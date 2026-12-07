"""Which recordings become segments, and which are recorded as rejected.

Spec section 4.1's alignment table, as executable rules:

| Segment length | Guarantee            | Handling                          |
|----------------|----------------------|-----------------------------------|
| >=3.0 s        | >=2 complete barcodes| offset fit + local rate check     |
| >=2.0 s        | >=1 complete barcode | offset from barcode, rate inherit |
| <2.0 s         | may contain zero     | unalignable -> RejectedSegment    |

**Those bounds are consequences of the decoder, not of frame geometry.** A 1 Hz
barcode guarantees one complete frame in any 1.0 s window -- but
`wl_sync.barcode.decode_edges` requires a preceding idle of >=400 ms to identify
a lead pulse, because a lead pulse and a run of two set bits are both 10 ms of
HIGH and are otherwise indistinguishable. So a frame decodes only if the window
*also* contains the end of the previous frame, which adds one inter-frame
interval to every bound. The parent spec records the original numbers as having
been right about the format and wrong about the thing that would read it.

The durations are **guarantees, not requirements**: below 2.0 s a file *may*
contain zero barcodes, not *does*. A short file that did decode one can be
positioned, and rejecting it would discard a segment that is in fact alignable.
So the barcode count decides first and the duration only explains a file that
has none.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING

from wl_sync.barcode import INTERVAL_US

from wl_xpreproc.timebase._syncbox_log import SyncBoxLog, read_syncbox_log

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable

    from wl_sync.barcode import Barcode

    from wl_xpreproc.contracts.events import DecodedEvent
    from wl_xpreproc.timebase.bridges import Fill, Placement
    from wl_xpreproc.timebase.extract import BitStream
    from wl_xpreproc.timebase.fit import RateFit

_INTERVAL_S = INTERVAL_US / 1_000_000.0

# One interval to guarantee a complete frame, plus one more because the decoder
# needs the previous frame's end in the same window. Derived rather than
# written down: a change to wl-sync's barcode cadence must fail a test here
# rather than silently invalidate the table above.
MIN_ALIGNABLE_DURATION_S = 2 * _INTERVAL_S

# Two barcodes, which buys local rate VERIFICATION -- a QC nicety, not a
# requirement, since section 4.5 fits rate per (system, session) and a segment
# needs only an offset locally.
MIN_LOCAL_RATE_DURATION_S = 3 * _INTERVAL_S

ALIGNABLE = "alignable"
TOO_SHORT = "too_short"
NO_BARCODE = "no_barcode"

# Not a verdict `classify_segment` can reach, because it is not a fact about
# this file: the file decoded a barcode and could be positioned, but its SYSTEM
# never got a clock fit, so there is no rate to hold fixed. A whole session with
# one decodable barcode on a system does that -- a mostly-dead cable, not a
# short file -- and calling it `no_barcode` would misname it on the one file
# that did have one.
UNFITTED_SYSTEM = "unfitted_system"

# Also not a verdict `classify_segment` can reach: the file DID carry
# barcodes and dropped frames removed them, so both `no_barcode` and
# `too_short` are true of what is left and wrong about why. Distinguished
# because the two call for different actions -- a short file is a recording
# that did not happen, a gap-corrupted one is a recording the camera failed
# to keep up with.
GAP_CORRUPTED = "gap_corrupted"

# Not a verdict `classify_segment` can reach either: the file decoded barcodes,
# but none of them is in session time's reference, so nothing places it. The
# sync box's own segment after a restart is on another clock, and a device
# recording begun after the restart saw only barcodes that segment emitted;
# part 2 of the design bridges both (design spec
# `2026-10-22-syncbox-records-and-segments-design.md` sections 4 and 7). Until
# 2026-10-22 `timebase/fit.py::fit_offset` raised on such a file and nothing
# caught it, so the whole stage failed instead of saying why.
NO_SHARED_BARCODE = "no_shared_barcode"

# Not a verdict `classify_segment` can reach either: under the NI's clock,
# session t = 0 is the first NI file's first sample (`timebase/clock.py::
# nidq_files` orders them), and a later NI file is SpikeGLX started again, on
# a timeline nothing yet joins to the first; part 3c joins it (design spec
# `2026-10-18-training-records-and-backup-clock-design.md`, amendment 40).
NI_RESTARTED = "ni_restarted"

# Not a verdict `classify_segment` can reach either: under the NI's clock an
# Intan recording is placed by matching its strobe edges to the NI's
# (`timebase/intan.py::place_intan`), and one whose edges match no single map
# well enough, or that has too few to tell from chance, is not placed at all.
# The reason is a fixed word; the best and runner-up fractions, or the edge
# count, go to that module's log (part 3b-2; amendment 49).
NO_STROBE_ANCHOR = "no_strobe_anchor"

# Not a verdict `classify_segment` can reach either: under the NI's clock a
# file carrying the sync box's barcodes is placed by the NI's own
# (`timebase/clock.py::ni_barcodes`), and one that decoded barcodes, every one
# of them before the NI's first or after its last, was recorded while the box
# ran but outside the NI's record of it, so nothing places it. Under the NI,
# and only there, it does not fail the session, nor does a system whose every
# file is it; a file that decoded no barcode at all is still `no_barcode`, and
# fails (part 3b-3; amendment 57). A file sharing none whose values lie between
# the NI's ends ran inside the span, under a hole in the NI's decode or a
# misdecoded value, so it is `NO_SHARED_BARCODE`, and fails (`unshared_reason`;
# ruling R14, amendment 76).
OUTSIDE_COVERED_SPAN = "outside_covered_span"

# Not a verdict `classify_segment` can reach either: under the NI's clock the
# eye tracker's file is placed by its analog copy on an NI channel
# (`timebase/analog_copy.py::place_eye_by_copy`), and one whose copy was found
# but refused, with no barcode to place it instead, is not placed at all. It
# fails the session, as an unplaced device does (design spec
# `2026-10-18-training-records-and-backup-clock-design.md`, amendments 77 and
# 78). Why it was refused is `timebase.SystemTimebase.Copy`'s `refusal`.
NO_ANALOG_MATCH = "no_analog_match"

# Not a verdict `classify_segment` can reach either: under lab time (part 4a;
# design spec `2026-10-18-training-records-and-backup-clock-design.md`
# amendments 21-23 and 87) the rig's own clock keeps time and no system is
# placed on it, every file being left out and named, not failed (section
# 6.4). Its cameras and eye tracker come by their host stamps, part 4c.
NOT_ON_LAB_TIME = "not_on_lab_time"

#: Every reason `RejectedSegment.reason` can hold, and where each is
#: decided. `TOO_SHORT` and `NO_BARCODE` come from `classify_segment`.
#: `UNFITTED_SYSTEM` is decided per SYSTEM, above the file, when no rate fit
#: exists for it to inherit, or, under the NI's clock, when the system has no
#: way onto it: no strobes, or barcodes the NI did not record (amendments 51
#: and 54). `NO_SHARED_BARCODE` is decided per FILE, in `Segment.make`,
#: against session time's reference. `GAP_CORRUPTED` is decided per FILE, in
#: `Segment.make`, overriding the verdict `classify_segment` returned for that
#: file rather than adding a fact `classify_segment` itself lacked the inputs
#: to see. `NI_RESTARTED` is decided per FILE, in `Segment.make`, under the
#: NI's clock. `NO_STROBE_ANCHOR` is decided per FILE, in `Segment.make`,
#: under the NI's clock, for an Intan recording whose strobes cannot anchor.
#: `OUTSIDE_COVERED_SPAN` is decided per FILE, in `Segment.make`, under the
#: NI's clock, against the range of the NI's barcode values, where
#: `NO_SHARED_BARCODE` would be under the sync box's (`unshared_reason`).
#: `NO_ANALOG_MATCH` is decided per SYSTEM, in `SystemTimebase.make`, under
#: the NI's clock, for the eye tracker whose copy was refused and whose
#: barcodes do not place it; `Segment.make` writes it for its file.
REJECTION_REASONS: frozenset[str] = frozenset(
    {TOO_SHORT, NO_BARCODE, UNFITTED_SYSTEM, GAP_CORRUPTED, NO_SHARED_BARCODE, NI_RESTARTED,
     NO_STROBE_ANCHOR, OUTSIDE_COVERED_SPAN, NO_ANALOG_MATCH, NOT_ON_LAB_TIME}
)


def unshared_reason(values, reference, on_the_ni: bool) -> str:
    """Why a file whose barcode `values` share none with `reference` (value ->
    session seconds) is rejected. `OUTSIDE_COVERED_SPAN` under the NI's clock
    where every value lies outside `[min(reference), max(reference)]`, the
    reference's first and last values, so the file was recorded outside the
    NI's record of the box; else `NO_SHARED_BARCODE`. "Outside" is decided by
    range, not by membership (ruling R14, amendment 76): a value between the
    ends that is not in the reference is a hole in the NI's decode or a
    misdecoded value, the file ran inside the span, and losing its placement
    must fail the session."""
    if on_the_ni and reference:
        low, high = min(reference), max(reference)
        if all(value < low or value > high for value in values):
            return OUTSIDE_COVERED_SPAN
    return NO_SHARED_BARCODE


def classify_segment(duration_s: float, n_barcodes: int) -> str:
    """`"alignable"`, or the reason this recording is not.

    `no_barcode` and `too_short` are deliberately distinct. A long file that
    decoded nothing is a different fault -- wrong line, wrong bit, dead cable,
    a device that was powered but not recording -- from a file that was never
    long enough to contain a barcode at all. Collapsing them into one reason
    loses the diagnosis, and the diagnosis is the entire purpose of recording a
    rejection rather than dropping the file (1c-1's own table comment: recorded
    "so that 'why is this session short' has an answer").
    """
    if n_barcodes >= 1:
        return ALIGNABLE
    if duration_s < MIN_ALIGNABLE_DURATION_S:
        return TOO_SHORT
    return NO_BARCODE


# --- What populate needs, kept out of the table classes themselves. ---
#
# The `make()` bodies in `schema/core.py` and `schema/timebase.py` delegate
# here, so the rules above and the work below sit in one module and the tables
# stay declarations. It also keeps this testable without a database.


def syncbox_logs(session_dir: Path) -> list[SyncBoxLog]:
    """Every segment of the session's sync box log, in the order of its
    header's `segment_index`: a file's name sorts `seg-1000.log` before
    `seg-999.log`. Each file is read once however many stages ask in one
    process (`_syncbox_log.read_syncbox_log`, part 1's deferred finding)."""
    from wl_xpreproc.timebase.extract import find_recordings

    logs = [read_syncbox_log(path) for path in find_recordings("syncbox", session_dir / "syncbox")]
    return sorted(logs, key=lambda log: (log.segment_index, log.path.name))


#: How a segment follows the segment before it on its clock (design spec
#: `2026-11-04-syncbox-header-design.md` section 4): the roll in place, with
#: nothing missing; a gap, the box recording elsewhere on the same clock; or a
#: contradiction of the box's claim of one clock, read as a restart.
FOLLOWS_ADJACENT = "adjacent"
FOLLOWS_GAP = "gap"
FOLLOWS_CONTRADICTION = "contradiction"
#: Across a roll in place the barcode value steps by one, or by two where the
#: frame grid was placed again after NTP's first sync stepped the clock
#: (wl-sync's `process_uuid` docstring).
ADJACENT_VALUE_STEPS = (1, 2)
#: The `timebase` values that put every path on one count (wl-sync's note 7,
#: its one-clock build): there a frame whose lead edge was not stamped has no
#: `B` record, every device recorded it and its value was spent, so one `B`
#: dropped just after a re-gridded roll steps the value by 3. Under these, 3 is
#: adjacent too; two drops (4 or more) are not told from a gap, and are one.
ONE_COUNT_TIMEBASES = frozenset({"rp1-pio-si", "rp1-pio"})
ONE_COUNT_VALUE_STEPS = (*ADJACENT_VALUE_STEPS, 3)
#: wl-sync's figure for RP1's crystal against CLOCK_MONOTONIC, the rate
#: unmeasured: code words on a split clock drift from barcodes by about this
#: times the time since the box's process began capture (design spec
#: `2026-11-04-syncbox-header-design.md` section 7). Defined here, beside the
#: timebases, since the daily report (`cli/report.py`) and the NI's
#: cross-check (`schema/timebase.py`) both read it.
SPLIT_CLOCK_PPM = 50.0
#: The `timebase` values whose ticks share one rate: the test backend's, with no
#: hardware clock, and the two of wl-sync's one-clock build, which put every
#: path on one count at one rate (its note 7). Every other value, or none,
#: leaves the rates unknown.
ONE_RATE_TIMEBASES = frozenset({"fake"}) | ONE_COUNT_TIMEBASES
#: The most a boundary's tick step may differ from its barcode value step
#: before one clock is contradicted: a roll in place's second frame comes
#: about 1.6 s after the first for a value step of 2, and NTP slews both.
MAX_STEP_DISAGREEMENT_S = 2.0


@dataclass(frozen=True, slots=True)
class SyncBoxSession:
    """A session's sync box segments as clocks (design spec
    `2026-11-04-syncbox-header-design.md` sections 4 and 5). A clock is one
    process of the box (`process_uuid`), its segments' ticks comparable by
    number, and a log written before that field is a process of its own; a
    boundary that contradicts one clock starts another. Per segment, in
    `logs`' order: its clock, how it follows the segment before it on that
    clock (None for a clock's first), and the barcodes that place it -- the
    box's own, less each process's first, whose frame goes out late by an
    amount nothing measures. Session time is the clock of the first segment
    whose barcodes place it, t = 0 at that clock's first.

    A later clock is placed in session time by a bridge (design spec
    `2026-12-01-syncbox-bridges-design.md` section 5.1): `placements` holds one
    per later clock, from `timebase/bridges.py`, and `fills` the NI's words
    for each downtime between two placed clocks, or why there are none
    (section 5.6). A *placed* segment is one of session time's clock or of a
    clock whose placement is placed, and the session's reference, codes,
    roles, gaps and losses read every placed segment. Without placements, as
    `read_syncbox_session` returns it, every answer is part 1's, session
    time's clock alone."""

    logs: tuple[SyncBoxLog, ...]
    clocks: tuple[int, ...]
    follows: tuple[str | None, ...]
    kept: tuple[tuple[tuple[int, int], ...], ...]
    timed: int | None
    placements: tuple[Placement, ...] = ()
    fills: tuple[Fill, ...] = ()

    @classmethod
    def from_logs(cls, logs: list[SyncBoxLog]) -> SyncBoxSession:
        clocks: list[int] = []
        follows: list[str | None] = []
        current: dict[str, int] = {}
        for index, log in enumerate(logs):
            if log.process_uuid is None or log.process_uuid not in current:
                clock, how = len(set(clocks)), None
            else:
                clock = current[log.process_uuid]
                members = [logs[i] for i in range(index) if clocks[i] == clock]
                how = _follows(members, log)
                if how.startswith(FOLLOWS_CONTRADICTION):
                    clock = len(set(clocks))
            if log.process_uuid is not None:
                current[log.process_uuid] = clock
            clocks.append(clock)
            follows.append(how)
        dropped: set[str] = set()
        kept = []
        for log in logs:
            barcodes = log.barcodes
            if log.process_uuid is not None and barcodes and log.process_uuid not in dropped:
                dropped.add(log.process_uuid)
                barcodes = barcodes[1:]
            kept.append(barcodes)
        timed = next((clocks[i] for i in range(len(logs)) if kept[i]), None)
        return cls(logs=tuple(logs), clocks=tuple(clocks), follows=tuple(follows), kept=tuple(kept), timed=timed)

    def with_bridges(self, placements: tuple[Placement, ...], fills: tuple[Fill, ...]) -> SyncBoxSession:
        """This session with its later clocks' `placements` and its
        downtimes' `fills`. Raises for a fill of a clock with no downtime,
        so `codes()` and `decoded()` read the same fills."""
        bridged = replace(self, placements=tuple(placements), fills=tuple(fills))
        with_downtime = {downtime.clock for downtime in bridged.downtimes()}
        for fill in bridged.fills:
            if fill.clock not in with_downtime:
                raise ValueError(f"sync box clock {fill.clock} has no downtime, so nothing fills one before it")
        return bridged

    def in_session_time(self, index: int) -> bool:
        """Whether segment `index` is of session time's own clock, not of a
        clock a bridge placed (`placed`)."""
        return self.timed is not None and self.clocks[index] == self.timed

    def placement(self, clock: int) -> Placement | None:
        return next((placement for placement in self.placements if placement.clock == clock), None)

    def _clock_placed(self, clock: int) -> bool:
        if self.timed is None:
            return False
        if clock == self.timed:
            return True
        placement = self.placement(clock)
        return placement is not None and placement.placed

    def placed(self, index: int) -> bool:
        """Whether segment `index` is placed in session time: of session time's
        clock, or of a clock a bridge placed."""
        return self._clock_placed(self.clocks[index])

    def clock_offset_s(self, clock: int) -> float:
        """What a tick of `clock` adds to its clock seconds to be in session
        seconds: 0.0 for session time's clock (ruling R1). Raises for a clock
        no bridge placed."""
        if self.timed is not None and clock == self.timed:
            return 0.0
        placement = self.placement(clock)
        if placement is None or not placement.placed:
            raise ValueError(f"sync box clock {clock} is not placed in session time")
        return placement.offset_s

    def _offsets(self) -> dict[int, float]:
        """Every placed clock's offset, session time's 0.0. Raises, as
        `origin_us` does, where no barcode places session time."""
        if self.timed is None:
            raise ValueError("the sync box log decoded no barcodes, so session time cannot be established")
        return {placement.clock: placement.offset_s for placement in self.placements if placement.placed} | {
            self.timed: 0.0}

    @property
    def origin_us(self) -> int:
        """The tick of session t = 0: the first barcode that places session
        time's clock, on the wire."""
        if self.timed is None:
            raise ValueError("the sync box log decoded no barcodes, so session time cannot be established")
        return next(barcodes[0][1] for i, barcodes in enumerate(self.kept) if self.in_session_time(i) and barcodes)

    def seconds(self, tick_us: int, clock: int | None = None) -> float:
        """A tick of `clock`, session time's when None, in session seconds:
        the box's own timeline, so identity rate (spec section 4.5), at the
        clock's offset. Raises for a clock no bridge placed."""
        if clock is None:
            return (tick_us - self.origin_us) / 1e6
        return (tick_us - self.origin_us) / 1e6 + self.clock_offset_s(clock)

    def _clock_ticks(self, clock: int) -> list[int]:
        """Every record of `clock`, of any path, in tick order."""
        return sorted(tick_us for i, log in enumerate(self.logs) if self.clocks[i] == clock for tick_us in _ticks(log))

    def clock_codes(self, clock: int) -> list[tuple[float, int]]:
        """Every code word of `clock` in its clock seconds, in emission order
        (ruling R1)."""
        origin_us = self.origin_us
        codes = [((tick_us - origin_us) / 1e6, word)
                 for i, log in enumerate(self.logs) if self.clocks[i] == clock for tick_us, word in log.codes]
        return sorted(codes, key=lambda pair: pair[0])

    def clock_extents(self) -> dict[int, tuple[float, float]]:
        """Each clock that holds a record, its first and last of any path, in
        its clock seconds."""
        origin_us = self.origin_us
        extents = {}
        for clock in sorted(set(self.clocks)):
            ticks = self._clock_ticks(clock)
            if ticks:
                extents[clock] = ((ticks[0] - origin_us) / 1e6, (ticks[-1] - origin_us) / 1e6)
        return extents

    def later_barcodes(self) -> dict[int, dict[int, float]]:
        """Every clock but session time's, its kept barcodes, value to its
        clock seconds: what a bridge places it by."""
        origin_us = self.origin_us
        return {clock: {value: (tick_us - origin_us) / 1e6
                        for i, barcodes in enumerate(self.kept) if self.clocks[i] == clock
                        for value, tick_us in barcodes}
                for clock in sorted(set(self.clocks)) if clock != self.timed}

    def _placed_barcodes(self) -> dict[int, tuple[int, int]]:
        """Every placed segment's kept barcodes, value to its clock and tick.
        Raises for a value on two placed clocks: neither reading of it is
        safe, so neither is taken."""
        offsets = self._offsets()
        out: dict[int, tuple[int, int]] = {}
        for i, barcodes in enumerate(self.kept):
            clock = self.clocks[i]
            if clock not in offsets:
                continue
            for value, tick_us in barcodes:
                if value in out and out[value][0] != clock:
                    raise ValueError(f"barcode {value} is on sync box clocks {out[value][0]} and {clock}, so "
                                     "neither places it")
                out[value] = (clock, tick_us)
        return out

    def barcode_clocks(self) -> dict[int, int]:
        """Every placed segment's kept barcodes, value to its clock."""
        return {value: clock for value, (clock, _tick_us) in self._placed_barcodes().items()}

    def reference(self) -> dict[int, float]:
        """Barcode value to session seconds: every placed segment's kept
        barcodes, each at its clock's offset."""
        origin_us = self.origin_us
        offsets = self._offsets()
        return {value: (tick_us - origin_us) / 1e6 + offsets[clock]
                for value, (clock, tick_us) in self._placed_barcodes().items()}

    def _words(self, clocks: Collection[int], fills: Iterable[Fill]) -> list[tuple[float, int]]:
        """The code words of `clocks`, each placed, and those of `fills`, in
        session seconds and in emission order: a stable sort, since
        `decode_stream` reads an escape's payload by position."""
        origin_us = self.origin_us
        offsets = self._offsets()
        codes = [((tick_us - origin_us) / 1e6 + offsets[self.clocks[i]], word)
                 for i, log in enumerate(self.logs) if self.clocks[i] in clocks for tick_us, word in log.codes]
        codes += [pair for fill in fills for pair in fill.words]
        return sorted(codes, key=lambda pair: pair[0])

    def own_codes(self) -> list[tuple[float, int]]:
        """Every placed segment's code words in session seconds, in emission
        order: the box's own, with no fill."""
        return self._words(self._offsets(), ())

    def codes(self) -> list[tuple[float, int]]:
        """Every placed segment's code words and every filled downtime's, in
        session seconds and in emission order."""
        return self._words(self._offsets(), [fill for fill in self.fills if fill.filled])

    def decoded(self) -> list[DecodedEvent]:
        """The session's code words decoded (ruling R9). A group is a run of
        placed clocks joined by filled downtimes, and is decoded as one
        stream; the groups' events are merged by session time, a stable
        sort. A restart left unfilled so never gives a later clock's words to
        an earlier escape's payload (spec section 5.6)."""
        from wl_xpreproc.contracts.events import decode_stream

        filled = {fill.clock: fill for fill in self.fills if fill.filled}
        joined = {downtime.clock for downtime in self.downtimes() if downtime.clock in filled}
        groups: list[list[int]] = []
        for clock in sorted(self._offsets()):
            if groups and clock in joined:
                groups[-1].append(clock)
            else:
                groups.append([clock])
        events: list[DecodedEvent] = []
        for group in groups:
            events += decode_stream(self._words(set(group), [filled[clock] for clock in group[1:]]))
        return sorted(events, key=lambda event: event.time_s)

    def downtimes(self) -> list[Downtime]:
        """Each stretch the box was down between two placed clocks consecutive
        among the placed, in clock order (ruling R6): from the earlier clock's
        last record, of any path, to the later clock's first, belonging to the
        later clock's first segment. A clock left unplaced between them lies
        inside it, its words lost to session time."""
        out = []
        ordered = [clock for clock in sorted(set(self.clocks)) if self._clock_placed(clock)]
        for earlier, later in zip(ordered, ordered[1:]):
            start_us = self._clock_ticks(earlier)[-1]
            stop_us = self._clock_ticks(later)[0]
            out.append(Downtime(index=self.clocks.index(later), clock=later, start_us=start_us, stop_us=stop_us,
                                start_s=self.seconds(start_us, earlier), stop_s=self.seconds(stop_us, later)))
        return out

    def gaps(self) -> list[tuple[int, int, int]]:
        """`(index, start_us, stop_us)` for each gap on a placed clock, its
        ticks that clock's: the box recorded elsewhere from the last record of
        the segment before `index` to the first of `index`, and the code words
        of that stretch are not in this folder."""
        out = []
        for index, how in enumerate(self.follows):
            if how == FOLLOWS_GAP and self.placed(index):
                before = max(tick_us for i in range(index) if self.clocks[i] == self.clocks[index]
                             for tick_us in _ticks(self.logs[i]))
                out.append((index, before, _ticks(self.logs[index])[0]))
        return out

    def losses(self) -> list[SegmentLoss]:
        """Every loss of the box's records, segment by segment in `logs`'
        order: a downtime before a placed clock's first segment that no fill
        filled (design spec `2026-12-01-syncbox-bridges-design.md` section
        5.6), or a gap before a placed segment, then its `L` records as the
        box wrote them, each window placed in session time where the segment
        is placed (design spec `2026-11-04-syncbox-header-design.md` section
        6)."""
        gaps = {index: (start_us, stop_us) for index, start_us, stop_us in self.gaps()}
        fills = {fill.clock: fill for fill in self.fills}
        restarts = {downtime.index: (downtime, fills.get(downtime.clock)) for downtime in self.downtimes()}
        out = []
        for index, log in enumerate(self.logs):
            def placed(tick_us: int | None, index: int = index) -> float | None:
                return None if tick_us is None or not self.placed(index) else self.seconds(tick_us, self.clocks[index])

            if index in restarts:
                downtime, fill = restarts[index]
                if fill is None or not fill.filled:
                    out.append(SegmentLoss(index=index, cause=RESTART, path="W", gpio=None, lost=None, bound=None,
                                           tick_us=downtime.stop_us, before_us=downtime.start_us,
                                           after_us=downtime.stop_us, start_s=downtime.start_s,
                                           stop_s=downtime.stop_s, why=None if fill is None else fill.why))
            if index in gaps:
                start_us, stop_us = gaps[index]
                out.append(SegmentLoss(index=index, cause=GAP, path="W", gpio=None, lost=None, bound=None,
                                       tick_us=stop_us, before_us=start_us, after_us=stop_us,
                                       start_s=placed(start_us), stop_s=placed(stop_us)))
            ends = log.desync_ends or (None,) * len(log.losses)
            out += [SegmentLoss(index=index, cause=loss.cause, path=loss.path, gpio=loss.gpio, lost=loss.count,
                                bound=loss.bound, tick_us=loss.tick_us, before_us=loss.before_us,
                                after_us=loss.after_us, start_s=placed(loss.before_us),
                                stop_s=placed(loss.after_us if loss.after_us is not None
                                              else self._desync_end(index, end) if loss.cause == "desync" else None))
                    for loss, end in zip(log.losses, ends, strict=True)]
        return out

    def _desync_end(self, index: int, end_us: int | None) -> int | None:
        """Where a desync of segment `index` the box left open ends: at the
        first code word after it in its own segment (`end_us`), or else at
        the first of the next segment on the same clock (wl-sync's note 8);
        None where no code word follows it, as on a box before `fc18551`,
        whose word pump stopped."""
        if end_us is not None:
            return end_us
        for later in range(index + 1, len(self.logs)):
            if self.clocks[later] == self.clocks[index] and self.logs[later].codes:
                return self.logs[later].codes[0][0]
        return None

    def fails_the_timing_check(self, runs: list[tuple[float, float | None]]) -> bool:
        """Whether a loss of a placed segment's code words fails the session's
        timing check, against its measured runs `(start_s, stop_s)`, `stop_s`
        None for a run that faulted (`timing_check_fails`). An unfilled
        downtime is read as a gap is."""
        return any(timing_check_fails(loss.path, loss.cause, loss.start_s, loss.stop_s, runs)
                   for loss in self.losses() if self.placed(loss.index))

    def roles(self) -> list[str]:
        """Each segment's role, as `timebase.SyncBoxSegment` stores it: every
        segment of session time's clock keeps session time, holding a barcode
        or not; every segment of a clock a bridge placed is bridged by a
        device or by the task PC; any other holding a barcode came after a
        restart, or a contradiction, and waits for a bridge; one holding none
        places nothing."""
        roles = []
        for i, log in enumerate(self.logs):
            placement = self.placement(self.clocks[i])
            if self.in_session_time(i):
                roles.append(SEGMENT_SESSION_TIME)
            elif placement is not None and placement.placed:
                roles.append(_bridged_role(placement.bridge))
            else:
                roles.append(SEGMENT_AFTER_RESTART if log.barcodes else SEGMENT_NO_BARCODE)
        return roles


@dataclass(frozen=True, slots=True)
class Downtime:
    """The stretch a box was down between two placed clocks (ruling R6):
    `index` is the later clock's first segment and `clock` the later clock;
    `start_us` is the earlier clock's last record, on its own ticks, and
    `stop_us` the later clock's first, on its own; `start_s` and `stop_s` are
    the two in session seconds."""

    index: int
    clock: int
    start_us: int
    stop_us: int
    start_s: float
    stop_s: float


def _bridged_role(bridge: str) -> str:
    """The role of a segment whose clock `bridge` placed."""
    from wl_xpreproc.timebase.bridges import BRIDGE_DEVICE, BRIDGE_TASK_PC

    return {BRIDGE_DEVICE: SEGMENT_BRIDGED_DEVICE, BRIDGE_TASK_PC: SEGMENT_BRIDGED_TASK_PC}[bridge]


#: A loss the reader finds rather than one the box writes: a gap on one
#: clock, the box recording elsewhere (`SyncBoxSession.gaps`).
GAP = "gap"
#: Another: a downtime between two placed clocks that no fill filled, its
#: code words lost with the box (`SyncBoxSession.downtimes`).
RESTART = "restart"


@dataclass(frozen=True, slots=True)
class SegmentLoss:
    """One loss of a segment's records, as `timebase.SyncBoxSegment.Loss`
    stores it: an `L` record as the box wrote it (wl-sync's `Loss`), or a gap
    or an unfilled downtime before the segment, whose `lost` and `bound` are
    None; its window placed in session time, `start_s` to `stop_s`, where the
    segment is placed and the end is known. `why` says why a downtime was not
    filled, and is None on every other loss and where no fill was tried."""

    index: int
    cause: str
    path: str
    gpio: int | None
    lost: int | None
    bound: str | None
    tick_us: int
    before_us: int | None
    after_us: int | None
    start_s: float | None
    stop_s: float | None
    why: str | None = None


def timing_check_fails(path: str, cause: str, start_s: float | None, stop_s: float | None,
                       runs: list[tuple[float, float | None]]) -> bool:
    """Whether one loss of a placed segment's records fails the session's
    timing check (design spec `2026-11-04-syncbox-header-design.md` section 6,
    decision 3.5): a loss of code words, a gap, or a downtime no fill filled
    (`RESTART`, design spec `2026-12-01-syncbox-bridges-design.md` section
    5.6), whose window overlaps a measured run, and a `desync` whose window
    has no end, after which no run can be measured to show what it lost. A
    `desync` a later code word closes (wl-sync's note 8,
    `SyncBoxSession.losses`) is a loss like any other. A lost edge is
    reported only: no stage here reads the box's edges.

    A window's ends are records the box captured (wl-sync's `Loss`), so one
    that ends on a run's RUN_END, or begins on the next run's RUN_START, lost
    nothing of either: the overlap is open at both ends. A run's stop is None
    when it faulted, with no RUN_END: its end is not known, and it is taken
    to last until the next run starts, runs not overlapping, or, the last
    run, without end."""
    if path != "W":
        return False
    if cause == "desync" and stop_s is None:
        return True
    low = -math.inf if start_s is None else start_s
    high = math.inf if stop_s is None else stop_s
    starts = sorted(run_start_s for run_start_s, _stop in runs)

    def end_s(run_start_s: float, run_stop_s: float | None) -> float:
        if run_stop_s is not None:
            return run_stop_s
        return next((start_s for start_s in starts if start_s > run_start_s), math.inf)

    return any(low < end_s(run_start_s, run_stop_s) and high > run_start_s for run_start_s, run_stop_s in runs)


def _path_ticks(log: SyncBoxLog) -> tuple[list[int], list[int]]:
    """Its barcodes' ticks and its code words', each path apart: the box
    orders its records within each path, not across them (wl-sync's
    `SyncBoxLogHeader.ordering`)."""
    return [tick_us for _value, tick_us in log.barcodes], [tick_us for tick_us, _word in log.codes]


def _ticks(log: SyncBoxLog) -> list[int]:
    return sorted([tick_us for _value, tick_us in log.barcodes] + [tick_us for tick_us, _word in log.codes])


def _follows(members: list[SyncBoxLog], log: SyncBoxLog) -> str:
    """How `log` follows the segments before it on its clock, `members`:
    each capture path's ticks go forward across the boundary, a path's late
    records landing in the next segment and a split clock's code words
    drifting from its frames (wl-sync's `cli._await_delivery`); then by the
    barcode values across the boundary where each side has one, otherwise by
    its ticks alone."""
    before = sorted(tick for member in members for tick in _ticks(member))
    after = _ticks(log)
    if not before or not after:
        return FOLLOWS_ADJACENT
    for earlier, later in zip(zip(*(_path_ticks(member) for member in members)), _path_ticks(log), strict=True):
        last = max((tick for ticks in earlier for tick in ticks), default=None)
        if later and last is not None and min(later) < last:
            return f"{FOLLOWS_CONTRADICTION}: its first tick is before the last of the segment it follows"
    last = max(((tick_us, value) for member in members for value, tick_us in member.barcodes), default=None)
    first = min(((tick_us, value) for value, tick_us in log.barcodes), default=None)
    if last is None or first is None:
        return FOLLOWS_ADJACENT if (after[0] - before[-1]) / 1e6 <= MAX_STEP_DISAGREEMENT_S else FOLLOWS_GAP
    value_step = first[1] - last[1]
    tick_step_s = (first[0] - last[0]) / 1e6
    if value_step <= 0:
        return f"{FOLLOWS_CONTRADICTION}: its barcode values do not go forward"
    if abs(tick_step_s - value_step) > MAX_STEP_DISAGREEMENT_S:
        return (f"{FOLLOWS_CONTRADICTION}: its ticks step {tick_step_s:.1f} s and its barcode values "
                f"{value_step} s")
    steps = ONE_COUNT_VALUE_STEPS if log.timebase in ONE_COUNT_TIMEBASES else ADJACENT_VALUE_STEPS
    return FOLLOWS_ADJACENT if value_step in steps else FOLLOWS_GAP


def read_syncbox_session(session_dir: Path) -> SyncBoxSession:
    """The session's sync box as clocks. Raises if the sync box recorded
    nothing: without a reference there is no session time at all, and every
    other system's fit would silently become a fit against whichever device
    happened to be read first."""
    logs = syncbox_logs(session_dir)
    if not logs:
        raise FileNotFoundError(
            f"{session_dir}: no sync box log, so this session has no session "
            "time. Every other system is positioned against it, so there is "
            "nothing to align to rather than one system missing"
        )
    return SyncBoxSession.from_logs(logs)


#: A sync box segment's role, as `timebase.SyncBoxSegment` stores it: session
#: time's clock, holding a barcode or not; no barcode, outside it; after a
#: restart, not yet bridged (design specs
#: `2026-10-22-syncbox-records-and-segments-design.md` section 6 and
#: `2026-11-04-syncbox-header-design.md` section 4); and a later clock a
#: device or the task PC placed (`2026-12-01-syncbox-bridges-design.md`
#: section 5.1).
SEGMENT_SESSION_TIME = "session_time"
SEGMENT_NO_BARCODE = "no_barcode"
SEGMENT_AFTER_RESTART = "after_restart_unbridged"
SEGMENT_BRIDGED_DEVICE = "bridged_by_device"
SEGMENT_BRIDGED_TASK_PC = "bridged_by_task_pc"
SEGMENT_ROLES = (SEGMENT_SESSION_TIME, SEGMENT_NO_BARCODE, SEGMENT_AFTER_RESTART, SEGMENT_BRIDGED_DEVICE,
                 SEGMENT_BRIDGED_TASK_PC)


def segment_roles(logs: list[SyncBoxLog]) -> list[str]:
    """Each segment's role, in the order of `logs` (`syncbox_logs`'s)."""
    return SyncBoxSession.from_logs(logs).roles()


def session_reference(session_dir: Path) -> dict[int, float]:
    """Barcode value -> session-time seconds, from the sync box's own log.

    Session time is t = 0 at the first barcode that places session time's
    clock (spec section 4.5; design spec
    `2026-11-04-syncbox-header-design.md` section 5). Every placed segment's
    barcodes are read from its `B` records with the barcode delay added:
    session time's clock's, and each later clock's a bridge placed, at its
    offset (`timebase/bridges.py::bridged_session`; design spec
    `2026-12-01-syncbox-bridges-design.md` section 5.1). Never from
    `GroundTruth`, which exists only in the synthetic generator and will not
    exist in January.
    """
    from wl_xpreproc.timebase import bridges

    session = bridges.bridged_session(session_dir)
    if session.timed is None:
        raise ValueError(
            f"{session_dir}: the sync box log decoded no barcodes, so session "
            "time cannot be established"
        )
    return session.reference()


def syncbox_scans(session_dir: Path) -> list[RecordingScan]:
    """The sync box's own scans, one per segment, from its records: its
    barcodes those that place it, as on the wire, and its extent from tick 0
    to its last frame's end (`timebase/extract.py::syncbox_stream`). Nothing is
    rendered into edges and decoded back, which lost a barcode within 400 ms
    of tick 0 (part 1's deferred finding). A placed segment that no barcode
    places is not scanned, of session time's clock or of a clock a bridge
    placed (`timebase/bridges.py::bridged_session`): its records are placed
    by its clock, and it is neither a segment nor a rejection."""
    from wl_sync.barcode import Barcode

    from wl_xpreproc.timebase import bridges
    from wl_xpreproc.timebase.extract import syncbox_stream

    session = bridges.bridged_session(session_dir)
    return [
        RecordingScan(path=log.path, stream=syncbox_stream(log),
                      barcodes=tuple(Barcode(value=value, start_us=tick_us) for value, tick_us in kept))
        for index, (log, kept) in enumerate(zip(session.logs, session.kept, strict=True))
        if kept or not session.placed(index)
    ]


@dataclass(frozen=True, slots=True)
class RecordingScan:
    """One recording, extracted and decoded, before anything is fitted."""

    path: Path
    stream: BitStream
    barcodes: tuple[Barcode, ...]
    #: How many decoded words were discarded because a gap fell inside them.
    #: Zero on every clean recording, which is all of them until a real
    #: session drops a frame.
    n_barcodes_dropped: int = 0

    @property
    def n_frame_gaps(self) -> int:
        return len(self.stream.gaps)

    @property
    def n_frames_missing(self) -> int:
        return self.stream.n_frames_missing

    @property
    def duration_s(self) -> float:
        return self.stream.n_samples / self.stream.fs_hz

    @property
    def verdict(self) -> str:
        return classify_segment(self.duration_s, len(self.barcodes))


def scan_system(system: str, system_dir: Path) -> list[RecordingScan]:
    """Extract and decode every recording of one system.

    Done once and reused by both the rate fit and the per-segment offsets: the
    rate pools every barcode in the session, and the offsets need the same
    barcodes grouped by recording, so extracting twice would double the I/O on
    the largest files in the pipeline to produce identical bytes.
    """
    from wl_xpreproc.timebase.extract import find_recordings

    if system == "syncbox":
        return syncbox_scans(system_dir.parent) if find_recordings(system, system_dir) else []
    return [scan_recording(system, path) for path in find_recordings(system, system_dir)]


def scan_recording(system: str, path: Path) -> RecordingScan:
    """Extract and decode one recording of one system other than the sync box:
    `scan_system`'s step for each file, and alone where one file is wanted
    (`timebase/clock.py::_ni_barcodes`, the NI's first file, ruling R16)."""
    from wl_sync.barcode import decode_edges

    from wl_xpreproc.timebase.extract import EXTRACTORS, barcode_clear_of_gaps

    stream = EXTRACTORS[system](path)
    decoded = decode_edges(list(stream.edges))
    kept = tuple(b for b in decoded if barcode_clear_of_gaps(b, stream.gaps))
    return RecordingScan(path=path, stream=stream, barcodes=kept, n_barcodes_dropped=len(decoded) - len(kept))


def rate_fit_from_row(row: dict) -> RateFit:
    """Rebuild a `RateFit` from a stored `SystemTimebase` row.

    The offset fit needs the rate, and the rate lives in the database once it
    has been fitted -- so a segment populated in a later process, or after a
    restart, uses the SAME rate the session was fitted with rather than
    re-deriving one from whatever barcodes happen to be at hand. Re-fitting
    there would silently make the offset depend on which recordings were
    present at that moment.
    """
    from wl_xpreproc.timebase.fit import RateFit

    return RateFit(
        fitted_rate_hz=row["fitted_rate_hz"],
        drift_ppm=row["drift_ppm"],
        n_matched=row["n_barcodes_matched"],
        residual_us_rms=row["residual_us_rms"],
        residual_us_max=row["residual_us_max"],
    )


def case_collisions(segment_ids: list[str]) -> list[tuple[str, str]]:
    """Each pair of `segment_ids` that differ only in case, in the order met.
    `core.Segment`'s key compares case-insensitively under MySQL's default
    collation, and a DataJoint definition cannot declare a binary one, so
    such a pair would collide on insert (the older minors' b14)."""
    seen: dict[str, str] = {}
    pairs = []
    for segment_id in segment_ids:
        folded = segment_id.casefold()
        if folded in seen:
            pairs.append((seen[folded], segment_id))
        else:
            seen[folded] = segment_id
    return pairs
