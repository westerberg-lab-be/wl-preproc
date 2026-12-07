"""Each sync box segment is its own clock (design spec
`2026-10-22-syncbox-records-and-segments-design.md` section 4). A segment is one
run of the box's process, and "ticks after a restart are not comparable BY
NUMBER to ticks before it" (wl-sync's `segment.py`); a restart resumes into the
open session's folder. Session time comes from the first segment holding a
barcode, and a later segment's records are never mixed into it."""

from __future__ import annotations

import datetime

import pytest
from wl_sync.log import SCHEMA_VERSION, BarcodeEmitted, CodeWord, Loss, SyncBoxLogHeader, write_log
from wl_sync.pins import GPIO_MAP

from wl_xpreproc.contracts.events import DecodeError, Escape, Marker, SimpleEvent, decode_stream
from wl_xpreproc.synth.recipe import CI_RECIPE, SyncBoxRestartSpec
from wl_xpreproc.synth.session import generate_session
from wl_xpreproc.timebase import segments
from wl_xpreproc.timebase.bridges import FILL_NO_NI, NO_DEVICE_NO_RIG, Fill, Placement
from wl_xpreproc.timebase.clock import syncbox_codes

RESTART = CI_RECIPE.model_copy(update={"syncbox_restart": SyncBoxRestartSpec(at_s=7.5, gap_s=1.2)})


def _restarted(tmp_path):
    truth = generate_session(tmp_path, RESTART)
    return tmp_path / RESTART.session_id, truth


def _segment(syncbox_dir, name, index, records, **fields):
    syncbox_dir.mkdir(parents=True, exist_ok=True)
    header = SyncBoxLogHeader(schema_version=SCHEMA_VERSION, session_id="2027-03-14_01", rig="rig0",
                              boot_id="b0", written_at=datetime.datetime(2027, 3, 14, 9, tzinfo=datetime.UTC),
                              gpio_map=GPIO_MAP, segment_index=index, **fields)
    write_log(syncbox_dir / name, header, records)


def test_a_restarted_box_writes_two_segments_on_unrelated_clocks(tmp_path):
    """The fixture is the case: the box emits nothing while down, so no device
    records a barcode in the gap, and the second segment's ticks start again
    below the first's."""
    session_dir, truth = _restarted(tmp_path)
    assert 1_000_008 not in {value for value, _ in truth.barcodes}
    first, second = segments.syncbox_logs(session_dir)
    assert (first.path.name, first.segment_index, second.path.name, second.segment_index) == (
        "seg-000.log", 0, "seg-001.log", 1)
    assert [value for value, _ in first.barcodes] == [999_999, *range(1_000_000, 1_000_008)]
    assert [value for value, _ in second.barcodes] == list(range(1_000_009, 1_000_015))
    assert second.barcodes[0][1] < first.barcodes[-1][1]


def test_segments_are_ordered_by_their_index_not_their_names(tmp_path):
    """`seg-1000.log` sorts before `seg-999.log` by name; the header's
    `segment_index` is what orders them."""
    syncbox_dir = tmp_path / "s" / "syncbox"
    _segment(syncbox_dir, "seg-999.log", 999, [BarcodeEmitted(tick_us=1_000_000, value=50)])
    _segment(syncbox_dir, "seg-1000.log", 1000, [BarcodeEmitted(tick_us=1_000_000, value=90)])
    assert [log.segment_index for log in segments.syncbox_logs(tmp_path / "s")] == [999, 1000]
    assert segments.session_reference(tmp_path / "s") == {50: 0.0}


def test_session_time_comes_from_the_first_segment_alone(tmp_path):
    """Part 1's view, which places nothing: the later clock's barcodes are
    not in it."""
    session_dir, truth = _restarted(tmp_path)
    reference = segments.read_syncbox_session(session_dir).reference()
    assert sorted(reference) == list(range(1_000_000, 1_000_008))
    for value, start_s in truth.barcodes:
        if value in reference:
            assert reference[value] == pytest.approx(start_s, abs=1e-6)


def test_session_reference_holds_the_bridged_clock_too(tmp_path):
    """The session's reference is the bridged session's: the NI recorded
    through the restart, so the later clock's barcodes, less its process's
    first, are placed at their offset (design spec
    `2026-12-01-syncbox-bridges-design.md` section 5.1)."""
    session_dir, truth = _restarted(tmp_path)
    reference = segments.session_reference(session_dir)
    assert sorted(reference) == [*range(1_000_000, 1_000_008), *range(1_000_010, 1_000_015)]
    assert reference == pytest.approx({value: start_s for value, start_s in truth.barcodes if value in reference},
                                      abs=1e-4)


def test_the_boxs_codes_after_a_restart_are_left_out_not_mixed_in(tmp_path):
    """Part 1's view: the later clock's code words are on another clock, and
    nothing in it places them."""
    session_dir, truth = _restarted(tmp_path)
    codes = segments.read_syncbox_session(session_dir).codes()
    before = [(time_s, word) for time_s, word in truth.code_words if time_s < RESTART.syncbox_restart.at_s]
    assert [word for _, word in codes] == [word for _, word in before]
    for (got_s, _), (want_s, _) in zip(codes, before, strict=True):
        assert got_s == pytest.approx(want_s, abs=1e-5)


def test_the_sessions_codes_after_a_restart_are_the_bridged_clocks_in_session_time(tmp_path):
    """The session's codes are the bridged session's: every word the rig
    emitted, the later clock's placed by its bridge, in emission order."""
    session_dir, truth = _restarted(tmp_path)
    codes = syncbox_codes(session_dir)
    assert [word for _, word in codes] == [word for _, word in truth.code_words]
    assert [time_s for time_s, _ in codes] == pytest.approx([time_s for time_s, _ in truth.code_words], abs=1e-4)


def test_a_first_segment_with_no_barcode_leaves_session_time_to_the_next(tmp_path):
    """A box that crashed within its first second logged no barcode there."""
    syncbox_dir = tmp_path / "s" / "syncbox"
    _segment(syncbox_dir, "seg-000.log", 0, [CodeWord(tick_us=500_000, word=0x8001)])
    _segment(syncbox_dir, "seg-001.log", 1, [BarcodeEmitted(tick_us=2_000_000, value=70),
                                             BarcodeEmitted(tick_us=3_000_000, value=71)])
    assert segments.read_syncbox_session(tmp_path / "s").roles() == ["no_barcode", "session_time"]
    assert segments.session_reference(tmp_path / "s") == {70: 0.0, 71: 1.0}


def test_a_box_that_logged_no_barcode_in_any_segment_gives_no_session_time(tmp_path):
    syncbox_dir = tmp_path / "s" / "syncbox"
    _segment(syncbox_dir, "seg-000.log", 0, [CodeWord(tick_us=500_000, word=0x8001)])
    with pytest.raises(ValueError, match="no barcodes"):
        segments.session_reference(tmp_path / "s")


def test_each_segment_has_a_role(tmp_path):
    """Session time's segment; one that logged no barcode, before it (a box
    that crashed within its first second) or after; and one after a restart,
    on another clock, waiting for part 2's bridge (section 6)."""
    syncbox_dir = tmp_path / "s" / "syncbox"
    _segment(syncbox_dir, "seg-000.log", 0, [CodeWord(tick_us=500_000, word=0x8001)])
    _segment(syncbox_dir, "seg-001.log", 1, [BarcodeEmitted(tick_us=2_000_000, value=70)])
    _segment(syncbox_dir, "seg-002.log", 2, [BarcodeEmitted(tick_us=500_000, value=75)])
    _segment(syncbox_dir, "seg-003.log", 3, [CodeWord(tick_us=600_000, word=0x8002)])
    assert segments.segment_roles(segments.syncbox_logs(tmp_path / "s")) == [
        "no_barcode", "session_time", "after_restart_unbridged", "no_barcode"]


# Design spec `2026-11-04-syncbox-header-design.md` sections 4 and 5: a clock
# is a process of the box, and a header from 2026-10-30 on names it.

PROCESS = "7c9e6679-7425-40de-944b-e07fc1f90ae7"
LATER_PROCESS = "16fd2706-8baf-433b-82eb-8c7fada847da"


def _barcodes(*pairs):
    return [BarcodeEmitted(tick_us=round(tick_s * 1e6), value=value) for tick_s, value in pairs]


def _codes(*pairs):
    return [CodeWord(tick_us=round(tick_s * 1e6), word=word) for tick_s, word in pairs]


def _rolled(tmp_path, *later, process=PROCESS, timebase=None):
    """`seg-000.log` of `PROCESS`, its first frame the late one, then
    `seg-001.log` of `process` holding `later`, both naming `timebase`."""
    syncbox_dir = tmp_path / "s" / "syncbox"
    _segment(syncbox_dir, "seg-000.log", 0, _barcodes((1.0, 100), (2.0, 101), (3.0, 102)) + _codes((2.5, 0x8001)),
             process_uuid=PROCESS, timebase=timebase)
    _segment(syncbox_dir, "seg-001.log", 1, list(later), process_uuid=process, timebase=timebase)
    return segments.read_syncbox_session(tmp_path / "s")


def test_a_roll_in_place_is_one_clock(tmp_path):
    """Two segments of one process in one folder are not a restart: their
    ticks compare by number, and session time and its codes take both."""
    session = _rolled(tmp_path, *_barcodes((4.0, 103), (5.0, 104)), *_codes((4.5, 0x8002)))
    assert (session.follows, session.roles()) == ((None, "adjacent"), ["session_time", "session_time"])
    assert session.reference() == {101: 0.0, 102: 1.0, 103: 2.0, 104: 3.0}
    assert session.codes() == [(0.5, 0x8001), (2.5, 0x8002)]
    assert session.gaps() == []


def test_a_roll_in_place_may_skip_one_value(tmp_path):
    """NTP's first sync can step the clock, and the frame grid placed again
    skips one value about 1.6 s on: adjacent, not a gap."""
    session = _rolled(tmp_path, *_barcodes((4.6, 104), (5.6, 105)))
    assert session.follows[1] == "adjacent" and session.gaps() == []


def test_a_roll_in_place_may_step_three_on_one_count(tmp_path):
    """wl-sync's note 7: on one count a frame whose lead edge was not stamped
    has no `B`, so one dropped just after a re-gridded roll steps the value by
    3, the ticks agreeing: adjacent under the two one-clock timebases."""
    session = _rolled(tmp_path, *_barcodes((5.6, 105), (6.6, 106)), timebase="rp1-pio-si")
    assert session.follows[1] == "adjacent" and session.gaps() == []


def test_a_step_of_three_is_a_gap_on_a_split_clock(tmp_path):
    """Only one count can drop a `B` unrecorded (note 7); a split clock's
    frames come from software, so its step of 3 is the box recording elsewhere."""
    session = _rolled(tmp_path, *_barcodes((5.6, 105), (6.6, 106)), timebase="split")
    assert session.follows[1] == "gap"


def test_a_step_of_four_is_a_gap_on_one_count(tmp_path):
    """Two dropped `B`s are not told apart from a gap: 4 or more is a gap on
    every timebase."""
    session = _rolled(tmp_path, *_barcodes((6.6, 106), (7.6, 107)), timebase="rp1-pio")
    assert session.follows[1] == "gap"


def test_a_gap_within_one_process_keeps_one_clock_and_is_named(tmp_path):
    """The box recorded elsewhere, on the same clock, and came back: session
    time is unbroken, and the stretch whose code words are not here is the
    gap's."""
    session = _rolled(tmp_path, *_barcodes((40.0, 140), (41.0, 141)), *_codes((40.2, 0x8003)))
    assert (session.follows[1], session.roles()) == ("gap", ["session_time", "session_time"])
    assert session.reference()[140] == 38.0
    assert session.gaps() == [(1, 3_000_000, 40_000_000)]


@pytest.mark.parametrize("tick_s", [
    pytest.param(2.9, id="captured-before-the-roll-and-delivered-after-its-wait"),
    pytest.param(2.6, id="on-a-split-clock-and-drifted-behind-the-frames"),
])
def test_a_code_word_that_crosses_a_roll_behind_a_barcode_leaves_one_clock(tmp_path, tick_s):
    """The box orders its records within each path, not across them
    (wl-sync's `SyncBoxLogHeader.ordering`): a word its path delivered after
    the roll's wait lands in the next segment, and a word on a split clock can
    carry a tick behind the frames by the crystal's drift. Each path still
    goes forward across the roll, so it is one clock, and every code word is
    placed."""
    session = _rolled(tmp_path, *_codes((tick_s, 0x8002)), *_barcodes((4.0, 103), (5.0, 104)))
    assert (session.follows[1], session.roles()) == ("adjacent", ["session_time", "session_time"])
    assert session.codes() == [(0.5, 0x8001), (pytest.approx(tick_s - 2.0), 0x8002)]


@pytest.mark.parametrize(("later", "why"), [
    (_barcodes((0.5, 103)), "its first tick is before the last of the segment it follows"),
    (_codes((2.4, 0x8002)) + _barcodes((4.0, 103)), "its first tick is before the last of the segment it follows"),
    (_barcodes((4.0, 101)), "its barcode values do not go forward"),
    (_barcodes((30.0, 103)), "its ticks step 27.0 s and its barcode values 1 s"),
])
def test_a_contradiction_of_one_clock_is_read_as_a_restart(tmp_path, later, why):
    """Decision 3.1: the box's claim is contradicted, so neither reading is
    safe, and the later segment waits for a bridge as a restart's does."""
    session = _rolled(tmp_path, *later)
    assert session.follows[1] == f"contradiction: {why}"
    assert session.roles() == ["session_time", "after_restart_unbridged"]
    assert sorted(session.reference()) == [101, 102]


def test_each_processs_late_first_barcode_is_dropped_and_an_older_logs_is_kept(tmp_path):
    """wl-sync: "EXCEPT THE FIRST `B` OF EACH `process_uuid`", whose frame
    goes out later than its tick says by an amount nothing measures. A folder
    cannot show whether its process began in it, so its first is dropped
    either way; a log from before the field names no process, and is read as
    part 1 read it."""
    session = _rolled(tmp_path, *_barcodes((0.4, 200), (1.4, 201)), process=LATER_PROCESS)
    assert session.kept == (((101, 2_000_000), (102, 3_000_000)), ((201, 1_400_000),))
    assert session.roles() == ["session_time", "after_restart_unbridged"]
    older = tmp_path / "older" / "syncbox"
    _segment(older, "seg-000.log", 0, _barcodes((1.0, 100), (2.0, 101)))
    assert segments.session_reference(tmp_path / "older") == {100: 0.0, 101: 1.0}


def test_a_segment_of_session_times_clock_that_no_barcode_places_still_places_its_codes(tmp_path):
    """A roll whose segment ends before its first frame: its codes are on
    session time's clock, and it is neither a segment nor a rejection."""
    session = _rolled(tmp_path, *_codes((3.4, 0x8002)))
    assert (session.follows[1], session.roles()) == ("adjacent", ["session_time", "session_time"])
    assert session.codes() == [(0.5, 0x8001), (1.4, 0x8002)]
    assert [scan.path.name for scan in segments.syncbox_scans(tmp_path / "s")] == ["seg-000.log"]


def test_a_barcode_at_tick_0_places_its_segment(tmp_path):
    """Part 1's deferred finding: rendered into edges and decoded back, a
    barcode within 400 ms of a segment's tick 0 had no idle before it and was
    lost."""
    syncbox_dir = tmp_path / "s" / "syncbox"
    _segment(syncbox_dir, "seg-000.log", 0, _barcodes((0.1, 50), (1.1, 51)))
    assert segments.session_reference(tmp_path / "s") == {50: 0.0, 51: 1.0}
    (scan,) = segments.syncbox_scans(tmp_path / "s")
    assert [(barcode.value, barcode.start_us) for barcode in scan.barcodes] == [(50, 100_000), (51, 1_100_000)]


def test_each_log_is_read_once_however_many_answers_a_stage_asks_for(tmp_path, monkeypatch):
    """Part 1's deferred finding: session time, the box's scans and its codes
    each read every log again."""
    from wl_xpreproc.timebase import _syncbox_log

    session_dir, _truth = _restarted(tmp_path)
    reads = []
    real = _syncbox_log.read_log
    monkeypatch.setattr(_syncbox_log, "read_log", lambda path: reads.append(path.name) or real(path))
    _syncbox_log._read.cache_clear()
    segments.session_reference(session_dir)
    segments.scan_system("syncbox", session_dir / "syncbox")
    syncbox_codes(session_dir)
    assert sorted(reads) == ["seg-000.log", "seg-001.log"]


def _synthetic(tmp_path, **update):
    recipe = CI_RECIPE.model_copy(update=update)
    truth = generate_session(tmp_path, recipe)
    return tmp_path / recipe.session_id, truth


def test_a_synthetic_session_is_timed_from_its_first_barcode_with_the_late_frame_dropped(tmp_path):
    session_dir, truth = _synthetic(tmp_path)
    reference = segments.session_reference(session_dir)
    assert reference == pytest.approx({value: start_s for value, start_s in truth.barcodes}, abs=1e-6)


def test_a_synthetic_roll_in_place_is_one_clock_and_every_code_is_placed(tmp_path):
    from wl_xpreproc.synth.recipe import SyncBoxRollSpec

    session_dir, truth = _synthetic(tmp_path, syncbox_roll=SyncBoxRollSpec(at_s=7.5))
    session = segments.read_syncbox_session(session_dir)
    assert (session.follows, session.roles()) == ((None, "adjacent"), ["session_time", "session_time"])
    assert session.reference() == pytest.approx(dict(truth.barcodes), abs=1e-6)
    codes = syncbox_codes(session_dir)
    assert [word for _, word in codes] == [word for _, word in truth.code_words]
    assert [time_s for time_s, _ in codes] == pytest.approx([time_s for time_s, _ in truth.code_words], abs=1e-5)


def test_a_synthetic_gap_keeps_one_clock_and_names_the_stretch_whose_codes_are_elsewhere(tmp_path):
    from wl_xpreproc.synth.recipe import SyncBoxRollSpec

    session_dir, truth = _synthetic(tmp_path, syncbox_roll=SyncBoxRollSpec(at_s=5.5, gap_s=3.0))
    session = segments.read_syncbox_session(session_dir)
    assert session.follows == (None, "gap")
    ((index, start_us, stop_us),) = session.gaps()
    assert index == 1 and session.seconds(start_us) < 5.5 and 8.5 <= session.seconds(stop_us) < 9.5
    assert [word for _, word in syncbox_codes(session_dir)] == [
        word for time_s, word in truth.code_words if not 5.5 <= time_s < 8.5]


def test_a_measured_barcode_delay_leaves_session_time_where_the_devices_see_it(tmp_path):
    """The box reads each barcode's tick that long before its frame is on
    the wire, which every device records: the reader adds it back."""
    session_dir, truth = _synthetic(tmp_path, syncbox_barcode_delay_us=1_500)
    assert segments.session_reference(session_dir) == pytest.approx(dict(truth.barcodes), abs=1e-6)
    assert syncbox_codes(session_dir)[0][0] == pytest.approx(truth.code_words[0][0], abs=1e-6)


# Section 6: the box's losses, and which fail the session's timing check.

RUNS = [(1.0, 3.0), (5.0, 9.0)]


@pytest.mark.parametrize(("path", "cause", "start_s", "stop_s", "fails"), [
    ("W", "fifo_full", 2.0, 2.5, True),
    ("W", "fifo_full", 3.5, 4.5, False),
    ("W", "fifo_full", None, 0.5, False),
    ("W", "fifo_full", 9.5, None, False),
    ("W", "fifo_full", 4.0, None, True),
    ("W", "gap", 2.5, 6.0, True),
    ("W", "gap", 3.2, 4.8, False),
    ("W", "fifo_full", 3.0, 5.0, False),
    ("W", "gap", 9.0, 9.5, False),
    ("W", "desync", 9.5, None, True),
    ("W", "desync", None, None, True),
    ("E", "buffer_overflow", 2.0, 2.5, False),
    ("E", "unaccounted", None, 6.0, False),
])
def test_a_loss_fails_the_timing_check_where_it_can_have_cost_a_runs_codes(path, cause, start_s, stop_s, fails):
    """Decision 3.5: a lost code word, or a gap, inside a measured run fails
    it; a desync always does, since no run after it can be measured to show
    what it lost; a lost edge never does, since no stage here reads edges. A
    window's ends are records the box captured, so one that ends on a run's
    RUN_END, or begins on the next run's RUN_START, lost nothing of either."""
    assert segments.timing_check_fails(path, cause, start_s, stop_s, RUNS) is fails


@pytest.mark.parametrize(("start_s", "stop_s", "runs", "fails"), [
    (3.5, 4.5, [(1.0, None), (5.0, 9.0)], True),
    (9.5, 10.0, [(1.0, 3.0), (5.0, None)], True),
    (0.2, 0.5, [(1.0, None), (5.0, 9.0)], False),
    (9.5, 10.0, [(1.0, None), (5.0, 9.0)], False),
    (5.0, 5.0, [(1.0, None), (5.0, 9.0)], False),
])
def test_a_faulted_runs_end_is_unknown_until_the_next_run_starts(start_s, stop_s, runs, fails):
    """A run with no RUN_END stops at its last event, which is not its end:
    a gap after it may hold the rest of it. Runs do not overlap, so it is over
    by the next run's start; the last run's has no end."""
    assert segments.timing_check_fails("W", "gap", start_s, stop_s, runs) is fails


def test_each_loss_is_kept_as_the_box_wrote_it_and_placed_in_session_time(tmp_path):
    from wl_sync.log import Loss

    session = _rolled(tmp_path, *_barcodes((40.0, 140), (41.0, 141)),
                      Loss(tick_us=40_500_000, path="E", gpio=GPIO_MAP["pd1_comp"], count=2, bound="exact",
                           cause="buffer_overflow", before_us=40_400_000, after_us=40_500_000),
                      Loss(tick_us=40_600_000, path="W", gpio=None, count=1, bound="at_least", cause="desync",
                           before_us=40_600_000, after_us=None))
    assert [(loss.index, loss.cause, loss.path, loss.lost, loss.bound, loss.start_s, loss.stop_s)
            for loss in session.losses()] == [
        (1, "gap", "W", None, None, 1.0, 38.0),
        (1, "buffer_overflow", "E", 2, "exact", 38.4, 38.5),
        (1, "desync", "W", 1, "at_least", 38.6, None)]
    assert session.fails_the_timing_check([])


def test_a_loss_on_another_clock_is_not_placed_and_does_not_fail_session_time(tmp_path):
    """A restarted process's segment is already tier D and waits for a bridge;
    its losses are kept, unplaced."""
    from wl_sync.log import Loss

    session = _rolled(tmp_path, *_barcodes((0.4, 200), (1.4, 201)),
                      Loss(tick_us=1_000_000, path="W", gpio=None, count=1, bound="at_least", cause="desync",
                           before_us=1_000_000, after_us=None), process=LATER_PROCESS)
    assert [(loss.cause, loss.start_s) for loss in session.losses()] == [("desync", None)]
    assert not session.fails_the_timing_check([(0.0, 10.0)])


# wl-sync's note 8: the box no longer stops capturing code words at a desync;
# it pairs its FIFO's stream again and goes on, so `W` records follow the
# record, and the first one is the first code word known to follow the loss.

def _desync(tick_s):
    return Loss(tick_us=round(tick_s * 1e6), path="W", gpio=None, count=2, bound="at_least", cause="desync",
                before_us=round(tick_s * 1e6), after_us=None)


def test_a_desync_is_closed_by_the_next_code_word(tmp_path):
    """Its window ends at the first `W` after it in the stream; `after_us`
    stays as the box wrote it, empty."""
    syncbox_dir = tmp_path / "s" / "syncbox"
    _segment(syncbox_dir, "seg-000.log", 0, [*_barcodes((1.0, 100), (2.0, 101), (3.0, 102)), *_codes((2.5, 0x8001)),
                                             _desync(2.5), *_codes((2.8, 0x8002))], process_uuid=PROCESS)
    (loss,) = segments.read_syncbox_session(tmp_path / "s").losses()
    assert (loss.cause, loss.after_us) == ("desync", None)
    assert (loss.start_s, loss.stop_s) == pytest.approx((0.5, 0.8))


def test_a_desync_with_no_code_word_after_it_stays_open(tmp_path):
    """The box before wl-sync `fc18551`, whose word pump stopped: nothing
    follows, and the window has no end."""
    syncbox_dir = tmp_path / "s" / "syncbox"
    _segment(syncbox_dir, "seg-000.log", 0, [*_barcodes((1.0, 100), (2.0, 101), (3.0, 102)), *_codes((2.5, 0x8001)),
                                             _desync(2.5)], process_uuid=PROCESS)
    (loss,) = segments.read_syncbox_session(tmp_path / "s").losses()
    assert loss.stop_s is None


def test_a_desync_is_closed_by_the_next_segments_first_code_word(tmp_path):
    """A desync that is its segment's last record: the first code word of the
    next segment on the same clock follows it."""
    syncbox_dir = tmp_path / "s" / "syncbox"
    _segment(syncbox_dir, "seg-000.log", 0, [*_barcodes((1.0, 100), (2.0, 101), (3.0, 102)), *_codes((2.5, 0x8001)),
                                             _desync(2.5)], process_uuid=PROCESS)
    _segment(syncbox_dir, "seg-001.log", 1, [*_barcodes((4.0, 103)), *_codes((4.4, 0x8002))], process_uuid=PROCESS)
    session = segments.read_syncbox_session(tmp_path / "s")
    (loss,) = session.losses()
    assert loss.stop_s == pytest.approx(2.4)


def test_a_closed_desync_between_runs_does_not_fail_the_timing_check():
    """Closed, a desync is a loss of code words like any other: it fails only
    where its window overlaps a measured run."""
    runs = [(0.0, 5.0), (10.0, 15.0)]
    assert not segments.timing_check_fails("W", "desync", 6.0, 8.0, runs)
    assert segments.timing_check_fails("W", "desync", 4.0, 8.0, runs)
    assert segments.timing_check_fails("W", "desync", 6.0, None, runs)


def test_desyncs_in_a_row_are_closed_by_the_same_code_word(tmp_path):
    """Note 8: one run of dropped words across several drains gives a record
    at each, their counts adding; the first `W` after them closes them all."""
    syncbox_dir = tmp_path / "s" / "syncbox"
    _segment(syncbox_dir, "seg-000.log", 0, [*_barcodes((1.0, 100), (2.0, 101), (3.0, 102)), *_codes((2.5, 0x8001)),
                                             _desync(2.5), _desync(2.5), *_codes((3.2, 0x8002))], process_uuid=PROCESS)
    losses = segments.read_syncbox_session(tmp_path / "s").losses()
    assert [loss.stop_s for loss in losses] == pytest.approx([1.2, 1.2])


def test_a_desync_before_any_code_word_is_closed_by_the_first(tmp_path):
    """Before any code word the box writes the record at its clock's tick with
    the window empty at both ends (note 6); the first `W` still closes it."""
    syncbox_dir = tmp_path / "s" / "syncbox"
    early = Loss(tick_us=2_200_000, path="W", gpio=None, count=1, bound="at_least", cause="desync",
                 before_us=None, after_us=None)
    _segment(syncbox_dir, "seg-000.log", 0, [*_barcodes((1.0, 100), (2.0, 101), (3.0, 102)), early,
                                             *_codes((2.5, 0x8001))], process_uuid=PROCESS)
    (loss,) = segments.read_syncbox_session(tmp_path / "s").losses()
    assert loss.start_s is None and loss.stop_s == pytest.approx(0.5)


def test_a_closed_desync_between_runs_passes_the_sessions_timing_check(tmp_path):
    """Through the session's own check: closed between two measured runs, a
    desync fails nothing (the requester's choice, 2026-11-20); open, it fails."""
    syncbox_dir = tmp_path / "s" / "syncbox"
    _segment(syncbox_dir, "seg-000.log", 0, [*_barcodes((1.0, 100), (2.0, 101), (3.0, 102)), *_codes((2.5, 0x8001)),
                                             _desync(2.5), *_codes((2.8, 0x8002))], process_uuid=PROCESS)
    session = segments.read_syncbox_session(tmp_path / "s")
    assert not session.fails_the_timing_check([(0.0, 0.4), (1.0, 2.0)])
    assert session.fails_the_timing_check([(0.0, 0.6)])


# Part 2 (design spec `2026-12-01-syncbox-bridges-design.md` sections 5.1 and
# 5.6): a later clock a bridge places joins session time at its offset, and the
# stretch between it and the clock before is a downtime, filled or a loss.

# The later process's first barcode (200) is dropped, and session time's origin
# is 101's tick, 2.0 s: clock 1's ticks 0.4 s to 2.4 s are -1.6 to 0.4 in its
# clock seconds, and 28.4 to 30.4 in session seconds at an offset of 30.0 s.
DEVICE = Placement(1, "device", "nidq", 30.0, 2, 0.01, 0.02)


def _later(tmp_path):
    return _rolled(tmp_path, *_barcodes((0.4, 200), (1.4, 201), (2.4, 202)), *_codes((2.0, 0x8002)),
                   process=LATER_PROCESS)


def _approx_codes(codes):
    return [(pytest.approx(time_s), word) for time_s, word in codes]


def test_the_inputs_a_bridge_reads_are_each_clocks_own_in_clock_seconds(tmp_path):
    session = _later(tmp_path)
    assert session.later_barcodes() == {1: pytest.approx({201: -0.6, 202: 0.4})}
    assert session.clock_extents() == {0: pytest.approx((-1.0, 1.0)), 1: pytest.approx((-1.6, 0.4))}
    assert session.clock_codes(0) == _approx_codes([(0.5, 0x8001)])
    assert session.clock_codes(1) == _approx_codes([(0.0, 0x8002)])
    assert session.barcode_clocks() == {101: 0, 102: 0}
    assert session.with_bridges((DEVICE,), ()).barcode_clocks() == {101: 0, 102: 0, 201: 1, 202: 1}


def test_a_placed_clock_joins_the_reference_and_the_codes(tmp_path):
    session = _later(tmp_path).with_bridges((DEVICE,), ())
    assert session.reference() == pytest.approx({101: 0.0, 102: 1.0, 201: 29.4, 202: 30.4})
    assert session.codes() == _approx_codes([(0.5, 0x8001), (30.0, 0x8002)])
    assert session.roles() == ["session_time", "bridged_by_device"]
    assert (session.placement(1), session.placement(0)) == (DEVICE, None)
    assert session.placed(0) and session.placed(1) and not session.in_session_time(1)
    assert (session.clock_offset_s(0), session.clock_offset_s(1)) == (0.0, 30.0)
    assert (session.seconds(400_000, 1), session.seconds(3_000_000)) == pytest.approx((28.4, 1.0))
    task_pc = session.with_bridges((Placement(1, "task_pc", "task_pc", 30.0, 3, 2.0, 4.0),), ())
    assert task_pc.roles() == ["session_time", "bridged_by_task_pc"]


def test_with_no_placement_the_view_is_part_ones(tmp_path):
    session = _later(tmp_path)
    assert (session.placements, session.fills) == ((), ())
    assert session.with_bridges((), ()) == session
    assert session.reference() == {101: 0.0, 102: 1.0}
    assert session.codes() == session.own_codes() == [(0.5, 0x8001)]
    assert session.decoded() == decode_stream(session.codes())
    assert session.roles() == ["session_time", "after_restart_unbridged"]
    assert (session.gaps(), session.losses(), session.downtimes()) == ([], [], [])
    assert not session.fails_the_timing_check([(0.0, 40.0)])
    assert session.seconds(3_000_000) == 1.0
    assert session.placed(0) and not session.placed(1)


def test_the_downtime_runs_from_the_last_record_to_the_first(tmp_path):
    (downtime,) = _later(tmp_path).with_bridges((DEVICE,), ()).downtimes()
    assert (downtime.index, downtime.clock, downtime.start_us, downtime.stop_us) == (1, 1, 3_000_000, 400_000)
    assert (downtime.start_s, downtime.stop_s) == pytest.approx((1.0, 28.4))


THIRD_PROCESS = "6fa459ea-ee8a-3ca4-894e-db77e160355e"


THIRD = Placement(2, "device", "nidq", 60.0, 2, 0.01, 0.02)


def _three(tmp_path):
    """`_later`'s two clocks and a third process, 0.3 s to 2.3 s on its own."""
    _later(tmp_path)
    _segment(tmp_path / "s" / "syncbox", "seg-002.log", 2, _barcodes((0.3, 300), (1.3, 301), (2.3, 302)),
             process_uuid=THIRD_PROCESS)
    return segments.read_syncbox_session(tmp_path / "s")


def test_a_downtime_lies_between_placed_clocks_consecutive_in_clock_order(tmp_path):
    """R6: from the earlier placed clock's last record, not session time's;
    and a clock left unplaced between two placed ones lies inside the
    downtime, which runs from the clock before it to the clock after."""
    session = _three(tmp_path)
    second, = session.with_bridges((DEVICE, THIRD), ()).downtimes()[1:]
    assert (second.index, second.clock, second.start_us, second.stop_us) == (2, 2, 2_400_000, 300_000)
    assert (second.start_s, second.stop_s) == pytest.approx((30.4, 58.3))
    unplaced = Placement(1, "none", NO_DEVICE_NO_RIG, None, 0, None, None)
    (across,) = session.with_bridges((unplaced, THIRD), ()).downtimes()
    assert (across.index, across.clock, across.start_us, across.stop_us) == (2, 2, 3_000_000, 300_000)
    assert (across.start_s, across.stop_s) == pytest.approx((1.0, 58.3))


def test_a_run_across_an_unplaced_clock_fails_the_timing_check(tmp_path):
    """The unplaced clock's words are not in session time, so a run spanning
    it lost them: the downtime around it is a restart loss."""
    unplaced = Placement(1, "none", NO_DEVICE_NO_RIG, None, 0, None, None)
    session = _three(tmp_path).with_bridges((unplaced, THIRD), ())
    assert [(loss.index, loss.cause, loss.start_s, loss.stop_s) for loss in session.losses()] == [
        (2, "restart", pytest.approx(1.0), pytest.approx(58.3))]
    assert session.fails_the_timing_check([(0.0, 100.0)])
    assert not session.fails_the_timing_check([(0.0, 0.9), (59.0, 61.0)])


def test_one_barcode_value_on_two_placed_clocks_is_refused(tmp_path):
    """Neither reading of it is safe, so neither wins (fix round 1, M1)."""
    session = _rolled(tmp_path, *_barcodes((0.4, 200), (1.4, 102), (2.4, 202)), process=LATER_PROCESS)
    assert session.reference() == {101: 0.0, 102: 1.0}
    placed = session.with_bridges((DEVICE,), ())
    for answer in (placed.reference, placed.barcode_clocks):
        with pytest.raises(ValueError, match="barcode 102 is on sync box clocks 0 and 1"):
            answer()


def test_a_fill_must_be_of_a_downtime(tmp_path):
    """`codes()` and `decoded()` read one set of fills (fix round 1, M2): a
    fill of a clock with no downtime is refused."""
    session = _later(tmp_path)
    unplaced = Placement(1, "none", NO_DEVICE_NO_RIG, None, 0, None, None)
    for placements in ((unplaced,), ()):
        with pytest.raises(ValueError, match="sync box clock 1 has no downtime"):
            session.with_bridges(placements, (Fill(1, 1.0, 28.4, ((10.0, 7),), None),))
    with pytest.raises(ValueError, match="sync box clock 2 has no downtime"):
        session.with_bridges((DEVICE,), (Fill(2, 1.0, 28.4, None, FILL_NO_NI),))


def test_an_unfilled_downtime_is_a_loss_the_timing_check_reads(tmp_path):
    session = _later(tmp_path).with_bridges((DEVICE,), ())
    loss = session.losses()[0]
    assert (loss.index, loss.cause, loss.path, loss.gpio, loss.lost, loss.bound, loss.tick_us, loss.before_us,
            loss.after_us, loss.why) == (1, "restart", "W", None, None, None, 400_000, 3_000_000, 400_000, None)
    assert (loss.start_s, loss.stop_s) == pytest.approx((1.0, 28.4))
    assert session.fails_the_timing_check([(0.0, 40.0)])
    assert not session.fails_the_timing_check([(0.0, 0.9), (29.0, 31.0)])
    refused = session.with_bridges((DEVICE,), (Fill(1, 1.0, 28.4, None, FILL_NO_NI),))
    assert [(loss.cause, loss.why) for loss in refused.losses()] == [("restart", FILL_NO_NI)]
    filled = session.with_bridges((DEVICE,), (Fill(1, 1.0, 28.4, ((10.0, 7),), None),))
    assert filled.losses() == []
    assert not filled.fails_the_timing_check([(0.0, 40.0)])
    assert (10.0, 7) in filled.codes() and (10.0, 7) not in filled.own_codes()
    assert filled.codes() == _approx_codes([(0.5, 0x8001), (10.0, 7), (30.0, 0x8002)])


def test_a_restart_loss_comes_first_in_its_segment(tmp_path):
    """Its desync is placed at the clock's offset, closed by the next word."""
    session = _rolled(tmp_path, *_barcodes((0.4, 200), (1.4, 201), (2.4, 202)), _desync(1.0), *_codes((2.0, 0x8002)),
                      process=LATER_PROCESS).with_bridges((DEVICE,), ())
    assert [(loss.index, loss.cause, loss.start_s, loss.stop_s) for loss in session.losses()] == [
        (1, "restart", pytest.approx(1.0), pytest.approx(28.4)),
        (1, "desync", pytest.approx(29.0), pytest.approx(30.0))]


def test_a_payload_cut_by_an_unfilled_downtime_fails_on_its_own_clock(tmp_path):
    """Review Focus 4: an escape whose payload the restart cut takes none of
    the later clock's words, which decode on their own."""
    syncbox_dir = tmp_path / "s" / "syncbox"
    _segment(syncbox_dir, "seg-000.log", 0, _barcodes((1.0, 100), (2.0, 101), (3.0, 102))
             + _codes((2.6, Escape.TRIAL_NUMBER), (2.7, 5)), process_uuid=PROCESS)
    _segment(syncbox_dir, "seg-001.log", 1, _barcodes((0.4, 200), (1.4, 201), (2.4, 202))
             + _codes((0.5, Marker.TRIAL_START)), process_uuid=LATER_PROCESS)
    session = segments.read_syncbox_session(tmp_path / "s").with_bridges((DEVICE,), ())
    cut, start = session.decoded()
    assert isinstance(cut, DecodeError) and cut.time_s == pytest.approx(0.6) and cut.time_s < 1.0
    assert isinstance(start, SimpleEvent) and (start.code, start.time_s) == (Marker.TRIAL_START, pytest.approx(28.5))
    filled = session.with_bridges((DEVICE,), (Fill(1, 1.0, 28.4, (), None),))
    assert filled.decoded() == decode_stream(filled.codes())
    assert not any(isinstance(event, SimpleEvent) for event in filled.decoded())


def test_the_clock_decodes_a_restart_left_unfilled_one_clock_at_a_time(tmp_path, monkeypatch):
    """`Clock.decoded` is the bridged session's decode (ruling R9), never its
    codes decoded as one stream, which would give the later clock's
    TRIAL_START to the cut escape as its payload. The placement is given, as
    `bridges.bridged_session` would give it."""
    from wl_xpreproc.timebase import bridges
    from wl_xpreproc.timebase.clock import Clock

    syncbox_dir = tmp_path / "s" / "syncbox"
    _segment(syncbox_dir, "seg-000.log", 0, _barcodes((1.0, 100), (2.0, 101), (3.0, 102))
             + _codes((2.6, Escape.TRIAL_NUMBER), (2.7, 5)), process_uuid=PROCESS)
    _segment(syncbox_dir, "seg-001.log", 1, _barcodes((0.4, 200), (1.4, 201), (2.4, 202))
             + _codes((0.5, Marker.TRIAL_START)), process_uuid=LATER_PROCESS)
    session = segments.read_syncbox_session(tmp_path / "s").with_bridges((DEVICE,), ())
    monkeypatch.setattr(bridges, "bridged_session", lambda session_dir: session)
    clock = Clock(source="syncbox", session_dir=tmp_path / "s")
    assert clock.decoded() == session.decoded() != decode_stream(clock.codes())
    assert any(isinstance(event, SimpleEvent) and event.code == Marker.TRIAL_START for event in clock.decoded())


def test_a_placed_segment_that_no_barcode_places_is_not_scanned(tmp_path, monkeypatch):
    """A later process's first segment, holding only its late first frame:
    its clock is placed, so its records are placed by its clock, and it is
    neither a segment nor a rejection, as on session time's clock."""
    from wl_xpreproc.timebase import bridges

    syncbox_dir = tmp_path / "s" / "syncbox"
    _segment(syncbox_dir, "seg-000.log", 0, _barcodes((1.0, 100), (2.0, 101), (3.0, 102)), process_uuid=PROCESS)
    _segment(syncbox_dir, "seg-001.log", 1, _barcodes((0.4, 200)) + _codes((0.5, 0x8001)),
             process_uuid=LATER_PROCESS)
    _segment(syncbox_dir, "seg-002.log", 2, _barcodes((1.4, 201), (2.4, 202)), process_uuid=LATER_PROCESS)
    session = segments.read_syncbox_session(tmp_path / "s")
    assert (session.clocks, session.kept[1]) == ((0, 1, 1), ())
    assert [scan.path.name for scan in segments.syncbox_scans(tmp_path / "s")] == [
        "seg-000.log", "seg-001.log", "seg-002.log"]
    monkeypatch.setattr(bridges, "bridged_session", lambda session_dir: session.with_bridges((DEVICE,), ()))
    assert [scan.path.name for scan in segments.syncbox_scans(tmp_path / "s")] == ["seg-000.log", "seg-002.log"]


def test_an_unplaced_clock_stays_waiting_and_its_records_stay_out(tmp_path):
    unplaced = Placement(1, "none", NO_DEVICE_NO_RIG, None, 0, None, None)
    session = _later(tmp_path).with_bridges((unplaced,), ())
    assert session.roles() == ["session_time", "after_restart_unbridged"]
    assert session.reference() == {101: 0.0, 102: 1.0}
    assert session.codes() == [(0.5, 0x8001)]
    assert (session.downtimes(), session.losses()) == ([], [])
    assert session.placement(1) == unplaced and not session.placed(1)
    with pytest.raises(ValueError, match="not placed"):
        session.clock_offset_s(1)


def test_with_no_session_time_the_placed_view_has_none_either(tmp_path):
    """As `codes()` raises where no barcode places session time, so does the
    decoded stream."""
    syncbox_dir = tmp_path / "s" / "syncbox"
    _segment(syncbox_dir, "seg-000.log", 0, _codes((0.5, 0x8001)))
    session = segments.read_syncbox_session(tmp_path / "s")
    for answer in (session.codes, session.decoded, session.reference, session.barcode_clocks):
        with pytest.raises(ValueError, match="no barcodes"):
            answer()
    assert (session.roles(), session.losses(), session.downtimes()) == (["no_barcode"], [], [])
