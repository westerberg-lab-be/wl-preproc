"""Emit a SpikeGLX run: two imec streams (AP and LF -- NP 1.0 digitises the
action-potential and local-field-potential bands separately) and an NI
(`nidq`) stream, each an interleaved int16 .bin plus a .meta sidecar.

**The barcode is carried on an NI digital line, not on the imec SY channel.**
Spec section 4.5: "SpikeGLX handles imec-NI sync internally... The barcode
aligns SpikeGLX-as-a-whole to session time via one NI digital line. Fewer
moving parts; the imec SMA stays free." That last clause is the point — the
imec SY channel is emitted, because the format always carries one, but nothing
drives it. Section 12 picks the PXIe-6353 for exactly this reason: 32
hardware-timed Port 0 lines fit the 16-bit codes, the strobe and the barcode.

> This emitter drove the barcode onto imec SY from Phase 1a until Phase 1c-4,
> with a test asserting that layout. Nothing caught the divergence because no
> code extracted a SpikeGLX barcode until 1c-4 wrote one, and then its plan's
> test globbed `*.nidq.bin` and found nothing. The same class as spec section
> 4.2's impossible strobe: a spec number no code has executed yet is a
> hypothesis, and so is a fixture no reader has consumed.

Field names in the .meta are what SpikeInterface's reader requires. Where this
disagrees with the reader, the reader wins — it is the thing the pipeline will
actually use.
"""

from __future__ import annotations

import datetime
import zoneinfo
from pathlib import Path

import numpy as np
from wl_sync.barcode import encode

from wl_xpreproc.ephys.geometry import electrode_rows
from wl_xpreproc.synth.ohdpi import OHDPI_FPS, OHDPI_PRE_ROLL_S, eye_traces
from wl_xpreproc.synth.recipe import SYNTH_EPOCH, EyeCopy, ProbeSpec, SessionRecipe
from wl_xpreproc.synth.rhs import STROBE_WIDTH_S
from wl_xpreproc.synth.timeline import (
    SAMPLE_COUNT_ROUNDING_SLACK,
    apply_drift,
    code_word_span_s,
)
from wl_xpreproc.synth.truth import GroundTruth
from wl_xpreproc.synth.waveforms import correlated_noise, render_traces

AP_GAIN = 500.0
NOISE_UV = 8.0
UV_PER_BIT = 2.34375  # Neuropixels 1.0 at gain 500

# NP 1.0 digitises the two bands separately -- the NHP probe paper: "the action
# potential band (10 bits, 30 kHz, 5.7 uV mean input-referred noise) and local
# field potential (LFP) band (10 bits, 2.5 kHz)". Emitting only AP left 2b-3
# and 2b-8 with nothing to read.
LF_SAMPLE_RATE_HZ = 2500.0

# Amplitude of the planted laminar gradient, and the depth over which it turns
# over. A CSD is a second spatial derivative, so an LF band identical at every
# depth has a CSD of zero everywhere and "the reference preserved the laminar
# gradient" becomes unfalsifiable.
LFP_UV = 120.0
LFP_FREQ_HZ = 8.0

# The LF band's own seed offset. +1 is this file's AP band (write_spikeglx
# below); +3 is RHS's (rhs.py). +2 looks free from inside this file but is
# not: session.py's camera-drop RNG is also `recipe.seed + 2`, even though it
# lives outside synth/spikeglx.py entirely -- a survey for a free slot has to
# cover every emitter keyed off recipe.seed, not just this module's own.
# Distinct offsets exist so two streams never draw the same noise; this one
# had, silently, until now.
LF_SEED_OFFSET = 4

# The further probes' noise (`_write_quiet_probe`), drawn from
# `(recipe.seed, EXTRA_PROBE_SEED, index)`: a tuple seed is its own stream,
# distinct from every integer seed the other emitters derive.
EXTRA_PROBE_SEED = 5

# A different tick origin from the sync box, deliberately — see syncbox.py. It
# is shared by both of this system's streams: SpikeGLX starts and stops imec
# and NI together, which is what makes "spikeglx" one segment unit rather than
# two (spec section 8.3.1's `system`, not `device`).
SPIKEGLX_PRE_ROLL_S = 0.7

# The NI card samples the barcode at 30 kHz. Spec section 4.1: "Barcode
# consumers are only 30 kHz samplers (NI, Intan)" — so this matches imec's rate
# today by that constraint rather than by sharing a clock, and it is declared
# separately because nothing requires the two to agree. `extract_spikeglx`
# reads it out of the .meta rather than assuming it, and a test writes a .meta
# at a different rate to prove that: with every fixture in the repo at 30 kHz,
# a hardcoded rate is otherwise indistinguishable from a rate that was read.
NIDQ_SAMPLE_RATE_HZ = 30_000.0

# Which Port 0 line carries the barcode. Zero-based, and this project's wiring
# convention rather than anything SpikeGLX records: the digital word's lines are
# named XD0.. and carry no semantics. `wl_xpreproc/timebase/extract.py` states
# the consuming half of the same convention.
NIDQ_BARCODE_XD_LINE = 0

# Spec section 4.2's routing table gives the NI 16 data lines plus strobe, and
# section 12 picks the PXIe-6353 for the 32 hardware-timed Port 0 lines that
# requires. One digital word cannot carry all of it:
#
#   word 0, bit 0        barcode          (section 4.5 -- the timebase's own line)
#   word 0, bit 1        code strobe      (T1 = 500 us, section 4.2.1)
#   word 1, bits 0..15   the 16 data lines, latched at the strobe's FAR edge
#
# Eighteen lines -- barcode, strobe, 16 data -- do not fit in one 16-bit word,
# which is why NI (and `_nidq_meta.py`'s own docstring) saves a 32-line port as
# TWO digital words rather than one. The latch is the far edge of T1, so the
# data is sampled where the strobe falls, not where it rises: section 4.2.1,
# "T1 is the strobe pulse width, and the latching edge is its far end."
NIDQ_CODE_STROBE_XD_LINE = 1
NIDQ_N_DIGITAL_WORDS = 2

# `niAiRangeMax` of the meta: an int16 analog sample is `value * range / 32768` volts.
NIDQ_AI_RANGE_V = 5.0


# SpikeGLX's own type for each part number the generator writes (`pnToType`,
# SpikeGLX's Src-imro/IMROTbl.cpp): what `imDatPrb_type` holds, and what the
# `~imroTbl` header named before SpikeGLX 20260115. A type is shared across
# part numbers -- NP1030 and NP1032 are both 1030 -- so it is a table, not
# something derivable from the part number's digits. Only the part numbers
# the generator writes are held; another is refused, never written as 0.
SPIKEGLX_PROBE_TYPE: dict[str, int] = {"NP1000": 0, "NP1032": 1030}


def _spikeglx_type(part_number: str) -> int:
    try:
        return SPIKEGLX_PROBE_TYPE[part_number]
    except KeyError:
        raise ValueError(f"part number {part_number} has no SpikeGLX type in the generator's table "
                         f"({', '.join(SPIKEGLX_PROBE_TYPE)}), so its .meta cannot be written") from None


def _meta_text(
    recipe: SessionRecipe,
    n_samples: int,
    n_channels: int,
    bin_name: str,
    band: str = "ap",
    probe: ProbeSpec | None = None,
) -> str:
    """One imec stream's `.meta`, for `probe` -- `imec0`'s when not given."""
    probe = probe or recipe.probes()[0]
    n_ap = recipe.n_ap_channels
    file_bytes = n_samples * n_channels * 2
    sites = probe.sites(n_ap)
    rate = recipe.ap_sample_rate_hz if band == "ap" else LF_SAMPLE_RATE_HZ
    # SpikeInterface picks the stream apart on this pair: (n_ap, 0, 1) is an AP
    # file and (0, n_ap, 1) is an LF one. Getting it wrong yields a file the
    # reader opens as the wrong band rather than one it refuses.
    ap_lf_sy = f"{n_ap},0,1" if band == "ap" else f"0,{n_ap},1"

    # The header names the probe's type, or from SpikeGLX 20260115 its part
    # number, then the channel count. (It once wrote the channel count first,
    # which probeinterface before 0.4 never read.)
    probe_type = _spikeglx_type(probe.part_number)
    first = probe.part_number if recipe.imro_header == "part_number" else probe_type
    imro = f"({first},{n_ap})" + "".join(
        f"({c} {probe.bank} 0 {int(AP_GAIN)} 250 1)" for c in range(n_ap)
    )
    chan_map = (
        f"({n_ap},0,1)"
        + "".join(f"(AP{c};{c}:{c})" for c in range(n_ap))
        + f"(SY0;{n_ap}:{n_ap})"
    )
    # Read from probeinterface's offline table rather than fabricated. The
    # fabricated version alternated x between 16 and 48, which is not the
    # layout of any probe -- NP1000's first four sites are (16,0), (48,0),
    # (0,20), (32,20). Nothing caught it because nothing read the map back.
    geom = f"({probe.part_number},1,0,70)" + "".join(
        f"({s['shank']}:{s['x_coord']:g}:{s['y_coord']:g}:1)" for s in sites
    )
    lines = [
        "typeThis=imec",
        # SpikeInterface's reader requires fileName — it reconstructs the original
        # path from it. Omitting it raises KeyError rather than degrading.
        f"fileName={bin_name}",
        f"imSampRate={rate:g}",
        f"nSavedChans={n_channels}",
        f"fileSizeBytes={file_bytes}",
        f"fileTimeSecs={n_samples / rate:.6f}",
        f"acqApLfSy={ap_lf_sy}",
        f"snsApLfSy={ap_lf_sy}",
        "imAiRangeMax=0.6",
        "imAiRangeMin=-0.6",
        "imMaxInt=512",
        f"imDatPrb_type={probe_type}",
        # The reader looks up probe geometry by part number in ProbeInterface's
        # table and raises if it is absent. Read from the recipe rather than
        # hardcoded NP1000 (Neuropixels 1.0) -- SessionRecipe.probe_part_number
        # is what lets a fixture name NP1032 instead.
        f"imDatPrb_pn={probe.part_number}",
        # The probe's serial: what an insertion is joined on (design spec
        # `2026-09-30-nwb-probes-design.md` section 2.1).
        f"imDatPrb_sn={probe.serial}",
        # Which channels were saved. ProbeInterface requires it to map the
        # imroTbl onto physical sites; "all" is the whole-probe case.
        "snsSaveChanSubset=all",
        # Sample index of the first sample in this file. Zero is correct here
        # because generated sessions always start at the beginning of their run;
        # omitting it makes the reader warn and assume the same thing.
        "firstSample=0",
        f"~imroTbl={imro}",
        f"~snsChanMap={chan_map}",
        f"~snsGeomMap={geom}",
    ]
    return "\n".join(lines) + "\n"


def write_spikeglx(
    dir_path: Path, recipe: SessionRecipe, truth: GroundTruth, drift_ppm: float = 0.0
) -> Path:
    rng = np.random.default_rng(recipe.seed + 1)
    fs = recipe.ap_sample_rate_hz
    n_samples = int((recipe.duration_s + SPIKEGLX_PRE_ROLL_S) * fs)
    n_channels = recipe.n_ap_channels + 1

    sites = recipe.recorded_sites()
    data = np.zeros((n_samples, n_channels), dtype=np.float64)
    if truth.units:
        data[:, :-1] = (
            render_traces(
                sites,
                truth.units,
                truth.spikes,
                n_samples=n_samples,
                sampling_rate_hz=fs,
                noise_uv=NOISE_UV,
                seed=recipe.seed + 1,
                time_offset_s=SPIKEGLX_PRE_ROLL_S,
                drift_ppm=drift_ppm,
            )
            / UV_PER_BIT
        )
    else:
        # Timing-only fixtures plant no units. Paying for template rendering to
        # validate a barcode is waste, and every Phase 1c recipe is this case.
        data[:, :-1] = rng.normal(0.0, NOISE_UV / UV_PER_BIT, (n_samples, n_channels - 1))

    # The SY channel is emitted and left at zero. `snsApLfSy` declares it, so a
    # reader expects the column and reshaping breaks without it — but nothing
    # drives it, because spec section 4.5 keeps the imec SMA free and puts the
    # barcode on NI instead. A fixture that drove a barcode here would describe
    # a rig nobody is going to build.
    data[:, -1] = 0

    bin_path = dir_path / f"{recipe.session_id}_imec0.ap.bin"
    data.astype(np.int16).tofile(bin_path)
    bin_path.with_suffix(".meta").write_text(
        _meta_text(recipe, n_samples, n_channels, bin_path.name), encoding="utf-8"
    )
    write_nidq(dir_path, recipe, truth, drift_ppm=drift_ppm)
    _write_lf(dir_path, recipe, truth, drift_ppm=drift_ppm)
    for index, probe in enumerate(recipe.extra_probes, start=1):
        _write_quiet_probe(dir_path, recipe, probe, index)
    if recipe.spikeglx_restart is not None:
        _restart(dir_path, recipe)
    # The imec binary, not the NI one: it is the stream the TRUNCATED_FILE fault
    # truncates and the one every existing caller means by "the SpikeGLX file".
    return bin_path


def _write_lf(dir_path: Path, recipe: SessionRecipe, truth: GroundTruth, drift_ppm: float) -> Path:
    """The LFP band: a depth-varying low-frequency field, no spikes.

    Spikes are deliberately absent rather than low-passed away. The AP band is
    where they are ground truth; a filtered copy of them here would be a second
    representation of one fact, free to disagree with the first.
    """
    fs = LF_SAMPLE_RATE_HZ
    n_samples = int((recipe.duration_s + SPIKEGLX_PRE_ROLL_S) * fs)
    n_channels = recipe.n_ap_channels + 1
    sites = recipe.recorded_sites()

    data = np.zeros((n_samples, n_channels), dtype=np.float64)
    if truth.units:
        data[:, :-1] = correlated_noise(
            sites, n_samples, fs, NOISE_UV, seed=recipe.seed + LF_SEED_OFFSET
        )
        ys = np.array([s["y_coord"] for s in sites], dtype=float)
        # np.ptp(), not ys.ptp(): NumPy 2.0 removed the method, and this repo runs 2.4.
        depth = (ys - ys.min()) / max(float(np.ptp(ys)), 1.0)
        t = np.arange(n_samples, dtype=float) / fs
        # `t` is already a DEVICE-sample time axis (sample index / nominal
        # fs) -- unlike every other apply_drift call in this file (the spike
        # times above, and the barcode/code-word times in write_nidq), which
        # all start from a SESSION time and convert forward. Running a device
        # axis back through apply_drift applied its session->device contract
        # backwards: a session-time f Hz signal appears at
        # f/(1+drift_ppm*1e-6) once read off the device's own sample clock,
        # not f*(1+drift_ppm*1e-6). Unreachable today -- no recipe combines
        # drift_ppm with n_units -- but wrong regardless.
        phase = np.sin(2 * np.pi * LFP_FREQ_HZ * t / (1.0 + drift_ppm * 1e-6))
        data[:, :-1] += np.outer(phase, LFP_UV * np.cos(np.pi * depth))
    else:
        # Timing-only fixtures plant no units -- the same case write_spikeglx's
        # AP-band branch above handles, and for the same reason: give the band
        # a real noise floor rather than leaving it bit-for-bit zero. A
        # uniformly-zero band would be labelled `dead` on every channel by any
        # detector and has zero PSD -- a fixture describing hardware nobody
        # owns, the same category §1 corrected for the rest of the generator.
        rng = np.random.default_rng(recipe.seed + LF_SEED_OFFSET)
        data[:, :-1] = rng.normal(0.0, NOISE_UV, (n_samples, n_channels - 1))

    data /= UV_PER_BIT
    data[:, -1] = 0
    bin_path = dir_path / f"{recipe.session_id}_imec0.lf.bin"
    data.astype(np.int16).tofile(bin_path)
    bin_path.with_suffix(".meta").write_text(
        _meta_text(recipe, n_samples, n_channels, bin_path.name, band="lf"),
        encoding="utf-8",
    )
    return bin_path


def _write_quiet_probe(dir_path: Path, recipe: SessionRecipe, probe: ProbeSpec, index: int) -> None:
    """A further probe's AP and LF streams, `imec<index>`: a noise floor on
    every channel and the SY column at zero, as `write_spikeglx`'s own
    timing-only branch writes `imec0`'s. Seeded by a tuple rather than an
    offset from `recipe.seed`, so no survey of the other emitters' offsets
    (see `LF_SEED_OFFSET`) is needed to know it draws its own noise."""
    rng = np.random.default_rng((recipe.seed, EXTRA_PROBE_SEED, index))
    n_channels = recipe.n_ap_channels + 1
    for band, fs in (("ap", recipe.ap_sample_rate_hz), ("lf", LF_SAMPLE_RATE_HZ)):
        n_samples = int((recipe.duration_s + SPIKEGLX_PRE_ROLL_S) * fs)
        data = np.zeros((n_samples, n_channels), dtype=np.float64)
        data[:, :-1] = rng.normal(0.0, NOISE_UV / UV_PER_BIT, (n_samples, n_channels - 1))
        bin_path = dir_path / f"{recipe.session_id}_imec{index}.{band}.bin"
        data.astype(np.int16).tofile(bin_path)
        bin_path.with_suffix(".meta").write_text(
            _meta_text(recipe, n_samples, n_channels, bin_path.name, band=band, probe=probe), encoding="utf-8"
        )


def _restart(dir_path: Path, recipe: SessionRecipe) -> None:
    """Cut every stream of the run at the restart, as SpikeGLX stopping and
    starting again would: the first run keeps what was recorded before
    `at_s`, and the second what was recorded from `at_s + gap_s`. Each file's `.meta` is written again for what it now
    holds -- the second run's at `imec0`'s new bank when the restart changes
    it -- and `firstSample` stays 0, since each run starts its own count.

    **The second run takes SpikeGLX's own names, `<session_id>_g1_t0.nidq.bin`
    and `<session_id>_g1_t0.imec<N>.<band>.bin`**, while the first keeps the
    flat names every fixture already uses. spikeinterface's reader parses the
    gate from `_g<N>_t<N>.`; named `<session_id>_g1_imec0...` instead, both
    runs resolved to segment 0 and it refused the folder (measured,
    spikeinterface 0.104.8). With these names it reads two segments.

    The cut is at the stream's nominal rate, so under drift the streams' cuts
    differ by the drift over `at_s` -- microseconds, and nothing reads them
    finer than the barcodes each run carries."""
    restart = recipe.spikeglx_restart
    after = recipe if restart.probe_bank is None else recipe.model_copy(update={"probe_bank": restart.probe_bank})
    run = recipe.session_id
    streams = [(f"{run}.nidq.bin", f"{run}_g1_t0.nidq.bin", NIDQ_SAMPLE_RATE_HZ, None, None)]
    for index in range(len(recipe.probes())):
        for band, fs in (("ap", recipe.ap_sample_rate_hz), ("lf", LF_SAMPLE_RATE_HZ)):
            streams.append((f"{run}_imec{index}.{band}.bin", f"{run}_g1_t0.imec{index}.{band}.bin", fs, band, index))
    for name, name_after, fs, band, index in streams:
        n_channels = _nidq_n_channels(recipe) if band is None else recipe.n_ap_channels + 1
        data = np.fromfile(dir_path / name, dtype=np.int16).reshape(-1, n_channels)
        cut = round((restart.at_s + SPIKEGLX_PRE_ROLL_S) * fs)
        resume = round((restart.at_s + restart.gap_s + SPIKEGLX_PRE_ROLL_S) * fs)
        for target, part, source in ((dir_path / name, data[:cut], recipe), (dir_path / name_after, data[resume:], after)):
            part.tofile(target)
            text = (
                _nidq_meta_text(source, len(part), target.name)
                if band is None
                else _meta_text(source, len(part), n_channels, target.name, band=band, probe=source.probes()[index])
            )
            target.with_suffix(".meta").write_text(text, encoding="utf-8")


def _nidq_file_create_time(recipe: SessionRecipe) -> str:
    """SpikeGLX's `fileCreateTime`: the recording machine's local time of the
    NI's first sample, to the second, with no zone."""
    first_sample = SYNTH_EPOCH - datetime.timedelta(seconds=SPIKEGLX_PRE_ROLL_S)
    local = first_sample.astimezone(zoneinfo.ZoneInfo(recipe.nidq_timezone))
    return local.strftime("%Y-%m-%dT%H:%M:%S")


def _nidq_meta_text(recipe: SessionRecipe, n_samples: int, bin_name: str) -> str:
    """The `.nidq.meta` fields SpikeInterface's reader actually consumes.

    `snsMnMaXaDw` is the NI channel-type census — multiplexed neural,
    multiplexed aux, non-muxed analog, digital words — and the reader slices
    gains by it, so `0,0,0,2` says this file is two digital word channels and
    nothing else: word 0 (barcode, bit 0, and strobe, bit 1) and word 1 (the 16
    data lines, bits 0-15). `snsMnMaXaDw`'s fourth field is the one
    `read_nidq_meta` actually parses; `niXDChans1` and `~snsChanMap` are
    descriptive, but without them the reader reports zero digital channels and
    the barcode line is invisible to anything that asks the reader rather than
    the bytes.
    """
    n_xa = recipe.eye_copy.n_channels if recipe.eye_copy is not None else 0
    n_saved = n_xa + NIDQ_N_DIGITAL_WORDS
    file_bytes = n_samples * n_saved * 2
    # Written only with analog channels, so a file without them is the bytes it
    # always was. SpikeGLX lists a non-muxed analog channel as `XA<k>`, and the
    # word-0 and word-1 digital lines after them.
    analog_fields = [f"niXAChans1=0:{n_xa - 1}"] if n_xa else []
    analog_map = "".join(f"(XA{k};{k})" for k in range(n_xa))
    return "\n".join(
        [
            "typeThis=nidq",
            f"fileName={bin_name}",
            f"niSampRate={NIDQ_SAMPLE_RATE_HZ:g}",
            f"nSavedChans={n_saved}",
            f"fileSizeBytes={file_bytes}",
            f"fileTimeSecs={n_samples / NIDQ_SAMPLE_RATE_HZ:.6f}",
            f"acqMnMaXaDw=0,0,{n_xa},{NIDQ_N_DIGITAL_WORDS}",
            f"snsMnMaXaDw=0,0,{n_xa},{NIDQ_N_DIGITAL_WORDS}",
            # Gains for channel types this file has none of. The reader indexes
            # them unconditionally, so absent fields are a KeyError rather than
            # an unused default.
            "niMNGain=200",
            "niMAGain=1",
            "niAiRangeMax=5",
            "niAiRangeMin=-5",
            "firstSample=0",
            f"fileCreateTime={_nidq_file_create_time(recipe)}",
            *analog_fields,
            "niXDChans1=0:1",
            f"~snsChanMap=(0,0,{n_xa},{NIDQ_N_DIGITAL_WORDS},0){analog_map}(XD0;0:1)(XD1;0:15)",
        ]
    ) + "\n"


def _nidq_n_channels(recipe: SessionRecipe) -> int:
    """Channels per NI sample: the analog copy's, if any, then the digital words."""
    n_xa = recipe.eye_copy.n_channels if recipe.eye_copy is not None else 0
    return n_xa + NIDQ_N_DIGITAL_WORDS


# The eye tracker's processing delay (amendment 84, from the instrument's paper,
# 10.1016/j.jneumeth.2026.110693): 1.1 ms median with 0.1 ms IQR, and 2% of
# frames 10 ms or more, up to 50 ms. The DAC's 3-4 ms is `EyeCopy.lag_s`.
EYE_PROCESSING_MEDIAN_S = 1.1e-3
EYE_PROCESSING_IQR_S = 0.1e-3
EYE_SLOW_FRAME_FRACTION = 0.02
EYE_SLOW_FRAME_RANGE_S = (10e-3, 50e-3)

# Mixed in the copy, so that it is not any one column the matcher reads (78),
# and limited by `tanh` at this many standard deviations of the mix, so that it
# is not a linear map of the family the matcher fits jointly either: P1-P4
# (X, Y) explains R^2 0.880-0.930 of it over six seeds, in 10-frame means
# (0.997 at 3 SDs), while each 10 s window still reaches R 0.925-0.94 at the
# least, 0.96 at the median, and its pairs lie within 0.07 ms of the truth
# (`tests/synth/test_eye_copy.py`).
EYE_COPY_X_WEIGHT = 0.7
EYE_COPY_Y_WEIGHT = 0.3
EYE_COPY_TANH_SCALE_SDS = 0.8

# An independent stream from the recipe's seed, so no other draw moves.
_EYE_COPY_SEED_KEY = 0xEC09


def eye_copy_frame_arrivals_s(recipe: SessionRecipe, copy: EyeCopy, ni_drift_ppm: float) -> np.ndarray:
    """When each eye frame's copy reaches the NI, in NI-file seconds: the frame's
    capture time, on the NI's clock, plus `lag_s`, the frame's own processing
    delay and any stall. Not sorted: a slow frame arrives after later ones, and
    the DAC writes whatever arrives when it arrives, so a slow frame is shown
    late (stale) for its own interval and never holds the frames behind it back."""
    n = int((recipe.duration_s + OHDPI_PRE_ROLL_S) * OHDPI_FPS)
    eye_ppm = dict(recipe.system_drift_ppm).get("ohdpi", recipe.drift_ppm)
    session_s = (np.arange(n) / OHDPI_FPS - OHDPI_PRE_ROLL_S) / (1.0 + eye_ppm * 1e-6)
    arrival = session_s * (1.0 + ni_drift_ppm * 1e-6) + SPIKEGLX_PRE_ROLL_S + copy.lag_s
    if copy.jitter:
        rng = np.random.default_rng([recipe.seed, _EYE_COPY_SEED_KEY])
        delay = rng.normal(EYE_PROCESSING_MEDIAN_S, EYE_PROCESSING_IQR_S / 1.349, n)
        slow = rng.random(n) < EYE_SLOW_FRAME_FRACTION
        delay[slow] = rng.uniform(*EYE_SLOW_FRAME_RANGE_S, int(slow.sum()))
        arrival = arrival + delay
    if copy.stall is not None:
        start_s, stop_s, extra_s = copy.stall
        arrival = arrival + np.where((session_s >= start_s) & (session_s < stop_s), extra_s, 0.0)
    return arrival


def _eye_copy_analog(recipe: SessionRecipe, copy: EyeCopy, n_samples: int, ni_drift_ppm: float) -> np.ndarray:
    """The NI's analog channels as int16: every channel noise of `noise_v`,
    and `copy.channel` the eye's copy (or noise alone, or flat).

    The value is `0.7 * (P1-P4 X) + 0.3 * (P1-P4 Y)` of the left eye, soft-limited
    by `tanh` at `EYE_COPY_TANH_SCALE_SDS` standard deviations of the mix, times
    `gain_v` (volts per pixel), plus `offset_v`, held per frame from its
    arrival, averaged over `smoothing_samples`, with noise, clipped at
    `clip_v`. A mixed, nonlinear map, never one column of the eye file the
    matcher reads, nor a linear map of a family of them (78).
    Volts become int16 by SpikeGLX's convention: full scale is the range, so a
    reader gets volts back as `value * 5 / 32768`."""
    rng = np.random.default_rng([recipe.seed, _EYE_COPY_SEED_KEY, 1])
    volts = rng.normal(0.0, copy.noise_v, (n_samples, copy.n_channels))
    k = copy.channel
    if copy.source == "eye":
        x, y = eye_traces(recipe, dict(recipe.system_drift_ppm).get("ohdpi", recipe.drift_ppm)).left_p1_minus_p4()
        mixed = EYE_COPY_X_WEIGHT * x + EYE_COPY_Y_WEIGHT * y
        scale = EYE_COPY_TANH_SCALE_SDS * float(np.std(mixed))
        per_frame = copy.gain_v * scale * np.tanh(mixed / scale) + copy.offset_v
        arrival = eye_copy_frame_arrivals_s(recipe, copy, ni_drift_ppm)
        # The frame shown at each sample is the last to have arrived (ties to the
        # later frame): arrival order, not frame order.
        first = np.ceil(arrival * NIDQ_SAMPLE_RATE_HZ).astype(np.int64)
        order = np.argsort(first, kind="stable")
        position = np.searchsorted(first[order], np.arange(n_samples), side="right") - 1
        held = per_frame[order[np.clip(position, 0, None)]]
        if copy.smoothing_samples > 1:
            held = np.convolve(held, np.ones(copy.smoothing_samples) / copy.smoothing_samples, mode="same")
        volts[:, k] += held
    elif copy.source == "flat":
        volts[:, k] = copy.offset_v
    np.clip(volts, -copy.clip_v, copy.clip_v, out=volts)
    counts = np.rint(volts * (32768.0 / NIDQ_AI_RANGE_V))
    return np.clip(counts, -32768, 32767).astype(np.int16)


def write_nidq(
    dir_path: Path, recipe: SessionRecipe, truth: GroundTruth, drift_ppm: float = 0.0
) -> Path:
    """The NI stream: two digital words carrying the barcode, the code strobe
    and the 16 data lines (spec section 4.2's routing table; section 12's
    PXIe-6353).

    One int16 per word per sample, interleaved word 0 then word 1 — which is
    how NI hardware-timed digital input arrives, and why isolating any one
    line downstream is a mask rather than a stride. Word 0 carries the barcode
    (bit 0) and the strobe (bit 1); word 1 carries the 16 data lines at bits
    0-15, because 18 lines do not fit in one 16-bit word.

    The same `SPIKEGLX_PRE_ROLL_S` origin as the imec stream, because SpikeGLX
    starts them together — and a different origin from the sync box's, so a
    pipeline that never computes an offset fails.
    """
    strobe_width = max(1, int(round(STROBE_WIDTH_S * NIDQ_SAMPLE_RATE_HZ)))

    # `code_word_span_s` -- shared with `synth/rhs.py` -- extends the buffer
    # past recipe.duration_s when SESSION_END lands after it, which
    # timeline.py's own spacing rule always does. Barcodes never need this;
    # code words do.
    session_span_s = code_word_span_s(recipe, truth, drift_ppm, STROBE_WIDTH_S)
    strobes = [
        (int(round((apply_drift(time_s, drift_ppm) + SPIKEGLX_PRE_ROLL_S) * NIDQ_SAMPLE_RATE_HZ)), word)
        for time_s, word in truth.code_words
    ]
    # One sample past the last strobe, low: the reader latches a word on its
    # strobe's falling edge, and a span that ends where the last pulse ends
    # leaves that pulse high to the file's end -- a word never latched. The
    # span above kept CI_RECIPE's SESSION_END only by rounding, and a session
    # whose blocks sit in runs lost it.
    n_samples = max(
        int((session_span_s + SPIKEGLX_PRE_ROLL_S) * NIDQ_SAMPLE_RATE_HZ) + SAMPLE_COUNT_ROUNDING_SLACK,
        max((sample + strobe_width for sample, _ in strobes), default=0) + 1,
    )
    control = np.zeros(n_samples, dtype=np.uint16)  # word 0: barcode + strobe
    data = np.zeros(n_samples, dtype=np.uint16)  # word 1: the 16 data lines

    for value, start_s in truth.barcodes:
        cursor = int(
            (apply_drift(start_s, drift_ppm) + SPIKEGLX_PRE_ROLL_S) * NIDQ_SAMPLE_RATE_HZ
        )
        for level, duration_us in encode(value):
            width = int(round(duration_us * 1e-6 * NIDQ_SAMPLE_RATE_HZ))
            # OR the line in rather than assigning the word: the strobe is the
            # same array, so an assignment here would clear it.
            if level and cursor + width <= n_samples:
                control[cursor : cursor + width] |= 1 << NIDQ_BARCODE_XD_LINE
            cursor += width

    # Strobe must be strictly narrower than the word spacing, or consecutive
    # strobes merge into one long high with no falling edge between them and
    # the words become uncountable. Phase 1b shipped exactly that defect: a
    # 1 ms pulse at 1 ms spacing rendered 31 words as 5 countable edges.
    for sample, word in strobes:
        if sample + strobe_width > n_samples:
            continue
        control[sample : sample + strobe_width] |= 1 << NIDQ_CODE_STROBE_XD_LINE
        data[sample : sample + strobe_width] = word & 0xFFFF

    bin_path = dir_path / f"{recipe.session_id}.nidq.bin"
    # NI writes every analog channel first, then digital word 0, then word 1;
    # without an `eye_copy` this stream has none, so each sample is (word 0, word 1).
    # `.view`, not `.astype`: values like Escape.BLOCK_START (0x8002) exceed
    # int16's signed range, and what this file needs written to disk is the
    # 16-bit pattern, which `.view` reinterprets by definition and round-trips
    # exactly through the reader's own `.astype(np.uint16)` on the other end.
    # `.astype` is a VALUE cast, and it neither raises nor warns on those
    # out-of-range values -- checked under `-W error` against numpy 2.4.6, an
    # earlier version of this comment claimed it would. It happens to produce
    # the identical bytes, by numpy's own unsigned-to-signed wraparound, so
    # the difference here is intent rather than output: `.view` says "these
    # bits", which is what the format specifies, while `.astype` says "these
    # values" and would go silently wrong the day the two stop coinciding.
    digital = np.column_stack((control, data)).view(np.int16)
    if recipe.eye_copy is None:
        interleaved = digital
    else:
        # Every analog channel first, as NI writes them, then the two words.
        analog = _eye_copy_analog(recipe, recipe.eye_copy, n_samples, drift_ppm)
        interleaved = np.column_stack((analog, digital))
    interleaved.tofile(bin_path)
    bin_path.with_suffix(".meta").write_text(
        _nidq_meta_text(recipe, n_samples, bin_path.name), encoding="utf-8"
    )
    return bin_path
