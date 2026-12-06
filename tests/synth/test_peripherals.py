import json

import pytest

from wl_xpreproc.contracts.manifest import SessionManifest
from wl_xpreproc.contracts.sidecar import BehaviorCameraSidecar
from wl_xpreproc.synth.peripherals import (
    CAMERA_FPS,
    camera_frame_count,
    write_camera_sidecar,
    write_manifest,
    write_task_file,
)
from wl_xpreproc.synth.recipe import CI_RECIPE
from wl_xpreproc.synth.timeline import build_timeline


def test_manifest_validates_against_the_real_contract(tmp_path):
    """The generator must not be able to emit something the pipeline rejects.
    If it can, one of the two is wrong."""
    path = tmp_path / "session_manifest.yaml"
    write_manifest(path, CI_RECIPE)
    manifest = SessionManifest.from_yaml(path.read_text())
    assert manifest.session_id == CI_RECIPE.session_id
    assert manifest.expected_systems == list(CI_RECIPE.systems)


def test_sidecar_validates_against_the_real_contract(tmp_path):
    path = tmp_path / "frames.yaml"
    write_camera_sidecar(path, CI_RECIPE, build_timeline(CI_RECIPE))
    sidecar = BehaviorCameraSidecar.from_yaml(path.read_text())
    assert sidecar.trigger_source == "syncbox"
    assert sidecar.frame_count == camera_frame_count(CI_RECIPE)


def test_sidecar_records_dropped_frames(tmp_path):
    path = tmp_path / "frames.yaml"
    write_camera_sidecar(path, CI_RECIPE, build_timeline(CI_RECIPE), dropped=(17, 402))
    assert BehaviorCameraSidecar.from_yaml(path.read_text()).dropped_frame_ids == [17, 402]


def test_the_sidecars_digital_line_carries_decodable_barcodes(tmp_path):
    """The camera aligns the same way every other system does — by decoding the
    barcode off its own digital line (design spec section 2). At 500 Hz that is
    2.5 samples per 5 ms bit, the thinnest margin in the design, so this is the
    fixture that proves the margin is real rather than arithmetic.
    """
    from wl_sync.barcode import decode_edges, edges_from_samples

    truth = build_timeline(CI_RECIPE)
    path = tmp_path / "frames.yaml"
    write_camera_sidecar(path, CI_RECIPE, truth)

    sidecar = BehaviorCameraSidecar.from_yaml(path.read_text())
    decoded = decode_edges(edges_from_samples(sidecar.digital_line, CAMERA_FPS))

    assert [b.value for b in decoded] == [v for v, _ in truth.barcodes]


def test_the_camera_has_its_own_tick_origin(tmp_path):
    """A fourth distinct origin (design spec section 10): identical ones would
    let a pipeline that never computes an offset pass every alignment test.

    It must also clear `IDLE_MIN_US`, or the first barcode silently fails to
    decode for want of a preceding idle — the trap that has now cost this
    project twice.
    """
    from wl_sync.barcode import IDLE_MIN_US, decode_edges, edges_from_samples

    from wl_xpreproc.synth.peripherals import BCAM_PRE_ROLL_S
    from wl_xpreproc.synth.rhs import RHS_PRE_ROLL_S
    from wl_xpreproc.synth.spikeglx import SPIKEGLX_PRE_ROLL_S
    from wl_xpreproc.synth.syncbox import SYNCBOX_PRE_ROLL_S

    origins = (SYNCBOX_PRE_ROLL_S, SPIKEGLX_PRE_ROLL_S, RHS_PRE_ROLL_S, BCAM_PRE_ROLL_S)
    assert len(set(origins)) == len(origins)
    assert BCAM_PRE_ROLL_S > IDLE_MIN_US / 1_000_000.0

    truth = build_timeline(CI_RECIPE)
    path = tmp_path / "frames.yaml"
    write_camera_sidecar(path, CI_RECIPE, truth)
    sidecar = BehaviorCameraSidecar.from_yaml(path.read_text())

    first = decode_edges(edges_from_samples(sidecar.digital_line, CAMERA_FPS))[0]
    assert first.start_us == pytest.approx(BCAM_PRE_ROLL_S * 1_000_000, abs=1e6 / CAMERA_FPS)


def test_task_file_lists_every_trial(tmp_path):
    truth = build_timeline(CI_RECIPE)
    path = tmp_path / "task.json"
    write_task_file(path, truth)
    payload = json.loads(path.read_text())
    assert len(payload["trials"]) == len(truth.trials)
    assert payload["trials"][0]["trial_id"] == truth.trials[0].trial_id


def test_task_file_carries_parameters_the_codes_do_not(tmp_path):
    """Codes own timing, the task file owns parameters — spec section 4.2. The
    fixture has to actually exercise that split."""
    truth = build_timeline(CI_RECIPE)
    path = tmp_path / "task.json"
    write_task_file(path, truth)
    trial = json.loads(path.read_text())["trials"][0]
    assert "condition" in trial
    assert "reward_ms" in trial


def test_camera_fps_clears_the_barcode_decoding_floor():
    """The behaviour camera carries the barcode like every other system
    (design spec section 2), so its frame rate IS its sampling rate for that
    line. At the previous 200 Hz it was exactly 1.0 samples per 5 ms bit —
    undecodable — which is a fixture contradicting the design.

    Asserted against the derived floor rather than a literal, so this fails if
    either the rate or wl-sync's bit slot moves.
    """
    from wl_xpreproc.timebase.extract import min_sample_rate_hz

    assert CAMERA_FPS >= min_sample_rate_hz()


def test_camera_fps_has_margin_over_the_floor():
    """400 Hz is the boundary, where samples can land on transitions. The spec
    records 500 Hz as the rate with a published system behind it, so the
    fixture runs with margin rather than at the edge."""
    from wl_xpreproc.timebase.extract import min_sample_rate_hz

    assert CAMERA_FPS >= 1.25 * min_sample_rate_hz()


def test_the_rig_record_has_wl_xcons_line_shape(tmp_path):
    """One line per planted trial, each with the fields wl-xcon's
    `Recorder.trial` writes and the subject on every line (design spec
    `2026-09-29-nwb-publishing-design.md` section 13)."""
    from wl_xpreproc.events.rigtrials import read_rig_trials
    from wl_xpreproc.synth.peripherals import write_rig_trials

    truth = build_timeline(CI_RECIPE)
    (tmp_path / "xcon").mkdir()
    write_rig_trials(tmp_path / "xcon" / "trials.jsonl", CI_RECIPE, truth)
    lines = [json.loads(line) for line in (tmp_path / "xcon" / "trials.jsonl").read_text().splitlines()]
    assert all(set(line) == {"index", "run", "trial_number", "subject", "outcome", "block", "condition", "params"}
               for line in lines)
    # Since XC-155: runs count from 0 in wl-xcon, indexes restart in each
    # run, and the number counts across the session (design spec
    # `2026-10-01-runs-and-trials-design.md` section 3.1).
    assert [(line["run"], line["index"]) for line in lines] == [
        (trial.block_id - 1, sum(1 for t in truth.trials[:position] if t.block_id == trial.block_id))
        for position, trial in enumerate(truth.trials)]
    record = read_rig_trials(tmp_path, CI_RECIPE.subject)
    assert record.problems == ()
    assert [trial.number for trial in record.trials] == [trial.trial_id for trial in truth.trials]
    assert {trial.condition for trial in record.trials} <= {"contrast-10", "contrast-25", "contrast-50", "contrast-100"}


def test_the_run_record_has_wl_xcons_row_shape(tmp_path):
    """With runs on, one start row and one end row per run, as wl-xcon's
    `run_row` writes them (design spec
    `2026-10-01-session-listing-and-run-requests-design.md` section 2.3). A
    run whose block is unclosed faulted, and its end row says so."""
    from wl_xpreproc.events.rigruns import read_rig_runs
    from wl_xpreproc.synth.peripherals import write_rig_runs
    from wl_xpreproc.synth.recipe import SessionRecipe

    recipe = SessionRecipe.model_validate({**CI_RECIPE.model_dump(), "runs": True, "unclosed_blocks": [1]})
    (tmp_path / "xcon").mkdir()
    write_rig_runs(tmp_path / "xcon", recipe, build_timeline(recipe))
    record = read_rig_runs(tmp_path, recipe.subject)
    assert record.problems == ()
    assert [(run.number, run.task, run.stop_kind) for run in record.runs] == [
        (1, recipe.blocks[0].task_type.name.lower(), "fault"),
        (2, recipe.blocks[1].task_type.name.lower(), "completed")]
    # `config.json` in the keys wl-xcon's `taskd.Session._fixed_config` names them (its `main`,
    # read at `5f79afe`); the reader uses only `subject`.
    config = json.loads((tmp_path / "xcon" / "config.json").read_text())
    assert (config["session_id"], config["subject"]) == (recipe.session_id, recipe.subject)


def test_a_session_without_runs_has_no_run_record(tmp_path):
    from wl_xpreproc.synth.session import generate_session

    generate_session(tmp_path, CI_RECIPE)
    assert not list(tmp_path.rglob("runs.jsonl")) and not list(tmp_path.rglob("config.json"))


def test_the_rig_record_carries_the_kind_the_calibration_and_the_accepted_warnings(tmp_path):
    """wl-xcon's engine build B, as its code writes it (read at `b2c2850`):
    `config.json`'s `session_kind` and `calibration`, each run's start row's
    `calibration`, and one `warnings.jsonl` row per accepted warning (design
    spec `2026-10-14-session-kind-and-warnings-design.md` section 1)."""
    from wl_xpreproc.events.rigruns import read_rig_runs
    from wl_xpreproc.events.rigsession import read_rig_session
    from wl_xpreproc.synth.peripherals import write_rig_runs
    from wl_xpreproc.synth.recipe import RigRecordSpec, RigWarningSpec, SessionRecipe

    rig = RigRecordSpec(session_kind="piloting", warnings=(RigWarningSpec(code="default-calibration"),
                                                           RigWarningSpec(code="luminance-step", run=1, how="start")))
    recipe = SessionRecipe.model_validate({**CI_RECIPE.model_dump(), "runs": True, "rig_record": rig.model_dump()})
    (tmp_path / "xcon").mkdir()
    write_rig_runs(tmp_path / "xcon", recipe, build_timeline(recipe))
    session = read_rig_session(tmp_path, recipe.subject)
    assert (session.kind, session.calibration.id, session.calibration.standard) == (
        "piloting", rig.calibration_id, False)
    assert [(warning.code, warning.run_index, warning.how, warning.by_name) for warning in session.warnings] == [
        ("default-calibration", None, "open", "synth"), ("luminance-step", 1, "start", "synth")]
    assert session.problems == ()
    assert [run.calibration for run in read_rig_runs(tmp_path, recipe.subject).runs] == [rig.calibration_id] * 2


def test_a_recipe_without_a_rig_record_writes_config_as_before(tmp_path):
    """Off by default, so every existing profile's files are byte-identical."""
    from wl_xpreproc.synth.peripherals import write_rig_runs
    from wl_xpreproc.synth.recipe import SessionRecipe

    recipe = SessionRecipe.model_validate({**CI_RECIPE.model_dump(), "runs": True})
    (tmp_path / "xcon").mkdir()
    write_rig_runs(tmp_path / "xcon", recipe, build_timeline(recipe))
    from wl_xpreproc.synth.peripherals import RIG_SETUP

    assert json.loads((tmp_path / "xcon" / "config.json").read_text()) == {
        "session_id": recipe.session_id, "subject": recipe.subject, "setup": RIG_SETUP}
    assert "calibration" not in (tmp_path / "xcon" / "runs.jsonl").read_text()
    assert not (tmp_path / "xcon" / "warnings.jsonl").exists()


def test_a_rig_record_needs_runs():
    """The record is written with the runs' (`write_rig_runs`), so a recipe
    asking for one without runs would silently write nothing."""
    from wl_xpreproc.synth.recipe import RigRecordSpec, SessionRecipe

    with pytest.raises(ValueError, match="rig_record needs runs"):
        SessionRecipe.model_validate({**CI_RECIPE.model_dump(), "rig_record": RigRecordSpec().model_dump()})


# -- The rig's training records (design spec
# `2026-10-18-training-records-and-backup-clock-design.md` section 3).

def _training(changes=(), controls=()):
    from wl_xpreproc.synth.recipe import RigRecordSpec, SessionRecipe

    rig = RigRecordSpec(changes=changes, controls=controls)
    return SessionRecipe.model_validate({**CI_RECIPE.model_dump(), "runs": True, "rig_record": rig.model_dump()})


def test_each_act_strobes_its_code_mid_trial_and_one_that_strobed_nothing_strobes_none():
    from wl_xpreproc.synth.recipe import RigChangeSpec, RigControlSpec

    recipe = _training(changes=(RigChangeSpec(trial=2),),
                       controls=(RigControlSpec(trial=2), RigControlSpec(trial=3, kind="note", event_code=None)))
    truth = build_timeline(recipe)
    (change,), (pause, note) = truth.change_times, truth.control_times
    assert (change, 4130) in truth.code_words and (pause, 4131) in truth.code_words
    second, third = truth.trials[1], truth.trials[2]
    assert second.start_s < change < pause < second.end_s
    assert note == (third.start_s + third.end_s) / 2
    assert len(truth.code_words) == len(build_timeline(_training()).code_words) + 2


def test_the_training_records_are_written_in_wl_xcons_keys():
    """`record.py`'s `parameter_change` and `control` (wl-xcon's `7398d3e`),
    read back with nothing to report."""
    import tempfile
    from pathlib import Path

    from wl_xpreproc.events.rigrecords import read_rig_records
    from wl_xpreproc.synth.peripherals import write_rig_runs
    from wl_xpreproc.synth.recipe import RigChangeSpec, RigControlSpec

    recipe = _training(changes=(RigChangeSpec(trial=1), RigChangeSpec(trial=4, name="seed", was=1, now=[2, 3])),
                       controls=(RigControlSpec(trial=4, kind="reward", event_code=4134, detail={"ml": 0.1}),))
    with tempfile.TemporaryDirectory() as directory:
        xcon = Path(directory) / "xcon"
        xcon.mkdir()
        write_rig_runs(xcon, recipe, build_timeline(recipe))
        changes = [json.loads(line) for line in (xcon / "parameter_changes.jsonl").read_text().splitlines()]
        (control,) = [json.loads(line) for line in (xcon / "controls.jsonl").read_text().splitlines()]
        records = read_rig_records(Path(directory))
    assert [set(row) for row in changes] == [{"sequence", "name", "was", "now", "by", "run", "event_code"}] * 2
    assert [(row["sequence"], row["run"], row["now"]) for row in changes] == [(1, 0, 0.25), (2, 1, [2, 3])]
    assert set(control) == {"kind", "by", "at", "at_local", "trial_index", "event_code", "run", "ml"}
    # wl-xcon counts a run's trials from 0 (`taskd.py` sets its index to 0 at
    # each run's start): trial 4 is run 1's first (the final review's M3).
    assert (control["trial_index"], control["run"], control["event_code"]) == (0, 1, 4134)
    assert (len(records.changes), len(records.controls), records.problems) == (2, 1, ())


def test_the_rigs_instants_are_its_clock_within_the_stated_jitter(tmp_path):
    """Its run rows and its controls, stamped on the rig's anchored wall
    clock, each within `RIG_STAMP_JITTER_S` of its code."""
    from wl_xpreproc.synth.peripherals import (RIG_CLOCK_LEAD_S, RIG_DRIFT_PPM, RIG_STAMP_JITTER_S,
                                              write_rig_runs)
    from wl_xpreproc.synth.recipe import SYNTH_EPOCH, RigControlSpec

    recipe = _training(controls=(RigControlSpec(trial=2), RigControlSpec(trial=3, kind="resume", event_code=4132)))
    truth = build_timeline(recipe)
    (tmp_path / "xcon").mkdir()
    write_rig_runs(tmp_path / "xcon", recipe, truth)
    runs = [json.loads(line) for line in (tmp_path / "xcon" / "runs.jsonl").read_text().splitlines()]
    controls = [json.loads(line) for line in (tmp_path / "xcon" / "controls.jsonl").read_text().splitlines()]
    planted = [time for block in truth.blocks for time in (block.start_s, block.end_s)] + list(truth.control_times)
    for row, time in zip(runs + controls, planted, strict=True):
        ideal = SYNTH_EPOCH.timestamp() + RIG_CLOCK_LEAD_S + time * (1 + RIG_DRIFT_PPM / 1e6)
        assert abs(row["at"] - ideal) <= RIG_STAMP_JITTER_S


def test_a_rig_record_without_acts_writes_no_training_records(tmp_path):
    from wl_xpreproc.synth.peripherals import write_rig_runs

    recipe = _training()
    (tmp_path / "xcon").mkdir()
    write_rig_runs(tmp_path / "xcon", recipe, build_timeline(recipe))
    assert not (tmp_path / "xcon" / "parameter_changes.jsonl").exists()
    assert not (tmp_path / "xcon" / "controls.jsonl").exists()


def test_an_act_past_the_sessions_trials_is_refused():
    from wl_xpreproc.synth.recipe import RigControlSpec

    with pytest.raises(ValueError, match=r"rig_record acts in trials \[5\], past the session's 4"):
        _training(controls=(RigControlSpec(trial=5),))


def test_the_config_records_this_rigs_display_setup_unless_a_recipe_says_not(tmp_path):
    """As wl-xcon's does since 2026-09-29, this rig in direct view: each eye's
    field `atan(half-size / distance)` per axis, as wl-xcon's `geometry.py`
    computes it (design spec `2026-11-06-eye-lost-data-and-region-design.md`
    section 7)."""
    import math

    from wl_xpreproc.synth.peripherals import RIG_SETUP, write_rig_runs
    from wl_xpreproc.synth.recipe import SessionRecipe

    assert RIG_SETUP["view"] == "direct"
    assert RIG_SETUP["half_field_deg"] == [math.degrees(math.atan(58.997 / 2 / 50.0)),
                                           math.degrees(math.atan(33.293 / 2 / 50.0))]
    recipe = SessionRecipe.model_validate({**CI_RECIPE.model_dump(), "runs": True, "setup_recorded": False})
    (tmp_path / "xcon").mkdir()
    write_rig_runs(tmp_path / "xcon", recipe, build_timeline(recipe))
    assert "setup" not in json.loads((tmp_path / "xcon" / "config.json").read_text())


def test_a_rig_record_with_fields_writes_what_wl_xcons_later_builds_add():
    """Design spec `2026-11-07-rig-record-fields-design.md` section 10: each
    trial line, run row and change row in the shape wl-xcon's engine builds
    C2a, C2b and C3 and its XC-399 write, read back with nothing to report;
    the end row's presentations are the run's lines. Without `fields` none
    is written (`test_the_rig_record_has_wl_xcons_line_shape`)."""
    import tempfile
    from pathlib import Path

    from wl_xpreproc.events.rigrecords import change_fields, read_rig_records
    from wl_xpreproc.events.rigruns import read_rig_runs
    from wl_xpreproc.events.rigtrials import read_rig_trials
    from wl_xpreproc.synth.peripherals import write_rig_runs, write_rig_trials
    from wl_xpreproc.synth.recipe import RigChangeSpec, RigRecordSpec, SessionRecipe

    rig = RigRecordSpec(fields=True, changes=(RigChangeSpec(trial=1),
                                              RigChangeSpec(trial=2, kind="clear", name="owed", event_code=None)))
    recipe = SessionRecipe.model_validate({**CI_RECIPE.model_dump(), "runs": True, "rig_record": rig.model_dump()})
    truth = build_timeline(recipe)
    with tempfile.TemporaryDirectory() as directory:
        xcon = Path(directory) / "xcon"
        xcon.mkdir()
        write_rig_trials(xcon / "trials.jsonl", recipe, truth)
        write_rig_runs(xcon, recipe, truth)
        trials = read_rig_trials(Path(directory), recipe.subject)
        runs = read_rig_runs(Path(directory), recipe.subject)
        records = read_rig_records(Path(directory))
        changes = [json.loads(line) for line in (xcon / "parameter_changes.jsonl").read_text().splitlines()]
    assert (trials.problems, runs.problems, records.problems) == ((), (), ())
    first = [trial for trial in trials.trials if trial.run == 0]
    assert [trial.repeat_of for trial in first] == [None, 0, None] and first[2].live == ("contrast",)
    assert [len(trial.stimuli) for trial in first] == [2, 2, 3]
    # The second run is plain (`synth/peripherals.py::RUN_DESIGNS`).
    assert [(run.plan, run.presentations) for run in runs.runs] == [
        (plan, sum(1 for trial in trials.trials if trial.run == index))
        for index, plan in enumerate(["synthetic", None])]
    assert [run.block_ends[0].block_in_session for run in runs.runs] == [1, 2]
    assert ["sequence" in row for row in changes] == [True, False]
    fields, problems = change_fields([change.row for change in records.changes])
    assert [(field.kind, field.change, field.strobed_nothing) for field in fields] == [("set", 1, False),
                                                                                    ("clear", 2, True)]
    assert problems == []


# Spec section 10's mix (the final review's I3): the synthetic stream wraps each
# block in a run of its own, so the mix is spread over three runs -- a plan's
# factorial played sequence-balanced, a plain run, and a plan's priming block a
# person moves on from to a block that runs no trial -- and its change log holds
# every kind, a revert of two settings one act. Trials 1-3 are the first run's,
# 4 the second's, 5-6 the third's.
_MEMBER = {"kind": "member", "name": "synth"}
MIX_BLOCKS = [*(block.model_dump() for block in CI_RECIPE.blocks), {**CI_RECIPE.blocks[0].model_dump(), "n_trials": 2}]
MIX_MONTAGES = [{"start_s": 0.0, "end_s": 21.0}]
MIX_RIG = {
    "fields": True,
    "changes": [
        {"trial": 1},
        {"trial": 2, "kind": "clear", "name": "owed", "was": 2, "now": 0, "event_code": None, "by": _MEMBER,
         "detail": {"condition": "contrast-50", "block": "block-1", "rest": True, "cleared": 2}},
        {"trial": 3, "kind": "hand_back", "name": "contrast", "was": 0.5, "now": None, "by": _MEMBER,
         "detail": {"to": "conditions"}},
        {"trial": 3, "kind": "range", "name": "fix_hold_s", "by": _MEMBER,
         "was": {"class": "Uniform", "fields": {"high": 0.35, "low": 0.3, "repeat": "fresh"}},
         "now": {"class": "Uniform", "fields": {"high": 0.4, "low": 0.3, "repeat": "fresh"}},
         "detail": {"from": "block", "block": "block-1"}},
        {"trial": 4, "kind": "revert", "name": "contrast", "was": 0.4, "now": 0.5, "change": 5, "by": _MEMBER,
         "detail": {"moment": 0}},
        {"trial": 4, "kind": "revert", "name": "fix_hold_s", "was": 0.4, "now": 0.3, "change": 5, "by": _MEMBER,
         "detail": {"moment": 0}},
        {"trial": 5, "kind": "drum", "name": "drumming", "was": None, "now": "block", "event_code": None,
         "by": _MEMBER, "detail": {"scope": "block", "block": "block-3"}},
        {"trial": 5, "kind": "training", "name": "clear", "was": False, "now": True, "event_code": None,
         "by": _MEMBER, "detail": {"setting": "clear"}},
    ],
    "controls": [{"trial": 2},
                 {"trial": 6, "kind": "next_block", "event_code": None, "by": _MEMBER,
                  "detail": {"block": "block-3", "to": "probe", "dropped": None}}],
}


def test_a_rig_record_with_fields_writes_section_10s_mix():
    """Design spec `2026-11-07-rig-record-fields-design.md` section 10, each
    shape as wl-xcon's own writers make it (`record.py`'s `_stimuli` and change
    row, `taskd.py`'s start row, `_generated`, `_logged` and `_move`, read at
    engine-c3 `7ea7913`): a plain run beside two runs of plans, a factorial, a
    sequence-balanced and a priming block, an appearance-valued setting, a
    Blank, a set, a hand-back, a range edit, a revert of two settings, a clear,
    a drum, a training switch and a next_block, all read back with nothing to
    report (the final review's I3)."""
    import tempfile
    from pathlib import Path

    from wl_xpreproc.events.rigrecords import acts, change_fields, read_rig_records
    from wl_xpreproc.events.rigruns import read_rig_runs
    from wl_xpreproc.events.rigtrials import read_rig_trials
    from wl_xpreproc.synth.peripherals import write_rig_runs, write_rig_trials
    from wl_xpreproc.synth.recipe import SessionRecipe

    recipe = SessionRecipe.model_validate({**CI_RECIPE.model_dump(), "runs": True, "blocks": MIX_BLOCKS,
                                           "montages": MIX_MONTAGES, "rig_record": MIX_RIG})
    truth = build_timeline(recipe)
    with tempfile.TemporaryDirectory() as directory:
        xcon = Path(directory) / "xcon"
        xcon.mkdir()
        write_rig_trials(xcon / "trials.jsonl", recipe, truth)
        write_rig_runs(xcon, recipe, truth)
        trials = read_rig_trials(Path(directory), recipe.subject)
        runs = read_rig_runs(Path(directory), recipe.subject)
        records = read_rig_records(Path(directory))
    assert (trials.problems, runs.problems, records.problems) == ((), (), ())
    assert [run.plan for run in runs.runs] == ["synthetic", None, "priming"]
    balanced, plain, priming = runs.runs
    assert [condition["name"] for condition in balanced.generated[0]["conditions"]] == [
        "contrast-10", "contrast-25", "contrast-50", "contrast-100"]
    assert (plain.generated, priming.generated) == ([], [])
    assert [(end.block, end.ended, end.by_kind, end.block_in_session) for end in priming.block_ends] == [
        ("block-3", "next", "member", 3), ("probe", "run", None, None)]
    assert [(shortfall.condition, shortfall.because) for shortfall in balanced.shortfalls] == [
        ("contrast-50", "cleared")]
    by_run = {index: [trial for trial in trials.trials if trial.run == index] for index in range(3)}
    assert [trial.planned.lead_in for trial in by_run[0]] == [True, False, False]
    assert [trial.planned for trial in by_run[1]] == [None]
    assert [(trial.planned.run, trial.planned.switch) for trial in by_run[2]] == [(0, True), (1, True)]
    assert [trial.params["target_appearance"]["class"] for trial in by_run[2]] == ["Disc", "Square"]
    assert [(stimulus.name, stimulus.drawn) for stimulus in by_run[1][0].stimuli][-1] == ("mask", False)
    fields, problems = change_fields([change.row for change in records.changes])
    assert [field.kind for field in fields] == ["set", "clear", "hand_back", "range", "revert", "revert", "drum",
                                                "training"]
    assert [field.change for field in fields] == [1, 2, 3, 4, 5, 5, 7, 8]
    assert (fields[2].to, fields[3].from_draw, fields[3].block, fields[4].moment) == (
        "conditions", "block", "block-1", 0)
    assert json.loads(fields[1].detail)["condition"] == "contrast-50" and json.loads(fields[6].detail) == {
        "block": "block-3", "scope": "block"}
    assert [field.strobed_nothing for field in fields] == [False, True, False, False, False, False, True, True]
    assert problems == [] and acts(fields) == 4


# The console settings build (design spec `2026-11-28-console-settings-reader-design.md`,
# decision D5): the same mix with wl-xcon's console shapes added -- a form, two
# training-switch changes and two withdrawals of one act in the change log. The
# withdrawals name and account their stager, which nothing publishes.
_STAGER = {"kind": "member", "name": "Ada Staged", "account": "ada@lab"}
CONSOLE_RIG = {
    **MIX_RIG, "console": True,
    "changes": [
        *MIX_RIG["changes"],
        {"trial": 2, "kind": "form", "name": "search_size", "was": None, "now": {"class": "Scaled", "fields": {"factor": 0.3}},
         "by": _MEMBER, "detail": {"shape": "scaled"}},
        {"trial": 5, "kind": "shaping", "name": "shaping", "was": "on", "now": "full", "event_code": None,
         "by": _MEMBER},
        {"trial": 6, "kind": "shaping", "name": "shaping", "was": "full", "now": "on", "event_code": None,
         "by": _MEMBER, "detail": {"moment": 0}},
        {"trial": 6, "kind": "withdrawn", "name": "contrast", "was": 0.5, "now": 0.5, "change": 12, "event_code": None,
         "by": _MEMBER, "detail": {"cid": "c-9f3a2b7e41", "withdrawn": {"kind": "set", "now": 0.8},
                                   "staged_by": _STAGER}},
        {"trial": 6, "kind": "withdrawn", "name": "fix_hold_s", "was": 0.3, "now": 0.3, "change": 12,
         "event_code": None, "by": _MEMBER,
         "detail": {"cid": "c-9f3a2b7e41", "withdrawn": {"kind": "set", "now": 0.4}, "staged_by": _STAGER}},
    ],
}


def _write_mix(rig: dict, directory):
    from pathlib import Path

    from wl_xpreproc.synth.peripherals import write_rig_runs, write_rig_trials
    from wl_xpreproc.synth.recipe import SessionRecipe

    recipe = SessionRecipe.model_validate({**CI_RECIPE.model_dump(), "runs": True, "blocks": MIX_BLOCKS,
                                           "montages": MIX_MONTAGES, "rig_record": rig})
    truth = build_timeline(recipe)
    xcon = Path(directory) / "xcon"
    xcon.mkdir()
    write_rig_trials(xcon / "trials.jsonl", recipe, truth)
    write_rig_runs(xcon, recipe, truth)
    return xcon


def test_console_needs_fields():
    from pydantic import ValidationError

    from wl_xpreproc.synth.recipe import RigRecordSpec

    with pytest.raises(ValidationError) as caught:
        RigRecordSpec(console=True)
    assert [error["type"] for error in caught.value.errors()] == ["console_needs_fields"]


def test_a_record_without_console_writes_none_of_its_keys(tmp_path):
    xcon = _write_mix(MIX_RIG, tmp_path)
    for name in ("trials.jsonl", "runs.jsonl"):
        text = (xcon / name).read_text(encoding="utf-8")
        for key in ("shaping", "size_deg", "light_xy", "window_deg", "color_sets", "trial_kind", "stepped",
                    "found_by", "odd_place", "specials", "correct_reject", "light_xyz_cd_m2"):
            assert key not in text, (name, key)


def test_a_console_record_reads_back_whole(tmp_path):
    from wl_xpreproc.events.rigrecords import change_fields, read_rig_records
    from wl_xpreproc.events.rigruns import read_rig_runs
    from wl_xpreproc.events.rigtrials import AsDrawn, read_rig_trials

    _write_mix(CONSOLE_RIG, tmp_path)
    subject = CI_RECIPE.subject
    trials = read_rig_trials(tmp_path, subject)
    runs = read_rig_runs(tmp_path, subject)
    records = read_rig_records(tmp_path)
    assert (trials.problems, runs.problems, records.problems) == ((), (), ())
    assert [trial.shaping for trial in trials.trials if trial.run == 2] == ["full", "full"]
    assert {trial.shaping for trial in trials.trials if trial.run != 2} == {"on"}
    fix = next(stimulus for stimulus in trials.trials[0].stimuli if stimulus.name == "fix")
    assert fix.as_drawn == AsDrawn(0.3, None, (0.3, 0.6), light_xyz_cd_m2=(5.0, 10.0, 5.0 / 3.0))
    assert runs.runs[0].color_sets["isohue"]["realized"][0]["macaque_row"] == [0.1, 0.8, 0.1]
    fields, problems = change_fields([change.row for change in records.changes])
    assert problems == []
    assert [field.kind for field in fields][-5:] == ["form", "shaping", "shaping", "withdrawn", "withdrawn"]


def test_a_console_record_writes_the_pop_out_revision(tmp_path):
    """wl-xcon wrote the pop-out revision (XC-543) in the same console build
    as its console settings (its main `293a66e1`), so the synthetic rig
    writes it with them: every line's kind and whether it stepped, one
    target-absent special held to a correct reject, each array's found_by and
    each object's drawn, and the start row's specials."""
    from wl_xpreproc.events.rigruns import read_rig_runs
    from wl_xpreproc.events.rigtrials import read_rig_trials

    _write_mix(CONSOLE_RIG, tmp_path)
    trials = read_rig_trials(tmp_path, CI_RECIPE.subject).trials
    assert {trial.trial_kind for trial in trials} == {"normal", "target_absent"}
    special = [trial for trial in trials if trial.trial_kind == "target_absent"]
    assert len(special) == 1 and special[0].outcome == "correct_reject" and special[0].stepped is False
    assert {trial.stepped for trial in trials if trial.trial_kind == "normal"} == {None}
    catch = next(stimulus for stimulus in special[0].stimuli if stimulus.name == "search")
    assert (catch.found_by, catch.target, catch.odd_place) == ("none", None, 0)
    # The session's one array is the special's (run 0's third trial); an array
    # found by look is the readers' unit tests'.
    assert special[0].run == 0 and special[0].index == 2
    assert {look.drawn for trial in trials for stimulus in trial.stimuli or () for look in stimulus.objects_as_drawn} == {True}
    runs = read_rig_runs(tmp_path, CI_RECIPE.subject).runs
    assert {json.dumps(run.specials, sort_keys=True) for run in runs} == {json.dumps(
        {"target_absent": {"share": "target_absent_percent", "structure": "target_absent"}}, sort_keys=True)}


def test_a_console_record_writes_each_looks_light(tmp_path):
    """XC-562: each look whose light_xy is written carries the XYZ the rig drew
    it with, consistent with that chromaticity (Y 10 cd/m2), and null where
    light_xy is."""
    from wl_xpreproc.events.rigtrials import read_rig_trials

    _write_mix(CONSOLE_RIG, tmp_path)
    trials = read_rig_trials(tmp_path, CI_RECIPE.subject).trials
    fix = next(stimulus for stimulus in trials[0].stimuli if stimulus.name == "fix")
    assert fix.as_drawn.light_xyz_cd_m2 == pytest.approx((5.0, 10.0, 5.0 / 3.0), abs=1e-12)
    target = next(stimulus for stimulus in trials[0].stimuli if stimulus.name == "target")
    assert target.as_drawn.light_xyz_cd_m2 is None and "light_xyz_cd_m2" in target.carries


def test_a_rig_record_with_paradigms_writes_each_runs_paradigm_and_config():
    """The paradigms piece (design spec `2026-12-03-paradigms-design.md` goal
    8): with `paradigms`, each start row is the new form; run 1 started from
    the `standard` config with a changed setting at each end, every other run
    from no config. Without it no row carries `task_file`."""
    import tempfile
    from pathlib import Path

    from wl_xpreproc.events.rigruns import read_rig_runs
    from wl_xpreproc.synth.peripherals import write_rig_runs
    from wl_xpreproc.synth.recipe import RigRecordSpec, SessionRecipe

    def runs_of(rig):
        recipe = SessionRecipe.model_validate({**CI_RECIPE.model_dump(), "runs": True, "rig_record": rig.model_dump()})
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / "xcon").mkdir()
            write_rig_runs(Path(directory) / "xcon", recipe, build_timeline(recipe))
            return recipe, read_rig_runs(Path(directory), recipe.subject)

    recipe, runs = runs_of(RigRecordSpec(paradigms=True))
    assert runs.problems == ()
    first, *others = runs.runs
    assert first.new_form and first.config == "standard" and first.task_code == int(recipe.blocks[0].task_type)
    assert first.task_file == f"tasks/{first.task}.py" and first.paradigm_home == "synthetic"
    assert first.config_changed_at_start == [{"name": "reward_ml", "config": 0.2, "run": 0.25}]
    assert first.config_changed_at_end == [{"name": "reward_ml", "config": 0.2, "run": 0.3}]
    assert others and all(run.new_form and run.config is None and run.config_changed_at_end is None
                          for run in others)
    _recipe, plain = runs_of(RigRecordSpec())
    assert not any(run.new_form for run in plain.runs)


def test_a_rig_record_of_a_demo_writes_the_demo_key():
    """The demo marking: `RigRecordSpec.demo` writes wl-xcon's `demo` into
    `config.json`, as its `Demo.as_record` does; without it, no key."""
    import tempfile
    from pathlib import Path

    from wl_xpreproc.synth.peripherals import write_rig_runs
    from wl_xpreproc.synth.recipe import RigRecordSpec, SessionRecipe

    def config_of(rig):
        recipe = SessionRecipe.model_validate({**CI_RECIPE.model_dump(), "runs": True, "rig_record": rig.model_dump()})
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / "xcon").mkdir()
            write_rig_runs(Path(directory) / "xcon", recipe, build_timeline(recipe))
            return json.loads((Path(directory) / "xcon" / "config.json").read_text())

    assert config_of(RigRecordSpec(demo=True))["demo"] == {"gaze": "mouse", "noise_deg": 0.02,
                                                           "stand_in_housings": True}
    assert "demo" not in config_of(RigRecordSpec())


def test_a_lab_time_session_writes_the_rigs_timed_event_log():
    """Lab time, part 4a (the plan's Task 3): a lab-time recipe writes
    wl-xcon's `xcon/words.jsonl` and `xcon/clock.jsonl` (its `7c0845b6`), its
    words every code of the timeline on the rig's anchored clock, which
    `read_lab_timeline` places back on session time: within 5 ms, the rig
    clock's 20 ppm over the session."""
    import tempfile
    from pathlib import Path

    import pytest

    from wl_xpreproc.synth.recipe import LAB_TIME_RECIPE
    from wl_xpreproc.synth.session import generate_session
    from wl_xpreproc.timebase.labtime import read_lab_timeline

    with tempfile.TemporaryDirectory() as directory:
        truth = generate_session(Path(directory), LAB_TIME_RECIPE)
        session_dir = Path(directory) / LAB_TIME_RECIPE.session_id
        timeline = read_lab_timeline(session_dir)
        systems = sorted(path.name for path in session_dir.iterdir() if path.is_dir())
    assert systems == ["xcon"]
    assert timeline.problems == () and timeline.losses == () and timeline.synchronized_at_open is True
    (stretch,) = timeline.stretches
    assert [word for _, word in stretch] == [word for _, word in truth.code_words]
    assert [t for t, _ in stretch] == pytest.approx([t for t, _ in truth.code_words], abs=0.005)
