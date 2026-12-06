"""Placing a later sync box clock on session time, tested without a file.

`bridges.py`'s core is pure, as `fit.py` is (spec 2026-12-01 §5.1 to §5.3), so
everything here runs on hand-built barcodes and a stub task PC.

The fixture throughout: session time's clock (0) logged barcodes 100-109 at
clock seconds 0-9. The later clock (1) logged 200-204 at clock seconds 10-14,
and they lie at session seconds 40-44, so its offset is 30 s. Device `A` holds
both: 100-109 at its seconds 2-11 and 200-204 at its seconds 42-46.
"""

import pytest
from wl_sync.barcode import Barcode

from wl_xpreproc.timebase import bridges
from wl_xpreproc.timebase.bridges import (
    BEFORE_SESSION_TIME,
    FILL_DISAGREES,
    FILL_EDGE_S,
    FILL_NOT_COVERED,
    NO_DEVICE_MISSES,
    NO_DEVICE_NO_RIG,
    NO_DEVICE_OVERLAPS,
    NO_DEVICE_RIG_UNFITTED,
    NO_DEVICE_TOO_FEW,
    NO_RECORDS,
    PAIRS_DISAGREE,
    TOO_FEW_PAIRS,
    TOO_MANY_CLOCKS,
    ClockOffset,
    Device,
    Fill,
    Placement,
    device_pairs,
    fill_downtime,
    fit_clock_offset,
    place_in_order,
)
from wl_xpreproc.timebase.segments import Downtime

REFERENCE = {100 + i: float(i) for i in range(10)}
LATER_1 = {200 + i: 10.0 + i for i in range(5)}
# Clock 2's barcodes 300-304 at its clock seconds 20-24, which lie at session
# seconds 70-74: an offset of 50 s.
LATER_2 = {300 + i: 20.0 + i for i in range(5)}
EXTENTS = {0: (0.0, 9.0), 1: (10.0, 14.0), 2: (20.0, 24.0)}


def _barcodes(values_at: dict[int, float]) -> tuple[Barcode, ...]:
    return tuple(Barcode(value=v, start_us=round(s * 1e6)) for v, s in values_at.items())


def _device(through: str, *recordings: dict[int, float], limit_s: float = 100e-6) -> Device:
    return Device(
        through=through,
        recordings=tuple(_barcodes(r) for r in recordings),
        nominal_rate_hz=30_000.0,
        limit_s=limit_s,
    )


A_RECORDING = {100 + i: 2.0 + i for i in range(10)} | {200 + i: 42.0 + i for i in range(5)}
A = _device("bcam", A_RECORDING, limit_s=1 / 30)
# B began during clock 1 and recorded through the second restart: clock 1's
# 200-204 at its seconds 5-9 (session 40-44) and clock 2's 300-304 at 35-39
# (session 70-74).
B = _device("nidq", {200 + i: 5.0 + i for i in range(5)} | {300 + i: 35.0 + i for i in range(5)})
NI_SESSION_TIME_ONLY = _device("nidq", {100 + i: 3.0 + i for i in range(10)})


def _no_task_pc(clock, offsets):
    raise AssertionError(f"the task PC was asked about clock {clock}")


class _StubTaskPC:
    """Records each call, and answers each clock from `answers`."""

    def __init__(self, answers):
        self.answers = answers
        self.calls: list[tuple[int, dict[int, float]]] = []

    def __call__(self, clock, offsets):
        self.calls.append((clock, dict(offsets)))
        return self.answers[clock]


def _pairs_at(offset_s: float, clock_seconds=(10.0, 11.0, 12.0, 13.0, 14.0)):
    return [(t, t + offset_s) for t in clock_seconds]


# --- the offset fit ----------------------------------------------------------


def test_an_offset_is_the_mean_difference_at_rate_one():
    fit = fit_clock_offset([(0.0, 30.0), (1.0, 31.0)], 1e-4)
    assert isinstance(fit, ClockOffset)
    assert fit.offset_s == pytest.approx(30.0, abs=1e-12)
    assert fit.n_pairs == 2
    assert fit.residual_ms_rms == pytest.approx(0.0, abs=1e-9)
    assert fit.residual_ms_max == pytest.approx(0.0, abs=1e-9)


def test_an_offset_keeps_its_residuals_in_milliseconds():
    fit = fit_clock_offset([(0.0, 30.0), (1.0, 31.002)], 0.05)
    assert fit.offset_s == pytest.approx(30.001, abs=1e-9)
    assert fit.residual_ms_rms == pytest.approx(1.0, abs=1e-6)
    assert fit.residual_ms_max == pytest.approx(1.0, abs=1e-6)


def test_too_few_pairs_or_pairs_that_disagree_place_nothing():
    assert fit_clock_offset([], 1e-4) == TOO_FEW_PAIRS
    assert fit_clock_offset([(0.0, 30.0)], 1e-4) == TOO_FEW_PAIRS
    assert fit_clock_offset([(0.0, 30.0), (1.0, 31.001)], 100e-6) == PAIRS_DISAGREE


# --- the device bridge ---------------------------------------------------------


def test_a_device_places_a_later_clock_by_its_barcodes_on_both():
    pairs = device_pairs(A, REFERENCE, LATER_1)
    assert len(pairs) == 5
    for i, (clock_s, session_s) in enumerate(pairs):
        assert clock_s == pytest.approx(10.0 + i, abs=1e-9)
        assert session_s == pytest.approx(40.0 + i, abs=1e-9)


def test_a_recording_sharing_no_barcode_with_session_time_gives_no_pairs():
    later_only = _device("nidq", {200 + i: 42.0 + i for i in range(5)})
    assert device_pairs(later_only, REFERENCE, LATER_1) == []
    # Pooled with a recording that fits, it still has no offset of its own.
    split = _device("nidq", {100 + i: 2.0 + i for i in range(10)}, {200 + i: 42.0 + i for i in range(5)})
    assert device_pairs(split, REFERENCE, LATER_1) == []


# --- the order -----------------------------------------------------------------


def test_the_first_device_in_order_places_it():
    placements = place_in_order(
        [1], 0, REFERENCE, {1: LATER_1}, EXTENTS, [NI_SESSION_TIME_ONLY, A], _no_task_pc
    )
    assert len(placements) == 1
    (placement,) = placements
    assert isinstance(placement, Placement)
    assert placement.placed
    assert (placement.clock, placement.bridge, placement.through, placement.n_pairs) == (1, "device", "bcam", 5)
    assert placement.offset_s == pytest.approx(30.0, abs=1e-9)
    assert placement.residual_ms_max == pytest.approx(0.0, abs=1e-6)
    assert placement.residual_ms_rms == pytest.approx(0.0, abs=1e-6)


def test_of_two_devices_that_could_place_it_the_first_does():
    ni_copy = _device("nidq", A_RECORDING)
    for devices, through in (([ni_copy, A], "nidq"), ([A, ni_copy], "bcam")):
        (placement,) = place_in_order([1], 0, REFERENCE, {1: LATER_1}, EXTENTS, devices, _no_task_pc)
        assert (placement.bridge, placement.through) == ("device", through)


def test_a_task_pc_reason_outside_its_four_is_refused():
    for reason in (NO_RECORDS, NO_DEVICE_OVERLAPS, "the rig was unplugged"):
        with pytest.raises(ValueError, match="task PC"):
            place_in_order([1], 0, REFERENCE, {1: LATER_1}, EXTENTS, [], _StubTaskPC({1: reason}))


def test_session_times_own_clock_is_not_among_the_clocks_placed():
    with pytest.raises(ValueError, match="session time's clock"):
        place_in_order([0, 1], 0, REFERENCE, {1: LATER_1}, EXTENTS, [A], _no_task_pc)


def test_a_device_placed_clock_is_a_reference_for_the_next():
    placements = place_in_order(
        [1, 2], 0, REFERENCE, {1: LATER_1, 2: LATER_2}, EXTENTS, [A, B], _no_task_pc
    )
    assert [(p.clock, p.bridge, p.through) for p in placements] == [(1, "device", "bcam"), (2, "device", "nidq")]
    assert placements[1].offset_s == pytest.approx(50.0, abs=1e-9)
    assert placements[1].n_pairs == 5


def test_a_task_pc_placed_clock_is_no_reference():
    task_pc = _StubTaskPC({1: _pairs_at(30.0), 2: NO_DEVICE_NO_RIG})
    placements = place_in_order(
        [1, 2], 0, REFERENCE, {1: LATER_1, 2: LATER_2}, EXTENTS, [B], task_pc
    )
    assert [(p.clock, p.bridge, p.through) for p in placements] == [
        (1, "task_pc", "task_pc"),
        (2, "none", NO_DEVICE_NO_RIG),
    ]
    assert placements[0].offset_s == pytest.approx(30.0, abs=1e-9)
    assert not placements[1].placed
    assert task_pc.calls == [(1, {0: 0.0}), (2, {0: 0.0})]


def test_the_task_pc_is_given_every_device_placed_offset():
    task_pc = _StubTaskPC({2: NO_DEVICE_RIG_UNFITTED})
    placements = place_in_order([1, 2], 0, REFERENCE, {1: LATER_1, 2: LATER_2}, EXTENTS, [A], task_pc)
    assert [(p.bridge, p.through) for p in placements] == [("device", "bcam"), ("none", NO_DEVICE_RIG_UNFITTED)]
    ((clock, offsets),) = task_pc.calls
    assert clock == 2
    assert offsets.keys() == {0, 1}
    assert offsets[0] == 0.0
    assert offsets[1] == pytest.approx(30.0, abs=1e-9)


def test_the_task_pc_refusals_are_named():
    # Under 2 pairs, and pairs whose largest miss is past 50 ms.
    few = _StubTaskPC({1: _pairs_at(30.0)[:1]})
    missing = _StubTaskPC({1: [(10.0, 40.0), (11.0, 41.2)]})
    for task_pc, reason in ((few, NO_DEVICE_TOO_FEW), (missing, NO_DEVICE_MISSES)):
        (placement,) = place_in_order([1], 0, REFERENCE, {1: LATER_1}, EXTENTS, [], task_pc)
        assert (placement.bridge, placement.through, placement.offset_s) == ("none", reason, None)
        assert placement.residual_ms_rms is None and placement.residual_ms_max is None


def test_a_bridge_that_overlaps_the_clock_before_is_refused():
    """Review Focus 1: A's offset of 30 s puts clock 1's first record at 5.0,
    before clock 0's last record at 9.0. That placement is refused, the task PC
    is tried, and a task PC that overlaps too places nothing."""
    extents = EXTENTS | {1: (-25.0, 10.0)}

    overlapping = _StubTaskPC({1: _pairs_at(30.0)})
    (placement,) = place_in_order([1], 0, REFERENCE, {1: LATER_1}, extents, [A], overlapping)
    assert [clock for clock, _ in overlapping.calls] == [1]
    assert (placement.bridge, placement.through) == ("none", NO_DEVICE_OVERLAPS)

    # 35 s puts the first record at 10.0, after 9.0: the task PC places it.
    clear = _StubTaskPC({1: _pairs_at(35.0)})
    (placement,) = place_in_order([1], 0, REFERENCE, {1: LATER_1}, extents, [A], clear)
    assert (placement.bridge, placement.through) == ("task_pc", "task_pc")
    assert placement.offset_s == pytest.approx(35.0, abs=1e-9)


def test_a_first_record_at_the_previous_last_record_is_no_overlap():
    extents = EXTENTS | {0: (0.0, 40.0), 1: (10.0, 14.0)}
    (placement,) = place_in_order([1], 0, REFERENCE, {1: LATER_1}, extents, [A], _no_task_pc)
    assert (placement.bridge, placement.through) == ("device", "bcam")


def test_a_task_pc_placed_clock_ends_where_the_next_must_begin():
    # Clock 1, placed by the task PC at 30 s, ends at session 44. Clock 2 at
    # 20 s would begin at session 40, inside it.
    task_pc = _StubTaskPC({1: _pairs_at(30.0), 2: _pairs_at(20.0, (20.0, 21.0, 22.0))})
    placements = place_in_order([1, 2], 0, REFERENCE, {}, EXTENTS, [], task_pc)
    assert [(p.bridge, p.through) for p in placements] == [("task_pc", "task_pc"), ("none", NO_DEVICE_OVERLAPS)]


def test_clocks_past_255_and_clocks_with_no_records_are_not_placed(monkeypatch):
    """Review Focus 5: neither consults a device or the task PC."""

    def _no_device(*args):
        raise AssertionError("a device was consulted")

    monkeypatch.setattr(bridges, "device_pairs", _no_device)
    extents = EXTENTS | {256: (100.0, 110.0)}
    placements = place_in_order([3, 256], 0, REFERENCE, {256: LATER_1}, extents, [A], _no_task_pc)
    assert [(p.clock, p.bridge, p.through) for p in placements] == [
        (3, "none", NO_RECORDS),
        (256, "none", TOO_MANY_CLOCKS),
    ]
    assert all(p.offset_s is None and p.n_pairs == 0 for p in placements)


def test_a_clock_before_session_time_is_not_placed(monkeypatch):
    """Pre-flight P6: a first segment with no barcode is a clock earlier than
    session time's. It is not placed in this piece, and it is never compared
    against session time's extent, which is what the next clock is placed after."""
    consulted = []
    real_device_pairs = bridges.device_pairs

    def _recording_device_pairs(device, reference, later):
        consulted.append(later)
        return real_device_pairs(device, reference, later)

    monkeypatch.setattr(bridges, "device_pairs", _recording_device_pairs)
    task_pc = _StubTaskPC({})
    # Clock 0 ran before session time's clock 1, and clock 2 after it. Clock 0's
    # extent lies far past clock 1's, so seeding the overlap check with it would
    # refuse clock 2.
    extents = {0: (0.0, 500.0), 1: (0.0, 9.0), 2: (10.0, 14.0)}
    placements = place_in_order(
        [0, 2], 1, REFERENCE, {0: LATER_1, 2: LATER_1}, extents, [A], task_pc
    )
    assert [(p.clock, p.bridge, p.through) for p in placements] == [
        (0, "none", BEFORE_SESSION_TIME),
        (2, "device", "bcam"),
    ]
    assert placements[0].offset_s is None
    assert consulted == [LATER_1]
    assert task_pc.calls == []


def test_every_unplaced_reason_fits_its_column():
    reasons = {
        name: value
        for name, value in vars(bridges).items()
        if (name.startswith("NO_") or name in {"TOO_MANY_CLOCKS", "BEFORE_SESSION_TIME"})
        and isinstance(value, str)
    }
    assert len(reasons) == 8
    for name, value in reasons.items():
        assert len(value) <= 64, (name, len(value))


def test_the_report_and_the_nwb_notes_word_each_bridge_from_one_constant():
    """What placed a later clock, by `bridge_through`, worded once for both
    the daily report and the NWB file's notes, so the two cannot drift."""
    from wl_xpreproc.cli import report
    from wl_xpreproc.nwb import timebase as nwb_timebase

    assert bridges.BRIDGE_SOURCES == {
        bridges.THROUGH_NIDQ: "the NI's barcodes", bridges.THROUGH_INTAN: "Intan's barcodes",
        bridges.THROUGH_OHDPI: "the eye tracker's barcodes", bridges.THROUGH_BCAM: "the behaviour camera's barcodes",
        bridges.THROUGH_TASK_PC: "the task PC's coded moments"}
    assert report.BRIDGE_SOURCES is bridges.BRIDGE_SOURCES
    assert nwb_timebase.BRIDGE_SOURCES is bridges.BRIDGE_SOURCES
    assert not hasattr(report, "_BRIDGE_SOURCES") and not hasattr(nwb_timebase, "_BRIDGE_SOURCES")


def test_every_unfilled_reason_is_true_of_each_case_and_fits_its_column():
    """`Loss.why`'s phrases: `FILL_NO_NI` covers no NI file and an unreadable
    first file; `FILL_NO_LINE` covers an NI whose rate cannot be fitted and a
    first file that shares no barcode with session time."""
    assert bridges.FILL_NO_NI == "no readable NI recording"
    assert bridges.FILL_NO_LINE == "the NI's first file has no line on session time"
    reasons = {name: value for name, value in vars(bridges).items()
               if name.startswith("FILL_") and isinstance(value, str)}
    assert len(reasons) == 4
    for name, value in reasons.items():
        assert len(value) <= 64, (name, len(value))


# --- the fill --------------------------------------------------------------------


def test_a_fill_holds_only_what_lies_strictly_inside_its_edges():
    fill = Fill(1, 10.0, 12.0, (), None)
    assert fill.filled
    assert fill.source == "nidq"
    assert fill.holds(11.0)
    assert not fill.holds(10.0004)
    assert not fill.holds(11.9996)
    assert FILL_EDGE_S == pytest.approx(0.0005)
    refused = Fill(1, 10.0, 12.0, None, bridges.FILL_NO_NI)
    assert not refused.filled


# --- filling a downtime from the NI (R7, R8) -------------------------------------
#
# The downtime runs from 10.0 to 12.0. The box's own words lie either side of
# it, the NI's barcodes every second from 8.0 to 14.0, and the NI's words copy
# the box's to within 20 µs, with two of its own in the downtime.

DOWNTIME = Downtime(index=1, clock=1, start_us=10_000_000, stop_us=2_000_000, start_s=10.0, stop_s=12.0)
BOX_WORDS = ((9.5, 1), (10.0, 2), (12.0, 3), (12.4, 4))
NI_WORDS = ((9.5, 1), (10.00002, 2), (10.5, 7), (11.0, 8), (11.99998, 3), (12.4, 4))
NI_BARCODES_S = tuple(8.0 + i for i in range(7))


def test_a_downtime_the_ni_covers_is_filled_with_its_words_strictly_inside():
    fill = fill_downtime(DOWNTIME, BOX_WORDS, NI_WORDS, NI_BARCODES_S)
    assert fill.clock == 1
    assert fill.start_s == pytest.approx(10.0)
    assert fill.stop_s == pytest.approx(12.0)
    assert fill.source == "nidq"
    assert fill.why is None
    assert fill.words == ((10.5, 7), (11.0, 8))


def test_the_guard_counts_words_so_a_burst_at_its_outer_edge_is_not_cut():
    box = ((9.0, 5), *BOX_WORDS)
    ni = ((8.99996, 5), *NI_WORDS)
    fill = fill_downtime(DOWNTIME, box, ni, NI_BARCODES_S)
    assert fill.why is None
    assert fill.words == ((10.5, 7), (11.0, 8))


def test_the_guard_counts_words_after_the_downtime_too():
    box = (*BOX_WORDS, (13.0, 6))
    ni = (*NI_WORDS, (13.00004, 6))
    assert fill_downtime(DOWNTIME, box, ni, NI_BARCODES_S).words == ((10.5, 7), (11.0, 8))
    other = (*NI_WORDS, (13.00004, 9))
    assert fill_downtime(DOWNTIME, box, other, NI_BARCODES_S).why == FILL_DISAGREES


def test_a_fill_is_refused_where_the_records_disagree_at_a_boundary():
    ni = tuple(word for word in NI_WORDS if word != (10.00002, 2))
    fill = fill_downtime(DOWNTIME, BOX_WORDS, ni, NI_BARCODES_S)
    assert fill.why == FILL_DISAGREES
    assert fill.words is None
    assert not fill.filled
    assert (fill.clock, fill.start_s, fill.stop_s) == (1, pytest.approx(10.0), pytest.approx(12.0))


def test_a_fill_is_refused_where_a_word_differs_at_the_far_boundary():
    ni = tuple((t, 9) if code == 3 else (t, code) for t, code in NI_WORDS)
    fill = fill_downtime(DOWNTIME, BOX_WORDS, ni, NI_BARCODES_S)
    assert fill.why == FILL_DISAGREES
    assert fill.words is None


def test_an_end_word_copied_past_the_edge_is_refused_not_filled_twice():
    ni = tuple((10.0006, 2) if word == (10.00002, 2) else word for word in NI_WORDS)
    fill = fill_downtime(DOWNTIME, BOX_WORDS, ni, NI_BARCODES_S)
    assert fill.why == FILL_DISAGREES
    assert fill.words is None


def test_an_end_word_copied_before_the_far_edge_is_refused_not_filled_twice():
    ni = tuple((11.9994, 3) if word == (11.99998, 3) else word for word in NI_WORDS)
    fill = fill_downtime(DOWNTIME, BOX_WORDS, ni, NI_BARCODES_S)
    assert fill.why == FILL_DISAGREES
    assert fill.words is None


def test_a_side_where_both_records_are_silent_passes():
    box = ((12.0, 3), (12.4, 4))
    ni = ((10.5, 7), (11.0, 8), (11.99998, 3), (12.4, 4))
    assert fill_downtime(DOWNTIME, box, ni, NI_BARCODES_S).words == ((10.5, 7), (11.0, 8))
    box = ((9.5, 1), (10.0, 2))
    ni = ((9.5, 1), (10.00002, 2), (10.5, 7), (11.0, 8))
    assert fill_downtime(DOWNTIME, box, ni, NI_BARCODES_S).words == ((10.5, 7), (11.0, 8))


def test_a_side_where_the_box_is_silent_and_the_ni_is_not_is_refused():
    before_silent = ((12.0, 3), (12.4, 4))
    fill = fill_downtime(DOWNTIME, before_silent, NI_WORDS, NI_BARCODES_S)
    assert fill.why == FILL_DISAGREES
    assert fill.words is None
    after_silent = ((9.5, 1), (10.0, 2))
    fill = fill_downtime(DOWNTIME, after_silent, NI_WORDS, NI_BARCODES_S)
    assert fill.why == FILL_DISAGREES
    assert fill.words is None


def test_a_silent_side_reaches_the_edge_as_the_count_does():
    """An NI word within the edge, which is neither filled nor the box's, is a
    disagreement with a silent box as it would be under the count."""
    ni = ((10.0003, 5), (10.5, 7), (11.0, 8), (11.99998, 3), (12.4, 4))
    assert fill_downtime(DOWNTIME, ((12.0, 3), (12.4, 4)), ni, NI_BARCODES_S).why == FILL_DISAGREES
    ni = ((9.5, 1), (10.00002, 2), (10.5, 7), (11.0, 8), (11.9997, 5))
    assert fill_downtime(DOWNTIME, ((9.5, 1), (10.0, 2)), ni, NI_BARCODES_S).why == FILL_DISAGREES


def test_a_downtime_the_ni_does_not_cover_is_not_filled():
    barcodes = tuple(s for s in NI_BARCODES_S if s <= 12.0) + (12.5,)
    fill = fill_downtime(DOWNTIME, BOX_WORDS, NI_WORDS, barcodes)
    assert fill.why == FILL_NOT_COVERED
    assert fill.words is None


def test_coverage_needs_a_barcode_a_guard_before_the_start():
    barcodes = tuple(s for s in NI_BARCODES_S if s >= 10.0)
    assert fill_downtime(DOWNTIME, BOX_WORDS, NI_WORDS, barcodes).why == FILL_NOT_COVERED
    assert fill_downtime(DOWNTIME, BOX_WORDS, NI_WORDS, (9.0, 13.0)).words == ((10.5, 7), (11.0, 8))
    assert fill_downtime(DOWNTIME, BOX_WORDS, NI_WORDS, ()).why == FILL_NOT_COVERED


def test_coverage_is_checked_before_the_guard():
    ni = tuple(word for word in NI_WORDS if word != (10.00002, 2))
    assert fill_downtime(DOWNTIME, BOX_WORDS, ni, (12.5,)).why == FILL_NOT_COVERED


# --- the task PC's pairs ---------------------------------------------------------
#
# The shape (spec §5.4): clock 0 holds run 1 (0.0 to 10.0) and run 2's start
# (10.0). Clock 1, whose true offset is 35.0, holds run 2's end at its clock
# second 5.0 and run 3 at 5.0 to 15.0. Each rig instant is `ZERO + session_s`
# exactly, with `ZERO` the training records' own.


def _run_start(t: float, number: int) -> list[tuple[float, int]]:
    from wl_xpreproc.contracts.events import Escape, encode_payload

    return [(t + 0.001 * i, word) for i, word in enumerate(encode_payload(Escape.RUN_START, [number, 1]))]


def _run_end(t: float) -> list[tuple[float, int]]:
    from wl_xpreproc.contracts.events import Marker

    return [(t, int(Marker.RUN_END))]


def _stream(*words: list[tuple[float, int]]):
    from wl_xpreproc.contracts.events import decode_stream

    return decode_stream([word for group in words for word in group])


def _rig_run(number: int, start_s: float | None, end_s: float | None):
    from tests.events.test_rigtiming import ZERO
    from wl_xpreproc.events.rigruns import RigRun

    return RigRun(number=number, task=None, stopped_because=None, stop_kind=None,
                  start_at=None if start_s is None else ZERO + start_s,
                  end_at=None if end_s is None else ZERO + end_s)


def _at(session_s: float) -> float:
    from tests.events.test_rigtiming import ZERO

    return ZERO + session_s


def _rig_records(changes=(), controls=()):
    from wl_xpreproc.events.rigrecords import RigRecords

    return RigRecords(changes=tuple(changes), controls=tuple(controls), problems=())


def _rig_control(line: int, code: int, session_s: float):
    from tests.events.test_rigtiming import _control

    return _control(line, code=code, at=_at(session_s))


def _rig_change(line: int, code: int, session_s: float):
    import dataclasses

    from tests.events.test_rigtiming import _change

    return dataclasses.replace(_change(line, code=code), at=_at(session_s))


RUNS = (_rig_run(1, 0.0, 10.0), _rig_run(2, 10.0, 40.0), _rig_run(3, 40.0, 50.0))
CLOCK_0 = (_run_start(0.0, 1), _run_end(10.0), _run_start(10.0, 2))
CLOCK_1 = (_run_end(5.0), _run_start(5.0, 3), _run_end(15.0))
RUN_PAIRS = [(5.0, 40.0), (5.0, 40.0), (15.0, 50.0)]


def _approx_pairs(pairs):
    return [pytest.approx(pair, abs=1e-6) for pair in pairs]


def test_the_task_pc_places_a_clock_by_run_rows_alone():
    from wl_xpreproc.timebase.bridges import task_pc_pairs

    streams = [(0, _stream(*CLOCK_0)), (1, _stream(*CLOCK_1))]
    pairs = task_pc_pairs(_rig_records(), RUNS, streams, {0: 0.0}, 1)
    assert pairs == _approx_pairs(RUN_PAIRS)
    fit = fit_clock_offset(pairs, bridges.RIG_CLOCK_LIMIT_S)
    assert isinstance(fit, ClockOffset)
    assert fit.offset_s == pytest.approx(35.0, abs=1e-6)
    assert fit.n_pairs == 3


def test_a_coded_control_on_the_later_clock_is_a_pair():
    """Occurrences are counted across both clocks in order (R5): code 4131's
    second row takes its second occurrence, on clock 1. Code 4133 has one row
    and two occurrences, one per clock, so neither clock's is its pair, though
    clock 1's alone would have matched it."""
    from wl_xpreproc.timebase.bridges import task_pc_pairs

    records = _rig_records(controls=[_rig_control(1, 4131, 3.0), _rig_control(2, 4131, 43.0),
                                     _rig_control(3, 4133, 44.0)])
    streams = [(0, _stream(*CLOCK_0, [(3.0, 4131)], [(4.0, 4133)])),
               (1, _stream(*CLOCK_1, [(8.0, 4131)], [(9.0, 4133)]))]
    pairs = task_pc_pairs(records, RUNS, streams, {0: 0.0}, 1)
    assert pairs == _approx_pairs([*RUN_PAIRS, (8.0, 43.0)])


def test_a_coded_change_on_the_later_clock_is_a_pair():
    """A change row its code times is a moment, as a coded control is."""
    from wl_xpreproc.timebase.bridges import task_pc_pairs

    records = _rig_records(changes=[_rig_change(1, 4130, 3.0), _rig_change(2, 4130, 46.0)])
    streams = [(0, _stream(*CLOCK_0, [(3.0, 4130)])), (1, _stream(*CLOCK_1, [(11.0, 4130)]))]
    pairs = task_pc_pairs(records, RUNS, streams, {0: 0.0}, 1)
    assert pairs == _approx_pairs([*RUN_PAIRS, (11.0, 46.0)])


def test_change_rows_that_break_the_reference_fit_are_no_pair_and_the_clock_is_placed():
    """Every change instant is 1 s off its code. On session time's clock that
    keeps the rig's clock from fitting, so it is fitted without the change
    rows, as `time_records` fits it (spec §5.4: today's matching, unchanged).
    The change row on clock 1 is then no pair either: with it, the pairs would
    miss by 0.67 s and refuse the placement that run 3's start and end give."""
    from wl_xpreproc.timebase.bridges import BRIDGE_TASK_PC, task_pc_pairs

    runs = (_rig_run(1, 0.0, 10.0), _rig_run(2, 10.0, 20.0), _rig_run(3, 40.0, 50.0))
    records = _rig_records(changes=[_rig_change(1, 4130, 4.0), _rig_change(2, 4130, 47.0)])
    streams = [
        (0, _stream(_run_start(0.0, 1), [(3.0, 4130)], _run_end(10.0), _run_start(10.0, 2), _run_end(20.0))),
        (1, _stream(_run_start(5.0, 3), [(11.0, 4130)], _run_end(15.0))),
    ]
    pairs = task_pc_pairs(records, runs, streams, {0: 0.0}, 1)
    assert pairs == _approx_pairs([(5.0, 40.0), (15.0, 50.0)])

    (placement,) = place_in_order(
        clocks=[1],
        timed=0,
        reference={},
        later={},
        extents={0: (0.0, 20.0), 1: (5.0, 15.0)},
        devices=(),
        task_pc=lambda clock, offsets: task_pc_pairs(records, runs, streams, offsets, clock),
    )
    assert placement.bridge == BRIDGE_TASK_PC
    assert placement.offset_s == pytest.approx(35.0, abs=1e-6)
    assert placement.n_pairs == 2


def test_without_two_moments_on_the_reference_the_rig_clock_does_not_fit():
    from wl_xpreproc.timebase.bridges import task_pc_pairs

    streams = [(0, _stream(_run_start(0.0, 1))), (1, _stream(*CLOCK_1))]
    assert task_pc_pairs(_rig_records(), RUNS, streams, {0: 0.0}, 1) == NO_DEVICE_RIG_UNFITTED


def test_a_run_start_lost_in_the_downtime_is_refused_not_misplaced():
    """Run 1's `RUN_END` and run 2's `RUN_START` both fell in the downtime,
    and run 2 began 3 s after run 1 ended. So clock 1's first `RUN_END`, run
    2's, joins run 1, and pairs run 1's end row with it: 10 s off the rest.
    The task PC's pairs disagree, and the clock is not placed (Review Focus 2)."""
    from wl_xpreproc.timebase.bridges import task_pc_pairs

    runs = (_rig_run(1, 0.0, 30.0), _rig_run(2, 33.0, 40.0), _rig_run(3, 40.0, 50.0))
    records = _rig_records(controls=[_rig_control(1, 4131, 5.0)])
    streams = [(0, _stream(_run_start(0.0, 1), [(5.0, 4131)])), (1, _stream(*CLOCK_1))]
    pairs = task_pc_pairs(records, runs, streams, {0: 0.0}, 1)
    assert pairs == _approx_pairs([(5.0, 30.0), *RUN_PAIRS[1:]])

    placements = place_in_order(
        clocks=[1],
        timed=0,
        reference={},
        later={},
        extents={0: (0.0, 5.0), 1: (5.0, 15.0)},
        devices=(),
        task_pc=lambda clock, offsets: task_pc_pairs(records, runs, streams, offsets, clock),
    )
    assert len(placements) == 1
    assert not placements[0].placed
    assert placements[0].through == NO_DEVICE_MISSES
    assert placements[0].offset_s is None
