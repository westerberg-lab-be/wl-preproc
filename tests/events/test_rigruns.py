"""The rig's own run record, `xcon/runs.jsonl` (design spec
`2026-10-01-session-listing-and-run-requests-design.md` section 2.3)."""

from __future__ import annotations

import json


def _record(tmp_path, rows, config=None):
    (tmp_path / "xcon").mkdir()
    (tmp_path / "xcon" / "runs.jsonl").write_text("\n".join(rows) + "\n", encoding="utf-8")
    if config is not None:
        (tmp_path / "xcon" / "config.json").write_text(json.dumps(config), encoding="utf-8")
    return tmp_path


def _start(run, task, **fields):
    return json.dumps({"event": "start", "run": run, "at": 0.0, "task": task, **fields})


def _end(run, stopped_because, stop_kind):
    return json.dumps({"event": "end", "run": run, "at": 1.0, "stopped_because": stopped_because,
                       "stop_kind": stop_kind})


def test_a_run_is_its_start_row_and_its_end_row(tmp_path):
    """wl-xcon's `record.py::run_row`: the start row names the task, the end
    row why the run stopped. Before `run_in_session`, a run's number is its
    0-based `run` plus one."""
    from wl_xpreproc.events.rigruns import RigRun, read_rig_runs

    rows = [_start(0, "fixation_detection"), _end(0, "every block is finished", "completed"),
            _start(1, "rf_map"), _end(1, "stopped by jw", "operator")]
    record = read_rig_runs(_record(tmp_path, rows), "pico")
    assert record.runs == (RigRun(1, "fixation_detection", "every block is finished", "completed", start_at=0.0,
                                  end_at=1.0),
                           RigRun(2, "rf_map", "stopped by jw", "operator", start_at=0.0, end_at=1.0))
    assert record.problems == ()


def test_run_in_session_is_the_number_when_the_start_row_carries_it(tmp_path):
    """wl-xcon's session-levels change adds `run_in_session` to the start row
    only; its end row is matched to it through the shared `run`."""
    from wl_xpreproc.events.rigruns import read_rig_runs

    rows = [_start(0, "rf_map", run_in_session=7), _end(0, "every block is finished", "completed")]
    (run,) = read_rig_runs(_record(tmp_path, rows), "pico").runs
    assert (run.number, run.task, run.stop_kind) == (7, "rf_map", "completed")


def test_a_run_whose_process_was_killed_has_no_stop_reason(tmp_path):
    """wl-xcon writes a run's end row on every way out, a fault included
    (`stop_kind` "fault"); only a killed process leaves none."""
    from wl_xpreproc.events.rigruns import read_rig_runs

    (run,) = read_rig_runs(_record(tmp_path, [_start(0, "rf_map")]), "pico").runs
    assert (run.stopped_because, run.stop_kind) == (None, None)


def test_a_row_it_cannot_read_is_reported_by_line_and_left_out(tmp_path):
    from wl_xpreproc.events.rigruns import read_rig_runs

    rows = [_start(0, "rf_map"), "{not json", json.dumps({"event": "start"}), json.dumps({"event": "pause", "run": 0})]
    record = read_rig_runs(_record(tmp_path, rows), "pico")
    assert [run.number for run in record.runs] == [1]
    assert [problem.split(":")[0] for problem in record.problems] == ["runs.jsonl line 2", "runs.jsonl line 3",
                                                                   "runs.jsonl line 4"]


def test_a_record_of_another_animal_is_not_read(tmp_path):
    """Its rows carry no subject; its `config.json` does."""
    from wl_xpreproc.events.rigruns import read_rig_runs

    record = read_rig_runs(_record(tmp_path, [_start(0, "rf_map")], config={"subject": "other"}), "pico")
    assert record.runs == ()
    assert len(record.problems) == 1 and "'other'" in record.problems[0]


def test_a_record_naming_the_animals_folder_spelling_is_read(tmp_path):
    """wl-xcon's `config.json` names the animal's folder (`Ziggy`), and the
    ID that lands is that lowercased (`ziggy`): the same animal."""
    from wl_xpreproc.events.rigruns import read_rig_runs

    record = read_rig_runs(_record(tmp_path, [_start(0, "rf_map")], config={"subject": "Pico"}), "pico")
    assert len(record.runs) == 1 and record.problems == ()


def test_a_session_without_a_record_has_none(tmp_path):
    from wl_xpreproc.events.rigruns import read_rig_runs

    assert read_rig_runs(tmp_path, "pico") is None


def test_a_run_named_twice_keeps_its_first_rows_and_says_so(tmp_path):
    """The requester's decision 2, for the rig's own record: the first is
    listed (final review M3)."""
    from wl_xpreproc.events.rigruns import RigRun, read_rig_runs

    rows = [_start(0, "rf_map"), _end(0, "every block is finished", "completed"),
            _start(0, "fixation"), _end(0, "stopped by jw", "operator")]
    record = read_rig_runs(_record(tmp_path, rows), "pico")
    assert record.runs == (RigRun(1, "rf_map", "every block is finished", "completed", start_at=0.0, end_at=1.0),)
    assert record.problems == ("runs.jsonl line 3: run 0 has a second start row; the first is kept",
                               "runs.jsonl line 4: run 0 has a second end row; the first is kept")


def test_a_runs_calibration_is_its_start_rows(tmp_path):
    """wl-xcon's engine build B: each start row names the display calibration
    the run ran against (design spec `2026-10-14-session-kind-and-warnings-design.md`
    section 1); a row written before it names none."""
    from wl_xpreproc.events.rigruns import read_rig_runs

    rows = [_start(0, "rf_map", calibration="rig-a-2026-10-01"), _end(0, "every block is finished", "completed"),
            _start(1, "rf_map")]
    runs = read_rig_runs(_record(tmp_path, rows), "pico").runs
    assert [run.calibration for run in runs] == ["rig-a-2026-10-01", None]


def test_each_of_wl_xcons_runs_maps_to_its_number(tmp_path):
    """A warning names its run as wl-xcon counts it, from 0; the run's number
    is the start row's `run_in_session`, or that `run` plus one before it."""
    from wl_xpreproc.events.rigruns import read_rig_runs

    rows = [_start(0, "rf_map", run_in_session=7), _end(0, "every block is finished", "completed"),
            _start(1, "rf_map")]
    assert read_rig_runs(_record(tmp_path, rows), "pico").run_numbers == {0: 7, 1: 2}


def test_a_run_without_its_start_row_maps_to_no_number(tmp_path):
    """A warning joins a run only through its start row (design spec
    `2026-10-14-session-kind-and-warnings-design.md` section 2): a run whose
    start line was lost keeps its stop reason by `run` + 1, but that guess is
    not a number to join a warning by, since wl-xcon's numbers part from it
    once a session resumes (the session kind's deferred minor 3)."""
    from wl_xpreproc.events.rigruns import read_rig_runs

    rows = [_start(0, "rf_map"), _end(0, "every block is finished", "completed"),
            _end(1, "stopped by jw", "operator")]
    record = read_rig_runs(_record(tmp_path, rows), "pico")
    assert [run.number for run in record.runs] == [1, 2]
    assert record.run_numbers == {0: 1}


def test_a_runs_instants_are_its_rows_on_the_rigs_clock(tmp_path):
    """Each row's `at`, the rig's anchored wall clock, which the training
    records' clock fit matches to the run's codes (design spec
    `2026-10-18-training-records-and-backup-clock-design.md` section 3.3); an
    instant that is not a finite number is none."""
    from wl_xpreproc.events.rigruns import read_rig_runs

    rows = [_start(0, "rf_map", at=1773478800.5), _end(0, "every block is finished", "completed"),
            _start(1, "rf_map", at="soon"), json.dumps({"event": "end", "run": 1, "stopped_because": "stopped by jw"})]
    runs = read_rig_runs(_record(tmp_path, rows), "pico").runs
    assert [(run.start_at, run.end_at) for run in runs] == [(1773478800.5, 1.0), (None, None)]


def test_since_c2b_a_run_names_its_plan_and_how_each_block_ended(tmp_path):
    """Design spec `2026-11-07-rig-record-fields-design.md` section 5, in
    the shape `wl_xcon/taskd.py`'s two `run_row` calls write: the start row's
    plan, plan as declared, task hash, seed, draws, factorial and direction
    settings; the end row's counts, end reason, block ends, shortfalls and
    per-condition counts."""
    from wl_xpreproc.events.rigruns import BlockEnd, ConditionCount, Shortfall, read_rig_runs

    start = _start(0, "visual_search", plan="training", plan_form={"class": "Plan", "fields": {}},
                   versions={"task": "sha256:ab12", "allocation": "a.yaml"}, seed=1234,
                   draws={"hold": {"class": "Uniform", "fields": {"high": 0.8, "low": 0.2, "repeat": "fresh"}}},
                   generated=[], directions=["target_dir"])
    end = json.dumps({**json.loads(_end(0, "its plan's last block ended", "completed")), "trials": 40,
                      "presentations": 43, "end_reason": "plan_done",
                      "block_ends": [{"block": "easy", "ended": "rule", "by": None, "after_trial": 19,
                                      "block_in_session": 1, "position": 0, "passed_at": None,
                                      "varied": {"hold": [{"by": "draw"}]}, "planned": None, "counts": {}},
                                     {"block": "hard", "ended": "next", "by": {"kind": "member", "name": "jw"},
                                      "after_trial": 42, "block_in_session": None, "position": 1,
                                      "passed_at": None}],
                      "shortfalls": [{"block": "easy", "condition": "c1", "trials": 2, "because": "cap",
                                      "possible_avoidance": True, "after_trial": 17, "by": None}],
                      "conditions": [{"block": "easy", "condition": "c1", "trials": 20, "presentations": 23,
                                      "right": 15, "wrong": 5, "right_first": 12, "owed": 0, "repeats": 3,
                                      "moved_past": 2, "possible_avoidance": True, "drummed": 3, "failing": 0}]})
    (run,) = read_rig_runs(_record(tmp_path, [start, end]), "pico").runs
    assert (run.plan, run.plan_form, run.task_hash, run.seed, run.directions) == (
        "training", {"class": "Plan", "fields": {}}, "sha256:ab12", 1234, ("target_dir",))
    assert run.draws["hold"]["class"] == "Uniform" and run.generated == []
    assert (run.rig_trials, run.presentations, run.end_reason, run.index) == (40, 43, "plan_done", 0)
    assert run.block_ends == (
        BlockEnd("easy", "rule", None, 19, 1, 0, None, varied={"hold": [{"by": "draw"}]}, planned=None, counts={}),
        BlockEnd("hard", "next", "member", 42, None, 1, None))
    assert run.shortfalls == (Shortfall("easy", "c1", 2, "cap", True, 17, None),)
    assert run.conditions == (ConditionCount("easy", "c1", 20, 23, 15, 5, 12, 0, 3, 2, True, 3, 0),)
    assert run.carries >= {"plan", "task_hash", "seed", "rig_trials", "block_ends", "stop_kind"}


def _start_before_c2a(run, task_version):
    """A start row as wl-xcon wrote it before its engine build C2a
    (`taskd.py`'s `run_row("start", ...)`, read at its `main` of
    2026-10-16): the allocation and the task's version, the planned count,
    the seed, the blocks and the values it started with."""
    return _start(run, "rf_map", calibration=None, allocation="tasks/allocation.py",
                  versions={"task": task_version, "allocation": "tasks/allocation.py"}, trials=40, seed=7,
                  blocks=None, layers={"task": {}, "run": {}}, resolved={}, bounded={})


def _end_before_c2a(run):
    """An end row as wl-xcon wrote it before C2a: why it stopped, the trials
    it ran, its blocks and whether its code went out."""
    return json.dumps({**json.loads(_end(run, "every block is finished", "completed")), "trials": 38,
                       "blocks_run": ["main"], "strobed": True})


def test_rows_before_c2a_carry_what_wl_xcon_wrote_before_it(tmp_path):
    """Every start row since runs.jsonl began (wl-xcon's `8855083`,
    2026-09-29) names the task's version and the seed, and every end row the
    trials it ran: those are read; none of C2a's, C2b's or C3's fields is
    (the final review's I2)."""
    from wl_xpreproc.events.rigruns import read_rig_runs

    rows = [_start_before_c2a(0, "sha256:5d1f"), _end_before_c2a(0)]
    record = read_rig_runs(_record(tmp_path, rows), "pico")
    (run,) = record.runs
    assert run.carries == {"stopped_because", "stop_kind", "task_hash", "seed", "rig_trials"}
    assert (run.task_hash, run.seed, run.rig_trials) == ("sha256:5d1f", 7, 38)
    assert (run.plan, run.block_ends, run.shortfalls, run.presentations, run.end_reason) == (None, (), (), None, None)
    assert record.problems == ()


def test_a_task_named_by_its_path_has_no_content_hash(tmp_path):
    """From 2026-09-29 until its engine build C1 (`ef23b25`, 2026-10-11)
    wl-xcon's `versions.task` was the task's path; only a content hash,
    `sha256:` and its digest (`declarations.content_hash`), is published as
    one, and a path is not a problem to report (the final review's I2)."""
    from wl_xpreproc.events.rigruns import read_rig_runs

    rows = [_start_before_c2a(0, "tasks/fixation_detection.py"), _end_before_c2a(0)]
    record = read_rig_runs(_record(tmp_path, rows), "pico")
    (run,) = record.runs
    assert (run.task_hash, "task_hash" in run.carries, record.problems) == (None, False, ())


def test_a_run_field_it_cannot_read_is_none_and_said_by_its_path(tmp_path):
    from wl_xpreproc.events.rigruns import read_rig_runs

    end = json.dumps({**json.loads(_end(0, "done", "completed")), "presentations": "43",
                      "block_ends": [{"block": "easy", "ended": 3, "after_trial": 1.5}]})
    record = read_rig_runs(_record(tmp_path, [_start(0, "rf_map", seed="1234"), end]), "pico")
    (run,) = record.runs
    assert (run.seed, run.presentations, run.block_ends[0].ended, run.block_ends[0].after_trial) == (
        None, None, None, None)
    assert record.problems == (
        "1 run row: `block_ends[].after_trial` is not a whole number or null, so it is read as none",
        "1 run row: `block_ends[].ended` is not text or null, so it is read as none",
        "1 run row: `presentations` is not a whole number or null, so it is read as none",
        "1 run row: `seed` is not a whole number or null, so it is read as none",
    )


def test_a_run_says_the_block_it_started_at(tmp_path):
    """The pop-out search's start row names the block the run started at, null
    where it names none (agreed with wl-xcon on 2026-11-07); a row
    without it does not carry it."""
    from wl_xpreproc.events.rigruns import read_rig_runs

    rows = [_start(0, "popout", start_block="Fade-in"), _end(0, "done", "completed"),
            _start(1, "popout", start_block=None), _end(1, "done", "completed"),
            _start(2, "rf_map"), _end(2, "done", "completed")]
    record = read_rig_runs(_record(tmp_path, rows), "pico")
    assert [run.start_block for run in record.runs] == ["Fade-in", None, None]
    assert ["start_block" in run.carries for run in record.runs] == [True, True, False]
    assert record.problems == ()


ISOHUE = {"name": "isohue", "colors": {"blue": [0.19104, 0.18939]}, "apex": [0.31272, 0.329], "luminance_cd_m2": 15.0,
          "held": "macaque_2deg_LM1", "source": "a sentence",
          "realized": [{"luminance_cd_m2": 15.0, "desaturation": 0.0, "xy": {"blue": [0.19, 0.19]},
                        "xyz": {"blue": [3.0, 15.0, 9.0]}, "drive": {"blue": [0.1, 0.2, 0.9]}}]}


def test_a_run_says_where_each_stage_was_left_and_its_color_sets(tmp_path):
    """The pop-out search's start row (wl-xcon's XC-491, accepted 2026-11-14;
    `taskd.py`'s start row on its main at `dc30c0f`): `left`, each stage's
    staircase value as the run starts, `{}` afresh and null for any other
    plan order, and `color_sets`, each color set its task declares and how
    the rig drew it. Each is read by the optional fields' rule."""
    from wl_xpreproc.events.rigruns import read_rig_runs

    rows = [_start(0, "popout", left={"Fade-in": 0.4}, color_sets={"isohue": ISOHUE}), _end(0, "done", "completed"),
            _start(1, "popout", left={}, color_sets=None), _end(1, "done", "completed"),
            _start(2, "popout", left=[0.4], color_sets="isohue"), _end(2, "done", "completed")]
    record = read_rig_runs(_record(tmp_path, rows), "pico")
    assert [run.left for run in record.runs] == [{"Fade-in": 0.4}, {}, None]
    assert [run.color_sets for run in record.runs] == [{"isohue": ISOHUE}, None, None]
    assert all({"left", "color_sets"} <= run.carries for run in record.runs)
    assert record.problems == ("1 run row: `color_sets` is not an object or null, so it is read as none",
                               "1 run row: `left` is not an object or null, so it is read as none")


def test_a_block_ended_by_the_training_switch_is_read_as_written(tmp_path):
    from wl_xpreproc.events.rigruns import read_rig_runs

    varied = {"search_size": [{"by": "scaled", "from": 9, "factor": 0.3}]}
    end = json.dumps({**json.loads(_end(0, "done", "completed")),
                      "block_ends": [{"block": "easy", "ended": "shaping", "by": None, "after_trial": 3,
                                      "block_in_session": 1, "position": 0, "passed_at": None,
                                      "varied": varied}]})
    record = read_rig_runs(_record(tmp_path, [_start(0, "visual_search"), end]), "pico")
    (run,) = record.runs
    assert run.block_ends[0].ended == "shaping" and run.block_ends[0].varied == varied
    assert record.problems == ()


def test_a_run_says_its_special_trials(tmp_path):
    """The pop-out revision's start row (XC-543, accepted 2026-11-19): each
    special trial kind its task declares, with the setting that gives its share
    and the structure it plays; null for a task that declares none."""
    from wl_xpreproc.events.rigruns import read_rig_runs

    specials = {"target_absent": {"share": "target_absent_percent", "structure": "target_absent"}}
    rows = [_start(0, "popout", specials=specials), _end(0, "done", "completed"),
            _start(1, "popout", specials=None), _end(1, "done", "completed"),
            _start(2, "popout"), _end(2, "done", "completed")]
    record = read_rig_runs(_record(tmp_path, rows), "pico")
    assert [run.specials for run in record.runs] == [specials, None, None]
    assert ["specials" in run.carries for run in record.runs] == [True, True, False]
    assert record.problems == ()


# --- The paradigms piece: each run's paradigm, config and changed settings ---
# (design spec `2026-12-03-paradigms-design.md` goal 4 and section 2a; wl-xcon's
# paradigm design section 5.9).

_VERSIONS = {"task": "sha256:" + "a" * 64, "allocation": "sha256:" + "b" * 64, "config": "sha256:" + "c" * 64,
             "paradigms": {"popout": "sha256:" + "d" * 64, "attention": None}, "parts": {"stims": "sha256:" + "e" * 64}}
_SETTINGS = {"reward_ml": 0.2, "eccentricity_deg": 8.0}


def _new_start(run, **override):
    row = {"event": "start", "run": run, "at": 0.0, "task": "popout_search", "task_file": "tasks/popout_search.py",
           "task_code": 150, "paradigm_home": "popout", "paradigm_also_in": ["attention"], "config": "standard",
           "config_settings": _SETTINGS, "config_changed": [{"name": "reward_ml", "config": 0.2, "run": 0.25}],
           "versions": _VERSIONS}
    row.update(override)
    return json.dumps({name: value for name, value in row.items() if value is not _ABSENT})


_ABSENT = object()


def _new_end(run, changed=_ABSENT):
    row = {"event": "end", "run": run, "at": 1.0, "stopped_because": "every block is finished",
           "stop_kind": "completed"}
    if changed is not _ABSENT:
        row["config_changed"] = changed
    return json.dumps(row)


def test_a_new_form_run_says_its_paradigm_and_config(tmp_path):
    from wl_xpreproc.events.rigruns import read_rig_runs

    end_changed = [{"name": "eccentricity_deg", "config": 8.0, "run": 10.0}]
    (run,) = read_rig_runs(_record(tmp_path, [_new_start(0), _new_end(0, end_changed)]), "s").runs
    assert run.new_form and run.task == "popout_search" and run.task_file == "tasks/popout_search.py"
    assert (run.task_code, run.paradigm_home, run.paradigm_also_in) == (150, "popout", ("attention",))
    assert (run.config, run.config_settings, run.config_version) == ("standard", _SETTINGS, "sha256:" + "c" * 64)
    assert run.config_changed_at_start == [{"name": "reward_ml", "config": 0.2, "run": 0.25}]
    assert run.config_changed_at_end == end_changed
    assert run.paradigm_versions == _VERSIONS["paradigms"] and run.part_versions == _VERSIONS["parts"]
    assert {"task_file", "config", "config_changed_at_start", "config_changed_at_end"} <= run.carries


def test_a_run_with_no_config_says_so(tmp_path):
    from wl_xpreproc.events.rigruns import read_rig_runs

    start = _new_start(0, config=None, config_settings=None, config_changed=None,
                       versions={**_VERSIONS, "config": None})
    runs = read_rig_runs(_record(tmp_path, [start, _new_end(0, None)]), "s")
    (run,) = runs.runs
    assert run.new_form and run.task_file == "tasks/popout_search.py"
    assert (run.config, run.config_settings, run.config_version) == (None, None, None)
    assert (run.config_changed_at_start, run.config_changed_at_end) == (None, None)
    assert runs.problems == ()


def test_an_old_form_run_carries_none_of_them(tmp_path):
    from wl_xpreproc.events.rigruns import read_rig_runs

    runs = read_rig_runs(_record(tmp_path, [_start(0, "tasks/rf_map.py", config="standard"),
                                            _end(0, "every block is finished", "completed")]), "s")
    (run,) = runs.runs
    assert not run.new_form and run.task == "tasks/rf_map.py"
    assert all(getattr(run, name) is None for name in (
        "task_file", "task_code", "paradigm_home", "paradigm_also_in", "config", "config_settings",
        "config_changed_at_start", "config_changed_at_end", "config_version", "paradigm_versions", "part_versions"))
    assert "config" not in run.carries
    assert runs.problems == ("runs.jsonl: run 0's start row has `config` but no `task_file`, so it is not read",)


def test_a_killed_run_keeps_its_start_list_and_has_no_end_list(tmp_path):
    from wl_xpreproc.events.rigruns import read_rig_runs

    (run,) = read_rig_runs(_record(tmp_path, [_new_start(0)]), "s").runs
    assert run.config_changed_at_start == [{"name": "reward_ml", "config": 0.2, "run": 0.25}]
    assert run.config_changed_at_end is None and run.stopped_because is None


def test_a_task_file_that_is_not_text_is_still_the_new_form(tmp_path):
    from wl_xpreproc.events.rigruns import read_rig_runs

    runs = read_rig_runs(_record(tmp_path, [_new_start(0, task_file=5), _new_end(0, None),
                                            _new_start(1, task_file=""), _new_end(1, None)]), "s")
    assert [(run.new_form, run.task_file) for run in runs.runs] == [(True, ""), (True, "")]
    assert runs.problems == (
        "runs.jsonl: run 0's start row has a `task_file` that is not non-empty text, so it is read as ''",
        "runs.jsonl: run 1's start row has a `task_file` that is not non-empty text, so it is read as ''")


def test_a_malformed_changed_list_is_none_and_said(tmp_path):
    from wl_xpreproc.events.rigruns import read_rig_runs

    runs = read_rig_runs(_record(tmp_path, [
        _new_start(0, config_changed=[{"name": "reward_ml", "config": 0.2}]), _new_end(0, [3])]), "s")
    (run,) = runs.runs
    assert (run.config_changed_at_start, run.config_changed_at_end) == (None, None)
    assert runs.problems == (
        "runs.jsonl: run 0's start row's `config_changed` is not a list of objects each with a text `name`, "
        "`config` and `run`, so it is read as none",
        "runs.jsonl: run 0's end row's `config_changed` is not a list of objects each with a text `name`, "
        "`config` and `run`, so it is read as none")


def test_a_new_form_row_that_omits_a_field_reads_it_as_null_and_says_so(tmp_path):
    from wl_xpreproc.events.rigruns import read_rig_runs

    runs = read_rig_runs(_record(tmp_path, [_new_start(0, paradigm_also_in=_ABSENT), _new_end(0)]), "s")
    (run,) = runs.runs
    assert run.paradigm_also_in is None
    assert runs.problems == ("runs.jsonl: run 0's start row has no `paradigm_also_in`, so it is read as null",
                             "runs.jsonl: run 0's end row has no `config_changed`, so it is read as null")


def test_task_code_notes():
    """The design's section 2a item 5: a recorded task code is cross-checked
    against the run's strobed `RUN_START` code, and a difference is a note."""
    from wl_xpreproc.events.rigruns import RigRun, RigRuns, task_code_notes

    runs = RigRuns(runs=(RigRun(1, "a", None, None, new_form=True, task_code=150),
                         RigRun(2, "b", None, None, new_form=True, task_code=0),
                         RigRun(3, "c", None, None, new_form=True, task_code=None)), problems=())
    assert task_code_notes(runs, {1: 150, 2: 151, 3: 152}) == [
        "run 2: the rig's record says task code 0, the stream strobed 151"]
    assert task_code_notes(runs, {}) == []


def test_a_paradigm_also_in_it_cannot_read_is_none_not_empty(tmp_path):
    """The paradigms piece's final review, I1: `[]` says the task declares no
    other paradigm, which the rig did not record; an unreadable value is none
    and is said."""
    from wl_xpreproc.events.rigruns import read_rig_runs

    runs = read_rig_runs(_record(tmp_path, [_new_start(0, paradigm_also_in="attention"), _new_end(0, None),
                                            _new_start(1, paradigm_also_in=[1]), _new_end(1, None)]), "s")
    assert [run.paradigm_also_in for run in runs.runs] == [None, None]
    assert runs.problems == ("2 run rows: `paradigm_also_in` is not a list of text, so it is read as none",)
