"""The rig's own trial record, `xcon/trials.jsonl` (design spec
`2026-09-29-nwb-publishing-design.md` section 2.1)."""

from __future__ import annotations

import json


def _record(tmp_path, lines):
    (tmp_path / "xcon").mkdir()
    (tmp_path / "xcon" / "trials.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return tmp_path


def _line(index, subject="pico", condition="contrast-50", **params):
    return json.dumps({"index": index, "subject": subject, "outcome": "correct", "block": "main",
                       "condition": condition, "params": params or {"contrast": 0.5}})


def test_each_line_is_one_of_this_subjects_trials(tmp_path):
    """wl-xcon's `Recorder.trial` writes one JSON object per trial, with the
    subject on every line because two animals share one day's directory."""
    from wl_xpreproc.events.rigtrials import RigTrial, read_rig_trials

    session = _record(tmp_path, [_line(0), _line(1, subject="other"), _line(2, contrast=0.25)])
    record = read_rig_trials(session, "pico")
    assert record.trials == (
        RigTrial(number=0, index=0, outcome="correct", block="main", condition="contrast-50",
                 params={"contrast": 0.5}),
        RigTrial(number=2, index=2, outcome="correct", block="main", condition="contrast-50",
                 params={"contrast": 0.25}),
    )
    assert record.problems == ()


def test_a_line_naming_the_animals_folder_spelling_is_kept(tmp_path):
    from wl_xpreproc.events.rigtrials import read_rig_trials

    record = read_rig_trials(_record(tmp_path, [_line(0, subject="Pico"), _line(1, subject="Other")]), "pico")
    assert [trial.index for trial in record.trials] == [0]


def test_a_bad_line_is_reported_by_number_and_left_out(tmp_path):
    from wl_xpreproc.events.rigtrials import read_rig_trials

    bad_index = json.dumps({"index": "7", "subject": "pico", "outcome": "correct", "block": "main",
                            "condition": "c", "params": {}})
    session = _record(tmp_path, [_line(0), "not json", json.dumps({"index": 1}), bad_index, _line(3)])
    record = read_rig_trials(session, "pico")
    assert [trial.index for trial in record.trials] == [0, 3]
    assert [problem.split(":")[0] for problem in record.problems] == ["line 2", "line 3", "line 4"]


def test_a_session_without_a_record_has_none(tmp_path):
    from wl_xpreproc.events.rigtrials import read_rig_trials

    assert read_rig_trials(tmp_path, "pico") is None


def _line155(trial_number, run, index, **fields):
    """A line as wl-xcon writes it since XC-155: its run, its index within the
    run, and its number across the session."""
    return json.dumps({**json.loads(_line(index, **fields)), "run": run, "trial_number": trial_number})


def test_a_line_since_xc155_is_keyed_by_its_trial_number(tmp_path):
    """wl-xcon XC-155: each line's `trial_number` counts from 1 across the
    session and equals the stream's TRIAL_NUMBER, while `index` restarts in
    each run. The number is the key, so the second run's first trial is 3,
    not 0 (design spec `2026-10-01-runs-and-trials-design.md` section 3.1)."""
    from wl_xpreproc.events.rigtrials import read_rig_trials

    rows = [_line155(1, 0, 0), _line155(2, 0, 1), _line155(3, 1, 0)]
    record = read_rig_trials(_record(tmp_path, rows), "pico")
    assert [(trial.number, trial.index) for trial in record.trials] == [(1, 0), (2, 1), (3, 0)]
    assert record.problems == ()


def test_a_line_naming_a_run_without_its_number_is_left_out(tmp_path):
    """A run-numbered line with no `trial_number` has no session-wide key,
    so it joins nothing and the record says why; the lines that carry the
    number are still read. A number that is not an integer is a problem too."""
    from wl_xpreproc.events.rigtrials import read_rig_trials

    rows = [json.dumps({**json.loads(_line(0)), "run": 0}), _line155(2, 0, 1),
            json.dumps({**json.loads(_line155(3, 0, 2)), "trial_number": "3"})]
    record = read_rig_trials(_record(tmp_path, rows), "pico")
    assert [trial.number for trial in record.trials] == [2]
    assert [problem.split(":")[0] for problem in record.problems] == ["line 1", "line 3"]
    assert "trial_number" in record.problems[0]


def _line_c3(trial_number, index, **fields):
    """A line as wl-xcon writes it since its engine builds C2a, C2b and C3
    (`wl_xcon/record.py::Recorder.trial`), with the fluid it commanded."""
    return json.dumps({**json.loads(_line155(trial_number, 0, index)), "counting": "counted", "shown": True,
                       "repeat_of": None, "at_once": False, "previous": "contrast-50", "drummed": False,
                       "drumming": None, "aids": [], "structure": "default", "overridden": [], "drawn": {},
                       "live": [], "eased": [], "planned": None, "fluid_ml": 0.12, **fields})


def test_a_line_since_c2a_says_what_the_trial_paid_and_where_it_sits(tmp_path):
    """Design spec `2026-11-07-rig-record-fields-design.md` section 3: C2a's
    count and sequence, C2b's structure and overrides, C3's draws, a person's
    holds, eased settings and planned place, and the fluid commanded. What it
    paid is not its answer: a wrong answer under drumming is `owed`."""
    from wl_xpreproc.events.rigtrials import Planned, read_rig_trials

    rows = [_line_c3(1, 0),
            _line_c3(2, 1, counting="owed", repeat_of=0, at_once=True, drummed=True, drumming="block",
                     aids=["drumming", "clear"], overridden=["contrast"], live=["contrast", "hold"],
                     eased=["contrast"], drawn={"hold": "task", "jitter": 7},
                     planned={"cycle": 0, "position": 1, "lead_in": False}),
            _line_c3(3, 2, planned={"run": 2, "switch": True, "value": {"class": "Disc", "fields": {}}})]
    first, second, third = read_rig_trials(_record(tmp_path, rows), "pico").trials
    assert (first.run, first.counting, first.shown, first.repeat_of, first.at_once, first.previous) == (
        0, "counted", True, None, False, "contrast-50")
    assert (first.structure, first.fluid_ml, first.drawn, first.planned) == ("default", 0.12, {}, None)
    assert (second.counting, second.repeat_of, second.at_once, second.drummed, second.drumming) == (
        "owed", 0, True, True, "block")
    assert (second.aids, second.overridden, second.live, second.eased) == (
        ("drumming", "clear"), ("contrast",), ("contrast", "hold"), ("contrast",))
    assert second.drawn == {"hold": "task", "jitter": 7}
    assert second.planned == Planned(cycle=0, position=1, lead_in=False)
    assert third.planned == Planned(run=2, switch=True, value={"class": "Disc", "fields": {}})
    assert "planned" in third.carries and "counting" in third.carries


def test_a_line_before_c2a_carries_only_its_fluid(tmp_path):
    """A line as wl-xcon wrote it before its engine build C2a (`record.py`'s
    `trial`, read at its `main` of 2026-10-16) has carried the fluid it
    commanded since 2026-10-01 (`7e56b51`): that is read; none of the
    builds' fields is (the final review's I2)."""
    from wl_xpreproc.events.rigtrials import read_rig_trials

    line = {**json.loads(_line155(1, 0, 0)), "fluid_ml": 0.0, "last_reward_at": None}
    (trial,) = read_rig_trials(_record(tmp_path, [json.dumps(line)]), "pico").trials
    assert trial.carries == frozenset({"fluid_ml"})
    assert (trial.counting, trial.shown, trial.aids, trial.drawn, trial.planned, trial.fluid_ml) == (
        None, None, (), None, None, 0.0)


def test_a_field_it_cannot_read_is_none_said_once_and_its_line_kept(tmp_path):
    """Read, never repaired (section 2): a value of the wrong type is read as
    none and reported once per field, with how many lines; the line stays."""
    from wl_xpreproc.events.rigtrials import read_rig_trials

    rows = [_line_c3(1, 0, shown="yes"), _line_c3(2, 1, shown=1, aids="clear"),
            _line_c3(3, 2, planned={"cycle": "0"}, drawn={"hold": None}, fluid_ml=float("nan"))]
    record = read_rig_trials(_record(tmp_path, rows), "pico")
    assert [trial.number for trial in record.trials] == [1, 2, 3]
    assert [trial.shown for trial in record.trials] == [None, None, True]
    assert (record.trials[1].aids, record.trials[2].planned, record.trials[2].drawn,
            record.trials[2].fluid_ml) == ((), None, None, None)
    assert record.problems == (
        "1 trial line: `aids` is not a list of text, so it is read as none",
        "1 trial line: `drawn` is not an object naming each drawn setting's source, so it is read as none",
        "1 trial line: `fluid_ml` is not a finite number or null, so it is read as none",
        "1 trial line: `planned` is not a planned place, so it is read as none",
        "2 trial lines: `shown` is not true, false or null, so it is read as none",
    )


_FIX = {"name": "fix", "kind": "show", "frame": 1, "off": 61, "changed": None, "drawn": True, "unresolved": None,
        "eccentricity": 0.0, "direction": None, "x": 0.0, "y": 0.0}
_TARGET = {"name": "target", "kind": "update", "frame": 97, "off": None, "changed": ["opacity"], "drawn": True,
           "unresolved": None, "eccentricity": 27.23631347517073, "direction": 45.0, "x": 20.0, "y": 20.0}


def test_each_stimulus_a_trial_showed_is_read_with_where_and_when(tmp_path):
    """wl-xcon's XC-399 (design spec `2026-11-07-rig-record-fields-design.md`
    section 4): a `Show` or `Update` per entry, its frames, its cyclopean
    position and true angles; an array's objects and target; a per-eye
    stimulus's two positions. The polar angle is read from `direction` today
    and from `polar` once wl-xcon renames it."""
    from wl_xpreproc.events.rigtrials import Place, read_rig_trials

    search = {**_FIX, "name": "search", "frame": 85, "off": None, "target": 1,
              "objects": [{"eccentricity": 8.0, "direction": 0.0, "x": 8.0, "y": 0.0},
                          {"eccentricity": 8.0, "polar": 180.0, "x": -8.0, "y": 0.0}]}
    eyes = {**_FIX, "name": "dot", "eccentricity": None, "direction": None, "x": None, "y": None,
            "left": {"eccentricity": 1.0, "direction": 0.0, "x": 1.0, "y": 0.0,
                     "objects": [{"eccentricity": 2.0, "direction": 0.0, "x": 2.0, "y": 0.0}]},
            "right": {"eccentricity": 1.0, "direction": 180.0, "x": -1.0, "y": 0.0}}
    rows = [_line155(1, 0, 0, stimuli=None)]
    rows[0] = json.dumps({**json.loads(rows[0]), "stimuli": [_FIX, _TARGET, search, {**_TARGET, "polar": 46.0}, eyes]})
    (trial,) = read_rig_trials(_record(tmp_path, rows), "pico").trials
    fix, target, array, renamed, dot = trial.stimuli
    assert (fix.name, fix.kind, fix.frame, fix.off, fix.changed, fix.drawn) == ("fix", "show", 1, 61, (), True)
    assert fix.at == Place(x=0.0, y=0.0, eccentricity=0.0, polar=None)
    assert (target.kind, target.off, target.changed, target.at.polar) == ("update", None, ("opacity",), 45.0)
    assert array.target == 1 and array.objects == (Place(8.0, 0.0, 8.0, 0.0), Place(-8.0, 0.0, 8.0, 180.0))
    assert renamed.at.polar == 46.0
    assert dot.at == Place() and dot.left["x"] == 1.0 and dot.right["direction"] == 180.0
    assert dot.eye_objects == (("left", (Place(2.0, 0.0, 2.0, 0.0),)),)
    assert "stimuli" in trial.carries


def test_a_stimulus_field_it_cannot_read_is_none_and_said_by_its_path(tmp_path):
    from wl_xpreproc.events.rigtrials import read_rig_trials

    row = json.loads(_line155(1, 0, 0))
    rows = [json.dumps({**row, "stimuli": [{**_FIX, "frame": "1", "x": "0"}]}),
            json.dumps({**row, "trial_number": 2, "index": 1, "stimuli": "none"})]
    record = read_rig_trials(_record(tmp_path, rows), "pico")
    first, second = record.trials
    assert (first.stimuli[0].frame, first.stimuli[0].at.x, first.stimuli[0].at.y) == (None, None, 0.0)
    assert second.stimuli is None
    assert record.problems == (
        "1 trial line: `stimuli` is not a list of objects or null, so it is read as none",
        "1 trial line: `stimuli[].frame` is not a whole number or null, so it is read as none",
        "1 trial line: `stimuli[].x` is not a finite number or null, so it is read as none",
    )


def test_each_eyes_own_position_is_read(tmp_path):
    """A per-eye stimulus's `left` and `right` are each a position, read by
    the same rule as a cyclopean one (the final review's M4)."""
    from wl_xpreproc.events.rigtrials import Place, read_rig_trials

    left = {"x": 1.0, "y": 0.0, "eccentricity": 1.0, "direction": 0.0, "objects": None}
    right = {"x": -1.0, "y": 0.0, "eccentricity": 1.0, "direction": "west", "objects": None}
    entry = {"name": "dot", "kind": "show", "frame": 1, "off": None, "changed": None, "drawn": True,
             "unresolved": None, "eccentricity": None, "direction": None, "x": None, "y": None, "left": left,
             "right": right}
    record = read_rig_trials(_record(tmp_path, [_line_c3(1, 0, stimuli=[entry])]), "pico")
    (stimulus,) = record.trials[0].stimuli
    assert stimulus.eye_at == (("left", Place(1.0, 0.0, 1.0, 0.0)), ("right", Place(-1.0, 0.0, 1.0, None)))
    assert record.problems == ("1 trial line: `stimuli[].right.direction` is not a finite number or null, so it is "
                               "read as none",)


def test_a_line_says_each_color_set_it_drew_at_a_new_luminance(tmp_path):
    """XC-491 (accepted 2026-11-14, renamed `color_realized` at our ask): null
    except on a run's first line drawn at a luminance the run had not yet
    realized, then each set's realization there, by set name."""
    from wl_xpreproc.events.rigtrials import read_rig_trials

    entry = {"luminance_cd_m2": 12.0, "desaturation": 0.0, "xy": {"blue": [0.19, 0.19]},
             "xyz": {"blue": [2.4, 12.0, 7.2]}, "drive": {"blue": [0.1, 0.2, 0.8]}}
    rows = [_line_c3(1, 0, color_realized=None), _line_c3(2, 1, color_realized={"isohue": [entry]}),
            _line_c3(3, 2, color_realized=[entry])]
    record = read_rig_trials(_record(tmp_path, rows), "pico")
    assert [trial.color_realized for trial in record.trials] == [None, {"isohue": [entry]}, None]
    assert all("color_realized" in trial.carries for trial in record.trials)
    assert record.problems == ("1 trial line: `color_realized` is not an object or null, so it is read as none",)


def test_a_line_since_the_console_build_says_its_switch_and_a_full_source(tmp_path):
    from wl_xpreproc.events.rigtrials import read_rig_trials

    rows = [_line_c3(1, 0, shaping="frozen", drawn={"contrast": "full", "search_size": 9}), _line_c3(2, 1)]
    first, second = read_rig_trials(_record(tmp_path, rows), "pico").trials
    assert first.shaping == "frozen" and first.drawn == {"contrast": "full", "search_size": 9}
    assert "shaping" in first.carries
    assert second.shaping is None and "shaping" not in second.carries


_CONSOLE = {"name": "fix", "kind": "show", "frame": 1, "off": None, "changed": [], "drawn": True,
            "unresolved": None, "eccentricity": 0.0, "direction": None, "x": 0.0, "y": 0.0}


def test_each_stimulus_and_object_says_its_size_window_and_light(tmp_path):
    from wl_xpreproc.events.rigtrials import CONSOLE_KEYS, AsDrawn, read_rig_trials

    fix = {**_CONSOLE, "size_deg": 0.3, "light_xy": [0.3, 0.6]}
    array = {**_CONSOLE, "name": "search", "size_deg": None, "light_xy": None,
             "objects": [{"x": 1.0, "size_deg": 2.4, "window_deg": 3.6, "light_xy": [0.3, 0.6]},
                         {"x": 2.0, "size_deg": 2.4, "window_deg": None, "light_xy": None}]}
    eyes = {**_CONSOLE, "name": "dot", "left": {"x": 1.0, "objects": [{"x": 2.0, "size_deg": 1.0}]},
            "right": {"x": -1.0}}
    row = json.loads(_line_c3(1, 0))
    rows = [json.dumps({**row, "stimuli": [fix, array, eyes]})]
    record = read_rig_trials(_record(tmp_path, rows), "pico")
    f, a, e = record.trials[0].stimuli
    assert f.as_drawn == AsDrawn(0.3, None, (0.3, 0.6)) and f.carries == {"size_deg", "light_xy"}
    assert a.as_drawn == AsDrawn()
    assert a.objects_as_drawn == (AsDrawn(2.4, 3.6, (0.3, 0.6)), AsDrawn(2.4, None, None))
    assert a.carries == set(CONSOLE_KEYS)
    assert e.eye_objects_as_drawn == (("left", (AsDrawn(1.0),)),)
    assert record.problems == ()


def test_a_per_eyes_objects_say_their_window_and_light_and_a_bad_one_is_said_by_its_path(tmp_path):
    """The final review's M7: a per-eye array's objects are read under `left` and `right`, each with its own
    window and light, and an unreadable one is none, named by the eye's path."""
    from wl_xpreproc.events.rigtrials import CONSOLE_KEYS, AsDrawn, read_rig_trials

    eyes = {**_CONSOLE, "name": "dot",
            "left": {"x": 1.0, "objects": [{"x": 2.0, "size_deg": 1.0, "window_deg": 1.5, "light_xy": [0.3, 0.6]}]},
            "right": {"x": -1.0, "objects": [{"x": -2.0, "size_deg": 1.1, "window_deg": 1.6, "light_xy": [0.2, 0.5]},
                                             {"x": -3.0, "light_xy": [1, 2, 3]}]}}
    rows = [json.dumps({**json.loads(_line_c3(1, 0)), "stimuli": [eyes]})]
    record = read_rig_trials(_record(tmp_path, rows), "pico")
    (stimulus,) = record.trials[0].stimuli
    assert stimulus.eye_objects_as_drawn == (
        ("left", (AsDrawn(1.0, 1.5, (0.3, 0.6)),)),
        ("right", (AsDrawn(1.1, 1.6, (0.2, 0.5)), AsDrawn())))
    assert stimulus.carries == set(CONSOLE_KEYS)
    assert record.problems == (
        "1 trial line: `stimuli[].right.objects[].light_xy` is not a pair of finite numbers or null, so it is "
        "read as none",)


def test_a_stimulus_before_the_console_build_carries_none_of_its_keys(tmp_path):
    from wl_xpreproc.events.rigtrials import AsDrawn, read_rig_trials

    entry = {**_CONSOLE, "name": "search",
             "objects": [{"x": 1.0, "eccentricity": 8.0}, {"x": 2.0, "eccentricity": 8.0}]}
    rows = [json.dumps({**json.loads(_line_c3(1, 0)), "stimuli": [entry]})]
    (stimulus,) = read_rig_trials(_record(tmp_path, rows), "pico").trials[0].stimuli
    assert stimulus.carries == frozenset()
    assert stimulus.as_drawn == AsDrawn() and stimulus.objects_as_drawn == (AsDrawn(), AsDrawn())


def test_a_size_or_light_it_cannot_read_is_none_and_said_by_its_path(tmp_path):
    from wl_xpreproc.events.rigtrials import AsDrawn, read_rig_trials

    entry = {**_CONSOLE, "light_xy": [0.3], "size_deg": "big", "objects": [{"x": 1.0, "light_xy": [1, 2, 3]}]}
    rows = [json.dumps({**json.loads(_line_c3(1, 0)), "stimuli": [entry]})]
    record = read_rig_trials(_record(tmp_path, rows), "pico")
    (stimulus,) = record.trials[0].stimuli
    assert stimulus.as_drawn == AsDrawn() and stimulus.objects_as_drawn == (AsDrawn(),)
    assert record.problems == (
        "1 trial line: `stimuli[].light_xy` is not a pair of finite numbers or null, so it is read as none",
        "1 trial line: `stimuli[].objects[].light_xy` is not a pair of finite numbers or null, so it is read as none",
        "1 trial line: `stimuli[].size_deg` is not a finite number or null, so it is read as none",
    )


def test_a_line_since_the_pop_out_revision_says_its_kind_and_whether_it_stepped(tmp_path):
    """wl-xcon's XC-543 (accepted 2026-11-19, its `kind` renamed `trial_kind`
    at our ask): each line says the kind of trial it was and whether its
    outcome counted on its block's staircase, null where neither applies."""
    from wl_xpreproc.events.rigtrials import read_rig_trials

    rows = [_line_c3(1, 0, trial_kind="target_absent", stepped=False, outcome="correct_reject"),
            _line_c3(2, 1, trial_kind="normal", stepped=True), _line_c3(3, 2, trial_kind=None, stepped=None)]
    record = read_rig_trials(_record(tmp_path, rows), "pico")
    a, b, c = record.trials
    assert (a.trial_kind, a.stepped, a.outcome) == ("target_absent", False, "correct_reject")
    assert (b.trial_kind, b.stepped) == ("normal", True) and (c.trial_kind, c.stepped) == (None, None)
    assert {"trial_kind", "stepped"} <= a.carries and {"trial_kind", "stepped"} <= c.carries
    assert record.problems == ()


def test_a_line_before_the_revision_carries_neither(tmp_path):
    from wl_xpreproc.events.rigtrials import read_rig_trials

    trial = read_rig_trials(_record(tmp_path, [_line_c3(1, 0)]), "pico").trials[0]
    assert trial.trial_kind is None and trial.stepped is None
    assert not {"trial_kind", "stepped"} & trial.carries


def test_a_kind_or_step_it_cannot_read_is_none_and_said(tmp_path):
    from wl_xpreproc.events.rigtrials import read_rig_trials

    record = read_rig_trials(_record(tmp_path, [_line_c3(1, 0, trial_kind=3, stepped="yes")]), "pico")
    assert record.trials[0].trial_kind is None and record.trials[0].stepped is None
    assert any("trial_kind" in problem for problem in record.problems)
    assert any("stepped" in problem for problem in record.problems)


def test_an_array_says_how_its_target_is_found_and_which_places_are_drawn(tmp_path):
    """XC-543, accepted 2026-11-19 with our change: an array found by none
    writes target null and the place an odd one would hold as odd_place; each
    object says whether it was drawn. The entry's own drawn stays the entry's."""
    from wl_xpreproc.events.rigtrials import read_rig_trials

    catch = {**_CONSOLE, "name": "search", "found_by": "none", "target": None, "odd_place": 1,
             "objects": [{"x": 1.0, "drawn": True}, {"x": 2.0, "drawn": False}]}
    search = {**_CONSOLE, "name": "search", "found_by": "look", "target": 0, "odd_place": None,
              "objects": [{"x": 1.0, "drawn": True}]}
    row = json.loads(_line_c3(1, 0))
    record = read_rig_trials(_record(tmp_path, [json.dumps({**row, "stimuli": [catch, search]})]), "pico")
    c, s = record.trials[0].stimuli
    assert (c.found_by, c.target, c.odd_place) == ("none", None, 1)
    assert [look.drawn for look in c.objects_as_drawn] == [True, False]
    assert c.drawn is True and c.as_drawn.drawn is None
    assert {"found_by", "odd_place", "object_drawn"} <= c.carries
    assert (s.found_by, s.target, s.odd_place) == ("look", 0, None)
    assert record.problems == ()


def test_a_per_eye_arrays_objects_say_whether_they_were_drawn(tmp_path):
    from wl_xpreproc.events.rigtrials import read_rig_trials

    eyes = {**_CONSOLE, "name": "dot", "left": {"x": 1.0, "objects": [{"x": 2.0, "drawn": False}]},
            "right": {"x": -1.0}}
    row = json.loads(_line_c3(1, 0))
    stimulus = read_rig_trials(_record(tmp_path, [json.dumps({**row, "stimuli": [eyes]})]), "pico").trials[0].stimuli[0]
    assert [(eye, [look.drawn for look in looks]) for eye, looks in stimulus.eye_objects_as_drawn] == [("left", [False])]
    assert "object_drawn" in stimulus.carries and "found_by" not in stimulus.carries


def test_a_found_by_or_object_drawn_it_cannot_read_is_none_and_said_by_its_path(tmp_path):
    from wl_xpreproc.events.rigtrials import read_rig_trials

    array = {**_CONSOLE, "name": "search", "found_by": 2, "odd_place": "one", "objects": [{"x": 1.0, "drawn": "no"}]}
    row = json.loads(_line_c3(1, 0))
    record = read_rig_trials(_record(tmp_path, [json.dumps({**row, "stimuli": [array]})]), "pico")
    stimulus = record.trials[0].stimuli[0]
    assert stimulus.found_by is None and stimulus.odd_place is None and stimulus.objects_as_drawn[0].drawn is None
    for path in ("stimuli[].found_by", "stimuli[].odd_place", "stimuli[].objects[].drawn"):
        assert any(path in problem for problem in record.problems), path


def test_each_look_says_the_light_it_was_drawn_with(tmp_path):
    """wl-xcon's XC-562 (its main d05b736e): beside each light_xy, the CIE
    1931 XYZ in cd/m2 the rig drew that look's light with, null where
    light_xy is."""
    from wl_xpreproc.events.rigtrials import read_rig_trials

    array = {**_CONSOLE, "name": "search", "light_xy": None, "light_xyz_cd_m2": None,
             "objects": [{"x": 1.0, "light_xy": [0.3, 0.6], "light_xyz_cd_m2": [5.0, 10.0, 1.5]},
                         {"x": 2.0, "light_xy": None, "light_xyz_cd_m2": None}]}
    row = json.loads(_line_c3(1, 0))
    record = read_rig_trials(_record(tmp_path, [json.dumps({**row, "stimuli": [array]})]), "pico")
    stimulus = record.trials[0].stimuli[0]
    assert stimulus.as_drawn.light_xyz_cd_m2 is None
    assert [look.light_xyz_cd_m2 for look in stimulus.objects_as_drawn] == [(5.0, 10.0, 1.5), None]
    assert "light_xyz_cd_m2" in stimulus.carries and record.problems == ()


def test_a_per_eyes_objects_say_their_light(tmp_path):
    from wl_xpreproc.events.rigtrials import read_rig_trials

    eyes = {**_CONSOLE, "name": "dot", "left": {"x": 1.0, "objects": [{"x": 2.0, "light_xyz_cd_m2": [1.0, 2.0, 3.0]}]},
            "right": {"x": -1.0}}
    row = json.loads(_line_c3(1, 0))
    stimulus = read_rig_trials(_record(tmp_path, [json.dumps({**row, "stimuli": [eyes]})]), "pico").trials[0].stimuli[0]
    assert [(eye, [look.light_xyz_cd_m2 for look in looks]) for eye, looks in stimulus.eye_objects_as_drawn] == [
        ("left", [(1.0, 2.0, 3.0)])]
    assert "light_xyz_cd_m2" in stimulus.carries


def test_a_light_it_cannot_read_is_none_and_said_by_its_path(tmp_path):
    from wl_xpreproc.events.rigtrials import read_rig_trials

    array = {**_CONSOLE, "name": "search", "light_xyz_cd_m2": [1, 2],
             "objects": [{"x": 1.0, "light_xyz_cd_m2": [1, "a", 3]}]}
    row = json.loads(_line_c3(1, 0))
    record = read_rig_trials(_record(tmp_path, [json.dumps({**row, "stimuli": [array]})]), "pico")
    stimulus = record.trials[0].stimuli[0]
    assert stimulus.as_drawn.light_xyz_cd_m2 is None and stimulus.objects_as_drawn[0].light_xyz_cd_m2 is None
    for path in ("stimuli[].light_xyz_cd_m2", "stimuli[].objects[].light_xyz_cd_m2"):
        assert any(path in problem for problem in record.problems), path
