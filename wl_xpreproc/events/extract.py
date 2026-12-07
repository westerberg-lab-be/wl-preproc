# wl_xpreproc/events/extract.py
"""Per-system extraction of the event-code stream.

This module is the ONLY per-system code in Phase 1c-5, exactly as
`timebase/extract.py` is the only per-system code in 1c-4. Everything
downstream -- decode, trial assembly, agreement, tier -- is shared, because
every system carries the same protocol (design spec section 4.2).

**The three systems do not carry the same thing, and the return types say so.**
The sync box and the NI carry 16 data lines plus a strobe and yield WORDS. The
Intan RHS carries the strobe ONLY -- its 16 digital inputs cannot fit 16 data
lines plus strobe plus barcode -- and yields a WITNESS: a count and its timing,
never content. Returning empty words for the RHS would make a correct
strobe-only recording indistinguishable from a decode failure.

Native time throughout, never session time. Converting is the fit's job
(`timebase/fit.py`), and keeping them apart is what makes the transform
reversible as spec section 4.5 requires.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from wl_sync.log import CodeWord, read_log


@dataclass(frozen=True, slots=True)
class WordStream:
    """16-bit words with their native timestamps, from a full-code recorder."""

    words: tuple[tuple[int, int], ...]
    fs_hz: float


@dataclass(frozen=True, slots=True)
class StrobeWitness:
    """Strobe edges with no word content, from a strobe-only recorder.

    A distinct type from `WordStream` on purpose: spec section 4.7's tier B is
    "1 full-code record + >=1 independent strobe witness", so a witness is a
    real contribution rather than a degraded word stream, and the type system
    should not let one be mistaken for the other.
    """

    edge_samples: tuple[int, ...]
    fs_hz: float

    @property
    def n_edges(self) -> int:
        return len(self.edge_samples)


# `timebase/extract.py` names the barcode's line as RHS_BARCODE_DIGITAL_BIT = 0.
# The strobe is the next one, and it has no constant on the READING side yet --
# only `synth/rhs.py` names it, on the emitting side.
RHS_STROBE_DIGITAL_BIT = 1


# The sync box logs at microsecond resolution and is not a sampled line at all;
# 1 MHz is nominal, matching `timebase/extract.py`'s own treatment of it.
_SYNCBOX_NOMINAL_FS_HZ = 1_000_000.0


def extract_syncbox_words(path: Path) -> WordStream:
    """Words from the sync box log.

    The Pi decodes the 16 data lines itself and writes a `CodeWord` record, so
    there is nothing to decode here -- this is a read. `Edge` records in the
    same log are the barcode and are not words; letting one through would be a
    code nobody sent.
    """
    _header, records = read_log(path)
    words = tuple(
        (record.tick_us, record.word) for record in records if isinstance(record, CodeWord)
    )
    return WordStream(words=words, fs_hz=_SYNCBOX_NOMINAL_FS_HZ)


# Mirrors the emitter's allocation in `wl_xpreproc/synth/spikeglx.py`, which is
# spec section 4.2's routing table made concrete. TWO digital words: 18 lines do
# not fit in 16 bits, and NI saves a 32-line port as two words -- which is what
# section 12's PXIe-6353 was chosen for.
_NIDQ_STROBE_BIT = 1  # in digital word 0, beside the barcode at bit 0


def extract_nidq_words(nidq_bin: Path) -> WordStream:
    """Words from the NI digital line, each `(sample, word)`.

    **Latched at the strobe's FAR edge, not its rising one.** Spec section
    4.2.1: data and strobe assert together at the start of T1, and the latching
    edge is T1's far end -- so T1 IS the setup time rather than adding to it.
    Sampling the rising edge would read data that has been valid for zero
    microseconds; sampling the falling edge reads data valid for a full T1.

    **Timed at its RISING edge.** The sample a word carries is its pulse's
    first high sample, where the rig asserted it, as the sync box stamps its
    code words and as the NI's strobe is read against Intan's (design spec
    `2026-10-18-training-records-and-backup-clock-design.md`, amendment 49).
    Under the NI's clock these times are the session's events, and at the far
    edge each would be T1 late.
    """
    from wl_xpreproc.timebase._nidq_meta import read_nidq_meta

    meta_path = nidq_bin.with_suffix(".meta")
    meta = read_nidq_meta(meta_path)
    if meta.n_digital_words < 2:
        raise ValueError(
            f"{nidq_bin}: the sidecar declares {meta.n_digital_words} digital "
            "word(s), so this recording carries the barcode but no code lines. "
            "Spec section 4.2 routes 16 data lines plus strobe to the NI, which "
            "needs two words"
        )

    from wl_xpreproc.timebase.channels import column_chunks, n_values, strobe_words

    n_int16 = n_values(nidq_bin, np.int16)
    # The same guard, and the same message, `timebase/extract.py`'s
    # `extract_spikeglx` puts in front of the identical reshape. Both call
    # sites today reach this only after that sibling has already sized the same
    # file with the same divisor, so this is not covering a live gap -- it is
    # for a direct caller, and so that one module family does not describe the
    # same corruption two different ways (a bare numpy reshape error here, a
    # sentence naming the file and the sidecar there).
    if n_int16 % meta.n_channels:
        raise ValueError(
            f"{nidq_bin}: {n_int16} int16 samples do not divide into "
            f"the {meta.n_channels} channels {meta_path.name} declares; the "
            "file is truncated mid-sample or the sidecar describes a different "
            "recording"
        )
    # NI writes every analog channel before every digital word, so word 0 sits
    # at n_analog_channels and word 1 immediately after it. `extract_spikeglx`
    # takes word 0 for the barcode and already anticipates this second word.
    # Each is read through a memory map in chunks, never the whole file
    # (design spec `2026-11-14-scaling-long-sessions-design.md` section 4.1).
    #
    # Falling edges: high at i, low at i+1. The word is read at i, the last
    # sample the strobe was still asserted, and timed at its pulse's first
    # (`timebase/channels.py::strobe_words`).
    words = strobe_words(
        column_chunks(nidq_bin, meta.n_channels, meta.n_analog_channels, np.int16),
        column_chunks(nidq_bin, meta.n_channels, meta.n_analog_channels + 1, np.int16),
        _NIDQ_STROBE_BIT,
    )
    return WordStream(words=words, fs_hz=meta.sample_rate_hz)


def extract_nidq_strobe_rises(nidq_bin: Path) -> StrobeWitness:
    """The NI's strobe rising edges, each a sample index, in chunks.

    The strobe bit of digital word 0 (`_NIDQ_STROBE_BIT`), read at the `.meta`'s
    rate and timed at its rising edge as `extract_nidq_words` times its words and
    as Intan's strobe is read (`extract_rhs_witness`): the two lines share their
    edges, and amendment 49 pairs them. Raises as `extract_nidq_words` does on a
    sidecar with fewer than two digital words, and on a file that does not divide
    into the sidecar's channels.
    """
    from wl_xpreproc.timebase._nidq_meta import read_nidq_meta
    from wl_xpreproc.timebase.channels import column_chunks, n_values, strobe_rises

    meta_path = nidq_bin.with_suffix(".meta")
    meta = read_nidq_meta(meta_path)
    if meta.n_digital_words < 2:
        raise ValueError(
            f"{nidq_bin}: the sidecar declares {meta.n_digital_words} digital "
            "word(s), so this recording carries the barcode but no code lines. "
            "Spec section 4.2 routes 16 data lines plus strobe to the NI, which "
            "needs two words"
        )
    n_int16 = n_values(nidq_bin, np.int16)
    if n_int16 % meta.n_channels:
        raise ValueError(
            f"{nidq_bin}: {n_int16} int16 samples do not divide into "
            f"the {meta.n_channels} channels {meta_path.name} declares; the "
            "file is truncated mid-sample or the sidecar describes a different "
            "recording"
        )
    rising = strobe_rises(
        column_chunks(nidq_bin, meta.n_channels, meta.n_analog_channels, np.int16),
        _NIDQ_STROBE_BIT,
    )
    return StrobeWitness(edge_samples=rising, fs_hz=meta.sample_rate_hz)


def extract_rhs_witness(session_dir: Path) -> StrobeWitness:
    """Strobe edges from the Intan RHS. A witness, never words.

    Spec section 4.2: RHS receives the strobe only. Its 16 digital inputs
    cannot fit 16 data lines plus the strobe plus the barcode, and the design
    permits that because the Pi is always present as a full-code recorder --
    a rule that "does not generalize back to the Pi", which is the sole
    recorder on training days.
    """
    import numpy as np

    from wl_xpreproc.timebase._rhs_header import (
        INFO_FILENAME,
        find_recording_dir,
        read_sample_rate_hz,
    )
    from wl_xpreproc.timebase.extract import RHS_DIGITAL_IN_FILENAME

    recording_dir = find_recording_dir(session_dir)
    fs_hz = read_sample_rate_hz(recording_dir / INFO_FILENAME)
    from wl_xpreproc.timebase.channels import column_chunks, strobe_rises

    # Read in chunks (`timebase/channels.py`), never the whole file.
    rising = strobe_rises(column_chunks(recording_dir / RHS_DIGITAL_IN_FILENAME, 1, 0, np.uint16),
                          RHS_STROBE_DIGITAL_BIT)
    return StrobeWitness(edge_samples=rising, fs_hz=fs_hz)
