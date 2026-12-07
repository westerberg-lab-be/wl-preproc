"""Fitting a device's clock to session time.

Two fits, at two scales, and the split is the design's central claim (spec
section 4.5):

* **Rate, once per `(system, session)`**, pooling every barcode across every one
  of that system's segments. A full session fits rate to well under 1 ppm.
* **Offset, once per `(system, segment)`**, from that segment's own barcodes,
  with the session rate held fixed.

A 3 s segment therefore never estimates its own rate. That is not a shortcut:
fitting rate locally from two barcodes spanning ~2 s yields ~16 ppm, which is
*worse* than inheriting a session-wide fit. The split also buys a free integrity
check -- a segment whose local barcodes disagree with the device-level rate
indicates a mis-assigned file or a device clock reset, and that surfaces as
`residual_us`, never as a silent millisecond error.

Pure numeric: no DataJoint, no file I/O, no `wl_xpreproc.synth`. It is testable
without a database, and the tables in `schema/timebase.py` store what it
returns rather than computing anything themselves.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from wl_sync.barcode import Barcode

# Rate needs a slope, and a slope needs two points. One barcode establishes a
# position and nothing else.
_MIN_BARCODES_FOR_RATE = 2


@dataclass(frozen=True, slots=True)
class RateFit:
    """One system's clock against session time, over a whole session.

    `fitted_rate_hz` and `drift_ppm` are two views of one number --
    `fitted_rate_hz == nominal_rate_hz * (1 + drift_ppm / 1e6)` -- and a test
    asserts they cannot disagree. Both are kept because the tables store the
    rate and the reports read the drift.
    """

    fitted_rate_hz: float
    drift_ppm: float
    n_matched: int
    residual_us_rms: float
    residual_us_max: float

    @property
    def scale(self) -> float:
        """Device seconds per session second: `1 + drift_ppm / 1e6`.

        The quantity every conversion actually uses, named so that callers do
        not each re-derive it from `drift_ppm` and get the sign wrong once.
        """
        return 1.0 + self.drift_ppm / 1e6


@dataclass(frozen=True, slots=True)
class OffsetFit:
    """One segment's position, with the session rate held fixed.

    `offset_s` is what you ADD to rate-corrected device time to get session
    time: `session_s = device_s / rate.scale + offset_s`. The direction is
    asserted in the tests rather than left here, because a sign error is a
    session-long shift that every residual reports as zero -- the fit is
    perfectly self-consistent in the wrong frame.
    """

    offset_s: float
    residual_us: float
    n_barcodes: int


def _matched_pairs(
    device_barcodes: Sequence[Barcode], reference_s: Mapping[int, float]
) -> list[tuple[float, float]]:
    """`(session_s, device_s)` for every barcode both sides recorded.

    **Matched by value, never by ordinal position.** A barcode value is a
    32-bit monotonic counter (spec section 4.1), so it identifies itself; two
    lists paired by index instead agree perfectly on clean data and are
    catastrophically wrong on exactly the data that matters, because one
    dropped barcode shifts every later pair by one. Parent spec section 4.2
    applies the same rule to trials, for the same reason.

    A device barcode absent from the reference is dropped rather than paired
    with a neighbour: the sync box is the reference, and a barcode it did not
    record is not evidence about this device's clock.
    """
    pairs = []
    for barcode in device_barcodes:
        session_s = reference_s.get(barcode.value)
        if session_s is not None:
            pairs.append((session_s, barcode.start_us / 1e6))
    return pairs


def fit_rate(
    device_barcodes: Sequence[Barcode],
    reference_s: Mapping[int, float],
    nominal_rate_hz: float,
) -> RateFit:
    """Least squares of device time against session time, over one segment's
    barcodes -- or over several that share one device clock origin.
    `fit_rate_across` with one segment; see there."""
    return fit_rate_across([device_barcodes], reference_s, nominal_rate_hz)


def fit_rate_across(
    segments: Sequence[Sequence[Barcode]],
    reference_s: Mapping[int, float],
    nominal_rate_hz: float,
) -> RateFit:
    """One rate from every segment's barcodes, each segment with its OWN
    intercept: this module's split, one rate per system and one offset per
    segment.

    `reference_s` maps barcode value to sync-box session time in seconds; the
    sync box defines session time, so it needs no fit of its own.

    **Why each segment keeps its own intercept.** Each recording's barcodes
    are timed from that recording's own first sample, so a restarted system
    -- SpikeGLX stopping and starting again, which a bank change requires --
    starts its count again at zero. Pooled under one intercept, as this fit
    was until the probes design (2026-09-30) found it, two runs read as a
    clock running at a fraction of its rate: measured, -951,278 ppm on a
    synthetic 15 s session restarted at 9 s. Centred within each segment, the
    slope is the same whichever origin each recording counts from, and a
    single segment fits exactly as before.

    Raises `ValueError` below two matched barcodes, or when no segment's
    barcodes span an interval, rather than returning the nominal rate and
    zero drift. That return would be a number which reads like a measurement
    and is not one -- the defect shape this project's checkpoint records
    repeatedly -- and the caller that must handle it is spec section 4.1's
    rejection path, which needs to know.
    """
    groups = [_matched_pairs(barcodes, reference_s) for barcodes in segments]
    return _fit_rate_from_pairs(groups, nominal_rate_hz, "barcode")


def fit_pairs_across(
    groups: Sequence[Sequence[tuple[float, float]]], nominal_rate_hz: float
) -> RateFit:
    """`fit_rate_across`, from matched `(session_s, device_s)` pairs.

    Each group is one recording's pairs and keeps its own intercept, for the
    reason `fit_rate_across` gives. The pairs need not be barcodes: a strobe's
    edges, matched across two devices, are pairs too, and the arithmetic does
    not care what the points were read from. Raises `ValueError` as
    `fit_rate_across` does, naming "pair" where it names "barcode".
    """
    return _fit_rate_from_pairs(groups, nominal_rate_hz, "pair")


def _fit_rate_from_pairs(
    groups: Sequence[Sequence[tuple[float, float]]], nominal_rate_hz: float, noun: str
) -> RateFit:
    """The centred least squares behind both public rate fits. `noun` is what
    one point is called in the refusals ("barcode" or "pair"), so each caller's
    errors speak its own vocabulary."""
    n = sum(len(pairs) for pairs in groups)
    if n < _MIN_BARCODES_FOR_RATE:
        raise ValueError(
            f"{n} {noun}{'' if n == 1 else 's'} matched the "
            f"reference, and a rate needs at least {_MIN_BARCODES_FOR_RATE}: "
            "one point establishes a position, not a slope"
        )

    # Centred least squares, centred per segment. Centring is not cosmetic
    # here: session times run to thousands of seconds and the slope is being
    # resolved to parts per million, so the uncentred normal equations lose
    # the very digits the fit exists to produce.
    means = [
        (sum(session for session, _ in pairs) / len(pairs), sum(device for _, device in pairs) / len(pairs))
        for pairs in groups
        if pairs
    ]
    groups = [pairs for pairs in groups if pairs]
    covariance = sum(
        (session - mean_session) * (device - mean_device)
        for pairs, (mean_session, mean_device) in zip(groups, means, strict=True)
        for session, device in pairs
    )
    variance = sum(
        (session - mean_session) ** 2
        for pairs, (mean_session, _) in zip(groups, means, strict=True)
        for session, _device in pairs
    )
    if variance <= 0.0:
        raise ValueError(
            f"all {n} matched {noun}s share one session time within their segment, so no segment "
            "spans an interval and no rate can be fitted from them"
        )
    scale = covariance / variance

    # Residuals in the SESSION frame -- the error a downstream consumer would
    # actually make -- rather than in the device frame. The two differ by the
    # scale factor, which is a part-per-million effect on the residual itself
    # and so invisible; the reason to prefer the session frame is that it is
    # the frame the number is reported in.
    residuals_us = [
        abs((device - (mean_device - scale * mean_session)) / scale - session) * 1e6
        for pairs, (mean_session, mean_device) in zip(groups, means, strict=True)
        for session, device in pairs
    ]

    return RateFit(
        fitted_rate_hz=nominal_rate_hz * scale,
        drift_ppm=(scale - 1.0) * 1e6,
        n_matched=n,
        residual_us_rms=(sum(r * r for r in residuals_us) / n) ** 0.5,
        residual_us_max=max(residuals_us),
    )


def fit_offset(
    device_barcodes: Sequence[Barcode],
    reference_s: Mapping[int, float],
    rate_fit: RateFit,
) -> OffsetFit:
    """This segment's position, with `rate_fit`'s rate held fixed.

    The rate is an argument rather than something re-estimated here, and that
    is the whole point of the split -- see the module docstring.

    Raises `ValueError` on zero matched barcodes. Zero barcodes is not an offset
    of zero: it is unalignable, and spec section 4.1 sends the file to
    `RejectedSegment` with a reason rather than letting it become a segment
    positioned at the origin.
    """
    return _fit_offset_from_pairs(_matched_pairs(device_barcodes, reference_s), rate_fit, "barcode")


def fit_offset_to_pairs(
    pairs: Sequence[tuple[float, float]], rate_fit: RateFit
) -> OffsetFit:
    """`fit_offset`, from matched `(session_s, device_s)` pairs.

    Raises `ValueError` on no pairs, for the reason `fit_offset` gives.
    `OffsetFit.n_barcodes` counts the pairs: the field's name is older than
    the pairs that do not come from barcodes.
    """
    return _fit_offset_from_pairs(pairs, rate_fit, "pair")


def _fit_offset_from_pairs(
    pairs: Sequence[tuple[float, float]], rate_fit: RateFit, noun: str
) -> OffsetFit:
    """The mean-error offset behind both public offset fits; see `_fit_rate_from_pairs`
    for `noun`."""
    if not pairs:
        raise ValueError(
            f"no {noun}s in this segment matched the reference, so it cannot be "
            "positioned in session time at all -- which is a rejection with a "
            "reason, not an offset of zero"
        )

    scale = rate_fit.scale
    errors = [session - device / scale for session, device in pairs]
    offset_s = sum(errors) / len(errors)
    residuals_us = [abs(error - offset_s) * 1e6 for error in errors]

    return OffsetFit(
        offset_s=offset_s,
        residual_us=(sum(r * r for r in residuals_us) / len(residuals_us)) ** 0.5,
        n_barcodes=len(pairs),
    )
