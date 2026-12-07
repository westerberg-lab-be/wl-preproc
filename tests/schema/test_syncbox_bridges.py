"""A bridged session's timing stage, end to end (design spec
`2026-12-01-syncbox-bridges-design.md` §0 decisions 3 and 5, §5.5 to §5.7).
Each case lands one synthetic session whose sync box restarted, runs one
daemon pass, and pins the tier the session earns: a bridged session earns
its own, within the timing check, where a downtime filled from the NI counts
as covered and an unfilled one is a loss that fails the check when it
overlaps a run. `timebase.TimingProvenance.Bridge` names each later clock's
bridge and its downtime."""

from __future__ import annotations

import pytest

from tests.identities import new_animal


def _six_runs():
    """Six runs of one 3 s trial each, over an 18 s montage: Task 5's task-PC
    recipe (`tests/timebase/test_bridge_sessions.py::_task_pc_session`)."""
    from wl_xpreproc.synth.recipe import SyntheticTask
    from wl_xpreproc.synth.recipe import BlockSpec, MontageSpec

    return {"blocks": tuple(BlockSpec(task_type=SyntheticTask.RF_MAP, n_trials=1, trial_duration_s=3.0)
                            for _ in range(6)),
            "montages": (MontageSpec(start_s=0.0, end_s=18.0),)}


@pytest.fixture(scope="module")
def bridged(dj_conn, prefix, tmp_path_factory):
    """Eight `ci`-based sessions of one animal on one day, landed by name as
    `test_syncbox_losses.py::landed` lands its own, after one daemon pass,
    deleted after the module. Yields their keys, folders and generated truths,
    by name, and the daemon's report.

    - `ni_fill`: in runs, the box down at 8.5 s for 1.2 s; the NI recorded
      through it and fills it.
    - `no_ni`: the box and the behaviour camera only, in runs, down at 8.5 s.
    - `camera`: down at 7.5 s for 1.2 s, and SpikeGLX stopped at 7.0 s for
      1.9 s, so its first file ends before the restart and its second holds
      no barcode of session time's clock; no runs.
    - `task_pc`: the box alone, Task 5's six runs of 3 s, down at 10.0 s for
      1.2 s, so five coded moments fall on the later clock. Four runs down
      at 4.0 s give session time's clock three rig instants over 3 s, and
      the rig's clock fits at +1,352 ppm, past its limit; down at 7.0 s they
      place it on some seeds and not others. Six runs at 10.0 s placed it
      through the task PC on every seed tried (20270314 and 1 to 11).
    - `neither`: the box alone, in runs, down at 10.0 s: one coded moment
      after it.
    - `twice`: in runs, down at 4.0 s and again at 10.0 s.
    - `intan_fill`: the box, SpikeGLX and Intan, in runs, down at 8.5 s for
      1.2 s: the NI fills the downtime, and Intan strobes through it.
    - `plain`: no restart."""
    from wl_xpreproc import daemon
    from wl_xpreproc.schema import pipeline
    from wl_xpreproc.synth.recipe import RECIPES, RestartSpec, SyncBoxRestartSpec
    from wl_xpreproc.synth.session import generate_session

    from tests.schema.test_eye_populate import _land

    daemon.activate_all(prefix=prefix)
    animal = new_animal()
    root = tmp_path_factory.mktemp("bridged")
    cases = {
        "ni_fill": {"runs": True, "syncbox_restart": SyncBoxRestartSpec(at_s=8.5, gap_s=1.2)},
        "no_ni": {"systems": ("syncbox", "bcam"), "runs": True, "syncbox_restart": SyncBoxRestartSpec(at_s=8.5)},
        "camera": {"syncbox_restart": SyncBoxRestartSpec(at_s=7.5, gap_s=1.2),
                   "spikeglx_restart": RestartSpec(at_s=7.0, gap_s=1.9)},
        "task_pc": {"systems": ("syncbox",), "runs": True, **_six_runs(),
                    "syncbox_restart": SyncBoxRestartSpec(at_s=10.0, gap_s=1.2)},
        "neither": {"systems": ("syncbox",), "runs": True, "syncbox_restart": SyncBoxRestartSpec(at_s=10.0)},
        "twice": {"runs": True, "syncbox_restart": SyncBoxRestartSpec(at_s=4.0, gap_s=1.2),
                  "syncbox_later_restarts": (SyncBoxRestartSpec(at_s=10.0, gap_s=1.2),)},
        "intan_fill": {"systems": ("syncbox", "spikeglx", "rhs"), "runs": True,
                       "syncbox_restart": SyncBoxRestartSpec(at_s=8.5, gap_s=1.2)},
        "plain": {},
    }
    keys, folders, truths = {}, {}, {}
    for name, update in cases.items():
        session = animal.session(on=animal.first_day)
        recipe = RECIPES["ci"].model_copy(update={"subject": session.subject, "session_id": session.session_id,
                                                  **update})
        truths[name] = generate_session(root, recipe)
        keys[name] = _land(root, recipe, session.session_datetime, acquisition_systems=recipe.systems)
        folders[name] = root / recipe.session_id
    report = daemon.run_once(prefix=prefix)
    yield keys, folders, truths, report
    for key in keys.values():
        (pipeline.Session & key).delete(prompt=False)


def _overlapped_runs(truth, start_s: float, stop_s: float) -> list[int]:
    """The numbers of the generated runs, one per block, from 1, that the
    window `(start_s, stop_s)` overlaps."""
    return [number for number, block in enumerate(truth.blocks, start=1)
            if start_s < block.end_s and stop_s > block.start_s]


def _bridges(key) -> list[dict]:
    from wl_xpreproc.schema import timebase

    return (timebase.TimingProvenance.Bridge & key).to_dicts(order_by="box_clock")


def test_each_case_earns_its_tier(bridged):
    from wl_xpreproc.schema import timebase

    keys, _, _, report = bridged
    assert {name: (timebase.TimingProvenance & key).fetch1("tier") for name, key in keys.items()} == {
        "ni_fill": "A", "no_ni": "D", "camera": "A", "task_pc": "D", "neither": "D", "twice": "A", "intan_fill": "A",
        "plain": "A"}
    assert not [error for error in report["errors"] if any(key["subject"] in str(error) for key in keys.values())]


def test_each_tier_is_earned_for_its_reason(bridged):
    """`ni_fill` and `twice`: every downtime filled, so no loss, and two
    full-code records that agree. `camera`: its downtime unfilled, but no
    run to lose words from, and no word fell in it. `no_ni` and `task_pc`:
    a bridge placed every segment, so nothing is rejected, and the unfilled
    downtime overlaps a run, which fails the timing check (`no_ni`'s trial
    count disagrees too, its downtime holding trials). `neither`: the later
    segment is rejected as part 1 rejects it."""
    from wl_xpreproc.schema import core, timebase
    from wl_xpreproc.timebase import bridges, segments

    keys, folders, truths, _ = bridged
    for name in ("ni_fill", "twice", "camera"):
        row = (timebase.TimingProvenance & keys[name]).fetch1()
        assert (row["n_full_code_records"], row["event_code_agreement"], row["decode_errors"]) == (2, 1.0, 0), name
    for name in ("ni_fill", "twice"):
        assert not len(timebase.SyncBoxSegment.Loss & keys[name] & {"cause": "restart"}), name

    def timing_check_fails(name):
        runs = timebase.measured_runs(keys[name])
        return bridges.bridged_session(folders[name]).fails_the_timing_check(runs)

    # The restart's loss says why it was not filled (`Loss.why`, ruling R13).
    whys = {}
    for name in ("no_ni", "task_pc", "camera"):
        (loss,) = (timebase.SyncBoxSegment.Loss & keys[name] & {"cause": "restart"}).to_dicts()
        assert loss["path"] == "W", name
        whys[name] = loss["why"]
        if name != "camera":
            assert timing_check_fails(name), name
    assert whys == {"no_ni": bridges.FILL_NO_NI, "task_pc": bridges.FILL_NO_NI, "camera": bridges.FILL_NOT_COVERED}
    # `no_ni`'s downtime holds run 2's start, so the events measure one run
    # where the rig ran two; it overlaps both.
    (no_ni,) = _bridges(keys["no_ni"])
    assert _overlapped_runs(truths["no_ni"], no_ni["downtime_start_s"], no_ni["downtime_stop_s"]) == [1, 2]
    (task_pc,) = _bridges(keys["task_pc"])
    assert _overlapped_runs(truths["task_pc"], task_pc["downtime_start_s"], task_pc["downtime_stop_s"]) == [4]
    # `camera` is A because no word fell in its downtime: the box's own
    # words are every word the task PC strobed.
    assert not timebase.measured_runs(keys["camera"]) and not timing_check_fails("camera")
    assert len(bridges.bridged_session(folders["camera"]).own_codes()) == len(truths["camera"].code_words)
    (rejected,) = (core.RejectedSegment & keys["neither"]).to_dicts()
    assert (rejected["system"], rejected["file_path"], rejected["reason"]) == (
        "syncbox", "seg-001.log", segments.NO_SHARED_BARCODE)


def test_the_provenance_names_each_clocks_bridge_and_its_downtime(bridged):
    from wl_xpreproc.timebase.bridges import NO_DEVICE_TOO_FEW

    keys, _, _, _ = bridged
    assert {name: [(row["box_clock"], row["bridge"], row["bridge_through"], row["filled_words"] is None)
                   for row in _bridges(key)] for name, key in keys.items()} == {
        "ni_fill": [(1, "device", "nidq", False)],
        "no_ni": [(1, "device", "bcam", True)],
        "camera": [(1, "device", "bcam", True)],
        "task_pc": [(1, "task_pc", "task_pc", True)],
        "neither": [(1, "none", NO_DEVICE_TOO_FEW, True)],
        "twice": [(1, "device", "nidq", False), (2, "device", "nidq", False)],
        "intan_fill": [(1, "device", "nidq", False)],
        "plain": [],
    }
    (fill,) = _bridges(keys["ni_fill"])
    assert fill["filled_words"] == 17
    assert (fill["downtime_start_s"], fill["downtime_stop_s"]) == pytest.approx((8.0, 10.0), abs=1e-3)
    assert fill["first_segment"] == 1 and fill["bridge_pairs"] >= 2
    (task_pc,) = _bridges(keys["task_pc"])
    assert task_pc["bridge_residual_ms_max"] < 50
    assert task_pc["downtime_start_s"] < 10.0 < task_pc["downtime_stop_s"]
    assert task_pc["bridge_pairs"] == 5
    # A clock nothing placed has no downtime and no precision.
    (neither,) = _bridges(keys["neither"])
    unplaced = ("bridge_pairs", "bridge_residual_ms_rms", "bridge_residual_ms_max", "downtime_start_s",
                "downtime_stop_s")
    assert [neither[column] for column in unplaced] == [None] * len(unplaced)
    assert [row["first_segment"] for row in _bridges(keys["twice"])] == [1, 2]


def test_the_report_says_how_each_clock_was_placed(bridged, prefix):
    from wl_xpreproc.cli.report import build_report

    from tests.cli.test_report import _declared_count, _line_for, _section

    _, folders, _, _ = bridged
    section = _section(build_report(folders["task_pc"].parent, prefix=prefix), "Sync box restarts")

    def line(name):
        return _line_for(section, f"`{folders[name].name}`")

    assert "placed on session time by the task PC's coded moments over 5 pairs, to " in line("task_pc")
    assert line("neither").endswith("no bridge placed it: no device placed it, and under 2 coded moments fell on it")
    assert "lost its code words: no readable NI recording" in line("no_ni")
    assert "placed on session time by the behaviour camera's barcodes over " in line("no_ni")
    assert "filled from the NI with 17 code words" in line("ni_fill")
    # Each clock's downtime sits on that clock's one line, and is its own.
    twice = [row for row in section.splitlines() if f"`{folders['twice'].name}`" in row]
    assert len(twice) == 2 and all(row.count("its downtime") == 1 for row in twice)
    assert twice[0].split("its downtime")[1] != twice[1].split("its downtime")[1]
    assert not [row for row in section.splitlines() if "wait for a bridge" in row]
    assert _declared_count(section) == len([row for row in section.splitlines() if row.startswith("- ")])


def test_a_lost_downtime_is_a_loss_line_that_fails_the_session(bridged, prefix):
    import datetime

    from wl_xpreproc.cli.report import build_report

    from tests.cli.test_report import _line_for, _section

    keys, folders, _, _ = bridged
    at = max(key["session_datetime"] for key in keys.values()) + datetime.timedelta(hours=2)
    section = _section(build_report(folders["no_ni"].parent, prefix=prefix, now=at.replace(tzinfo=datetime.UTC)),
                       "Sync box losses (24 h)")
    line = _line_for(section, f"`{folders['no_ni'].name}`")
    assert "the box was down" in line and "None" not in line
    assert "(no readable NI recording)" in line
    assert "fails the session's timing check (tier D)" in line


def test_the_agreement_counts_the_boxs_own_words_only(bridged):
    """Spec §5.6, ruling R10: the filled words are the NI's, so they are
    held against nothing; the box's own are held against the NI's outside
    every filled stretch."""
    from wl_xpreproc.schema import timebase
    from wl_xpreproc.timebase import bridges

    keys, folders, _, _ = bridged
    assert (timebase.TimingProvenance & keys["ni_fill"]).fetch1("event_code_agreement") == 1.0
    session = bridges.bridged_session(folders["ni_fill"])
    assert len(session.codes()) - len(session.own_codes()) == 17


def test_every_segment_of_a_bridged_session_is_placed(bridged):
    from wl_xpreproc.schema import core

    keys, _, _, _ = bridged
    assert {name: len(core.RejectedSegment & keys[name]) for name in ("no_ni", "camera", "task_pc", "twice")} == {
        "no_ni": 0, "camera": 0, "task_pc": 0, "twice": 0}


def test_a_session_with_no_restart_has_no_bridge_row(bridged):
    from wl_xpreproc.schema import timebase

    keys, _, _, _ = bridged
    assert not len(timebase.TimingProvenance.Bridge & keys["plain"])
    assert (timebase.TimingProvenance & keys["plain"]).fetch1("tier") == "A"


def test_the_decode_errors_are_the_clocks_grouped_decode(bridged, monkeypatch):
    """Ruling R9: the errors counted are those of the clock's decode
    (`Clock.decoded`), each run of placed clocks joined by filled downtimes
    decoded as one stream, never the codes decoded again as one. The
    session is timed again with one error added to that decode, then
    restored."""
    from wl_xpreproc.contracts.events import DecodeError
    from wl_xpreproc.schema import timebase
    from wl_xpreproc.timebase import segments

    keys, _, _, _ = bridged
    key = keys["no_ni"]
    decoded = segments.SyncBoxSession.decoded
    monkeypatch.setattr(segments.SyncBoxSession, "decoded",
                        lambda self: [*decoded(self), DecodeError(time_s=0.5, reason="added")])
    try:
        (timebase.TimingProvenance & key).delete(prompt=False)
        timebase.TimingProvenance.populate(key)
        assert (timebase.TimingProvenance & key).fetch1("decode_errors") == 1
        assert len(timebase.TimingProvenance.Bridge & key) == 1
    finally:
        monkeypatch.undo()
        (timebase.TimingProvenance & key).delete(prompt=False)
        timebase.TimingProvenance.populate(key)
    assert (timebase.TimingProvenance & key).fetch1("decode_errors") == 0


def test_an_intan_recording_through_a_filled_downtime_is_a_witness(bridged):
    """Intan strobes every word, through the box's downtime too, and is
    independent of the box and the NI alike: its edge count is held against
    the session's whole code stream, fills included (`Clock.codes`), never
    the box's own words alone."""
    from wl_xpreproc.events.extract import extract_rhs_witness
    from wl_xpreproc.schema import timebase
    from wl_xpreproc.timebase import bridges

    keys, folders, _, _ = bridged
    session = bridges.bridged_session(folders["intan_fill"])
    (fill,) = session.fills
    assert fill.filled and fill.words
    n_edges = extract_rhs_witness(folders["intan_fill"] / "rhs").n_edges
    assert n_edges == len(session.codes()) > len(session.own_codes())
    assert (timebase.TimingProvenance & keys["intan_fill"]).fetch1("n_strobe_witnesses") == 1


def test_the_nwb_notes_name_ni_fills_bridge(bridged):
    from wl_xpreproc.nwb.gather import _bridge_notes

    keys, _, _, _ = bridged
    note, *placed = _bridge_notes(keys["ni_fill"])
    # Every file placed through the clock is named after the clock's own line.
    assert placed and all("is placed through the sync box's clock from seg-001.log" in line for line in placed)
    assert note.startswith("the sync box restarted: its clock from seg-001.log is placed on session time by the "
                           "NI's barcodes over ")
    assert note.endswith("; its downtime, 8.000 s to 10.000 s, is filled from the NI's 17 code words")
    assert _bridge_notes(keys["plain"]) == []


def test_the_nwb_notes_give_an_unplaced_clocks_reason_and_a_lost_downtime(bridged):
    from wl_xpreproc.nwb.gather import _bridge_notes
    from wl_xpreproc.timebase.bridges import NO_DEVICE_TOO_FEW

    keys, _, _, _ = bridged
    (unplaced,) = _bridge_notes(keys["neither"])  # an unplaced clock places no file
    assert unplaced.endswith(f"is not placed on session time: {NO_DEVICE_TOO_FEW}; no downtime")
    lost = _bridge_notes(keys["task_pc"])[0]
    assert "placed on session time by the task PC's coded moments over 5 pairs" in lost
    assert lost.endswith("lost the box's code words")
