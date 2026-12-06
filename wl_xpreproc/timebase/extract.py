"""Per-system extraction of a barcode bit stream.

This module is the ONLY per-system code in Phase 1c-4. Everything downstream —
decode, rate fit, offset fit, residual, rejection, tier — is shared across all
five systems, because all five carry the same barcode (design spec section 2).

A sixth system costs one function here and one synthetic emitter. It touches no
table and no fit.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
from wl_sync.barcode import BIT_SLOT_US, FRAME_US, edges_from_samples

from wl_xpreproc.timebase.channels import bit_edges, column_chunks, n_values

if TYPE_CHECKING:
    from wl_xpreproc.timebase._syncbox_log import SyncBoxLog


def min_sample_rate_hz() -> float:
    """The lowest sampling rate that can decode a barcode, derived rather than
    written down.

    Decoding needs at least two samples per bit slot. `BIT_SLOT_US` is
    wl-sync's, so deriving from it means a change there fails a test here
    instead of silently invalidating every camera system's assumed rate. Design
    spec section 3: this project has twice shipped timing arithmetic that no
    code had executed.
    """
    return 2.0 / (BIT_SLOT_US / 1_000_000.0)


@dataclass(frozen=True)
class BitStream:
    """A digital line's edges in the device's OWN time, plus the rate that
    sampled them.

    Native time, not session time: converting to session time is the fit's job
    (`timebase/fit.py`), and keeping the two apart is what makes the transform
    reversible as design spec section 4.5 requires.
    """

    edges: tuple[tuple[int, int], ...]
    fs_hz: float
    n_samples: int
    #: `(start_us, end_us)` per dropped-frame gap, in this stream's own time
    #: base -- the same one `edges` and `Barcode.start_us` use. Each spans the
    #: LAST KNOWN sample to the NEXT KNOWN one: the level is known at both
    #: ends and unknown strictly between, so bracketing is the conservative
    #: choice and is what makes a word overlapping either half-interval
    #: untrustworthy. Empty for every extractor but `extract_ohdpi`.
    gaps: tuple[tuple[int, int], ...] = ()
    #: Total frames absent across `gaps`. Carried rather than derived from the
    #: spans, which are rounded microseconds and cannot be inverted exactly at
    #: an arbitrary rate.
    n_frames_missing: int = 0

    def __post_init__(self) -> None:
        floor = min_sample_rate_hz()
        if self.fs_hz < floor:
            raise ValueError(
                f"{self.fs_hz} Hz is below the {floor} Hz floor for decoding a "
                f"{BIT_SLOT_US} us bit slot: at least two samples per bit are "
                "needed, so this stream cannot yield a barcode at all"
            )


def barcode_clear_of_gaps(barcode, gaps) -> bool:
    """Whether every sample this word was decoded from was actually recorded.

    **`decode_edges` cannot answer this, and that is the whole reason this
    exists.** It discards *unverifiable* frames -- ones failing its wrapper
    and trailer checks. A transition lost inside a gap produces no edge at
    all, so `_level_at` simply reports the level that was held; if the lost
    transition is in the data region rather than a wrapper, every structural
    check still passes and one bit decodes to the WRONG VALUE. The frame is
    not unverifiable. It is plausible and wrong. At 500 Hz a bit slot is 2.5
    samples, so a single dropped frame is about four tenths of a bit --
    enough to swallow a narrow pulse whole.

    Half-open at both ends: a word ending exactly where a gap opens, or
    opening exactly where one closes, is kept, because the sample at each gap
    boundary is a known one.
    """
    stop_us = barcode.start_us + FRAME_US
    return not any(
        barcode.start_us < gap_end and gap_start < stop_us
        for gap_start, gap_end in gaps
    )


# The sync box logs at microsecond resolution, so its "sampling rate" is
# nominal: it is not a sampled line at all. 1 MHz is stated rather than
# measured, and is only ever used to satisfy BitStream's floor check.
_SYNCBOX_NOMINAL_FS_HZ = 1_000_000.0


def extract_syncbox(path: Path) -> BitStream:
    """The sync box's log as a stream: its extent alone (`syncbox_stream`).
    Its barcodes are its `B` records, which `timebase/segments.py::
    syncbox_scans` reads as they are; until 2026-11 this rendered them into
    edges through `wl_sync.barcode.encode` for every stage to decode back,
    which lost a barcode within 400 ms of tick 0 and read every log once more
    than needed (design spec `2026-11-04-syncbox-header-design.md` section 5)."""
    from wl_xpreproc.timebase._syncbox_log import read_syncbox_log

    return syncbox_stream(read_syncbox_log(path))


def syncbox_stream(log: SyncBoxLog) -> BitStream:
    """One segment's extent, in its own ticks: from tick 0, the box's clock's
    origin, to the end of its last barcode frame, as every device's stream
    runs from its first sample to its last. No edges: nothing reads them."""
    last_us = max((tick_us for _value, tick_us in log.barcodes), default=None)
    return BitStream(edges=(), fs_hz=_SYNCBOX_NOMINAL_FS_HZ, n_samples=0 if last_us is None else last_us + FRAME_US)


# Which digital-in line carries the barcode is this project's wiring
# convention, not something the Intan header records: its digital channels are
# named DIGITAL-IN-00.. and carry no semantics. So it is stated here rather than
# discovered. (The sync box needs no such constant: it logs the barcodes it
# emits as records of their own, `_syncbox_log.py`.)
# Zero-based, and it is bit 0 that `wl_xpreproc/synth/rhs.py` drives -- but the
# authority for January is the rig's wiring, so this constant is the one place
# to change when that is measured rather than assumed.
RHS_BARCODE_DIGITAL_BIT = 0

# Public, not `_`-prefixed: `events/extract.py`'s `extract_rhs_witness` reads
# the same vendor file and had the literal a second time. The two modules are
# production peers -- `timebase` and `events` -- and Intan's own filename can
# never legitimately differ between them, so there is nothing for a second copy
# to express. (This is NOT the case `events/agreement.py`'s
# `MIN_CODE_WORD_SLOT_S` restates rather than imports: that one crosses from
# production into `synth` fixture generation, and its value is EXPECTED to
# diverge once a real behavioural stack is chosen.) The layering objection to
# importing across the two packages was already spent: `extract_rhs_witness`
# imports three names from `timebase._rhs_header`, a private module, to find
# the very directory it then reads this file from.
RHS_DIGITAL_IN_FILENAME = "digitalin.dat"


def extract_rhs(session_dir: Path) -> BitStream:
    """The barcode line out of an Intan RHS session's digital-in file.

    `session_dir` is the session's `rhs/` system directory. The rate comes from
    that recording's own `info.rhs`, never from a constant here: the RHS
    controller's clock is independent of every other system's by construction,
    and a rate assumed rather than read is a fit wrong by exactly the ratio
    nobody checked.

    `digitalin.dat` is one uint16 word per sample -- so the whole 16-line port
    is one array and isolating the barcode is a mask, not a stride.
    """
    from wl_xpreproc.timebase._rhs_header import (
        INFO_FILENAME,
        find_recording_dir,
        read_sample_rate_hz,
    )

    recording_dir = find_recording_dir(session_dir)
    fs_hz = read_sample_rate_hz(recording_dir / INFO_FILENAME)
    digital_path = recording_dir / RHS_DIGITAL_IN_FILENAME
    if not digital_path.is_file():
        raise FileNotFoundError(
            f"{digital_path}: the recording has an {INFO_FILENAME} but no "
            f"{RHS_DIGITAL_IN_FILENAME}, so it carries no barcode line"
        )
    # One channel of one word, read in chunks (`timebase/channels.py`).
    return BitStream(
        edges=bit_edges(column_chunks(digital_path, 1, 0, np.uint16), RHS_BARCODE_DIGITAL_BIT, fs_hz),
        fs_hz=fs_hz,
        n_samples=n_values(digital_path, np.uint16),
    )


# The consuming half of `wl_xpreproc/synth/spikeglx.py`'s wiring convention:
# which Port 0 line the barcode is on. Zero-based. SpikeGLX records the digital
# lines' existence (`niXDChans1`) but nothing about their meaning, so this is
# stated here rather than discovered -- the same shape as the RHS digital bit.
NIDQ_BARCODE_XD_LINE = 0

_NIDQ_META_SUFFIX = ".meta"


def extract_spikeglx(nidq_bin: Path) -> BitStream:
    """The barcode line out of a SpikeGLX `.nidq.bin`.

    **The NI stream, not imec.** Spec section 4.5: SpikeGLX handles imec-NI sync
    internally, and the barcode aligns SpikeGLX-as-a-whole through one NI
    digital line, leaving the imec SMA free. Pointing this at an `.ap.bin`
    would find a silent SY channel.

    The rate comes from the companion `.meta`, never from a constant here: a
    rate assumed rather than read is a fit that is wrong by exactly the ratio
    nobody checked.

    NI saves interleaved int16 -- any analog channels first, then the digital
    words -- so the barcode's word is at a stride the sidecar's census
    determines. A guessed channel count does not fail here; it reads a strided
    mixture of analog channels as though it were a digital line.
    """
    from wl_xpreproc.timebase._nidq_meta import read_nidq_meta

    meta_path = nidq_bin.with_suffix(_NIDQ_META_SUFFIX)
    if not meta_path.is_file():
        raise FileNotFoundError(
            f"{meta_path}: a SpikeGLX binary carries its shape and its sampling "
            "rate in this sidecar, and neither can be recovered from the "
            f"binary alone, so {nidq_bin.name} cannot be read without it"
        )
    meta = read_nidq_meta(meta_path)

    n_int16 = n_values(nidq_bin, np.int16)
    if n_int16 % meta.n_channels:
        raise ValueError(
            f"{nidq_bin}: {n_int16} int16 samples do not divide into "
            f"the {meta.n_channels} channels {meta_path.name} declares; the "
            "file is truncated mid-sample or the sidecar describes a different "
            "recording"
        )
    # The first digital word. `n_analog_channels` is its offset because NI
    # writes every analog channel ahead of every digital one, and a second
    # word -- how a 32-line port is saved -- would follow this one. Read
    # through a memory map in chunks, never the whole file (design spec
    # `2026-11-14-scaling-long-sessions-design.md` section 4.1).
    words = column_chunks(nidq_bin, meta.n_channels, meta.n_analog_channels, np.int16)

    return BitStream(
        edges=bit_edges(words, NIDQ_BARCODE_XD_LINE, meta.sample_rate_hz),
        fs_hz=meta.sample_rate_hz,
        n_samples=n_int16 // meta.n_channels,
    )


def extract_ohdpi(path: Path) -> BitStream:
    """The barcode line out of an OpenIrisDPI per-frame recording.

    At 500 Hz this is 2.5 samples per 5 ms bit -- the thinnest decoding margin
    in the design (design spec section 3), and `BitStream`'s floor check is what
    turns a recording below it into a refusal rather than an empty decode.

    The rate is **measured from the file's own timestamps** rather than taken
    from a constant. Design spec section 3.1 is why that matters here more than
    elsewhere: an edge is known only to within one sample period, which is 2 ms
    at this rate -- three orders of magnitude worse than the 33 us at 30 kHz,
    and larger than a whole frame. A rate that is also wrong compounds it.

    Columns were **verified against a real recording** on 2026-08-30; they live
    in `wl_xpreproc/eye/ohdpi.py`, which is the format's only reader. The sync
    line is `Int0` and the bit within it is `eye.ohdpi.SYNC_BIT_INDEX` -- rig
    wiring, and the one thing here another rig can change.
    """
    from wl_xpreproc.eye.ohdpi import SYNC_BIT_INDEX, read_ohdpi

    recording = read_ohdpi(path)
    # **The sample-index-to-time map is CORRECTED, not refused.**
    # `wl_sync.barcode.edges_from_samples` times each edge as
    # `round(index / fs_hz * 1e6)` -- a row's POSITION. Drop a frame and every
    # later edge is early by the missing frames' duration. The file states
    # exactly which frames are absent, in its own frame-number column, so the
    # trace is rebuilt at true length and the position becomes the true sample
    # index again. wl-sync is untouched: it owns the format the hardware
    # emits, and a second copy of that codec here would be free to drift.
    #
    # `np.repeat` IS hold-previous fill -- a row spanning a gap repeats its own
    # level across the missing slots, so NO TRANSITION IS INVENTED. That is
    # conservative rather than correct (the line may well have transitioned in
    # the hole), which is exactly why `segments.scan_system` then discards any
    # barcode overlapping a gap. See the design spec, sections 2 and 3.
    #
    # `read_ohdpi` already refuses a recording too short to establish a rate,
    # so `offsets[-1]` is always defined here.
    offsets = recording.frame_numbers - recording.frame_numbers[0]
    counts = np.diff(np.append(offsets, offsets[-1] + 1))
    bits = np.repeat((recording.digital >> SYNC_BIT_INDEX) & 1, counts)

    def _at(sample: int) -> int:
        return round(int(sample) / recording.fs_hz * 1_000_000)

    gaps = tuple(
        (_at(offsets[index]), _at(offsets[index + 1]))
        for index in np.flatnonzero(counts > 1)
    )
    return BitStream(
        edges=tuple(edges_from_samples(list(bits), fs_hz=recording.fs_hz)),
        fs_hz=recording.fs_hz,
        n_samples=int(bits.size),
        gaps=gaps,
        n_frames_missing=int(counts.sum() - counts.size),
    )


def extract_bcam(sidecar_path: Path) -> BitStream:
    """The barcode line out of a behaviour-camera sidecar.

    Both fields this needs -- `digital_line` and `frame_rate_hz` -- are
    **proposed additions to a published contract** (design spec section 13), so
    a sidecar written before the FLIR project adopts them carries neither. This
    refuses such a file by name rather than falling back on
    `wl_xpreproc.synth.CAMERA_FPS`: that constant is the rate the FIXTURE runs
    at, and a consumer that reads one while meaning the other is wrong by
    exactly the ratio nobody checks. Refusing is what makes bcam alignment
    "specified and unavailable" true rather than "silently wrong", and it is
    why no fallback path exists -- an unexercised fallback is the defect this
    project's checkpoint records three times over.

    Note that `dropped_frame_ids` is deliberately not consulted. Frame times
    here are known by construction, because section 4.6 requires the sync box
    to trigger the camera, so a dropped frame costs the samples it would have
    carried and shifts nothing after it. What that can cost is a barcode
    overlapping the gap, which surfaces downstream as a barcode this system did
    not recover -- not as a silent offset.
    """
    from wl_xpreproc.contracts.sidecar import read_sidecar

    sidecar = read_sidecar(sidecar_path)
    if sidecar.frame_rate_hz is None:
        raise ValueError(
            f"{sidecar_path}: no frame_rate_hz. A per-frame digital line cannot "
            "be timed without the rate that sampled it, and assuming the "
            "generator's rate would substitute the fixture's camera for this "
            "one. The field is a pending amendment to a published contract -- "
            "see the Phase 1c-4 design spec, section 13"
        )
    if sidecar.digital_line is None:
        raise ValueError(
            f"{sidecar_path}: no digital_line, so this camera recorded no sync "
            "line and cannot be aligned. The field is a pending amendment to a "
            "published contract -- see the Phase 1c-4 design spec, section 13"
        )

    return BitStream(
        edges=tuple(
            edges_from_samples(list(sidecar.digital_line), fs_hz=sidecar.frame_rate_hz)
        ),
        fs_hz=sidecar.frame_rate_hz,
        n_samples=len(sidecar.digital_line),
    )


# One extractor per system, and the set equality against `SYSTEMS` is asserted
# in the tests. That assertion is this phase's completeness claim: a system in
# `SYSTEMS` with no extractor is one that silently never aligns -- no Segment,
# no timebase, no coverage row, and nothing anywhere reporting the gap.
#
# The `Path` each takes is **one recording**, which is a file for four of the
# five and a directory for `rhs`, because Intan's "One File Per Signal Type"
# layout makes a recording a directory:
#
#     syncbox   the .log file
#     spikeglx  the .nidq.bin file    (NOT the imec .ap.bin -- spec 4.5)
#     rhs       the recording directory, or the system directory holding it
#     ohdpi     the per-frame recording file
#     bcam      the sidecar .yaml
#
# One recording is also one Segment candidate, which is why the unit is the
# recording rather than the system directory: section 4.1 rejects or accepts
# files individually.
EXTRACTORS: dict[str, Callable[[Path], BitStream]] = {
    "syncbox": extract_syncbox,
    "spikeglx": extract_spikeglx,
    "rhs": extract_rhs,
    "ohdpi": extract_ohdpi,
    "bcam": extract_bcam,
}


# How to find one system's recordings inside its session directory. Per-system
# knowledge, so it lives here beside EXTRACTORS rather than in `segments.py`:
# this module's contract is that it is the ONLY per-system code in the phase,
# and file layout is exactly that kind of knowledge.
#
# `rhs` is absent because its recording is a DIRECTORY, not a file, and is
# found by looking for an `info.rhs` rather than by a glob -- see below.
_RECORDING_GLOBS: dict[str, str] = {
    "syncbox": "*.log",
    # NOT "*.bin": that would also match the imec `.ap.bin`, whose SY channel
    # spec 4.5 deliberately leaves undriven. Extracting from it would yield a
    # silent line and a file rejected for `no_barcode` -- a diagnosis pointing
    # at a dead cable when the real fault is a glob.
    "spikeglx": "*.nidq.bin",
    # OpenIris writes `<session>.txt`. NOT "*.csv", which this shipped with and
    # which matches nothing real -- `find_recordings` returned an empty list on
    # every genuine session.
    "ohdpi": "*.txt",
    "bcam": "*.yaml",
}

# Names a system's glob matches that are not recordings. OpenIris writes
# `<session>-events.txt` into the same folder as `<session>.txt`, and it is a
# different format entirely -- the same class of hazard the spikeglx glob
# comment above describes, where a pattern quietly matching the wrong sibling
# produces a diagnosis pointing at the wrong fault.
#
# An explicit suffix list rather than a cleverer glob (e.g. "*[!s].txt", which
# also happens to exclude only "-events.txt" here): that pattern's exclusion
# criterion is "the stem does not end in s", which has nothing to do with the
# actual reason and would silently drop a session legitimately named
# "...-pass.txt". Encoding an accident of spelling instead of the intent is
# the shape of defect this repository keeps finding (Controller ruling,
# 2026-08-30, task 2).
_RECORDING_EXCLUDE_SUFFIXES: dict[str, tuple[str, ...]] = {
    "ohdpi": ("-events.txt",),
}


def find_recordings(system: str, system_dir: Path) -> list[Path]:
    """Every recording of one system, sorted, or empty if the directory is absent.

    An absent directory is not an error here. Device absence never blocks
    ingest (1c-2's rule), so a session whose `ohdpi` never ran has no `ohdpi`
    directory and that is an ordinary session, not a fault.

    Sorted so that populate order is deterministic. It does not affect the
    result -- segments are keyed by barcode value, which is monotonic by
    construction -- but an undefined order makes two runs of the same session
    write rows in different orders, and a diff between two runs then shows
    movement that is not a change.
    """
    if system not in EXTRACTORS:
        raise ValueError(f"unknown system: {system!r}, expected one of {sorted(EXTRACTORS)}")
    if not system_dir.is_dir():
        return []

    if system == "rhs":
        from wl_xpreproc.timebase._rhs_header import INFO_FILENAME

        if (system_dir / INFO_FILENAME).is_file():
            return [system_dir]
        return sorted(
            child
            for child in system_dir.iterdir()
            if child.is_dir() and (child / INFO_FILENAME).is_file()
        )

    excluded = _RECORDING_EXCLUDE_SUFFIXES.get(system, ())
    return sorted(
        path
        for path in system_dir.glob(_RECORDING_GLOBS[system])
        if not any(path.name.endswith(suffix) for suffix in excluded)
    )
