"""Placing a later sync box clock back on session time.

A sync box that restarts starts a new clock: its process counts the same
oscillator from a new origin, so a later clock differs from session time's only
by an offset, and its rate is exactly 1 (spec 2026-12-01, wl-sync part 2,
§5.1 to §5.3). This module finds that offset, which it calls a *bridge*, and
says why when none is found.

* **The offset's origin (R1).** A tick `t` of a later clock is
  `(t - origin_us) / 1e6 + offset_s` in session seconds, where `origin_us` is
  `SyncBoxSession.origin_us`, session time's t = 0 tick. A clock's ticks in
  those units are its *clock seconds*, and session time's clock has offset 0.
* **The order (§5.2, R2).** A clock is placed by the first of: a device, in
  the fixed order `nidq`, `intan`, `ohdpi`, `bcam`; then the task PC. A device
  is a system: its recordings pool one rate, each with its own intercept, as
  `SystemTimebase` fits them (`fit_rate_across`, then `fit_offset` per
  recording). A clock a device placed is a reference for the next clock. A
  clock the task PC placed is not, since its error is too coarse to chain.
* **No guessed placement.** At least `MIN_BRIDGE_PAIRS` pairs, rate exactly 1,
  and the largest residual within the bridge's limit, or the clock is not
  placed and the reason is one of this module's fixed phrases, each short
  enough for `bridge_through`'s 64 characters.
* **No overlap (R11).** A candidate placement that would put its clock's first
  record before the previous placed clock's last record is refused, and the
  next bridge in order is tried.
* **The fill (§5.6, R7, R8).** A downtime between two placed clocks is filled
  with the NI's code words where the NI's first file covers both its ends and
  the two records agree, word for word, at each end.

Pure, as `timebase/fit.py` is: no DataJoint and no file I/O. Reading a
session's files into these inputs is the caller's.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from wl_sync.barcode import Barcode

from wl_preproc.contracts.events import DecodedEvent
from wl_preproc.events.agreement import MIN_CODE_WORD_SLOT_S
from wl_preproc.events.assemble import assemble
from wl_preproc.events.rigrecords import CHANGES_NAME, CONTROLS_NAME, RigRecords
from wl_preproc.events.rigruns import RigRun
from wl_preproc.events.rigtiming import (
    RIG_CLOCK_LIMIT_S,
    RigClock,
    code_times,
    fit_with_changes,
    join_codes,
    run_instants,
)
from wl_preproc.timebase.fit import OffsetFit, RateFit, fit_offset, fit_rate_across

if TYPE_CHECKING:
    from wl_preproc.timebase.segments import Downtime

logger = logging.getLogger(__name__)

# What placed a clock.
BRIDGE_DEVICE = "device"
BRIDGE_TASK_PC = "task_pc"
BRIDGE_NONE = "none"

# Through what it was placed.
THROUGH_NIDQ = "nidq"
THROUGH_INTAN = "intan"
THROUGH_OHDPI = "ohdpi"
THROUGH_BCAM = "bcam"
THROUGH_TASK_PC = "task_pc"

# An offset needs two pairs: one pair is a position that nothing checks.
MIN_BRIDGE_PAIRS = 2
# `tinyint unsigned` holds a clock's number (R21).
MAX_CLOCK = 255
# How far past each end of a downtime the NI's first file must reach (R7), and
# the window of the fill's guard (R8).
FILL_GUARD_S = 1.0
# A fill holds the NI's words strictly inside its ends by half a code-word slot
# (R8), so a word at either end is the box's own and is never filled twice.
FILL_EDGE_S = MIN_CODE_WORD_SLOT_S / 2

# The offset fit's two refusals.
TOO_FEW_PAIRS = f"fewer than {MIN_BRIDGE_PAIRS} pairs"
PAIRS_DISAGREE = "its pairs miss their mean past the limit"

# Why a clock was not placed: `bridge_through` on an unplaced clock, a
# `varchar(64)`. The detail goes to this module's logger.
NO_RECORDS = "it logged no barcode and no code word"
TOO_MANY_CLOCKS = "the box restarted more than 255 times in the session"
NO_DEVICE_NO_RIG = "no device placed it, and the session has no rig record"
NO_DEVICE_RIG_UNFITTED = "no device placed it, and the rig's clock did not fit"
NO_DEVICE_TOO_FEW = "no device placed it, and under 2 coded moments fell on it"
NO_DEVICE_MISSES = "no device placed it, and its coded moments miss by over 50 ms"
NO_DEVICE_OVERLAPS = "no device placed it, and the task PC's overlaps the clock before"
# Pre-flight P6: a first segment with no barcode is a clock earlier than session
# time's. This piece places only later clocks.
BEFORE_SESSION_TIME = "it ran before session time's clock, so it is not placed"

# Why a downtime was not filled, for `Loss.why`.
FILL_NO_NI = "no NI recording"
FILL_NO_LINE = "the NI's first file shares no barcode with session time"
FILL_NOT_COVERED = "the NI's first file does not cover it"
FILL_DISAGREES = "the NI's code words disagree with the box's within 1 s of it"


@dataclass(frozen=True, slots=True)
class Placement:
    """One later clock's bridge to session time, or why there is none.

    `through` is the device's source or `task_pc` on a placed clock, and the
    reason on an unplaced one. `offset_s` and the residuals are None on an
    unplaced clock, and its `n_pairs` is 0.
    """

    clock: int
    bridge: str
    through: str
    offset_s: float | None
    n_pairs: int
    residual_ms_rms: float | None
    residual_ms_max: float | None

    @property
    def placed(self) -> bool:
        return self.bridge != BRIDGE_NONE


@dataclass(frozen=True, slots=True)
class ClockOffset:
    """A later clock's offset at rate 1, with its pairs' residuals in ms."""

    offset_s: float
    n_pairs: int
    residual_ms_rms: float
    residual_ms_max: float


@dataclass(frozen=True, slots=True)
class Device:
    """One system's recordings, as a bridge reads them.

    Each recording is its gap-clear barcodes, `start_us` in that recording's own
    native microseconds. `limit_s` is the largest residual its bridge accepts:
    100 µs for the NI and Intan, one frame period for a camera.
    """

    through: str
    recordings: tuple[tuple[Barcode, ...], ...]
    nominal_rate_hz: float
    limit_s: float


@dataclass(frozen=True, slots=True)
class Fill:
    """A downtime between two placed clocks, in session seconds, and the NI's
    code words that fill it, or why they do not (`why`, for `Loss.why`)."""

    clock: int
    start_s: float
    stop_s: float
    words: tuple[tuple[float, int], ...] | None
    why: str | None
    source: str = "nidq"

    @property
    def filled(self) -> bool:
        return self.words is not None

    def holds(self, time_s: float) -> bool:
        """Whether `time_s` lies strictly inside the fill's edges (R8)."""
        return self.start_s + FILL_EDGE_S < time_s < self.stop_s - FILL_EDGE_S


def fit_clock_offset(pairs: Sequence[tuple[float, float]], limit_s: float) -> ClockOffset | str:
    """The offset of `(clock_s, session_s)` pairs at rate exactly 1.

    The offset is the mean of `session_s - clock_s`, and each residual is one
    difference's distance from it. Returns `TOO_FEW_PAIRS` below
    `MIN_BRIDGE_PAIRS`, and `PAIRS_DISAGREE` when the largest residual is past
    `limit_s`: a refusal, never a guessed offset.
    """
    if len(pairs) < MIN_BRIDGE_PAIRS:
        return TOO_FEW_PAIRS
    differences = [session_s - clock_s for clock_s, session_s in pairs]
    offset_s = sum(differences) / len(differences)
    residuals_s = [abs(d - offset_s) for d in differences]
    if max(residuals_s) > limit_s:
        return PAIRS_DISAGREE
    return ClockOffset(
        offset_s=offset_s,
        n_pairs=len(pairs),
        residual_ms_rms=math.sqrt(sum(r * r for r in residuals_s) / len(residuals_s)) * 1e3,
        residual_ms_max=max(residuals_s) * 1e3,
    )


def device_line(
    device: Device, reference: Mapping[int, float]
) -> tuple[RateFit, tuple[OffsetFit | None, ...]] | None:
    """The device's line against `reference`, by the existing fits unchanged.

    One rate pooled over its recordings, then each recording's offset where it
    shares a barcode with `reference`, and None where it shares none. None
    where the rate cannot be fitted.
    """
    try:
        rate = fit_rate_across(device.recordings, reference, device.nominal_rate_hz)
    except ValueError:
        return None
    offsets = tuple(
        fit_offset(recording, reference, rate)
        if any(barcode.value in reference for barcode in recording)
        else None
        for recording in device.recordings
    )
    return rate, offsets


def device_pairs(
    device: Device, reference: Mapping[int, float], later: Mapping[int, float]
) -> list[tuple[float, float]]:
    """`(clock_s, session_s)` for each of the device's barcodes on a later clock.

    `later` maps each of the later clock's kept barcodes, by value, to its
    clock seconds. A barcode gives a pair only from a recording the device's
    line positions, and its session time is that line's.
    """
    line = device_line(device, reference)
    if line is None:
        return []
    rate, offsets = line
    pairs = []
    for recording, offset in zip(device.recordings, offsets, strict=True):
        if offset is None:
            continue
        for barcode in recording:
            clock_s = later.get(barcode.value)
            if clock_s is not None:
                pairs.append((clock_s, barcode.start_us / 1e6 / rate.scale + offset.offset_s))
    return pairs


def task_pc_pairs(
    records: RigRecords,
    runs: Sequence[RigRun],
    streams: Sequence[tuple[int, Sequence[DecodedEvent]]],
    offsets: Mapping[int, float],
    clock: int,
) -> list[tuple[float, float]] | str:
    """`(clock_s, session_s)` for each of the task PC's coded moments on `clock`.

    A coded moment is a run's start or end row, a coded control or a coded
    change row, matched to its code by today's rule (spec §5.4): the n-th row
    of a code takes its n-th occurrence, counted across every clock in
    `streams`, in clock order (R5). `streams` holds each clock's decoded
    events in its clock seconds.

    The rig's clock is fitted on the moments of the clocks in `offsets`, the
    reference, each at its clock seconds plus its offset, as `time_records`
    fits it: without the change rows when with them it would not fit, and
    then they give no pair either. Each moment on `clock` is then its clock
    second and the session time the rig's clock gives its instant. Returns `NO_DEVICE_RIG_UNFITTED` when the rig's
    clock does not fit, and why goes to this module's logger.
    """
    # Each event is re-timed to its position in one stream, so `assemble` and
    # `code_times` keep the clocks' order, and `where` maps a position back.
    combined: list[DecodedEvent] = []
    where: list[tuple[int, float]] = []
    for stream_clock, events in streams:
        for event in events:
            where.append((stream_clock, event.time_s))
            combined.append(replace(event, time_s=float(len(combined))))

    runs_at: dict[int, tuple[float, float | None]] = {}
    for run in assemble(combined).runs:
        runs_at.setdefault(run.run_number, (run.start_s, run.end_s))
    positions = code_times(combined)
    control_at, _ = join_codes(records.controls, positions, CONTROLS_NAME)
    change_at, _ = join_codes(records.changes, positions, CHANGES_NAME)

    def coded(rows: Sequence, found: Sequence) -> list[tuple[float, int]]:
        return [(row.at, int(at)) for row, at in zip(rows, found, strict=True) if at is not None and row.at is not None]

    moments = [(at, int(position)) for at, position in run_instants(runs, runs_at)]
    controls = coded(records.controls, control_at)
    changes = coded(records.changes, change_at)

    def on_reference(found: list[tuple[float, int]]) -> list[tuple[float, float]]:
        return [(at, where[p][1] + offsets[where[p][0]]) for at, p in found if where[p][0] in offsets]

    pairs = on_reference([*moments, *controls])
    changed = on_reference(changes)
    fitted, dropped = fit_with_changes(pairs, changed)
    if not isinstance(fitted, RigClock):
        logger.warning(
            "the task PC does not place sync box clock %d: the rig's clock does not fit, since %s", clock, fitted
        )
        return NO_DEVICE_RIG_UNFITTED
    # Change rows the fit left out are left out of the pairs too: instants
    # that kept the rig's clock from fitting would refuse a placement that the
    # runs and controls alone give.
    found = [*moments, *controls] if dropped else [*moments, *controls, *changes]
    return [(where[p][1], fitted.session_time(at)) for at, p in found if where[p][0] == clock]


def _placed(clock: int, bridge: str, through: str, fit: ClockOffset) -> Placement:
    return Placement(
        clock=clock,
        bridge=bridge,
        through=through,
        offset_s=fit.offset_s,
        n_pairs=fit.n_pairs,
        residual_ms_rms=fit.residual_ms_rms,
        residual_ms_max=fit.residual_ms_max,
    )


def _unplaced(clock: int, reason: str) -> Placement:
    logger.warning("sync box clock %d is not placed: %s", clock, reason)
    return Placement(
        clock=clock,
        bridge=BRIDGE_NONE,
        through=reason,
        offset_s=None,
        n_pairs=0,
        residual_ms_rms=None,
        residual_ms_max=None,
    )


_TASK_PC_REFUSALS = {TOO_FEW_PAIRS: NO_DEVICE_TOO_FEW, PAIRS_DISAGREE: NO_DEVICE_MISSES}
# The reasons a task PC may give in place of pairs. Any other is a caller's
# fault, not a reason to store.
_TASK_PC_REASONS = frozenset({NO_DEVICE_NO_RIG, NO_DEVICE_RIG_UNFITTED, NO_DEVICE_TOO_FEW, NO_DEVICE_MISSES})


def place_in_order(
    clocks: Sequence[int],
    timed: int,
    reference: Mapping[int, float],
    later: Mapping[int, Mapping[int, float]],
    extents: Mapping[int, tuple[float, float]],
    devices: Sequence[Device],
    task_pc: Callable[[int, Mapping[int, float]], Sequence[tuple[float, float]] | str],
) -> tuple[Placement, ...]:
    """One placement per clock in `clocks`: every clock but `timed`, ascending.

    - `reference` maps session time's barcodes, by value, to session seconds.
      A clock a device places joins it, at its offset, for the next clock.
    - `later[c]` maps clock `c`'s kept barcodes to its clock seconds.
    - `extents[c]` is clock `c`'s first and last record, in clock seconds.
    - `devices` are tried in order, each to its own `limit_s`.
    - `task_pc(c, offsets)` is given the offset of `timed` (0.0) and of every
      device-placed clock so far, and returns its pairs on clock `c` or one of
      the `NO_DEVICE_*` reasons. Its pairs are held to `RIG_CLOCK_LIMIT_S`.

    Raises `ValueError` when `timed` is among `clocks`, and when `task_pc`
    returns a reason other than `NO_DEVICE_NO_RIG`, `NO_DEVICE_RIG_UNFITTED`,
    `NO_DEVICE_TOO_FEW` or `NO_DEVICE_MISSES`.
    """
    if timed in clocks:
        raise ValueError(f"session time's clock {timed} is among the clocks to place, and it has no bridge")
    reference = dict(reference)
    offsets: dict[int, float] = {timed: 0.0}
    previous_end = extents[timed][1] if timed in extents else -math.inf
    placements = []
    for clock in clocks:
        if clock > MAX_CLOCK:
            placements.append(_unplaced(clock, TOO_MANY_CLOCKS))
            continue
        if clock < timed:
            placements.append(_unplaced(clock, BEFORE_SESSION_TIME))
            continue
        if clock not in extents:
            placements.append(_unplaced(clock, NO_RECORDS))
            continue
        first_s, last_s = extents[clock]
        clock_later = later.get(clock, {})

        placement = None
        for device in devices:
            fit = fit_clock_offset(device_pairs(device, reference, clock_later), device.limit_s)
            if isinstance(fit, str):
                why = fit
            elif first_s + fit.offset_s < previous_end:
                why = (
                    f"its offset {fit.offset_s:.6f} s puts its first record at "
                    f"{first_s + fit.offset_s:.6f} s, before the clock before ends at {previous_end:.6f} s"
                )
            else:
                placement = _placed(clock, BRIDGE_DEVICE, device.through, fit)
                break
            logger.warning("%s did not place sync box clock %d: %s", device.through, clock, why)

        if placement is not None:
            offsets[clock] = placement.offset_s
            reference |= {value: s + placement.offset_s for value, s in clock_later.items()}
        else:
            pairs = task_pc(clock, dict(offsets))
            if isinstance(pairs, str):
                if pairs not in _TASK_PC_REASONS:
                    raise ValueError(
                        f"the task PC gave {pairs!r} for sync box clock {clock}, which is not one of its reasons"
                    )
                placements.append(_unplaced(clock, pairs))
                continue
            fit = fit_clock_offset(pairs, RIG_CLOCK_LIMIT_S)
            if isinstance(fit, str):
                placements.append(_unplaced(clock, _TASK_PC_REFUSALS[fit]))
                continue
            if first_s + fit.offset_s < previous_end:
                logger.warning(
                    "the task PC's offset %.6f s for sync box clock %d puts its first record at %.6f s, "
                    "before the clock before ends at %.6f s",
                    fit.offset_s,
                    clock,
                    first_s + fit.offset_s,
                    previous_end,
                )
                placements.append(_unplaced(clock, NO_DEVICE_OVERLAPS))
                continue
            placement = _placed(clock, BRIDGE_TASK_PC, THROUGH_TASK_PC, fit)

        previous_end = last_s + placement.offset_s
        placements.append(placement)
    return tuple(placements)


def fill_downtime(
    downtime: Downtime,
    box_codes: Sequence[tuple[float, int]],
    ni_codes: Sequence[tuple[float, int]],
    ni_barcodes_s: Sequence[float],
) -> Fill:
    """The NI's code words that fill `downtime`, or why none do (§5.6).

    Every input is in session seconds and in time order: the box's own
    `(time_s, code)` words, and the NI first file's words and barcodes, each
    placed by that file's line.

    - **Coverage (R7)** first: the NI's file holds a barcode at or before
      `start_s - FILL_GUARD_S` and one at or after `stop_s + FILL_GUARD_S`,
      or the downtime is `FILL_NOT_COVERED`.
    - **The guard (R8)** then counts words, not windows. The box's words in
      `[start_s - FILL_GUARD_S, start_s]` must equal, code for code and in
      order, as many of the NI's words ending at `start_s + FILL_EDGE_S`; and
      its words in `[stop_s, stop_s + FILL_GUARD_S]` as many of the NI's
      beginning at `stop_s - FILL_EDGE_S`. Otherwise `FILL_DISAGREES`. A count
      cannot cut a burst at the window's outer edge, and an end word the NI
      copied past the edge shifts the count, so it is never filled twice.
      A side where the box holds no word agrees only if the NI holds none in
      that second either, from `start_s - FILL_GUARD_S` to
      `start_s + FILL_EDGE_S` before, and from `stop_s - FILL_EDGE_S` to
      `stop_s + FILL_GUARD_S` after: both silent leave nothing an escape could
      be cut across, and an NI word the box lacks is a disagreement.
    - **The fill (R8)** is the NI's words strictly inside
      `(start_s + FILL_EDGE_S, stop_s - FILL_EDGE_S)`, as `Fill.holds` says.
    """
    start_s, stop_s = downtime.start_s, downtime.stop_s

    def refused(why: str, detail: str) -> Fill:
        logger.warning("the downtime before sync box clock %d is not filled: %s", downtime.clock, detail)
        return Fill(clock=downtime.clock, start_s=start_s, stop_s=stop_s, words=None, why=why)

    if not any(s <= start_s - FILL_GUARD_S for s in ni_barcodes_s) or not any(
        s >= stop_s + FILL_GUARD_S for s in ni_barcodes_s
    ):
        return refused(
            FILL_NOT_COVERED,
            f"the NI's first file lacks a barcode {FILL_GUARD_S} s before its start at {start_s:.6f} s "
            f"or one {FILL_GUARD_S} s after its stop at {stop_s:.6f} s",
        )

    box_before = [code for t, code in box_codes if start_s - FILL_GUARD_S <= t <= start_s]
    box_after = [code for t, code in box_codes if stop_s <= t <= stop_s + FILL_GUARD_S]
    ni_ending = [(t, code) for t, code in ni_codes if t <= start_s + FILL_EDGE_S]
    ni_beginning = [(t, code) for t, code in ni_codes if t >= stop_s - FILL_EDGE_S]
    # A side where the box is silent has nothing to count: it agrees only if
    # the NI is silent in the same second, to the same edge.
    if box_before:
        ni_before = [code for _, code in ni_ending[max(0, len(ni_ending) - len(box_before)) :]]
    else:
        ni_before = [code for t, code in ni_ending if t >= start_s - FILL_GUARD_S]
    if box_after:
        ni_after = [code for _, code in ni_beginning[: len(box_after)]]
    else:
        ni_after = [code for t, code in ni_beginning if t <= stop_s + FILL_GUARD_S]
    if ni_before != box_before:
        return refused(
            FILL_DISAGREES,
            f"before {start_s:.6f} s the box's last words are {box_before} and the NI's {ni_before}",
        )
    if ni_after != box_after:
        return refused(
            FILL_DISAGREES,
            f"after {stop_s:.6f} s the box's first words are {box_after} and the NI's {ni_after}",
        )

    fill = Fill(clock=downtime.clock, start_s=start_s, stop_s=stop_s, words=(), why=None)
    return replace(fill, words=tuple((t, code) for t, code in ni_codes if fill.holds(t)))
