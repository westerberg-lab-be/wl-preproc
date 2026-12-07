"""Where each stimulus a trial showed was, and when (design spec
`2026-11-07-rig-record-fields-design.md` section 4)."""

from __future__ import annotations

import math

from wl_xpreproc.events.rigtrials import Place, RigTrial, Stimulus


def _stimulus(name="target", at=Place(20.0, 20.0, 27.23631347517073, 45.0), **fields):
    return Stimulus(**{"name": name, "kind": "show", "frame": 85, "off": None, "changed": (), "drawn": True,
                       "unresolved": None, "at": at, **fields})


def _rig(number, stimuli):
    return RigTrial(number=number, index=0, outcome="correct", block="b", condition="c", params={},
                    stimuli=stimuli, carries=frozenset({"stimuli"}))


def test_one_row_per_entry_and_one_per_array_object():
    """Frames as frames (-1 for none), positions as numbers (NaN for none),
    an array's objects in their own rows, a per-eye array's by eye."""
    from wl_xpreproc.nwb.stimuli import stimulus_rows

    fix = _stimulus("fix", at=Place(0.0, 0.0, 0.0, None), frame=1, off=61)
    array = _stimulus("search", at=Place(0.0, 0.0, 0.0, None), target=1,
                      objects=(Place(8.0, 0.0, 8.0, 0.0), Place(-8.0, 0.0, 8.0, 180.0)))
    per_eye = _stimulus("dot", at=Place(), left={"x": 1.0}, eye_objects=(("left", (Place(2.0, 0.0, 2.0, 0.0),)),))
    blank = _stimulus("catch", drawn=False, kind="update", changed=("at", "opacity"))
    matched = {3: _rig(3, (fix, array)), 4: _rig(4, (per_eye, blank)), 5: _rig(5, None)}
    entries, objects, notes = stimulus_rows([{"trial_id": number} for number in (3, 4, 5, 6)], matched)
    assert [(row["trial_id"], row["entry"], row["stimulus"]) for row in entries] == [
        (3, 0, "fix"), (3, 1, "search"), (4, 0, "dot"), (4, 1, "catch")]
    assert (entries[0]["frame"], entries[0]["off"], entries[1]["off"]) == (1, 61, -1)
    assert math.isnan(entries[0]["polar_deg"]) and entries[0]["eccentricity_deg"] == 0.0
    assert (entries[1]["target"], entries[1]["n_objects"], entries[0]["target"]) == (1, 2, -1)
    assert math.isnan(entries[2]["x_deg"]) and entries[2]["left"] == '{"x": 1.0}' and entries[2]["right"] == ""
    assert (entries[3]["drawn"], entries[3]["kind"], entries[3]["changed"]) == (0, "update", "at,opacity")
    assert [(row["trial_id"], row["entry"], row["eye"], row["object"], row["x_deg"]) for row in objects] == [
        (3, 1, "", 0, 8.0), (3, 1, "", 1, -8.0), (4, 0, "left", 0, 2.0)]
    assert notes == []


def test_a_position_whose_angles_are_not_its_x_and_ys_is_noted_never_corrected():
    """One formula, two implementations: the record's eccentricity and polar
    angle are checked against `eye/detect/geometry.py`, past 1e-9 degrees. A
    polar angle a hair under 360 agrees with 0."""
    from wl_xpreproc.nwb.stimuli import stimulus_rows

    right = _stimulus("right", at=Place(8.0, -1e-13, 8.0, 0.0))
    wrong_size = _stimulus("off", at=Place(20.0, 20.0, 28.28, 45.0))
    wrong_angle = _stimulus("turned", at=Place(20.0, 20.0, 27.23631347517073, 44.0))
    centre = _stimulus("centre", at=Place(0.0, 0.0, 0.0, 90.0))
    unplaced = _stimulus("nowhere", at=Place(None, None, None, None), unresolved="setting 'x' has no value")
    matched = {1: _rig(1, (right, wrong_size)), 2: _rig(2, (wrong_angle, centre, unplaced))}
    entries, _objects, notes = stimulus_rows([{"trial_id": 1}, {"trial_id": 2}], matched)
    assert entries[1]["eccentricity_deg"] == 28.28
    assert notes == ["3 stimulus entries give an eccentricity or polar angle that is not its x and y's, past 1e-09 "
                     "degrees; published as written (trial 1 entry 1, trial 2 entry 0, trial 2 entry 1)"]


def test_a_per_eye_arrays_objects_are_counted_and_each_eyes_place_checked():
    """A stimulus drawn by per-eye positions counts both eyes' objects, as
    `stimulus_objects` lists them, and each eye's own position is checked
    against our geometry as a cyclopean one is (the rig record fields' final
    review, M4)."""
    from wl_xpreproc.nwb.stimuli import stimulus_rows

    dot = Place(2.0, 0.0, 2.0, 0.0)
    per_eye = _stimulus("dot", at=Place(), left={"x": 1.0}, right={"x": -1.0},
                        eye_at=(("left", Place(1.0, 0.0, 1.0, 0.0)), ("right", Place(-1.0, 0.0, 1.0, 90.0))),
                        eye_objects=(("left", (dot, dot)), ("right", (dot,))))
    entries, objects, notes = stimulus_rows([{"trial_id": 4}], {4: _rig(4, (per_eye,))})
    assert entries[0]["n_objects"] == len(objects) == 3
    assert notes == ["1 stimulus entry give an eccentricity or polar angle that is not its x and y's, past 1e-09 "
                     "degrees; published as written (trial 4 entry 0)"]


def test_the_size_window_and_light_are_columns_where_some_entry_carries_them():
    """A session some entry carries the console's keys in gains the columns
    on every row; an array's own entry has none of its own."""
    from wl_xpreproc.events.rigtrials import AsDrawn
    from wl_xpreproc.nwb.stimuli import stimulus_rows

    fix = _stimulus("fix", as_drawn=AsDrawn(0.3, None, (0.3, 0.6)), carries=frozenset({"size_deg", "light_xy"}))
    array = _stimulus("search", at=Place(0.0, 0.0, 0.0, None), target=0,
                      objects=(Place(8.0, 0.0, 8.0, 0.0), Place(-8.0, 0.0, 8.0, 180.0)),
                      objects_as_drawn=(AsDrawn(2.4, 3.6, (0.3, 0.6)), AsDrawn(2.4)))
    matched = {1: _rig(1, (fix, array)), 2: _rig(2, ())}
    entries, objects, _notes = stimulus_rows([{"trial_id": 1}, {"trial_id": 2}, {"trial_id": 3}], matched)
    assert [row["trial_id"] for row in entries] == [1, 1]
    assert entries[0]["size_deg"] == 0.3 and entries[0]["light_xy"] == [0.3, 0.6]
    assert math.isnan(entries[1]["size_deg"]) and len(entries[1]["light_xy"]) == 2
    assert all(math.isnan(value) for value in entries[1]["light_xy"])
    assert [row["window_deg"] for row in objects][0] == 3.6 and math.isnan(objects[1]["window_deg"])
    assert [row["size_deg"] for row in objects] == [2.4, 2.4]
    assert objects[0]["light_xy"] == [0.3, 0.6]
    assert all(math.isnan(value) for value in objects[1]["light_xy"]) and len(objects[1]["light_xy"]) == 2


def test_a_file_no_entry_carries_them_in_has_todays_rows():
    """A record written before the console build: no row gains a key."""
    from wl_xpreproc.nwb.stimuli import stimulus_rows

    array = _stimulus("search", at=Place(0.0, 0.0, 0.0, None), objects=(Place(8.0, 0.0, 8.0, 0.0),))
    per_eye = _stimulus("dot", eye_objects=(("left", (Place(2.0, 0.0, 2.0, 0.0),)),))
    entries, objects, _notes = stimulus_rows([{"trial_id": 1}], {1: _rig(1, (_stimulus("fix"), array, per_eye))})
    assert {key for row in entries for key in row} == {
        "trial_id", "entry", "stimulus", "kind", "frame", "off", "changed", "drawn", "unresolved", "x_deg", "y_deg",
        "eccentricity_deg", "polar_deg", "target", "n_objects", "left", "right"}
    assert {key for row in objects for key in row} == {
        "trial_id", "entry", "eye", "object", "x_deg", "y_deg", "eccentricity_deg", "polar_deg"}
    assert len(objects) == 2


def test_a_per_eye_arrays_objects_carry_their_sizes_in_their_rows():
    """Two objects in each eye, every value different: each row holds its own
    object's size, window and light, by (eye, object)."""
    from wl_xpreproc.events.rigtrials import AsDrawn
    from wl_xpreproc.nwb.stimuli import stimulus_rows

    left = (Place(2.0, 0.0, 2.0, 0.0), Place(3.0, 0.0, 3.0, 0.0))
    right = (Place(-2.0, 0.0, 2.0, 180.0), Place(-3.0, 0.0, 3.0, 180.0))
    per_eye = _stimulus("dot", at=Place(), eye_objects=(("left", left), ("right", right)),
                        eye_objects_as_drawn=(
                            ("left", (AsDrawn(1.0, 1.5, (0.1, 0.2)), AsDrawn(1.1, 1.6, (0.11, 0.21)))),
                            ("right", (AsDrawn(2.0, 2.5, (0.3, 0.4)), AsDrawn(2.1, 2.6, (0.31, 0.41))))),
                        carries=frozenset({"size_deg", "window_deg", "light_xy"}))
    _entries, objects, _notes = stimulus_rows([{"trial_id": 1}], {1: _rig(1, (per_eye,))})
    assert {(row["eye"], row["object"]): (row["x_deg"], row["size_deg"], row["window_deg"], row["light_xy"])
            for row in objects} == {
        ("left", 0): (2.0, 1.0, 1.5, [0.1, 0.2]), ("left", 1): (3.0, 1.1, 1.6, [0.11, 0.21]),
        ("right", 0): (-2.0, 2.0, 2.5, [0.3, 0.4]), ("right", 1): (-3.0, 2.1, 2.6, [0.31, 0.41])}


def test_found_by_odd_place_and_drawn_are_columns_only_when_carried():
    """XC-543: an array's found_by and odd_place, and each object's drawn,
    where some entry carries them; -1 and '' on a line from before. A target
    of an array found by none is -1, odd_place its declared place."""
    from wl_xpreproc.events.rigtrials import AsDrawn
    from wl_xpreproc.nwb.stimuli import stimulus_rows

    places = (Place(8.0, 0.0, 8.0, 0.0), Place(-8.0, 0.0, 8.0, 180.0))
    catch = _stimulus("search", at=Place(0.0, 0.0, 0.0, None), target=None, objects=places, found_by="none",
                      odd_place=1, objects_as_drawn=(AsDrawn(drawn=True), AsDrawn(drawn=False)),
                      carries=frozenset({"found_by", "odd_place", "object_drawn"}))
    older = _stimulus("search", at=Place(0.0, 0.0, 0.0, None), target=0, objects=places[:1])
    entries, objects, _ = stimulus_rows([{"trial_id": 1}, {"trial_id": 2}], {1: _rig(1, (catch,)), 2: _rig(2, (older,))})
    assert [(row["found_by"], row["odd_place"], row["target"]) for row in entries] == [("none", 1, -1), ("", -1, 0)]
    assert [row["drawn"] for row in objects] == [1, 0, -1]
    assert [row["drawn"] for row in entries] == [1, 1]


def test_an_older_record_has_no_found_by_odd_place_or_object_drawn():
    from wl_xpreproc.nwb.stimuli import stimulus_rows

    array = _stimulus("search", at=Place(0.0, 0.0, 0.0, None), target=0, objects=(Place(8.0, 0.0, 8.0, 0.0),))
    entries, objects, _ = stimulus_rows([{"trial_id": 1}], {1: _rig(1, (array,))})
    assert not {"found_by", "odd_place"} & set(entries[0]) and entries[0]["drawn"] == 1
    assert "drawn" not in objects[0]


def test_the_revisions_descriptions_say_what_wl_xcon_means():
    """The final review's I1 and its re-graded minors: `look` is the odd one
    out by its look (wl-xcon `task.py`'s FOUND_BY), a task names its own
    special kinds, a frozen trial steps nothing, and an object's -1 also
    means a look with no value."""
    from wl_xpreproc.nwb.rig_record import TABLES
    from wl_xpreproc.nwb.trial_record import COLUMNS

    stimuli = dict(TABLES["stimuli"][1])
    assert "odd one out" in stimuli["found_by"] and "gaze" not in stimuli["found_by"]
    assert "names it" in stimuli["found_by"]
    assert "as its task names them" in COLUMNS["trial_kind"]
    assert "frozen" in COLUMNS["stepped"]
    objects = dict(TABLES["stimulus_objects"][1])
    assert "no value" in objects["drawn"] and "no value" in stimuli["odd_place"]


def test_the_light_is_a_column_only_when_carried():
    """XC-562: each entry's and object's light as drawn, [X, Y, Z] in cd/m2,
    NaN where null; absent where nothing of the file carries it, a console
    record from before it keeping its columns."""
    from wl_xpreproc.events.rigtrials import AsDrawn
    from wl_xpreproc.nwb.stimuli import stimulus_rows

    places = (Place(8.0, 0.0, 8.0, 0.0), Place(-8.0, 0.0, 8.0, 180.0))
    lit = _stimulus("search", at=Place(0.0, 0.0, 0.0, None), target=0, objects=places,
                    objects_as_drawn=(AsDrawn(light_xy=(0.3, 0.6), light_xyz_cd_m2=(5.0, 10.0, 1.5)), AsDrawn()),
                    carries=frozenset({"light_xy", "light_xyz_cd_m2"}))
    entries, objects, _ = stimulus_rows([{"trial_id": 1}], {1: _rig(1, (lit,))})
    assert all(math.isnan(value) for value in entries[0]["light_xyz_cd_m2"]) and len(entries[0]["light_xyz_cd_m2"]) == 3
    assert objects[0]["light_xyz_cd_m2"] == [5.0, 10.0, 1.5]
    assert all(math.isnan(value) for value in objects[1]["light_xyz_cd_m2"])
    before = _stimulus("search", at=Place(0.0, 0.0, 0.0, None), target=0, objects=places[:1],
                       objects_as_drawn=(AsDrawn(light_xy=(0.3, 0.6)),), carries=frozenset({"light_xy"}))
    entries, objects, _ = stimulus_rows([{"trial_id": 1}], {1: _rig(1, (before,))})
    assert "light_xy" in objects[0] and "light_xyz_cd_m2" not in objects[0] and "light_xyz_cd_m2" not in entries[0]


def test_the_colour_texts_name_the_light_as_drawn():
    """XC-562: the light is published, so no text tells a reader to compute it
    from a color's xyz, true only at saturation 1; the ring wl-xcon does not
    record yet (its XC-565) is named."""
    from wl_xpreproc.nwb.rig_record import TABLES
    from wl_xpreproc.nwb.run_record import RUN_COLUMNS
    from wl_xpreproc.nwb.trial_record import COLUMNS

    texts = [text for _name, (_d, columns) in TABLES.items() for _c, text in columns]
    texts += list(COLUMNS.values()) + [text for _c, text in RUN_COLUMNS.values()]
    # The old guidance is gone; the rule a file without the column needs is
    # named with where it holds (the final review's minor 3, re-graded).
    assert not any("a look's light is its color's xyz times its fraction" in text for text in texts)
    assert "light_xyz_cd_m2" in COLUMNS["color_realized"] and "light_xyz_cd_m2" in RUN_COLUMNS["color_sets"][1]
    # wl-xcon's XC-565 (its main 02ad4b34): since 2026-12-01 a ring or a bar in a color set's light writes its
    # light, so the null case holds only for a recording made before it.
    texts = [text for table in ("stimuli", "stimulus_objects") for name, text in TABLES[table][1]
             if name in ("light_xy", "light_xyz_cd_m2")]
    assert len(texts) == 4
    assert all("a ring or a bar drawn in a color set's light before wl-xcon's XC-565 (2026-12-01)" in text
               for text in texts)
    assert not any("does not record yet" in text for text in texts)


def test_the_light_texts_say_what_wl_xcon_means():
    """The light reader's final review: Y is CIE luminance, not the macaque
    luminance a color set holds (wl-xcon's amendment for XC-562); the null
    cases are wl-xcon's; light_xy's unreadable-light case holds since XC-562;
    a file without the column keeps the rule to compute it."""
    from wl_xpreproc.nwb.rig_record import TABLES
    from wl_xpreproc.nwb.run_record import RUN_COLUMNS
    from wl_xpreproc.nwb.trial_record import COLUMNS

    for table in ("stimuli", "stimulus_objects"):
        texts = dict(TABLES[table][1])
        light = texts["light_xyz_cd_m2"]
        assert "CIE luminance" in light and "macaque_row" in light and "D65" in light and "Y is its luminance" not in light
        assert "no calibration" in light and "luminance or saturation" in light and "gamut" in light
        assert "since wl-xcon's XC-562" in texts["light_xy"]
    for text in (COLUMNS["color_realized"], RUN_COLUMNS["color_sets"][1]):
        assert "where the stimuli tables carry it" in text and "macaque_row" in text
