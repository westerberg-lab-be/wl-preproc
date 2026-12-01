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

from wl_preproc.timebase import bridges
from wl_preproc.timebase.bridges import (
    BEFORE_SESSION_TIME,
    FILL_EDGE_S,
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
    fit_clock_offset,
    place_in_order,
)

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
