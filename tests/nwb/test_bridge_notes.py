"""`nwb.timebase.bridge_notes`: the file's timing notes name each sync box
clock's bridge and downtime, and each segment placed through one (design spec
`2026-12-01-syncbox-bridges-design.md` section 5.5, ruling R17). Pure."""

from __future__ import annotations

from wl_xpreproc.nwb.timebase import bridge_notes


def _bridge(**fields) -> dict:
    return {"box_clock": 1, "file_path": "seg-001.log", "bridge": "device", "bridge_through": "nidq",
            "bridge_pairs": 6, "bridge_residual_ms_rms": 0.0123, "bridge_residual_ms_max": 0.0456,
            "downtime_start_s": 8.0, "downtime_stop_s": 10.0, "filled_words": 17, **fields}


def test_a_device_bridge_and_its_fill_are_named():
    assert bridge_notes([_bridge()], []) == [
        "the sync box restarted: its clock from seg-001.log is placed on session time by the NI's barcodes over "
        "6 pairs, to 0.012 ms RMS and 0.046 ms at most; its downtime, 8.000 s to 10.000 s, is filled from the "
        "NI's 17 code words"]


def test_a_task_pc_bridge_and_a_lost_downtime_are_named():
    row = _bridge(bridge="task_pc", bridge_through="task_pc", bridge_pairs=5, bridge_residual_ms_rms=3.1,
                  bridge_residual_ms_max=6.8, downtime_start_s=8.25, downtime_stop_s=10.5, filled_words=None)
    assert bridge_notes([row], []) == [
        "the sync box restarted: its clock from seg-001.log is placed on session time by the task PC's coded "
        "moments over 5 pairs, to 3.100 ms RMS and 6.800 ms at most; its downtime, 8.250 s to 10.500 s, lost "
        "the box's code words"]


def test_an_unplaced_clock_gives_its_reason_and_a_null_downtime_says_so():
    row = _bridge(bridge="none", bridge_through="no device placed it, and under 2 coded moments fell on it",
                  bridge_pairs=None, bridge_residual_ms_rms=None, bridge_residual_ms_max=None,
                  downtime_start_s=None, downtime_stop_s=None, filled_words=None)
    assert bridge_notes([row], []) == [
        "the sync box restarted: its clock from seg-001.log is not placed on session time: no device placed it, "
        "and under 2 coded moments fell on it; no downtime"]


def test_a_placed_clock_with_a_null_downtime_says_so():
    (note,) = bridge_notes([_bridge(downtime_start_s=None, downtime_stop_s=None, filled_words=None)], [])
    assert note.endswith("0.046 ms at most; no downtime")


def test_a_segment_placed_through_a_bridged_clock_is_named():
    segments = [{"system": "ohdpi", "segment_id": "eye-1.csv", "box_clock": 1},
                {"system": "bcam", "segment_id": "cam-1.mp4", "box_clock": None}]
    assert bridge_notes([_bridge()], segments)[1:] == [
        "ohdpi file eye-1.csv is placed through the sync box's clock from seg-001.log, so its times are as good "
        "as that clock's bridge, 0.046 ms at most"]


def test_clocks_come_in_box_clock_order():
    notes = bridge_notes([_bridge(box_clock=2, file_path="b.log"), _bridge(box_clock=1, file_path="a.log")], [])
    assert ["a.log" in note for note in notes] == [True, False]


def test_no_bridge_no_note():
    assert bridge_notes([], []) == []
    assert bridge_notes([], [{"system": "ohdpi", "segment_id": "x", "box_clock": 1}]) == []
