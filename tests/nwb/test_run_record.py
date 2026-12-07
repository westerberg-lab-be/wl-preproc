"""What the rig's record says of each run and block beyond its task and
calibration (design spec `2026-11-07-rig-record-fields-design.md` section 5)."""

from __future__ import annotations

import inspect
import json
import re

import pytest

from wl_xpreproc.events.rigruns import BlockEnd, ConditionCount, RigRun, RigRuns, Shortfall


def _run(number=1, index=0, **fields):
    carries = {"stopped_because", "stop_kind", *fields}
    if "rig_trials" in fields:
        carries.add("rig_trials")
    return RigRun(number, "visual_search", "done", "completed", index=index, **fields, carries=frozenset(carries))


def _file(*numbers):
    runs = [{"run_number": number} for number in numbers]
    blocks = [{"block_number": 10 + number, "run_number": number} for number in numbers]
    return runs, blocks


def test_a_run_column_is_written_only_where_some_run_carries_its_field():
    """A record from before C2b gains what its runs carried before it: the
    stop kind and sentence (long in the listing, missing from the file), the
    rig's count of its trials, its task's content hash and its seed (the
    final review's I2), and nothing else."""
    from wl_xpreproc.nwb.run_record import run_record

    runs, blocks = _file(1, 2)
    old = RigRuns(runs=(RigRun(1, "rf_map", "done", "completed", index=0, rig_trials=38, task_hash="sha256:5d1f",
                               seed=7, carries=frozenset({"stopped_because", "stop_kind", "rig_trials",
                                                          "task_hash", "seed"})),), problems=())
    tables, notes = run_record(runs, blocks, old, {})
    assert runs[0]["record"] == {"stop_kind": "completed", "stopped_because": "done", "rig_trials": 38,
                                 "task_hash": "sha256:5d1f", "seed": "7", "marked_bad": False,
                                 "bad_reason": ""}
    assert runs[1]["record"] == {"stop_kind": "", "stopped_because": "", "rig_trials": -1, "task_hash": "",
                                 "seed": "", "marked_bad": False, "bad_reason": ""}
    assert (runs[0]["plan"], runs[0]["end_reason"], "record" in blocks[0]) == (None, None, False)
    assert tables == {"unopened_blocks": [], "shortfalls": [], "condition_counts": []} and notes == []


def test_a_planned_runs_columns_and_its_blocks_ends():
    """Each block end joins the measured block whose number it names; a trial
    index becomes the trial's trial_id through the run's own lines."""
    from wl_xpreproc.nwb.run_record import run_record

    runs, blocks = _file(1)
    rig = _run(plan="training", end_reason="plan_done", rig_trials=2, presentations=3, task_hash="sha256:ab",
               seed=7, plan_form={"class": "Plan"},
               block_ends=(BlockEnd("easy", "rule", None, 2, 11, 0, 1, varied={"hold": []}),
                           BlockEnd("hard", "next", "member", 2, None, 1, None)))
    place = {(0, 0): 101, (0, 1): 102, (0, 2): 103}
    tables, notes = run_record(runs, blocks, RigRuns(runs=(rig,), problems=()), place)
    record = runs[0]["record"]
    assert (record["plan"], record["end_reason"], record["rig_trials"], record["rig_presentations"]) == (
        "training", "plan_done", 2, 3)
    assert (record["task_hash"], record["seed"], record["plan_form"]) == ("sha256:ab", "7", '{"class": "Plan"}')
    assert (runs[0]["plan"], runs[0]["end_reason"], blocks[0]["ended"]) == ("training", "plan_done", "rule")
    assert blocks[0]["record"] == {"ended": "rule", "ended_by": "", "after_trial": 103, "position": 0,
                                   "passed_at": 102, "varied": '{"hold": []}', "planned": "", "counts": ""}
    assert tables["unopened_blocks"] == [{"run_number": 1, "block": "hard", "ended": "next", "ended_by": "member",
                                          "after_trial": 103, "position": 1}]
    assert notes == []


def test_what_each_run_owed_is_two_tables():
    from wl_xpreproc.nwb.run_record import run_record

    runs, blocks = _file(1)
    rig = _run(shortfalls=(Shortfall("easy", "c1", 2, "cap", True, 0, None),),
               conditions=(ConditionCount("easy", "c1", 20, 23, 15, 5, 12, 0, 3, 2, None, 3, 0),))
    tables, _notes = run_record(runs, blocks, RigRuns(runs=(rig,), problems=()), {(0, 0): 101})
    assert tables["shortfalls"] == [{"run_number": 1, "block": "easy", "condition": "c1", "trials": 2,
                                     "because": "cap", "possible_avoidance": 1, "after_trial": 101, "by_kind": ""}]
    (count,) = tables["condition_counts"]
    assert (count["trials"], count["presentations"], count["right_first"], count["possible_avoidance"]) == (
        20, 23, 12, -1)


def test_a_disagreement_with_the_stream_is_a_note_never_a_refusal():
    """A block end naming a block the stream never opened in its run; a
    measured block no end names; a presentation count that is not the run's
    lines; a trial index no line of the run names."""
    from wl_xpreproc.nwb.run_record import run_record

    runs, blocks = _file(1)
    blocks.append({"block_number": 12, "run_number": 1})
    rig = _run(presentations=5, block_ends=(BlockEnd("easy", "rule", None, 9, 11, 0, None),
                                            BlockEnd("hard", "time", None, None, 99, 1, None)))
    tables, notes = run_record(runs, blocks, RigRuns(runs=(rig,), problems=()), {(0, 0): 101, (0, 1): 102})
    assert blocks[0]["record"]["after_trial"] == -1 and blocks[1]["record"]["ended"] == ""
    assert notes == [
        "run 1: the rig's record ends block 99, which the recording never opened in it, so that end is on no block",
        "run 1: block 12 has no end in the rig's record",
        "run 1: the rig's end row counts 5 presentation(s) and its record holds 2 trial line(s)",
        "1 trial index(es) in the rig's run rows name no trial line of their run, so they are -1",
    ]


def test_a_plain_runs_empty_generated_is_published_as_its_description_says():
    """A run whose block types make no factorial writes `generated: []`:
    published as '[]', apart from '' for a run whose row does not say (the
    final review's M1)."""
    from wl_xpreproc.nwb.run_record import RUN_COLUMNS, run_record

    runs, blocks = _file(1, 2)
    run_record(runs, blocks, RigRuns(runs=(_run(generated=[]),), problems=()), {})
    assert (runs[0]["record"]["generated"], runs[1]["record"]["generated"]) == ("[]", "")
    assert "'[]'" in RUN_COLUMNS["generated"][1] and "''" in RUN_COLUMNS["generated"][1]


def test_a_block_ended_twice_keeps_its_first_end_and_says_so():
    """Two entries of one run's `block_ends` naming one measured block: the
    first is kept, as everywhere a number repeats here, and a note says so
    (the rig record fields' final review, M6)."""
    from wl_xpreproc.nwb.run_record import run_record

    runs, blocks = _file(1)
    rig = _run(block_ends=(BlockEnd("easy", "rule", None, 0, 11, 0, None),
                           BlockEnd("easy", "time", None, 0, 11, 1, None)))
    _tables, notes = run_record(runs, blocks, RigRuns(runs=(rig,), problems=()), {(0, 0): 101})
    assert (blocks[0]["ended"], blocks[0]["record"]["position"]) == ("rule", 0)
    assert notes == ["run 1: the rig's record ends block 11 twice; the first end is kept"]


def test_the_runs_table_says_the_block_each_run_started_at():
    """'' where a run's row names no block,
    written only where some run carries it (agreed with wl-xcon on
    2026-11-07)."""
    from wl_xpreproc.nwb.run_record import RUN_COLUMNS, run_record

    runs, blocks = _file(1, 2)
    run_record(runs, blocks, RigRuns(runs=(_run(start_block="Fade-in"),), problems=()), {})
    assert (runs[0]["record"]["start_block"], runs[1]["record"]["start_block"]) == ("Fade-in", "")
    assert RUN_COLUMNS["start_block"][0] == "start_block"


def test_the_runs_table_says_where_each_stage_was_left_and_the_runs_color_sets():
    """As JSON text, '{}' for a run that started afresh and '' where a row
    does not say (XC-491, accepted 2026-11-14)."""
    from wl_xpreproc.nwb.run_record import RUN_COLUMNS, run_record

    runs, blocks = _file(1, 2, 3)
    rigs = (_run(1, 0, left={"Fade-in": 0.4}, color_sets={"isohue": {"name": "isohue"}}), _run(2, 1, left={}))
    run_record(runs, blocks, RigRuns(runs=rigs, problems=()), {})
    assert [run["record"]["stages_left"] for run in runs] == ['{"Fade-in": 0.4}', "{}", ""]
    assert [run["record"]["color_sets"] for run in runs] == ['{"isohue": {"name": "isohue"}}', "", ""]
    # Named so it is no eye's column; each description says what a reader
    # needs (the review of 2026-11-14, M1, M2 and M6).
    column, text = RUN_COLUMNS["left"]
    assert column == "stages_left" and "'{}'" in text and "not the stage it starts in" in text
    text = RUN_COLUMNS["color_sets"][1]
    assert "light as drawn, at any saturation, is its light_xyz_cd_m2" in text and "held" in text
    assert all(word in text for word in ("light_xyz_cd_m2", "light_xy", "macaque_row", "design"))
    both = {"isohue": {"name": "isohue", "macaque_row": 3, "design": "generated"}}
    run_record(runs, blocks, RigRuns(runs=(_run(1, 0, color_sets=both),), problems=()), {})
    published = json.loads(runs[0]["record"]["color_sets"])
    assert published["isohue"]["macaque_row"] == 3 and published["isohue"]["design"] == "generated"


def test_the_runs_table_has_the_marks():
    """A run wl.works marks bad is marked in the file, as its request stated
    it (design spec `2026-11-24-wl-works-requests-design.md` section 4.1)."""
    from wl_xpreproc.nwb.run_record import RUN_COLUMNS

    assert RUN_COLUMNS["marked_bad"][1] == ("Whether wl.works' record marks the run bad for behaviour, as the "
                                            "request stated it.")
    assert RUN_COLUMNS["bad_reason"][1] == "Why, as wl.works' record gives it ('' if not marked)."


def test_the_marks_are_written_for_every_run_even_with_no_rig_record():
    from wl_xpreproc.nwb.run_record import run_record

    runs = [{"run_number": 1, "marked_bad": True, "bad_reason": "eye lost"}, {"run_number": 2}]
    run_record(runs, [], None, {})
    assert runs[0]["record"] == {"marked_bad": True, "bad_reason": "eye lost"}
    assert runs[1]["record"] == {"marked_bad": False, "bad_reason": ""}


_ENDED_SHAPING = ("shaping (the training switch closed the stage the full task's start ends, or ended the "
                  "full task's block as training was switched back on)")
_ENDED_WORDS = ("rule", "time", "fall_back", "next", "back", "run_time", "run", "shaping")


def _ended_texts():
    from wl_xpreproc.contracts.nwb_description import RunBlock
    from wl_xpreproc.nwb.rig_record import TABLES
    from wl_xpreproc.nwb.run_record import BLOCK_COLUMNS

    return {"BlockEnd": BlockEnd.__doc__, "BLOCK_COLUMNS": BLOCK_COLUMNS["ended"],
            "unopened_blocks": dict(TABLES["unopened_blocks"][1])["ended"], "RunBlock": inspect.getsource(RunBlock)}


@pytest.mark.parametrize("where", ["BlockEnd", "BLOCK_COLUMNS", "unopened_blocks", "RunBlock"])
def test_every_list_of_a_blocks_end_names_shaping(where):
    text = _ended_texts()[where]
    assert [word for word in _ENDED_WORDS if not re.search(rf"\b{word}\b", text)] == []
    # wl-xcon's addendum: the stage the full task's start closes, and the full task's block as training is
    # switched on again. One text in all four places.
    assert _ENDED_SHAPING in " ".join(text.replace("#", " ").split())


def test_a_block_ended_by_the_switch_and_a_scaled_size_are_published_as_written():
    from wl_xpreproc.nwb.run_record import BLOCK_COLUMNS, run_record

    varied = {"search_size": [{"by": "scaled", "from": 9, "factor": 0.3}]}
    runs, blocks = _file(1)
    rig = _run(block_ends=(BlockEnd("easy", "shaping", None, 0, 11, 0, None, varied=varied),))
    run_record(runs, blocks, RigRuns(runs=(rig,), problems=()), {(0, 0): 101})
    assert blocks[0]["ended"] == "shaping"
    assert blocks[0]["record"]["varied"] == json.dumps(varied, sort_keys=True)
    assert "scaled" in BLOCK_COLUMNS["varied"] and "factor" in BLOCK_COLUMNS["varied"]


def test_the_runs_table_says_each_runs_special_trials():
    """As JSON text, '' for a run whose row says none (XC-543); absent where no
    run carries the key."""
    from wl_xpreproc.nwb.run_record import RUN_COLUMNS, run_record

    runs, blocks = _file(1, 2)
    specials = {"target_absent": {"share": "target_absent_percent", "structure": "target_absent"}}
    rigs = (_run(1, 0, specials=specials), _run(2, 1, specials=None))
    run_record(runs, blocks, RigRuns(runs=rigs, problems=()), {})
    assert [run["record"]["specials"] for run in runs] == [
        '{"target_absent": {"share": "target_absent_percent", "structure": "target_absent"}}', ""]
    column, text = RUN_COLUMNS["specials"]
    assert column == "specials" and "the order of the draw is the task's" in text
    runs, blocks = _file(1)
    run_record(runs, blocks, RigRuns(runs=(_run(1, 0),), problems=()), {})
    assert "specials" not in runs[0]["record"]


def test_a_block_ended_three_times_is_said_once_with_its_count():
    """The older minors' a4: three ends of one block are one note that says
    three times, not two notes that each say twice."""
    from wl_xpreproc.nwb.run_record import run_record

    runs, blocks = _file(1)
    rig = _run(block_ends=(BlockEnd("easy", "rule", None, 0, 11, 0, None),
                           BlockEnd("easy", "time", None, 0, 11, 1, None),
                           BlockEnd("easy", "next", None, 0, 11, 2, None)))
    _tables, notes = run_record(runs, blocks, RigRuns(runs=(rig,), problems=()), {(0, 0): 101})
    assert blocks[0]["ended"] == "rule"
    assert notes == ["run 1: the rig's record ends block 11 3 times; the first end is kept"]


# --- The paradigms piece (design spec `2026-12-03-paradigms-design.md` goal 7) ---

_PARADIGM = ("task_file", "task_code", "paradigm_home", "paradigm_also_in", "config", "config_settings",
             "config_changed_at_start", "config_changed_at_end", "config_version", "paradigm_versions",
             "part_versions")
_COLUMNS = ("task_file", "paradigm_home", "paradigm_also_in", "config", "config_version", "config_settings",
            "config_changed_at_start", "config_changed_at_end", "paradigm_versions", "part_versions")
_CHANGED = [{"name": "reward_ml", "config": 0.2, "run": 0.25}]


def _new_form(number=1, index=0, **fields):
    values = {"task_file": "tasks/popout_search.py", "task_code": 150, "paradigm_home": "popout",
              "paradigm_also_in": ("attention",), "config": "standard", "config_settings": {"reward_ml": 0.2},
              "config_changed_at_start": _CHANGED, "config_changed_at_end": [], "config_version": "sha256:c",
              "paradigm_versions": {"popout": "sha256:d"}, "part_versions": {}, **fields}
    return RigRun(number, "popout_search", "done", "completed", index=index, new_form=True, **values,
                  carries=frozenset({"stopped_because", "stop_kind", *_PARADIGM}))


def test_a_new_form_run_publishes_its_paradigm_and_config():
    from wl_xpreproc.nwb.run_record import run_record

    runs, blocks = _file(1)
    run_record(runs, blocks, RigRuns(runs=(_new_form(),), problems=()), {})
    record = runs[0]["record"]
    assert (record["task_file"], record["paradigm_home"], record["config"], record["config_version"]) == (
        "tasks/popout_search.py", "popout", "standard", "sha256:c")
    assert record["paradigm_also_in"] == json.dumps(["attention"], sort_keys=True)
    assert record["config_settings"] == json.dumps({"reward_ml": 0.2}, sort_keys=True)
    assert record["config_changed_at_start"] == json.dumps(_CHANGED, sort_keys=True)
    assert record["config_changed_at_end"] == "[]"
    assert record["paradigm_versions"] == json.dumps({"popout": "sha256:d"}) and record["part_versions"] == "{}"
    assert "task_code" not in record


def test_a_file_of_old_form_runs_gains_no_column():
    from wl_xpreproc.nwb.run_record import run_record

    runs, blocks = _file(1)
    run_record(runs, blocks, RigRuns(runs=(_run(),), problems=()), {})
    assert not set(_COLUMNS) & set(runs[0]["record"])


def test_a_mixed_file_says_no_config_and_not_recorded_apart():
    from wl_xpreproc.nwb.run_record import run_record

    runs, blocks = _file(1, 2)
    no_config = _new_form(config=None, config_settings=None, config_changed_at_start=None,
                          config_changed_at_end=None, config_version=None)
    run_record(runs, blocks, RigRuns(runs=(no_config, _run(2, 1)), problems=()), {})
    new, old = runs[0]["record"], runs[1]["record"]
    assert new["task_file"] != "" and new["config"] == "" and new["config_changed_at_start"] == ""
    assert old["task_file"] == "" and old["config"] == "" and old["paradigm_also_in"] == ""


def test_the_descriptions_say_how_no_config_and_not_recorded_differ():
    from wl_xpreproc.nwb.run_record import RUN_COLUMNS

    config = RUN_COLUMNS["config"][1]
    assert "no config" in config and "not recorded" in config and "task_file" in config
    for name in ("config_changed_at_start", "config_changed_at_end"):
        assert "{name, config, run}" in RUN_COLUMNS[name][1]


def test_a_recorded_task_code_the_stream_contradicts_is_a_note_in_the_file():
    """The paradigms piece's final review, I2: the run record's problems do
    not reach the NWB file, so the cross-check is made where the file's own
    notes are (the design's section 2a item 5)."""
    from wl_xpreproc.nwb.run_record import run_record

    runs, blocks = _file(1, 2)
    runs[0]["task_type"], runs[1]["task_type"] = 150, 151
    _tables, notes = run_record(runs, blocks, RigRuns(runs=(_new_form(), _new_form(2, 1, task_code=150)),
                                                      problems=()), {})
    assert notes == ["run 2: the rig's record says task code 150, the stream strobed 151"]
