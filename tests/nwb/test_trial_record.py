"""What the rig's record says of each trial beyond its condition and settings,
as trials-table columns (design spec `2026-11-07-rig-record-fields-design.md`
section 3)."""

from __future__ import annotations

import math

from wl_xpreproc.events.rigtrials import Planned, RigRecord, RigTrial


def _rig(number, index, run=0, **fields):
    return RigTrial(number=number, index=index, outcome="correct", block="main", condition="c", params={}, run=run,
                    **fields, carries=frozenset(fields))


def _trials(*numbers):
    return [{"trial_id": number} for number in numbers]


def test_a_column_is_written_only_where_some_line_carries_its_field():
    """A record from before wl-xcon's engine build C2a gains its fluid alone,
    the one such field its lines carried (the final review's I2), beside the
    rig's own outcome, which every line gives (XC-543's reader, the
    requester's choice of 2026-11-29); a trial with no line has -1, '' or NaN."""
    from wl_xpreproc.nwb.trial_record import record_columns

    assert record_columns(_trials(1, 2), {1: _rig(1, 0)}, {}) == ({"rig_outcome": ["correct", ""]}, [])
    columns, notes = record_columns(_trials(1, 2), {1: _rig(1, 0, fluid_ml=0.0)}, {})
    assert sorted(columns) == ["fluid_ml", "rig_outcome"] and columns["fluid_ml"][0] == 0.0 and notes == []
    matched = {1: _rig(1, 0, counting="spent", shown=False, aids=("drumming", "clear"), fluid_ml=0.1)}
    columns, notes = record_columns(_trials(1, 2), matched, {})
    assert sorted(columns) == ["aids", "counting", "fluid_ml", "rig_outcome", "shown"]
    assert (columns["counting"], columns["shown"], columns["aids"]) == (["spent", ""], [0, -1], ["clear,drumming", ""])
    assert columns["fluid_ml"][0] == 0.1 and math.isnan(columns["fluid_ml"][1])
    assert notes == []


def test_a_repeat_names_the_trial_it_shows_again_by_its_trial_id():
    """Section 2's ruling: the rig names it by its index in the run; the
    column gives that trial's trial_id. One its run's lines do not name is
    -1, and the notes say so."""
    from wl_xpreproc.nwb.trial_record import places, record_columns

    lines = [_rig(11, 0, run=1), _rig(12, 1, run=1, repeat_of=0), _rig(13, 2, run=1, repeat_of=9),
             _rig(14, 0, run=2, repeat_of=None)]
    record = RigRecord(trials=tuple(lines), problems=())
    columns, notes = record_columns(_trials(11, 12, 13, 14), {line.number: line for line in lines}, places(record))
    assert columns["repeat_of"] == [-1, 11, -1, -1]
    assert notes == ["1 trial(s) show again a trial no line of their run names, so their repeat_of is -1 (trial 13)"]


def test_the_planned_place_is_six_columns_where_a_designed_block_ran():
    """Written only when some trial's planned place is not null: a
    sequence-balanced block's cycle, position and lead-in, a priming block's
    run, switch and value."""
    from wl_xpreproc.nwb.trial_record import record_columns

    plain = {1: _rig(1, 0, planned=None)}
    assert "planned_cycle" not in record_columns(_trials(1), plain, {})[0]
    matched = {1: _rig(1, 0, planned=Planned(cycle=0, position=0, lead_in=True)),
               2: _rig(2, 1, planned=Planned(run=3, switch=False, value=270.0)), 3: _rig(3, 2, planned=None)}
    columns, _notes = record_columns(_trials(1, 2, 3), matched, {})
    assert columns["planned_cycle"] == [0, -1, -1] and columns["planned_position"] == [0, -1, -1]
    assert columns["planned_lead_in"] == [1, -1, -1]
    assert (columns["planned_run"], columns["planned_switch"], columns["planned_value"]) == (
        [-1, 3, -1], [-1, 0, -1], ["", "270.0", ""])


def test_lists_are_sorted_and_comma_joined_and_draws_are_json_text():
    from wl_xpreproc.nwb.trial_record import record_columns

    matched = {1: _rig(1, 0, overridden=("b", "a"), live=("hold", "contrast"), eased=(),
                       drawn={"jitter": 7, "hold": "task"}, structure="default", previous=None, drumming=None)}
    columns, _notes = record_columns(_trials(1), matched, {})
    assert (columns["overridden"], columns["live"], columns["eased"]) == (["a,b"], ["contrast,hold"], [""])
    assert columns["drawn"] == ['{"hold": "task", "jitter": 7}']
    assert (columns["structure"], columns["previous"], columns["drumming"]) == (["default"], [""], [""])


def test_an_empty_draw_is_published_as_its_description_says():
    """A line since C3 that drew nothing carries `drawn: {}`: published as
    '{}', apart from '' for a trial whose line does not say (the final
    review's M1)."""
    from wl_xpreproc.nwb.trial_record import COLUMNS, record_columns

    columns, _notes = record_columns(_trials(1, 2), {1: _rig(1, 0, drawn={})}, {})
    assert columns["drawn"] == ["{}", ""]
    assert "'{}'" in COLUMNS["drawn"] and "''" in COLUMNS["drawn"]


def test_the_drawn_column_names_every_source_the_rig_writes():
    """Beside task, block, condition and a live change's id, the pop-out
    search's pool of pairings and a block's staircase (agreed with wl-xcon
    on 2026-11-07)."""
    from wl_xpreproc.nwb.trial_record import COLUMNS

    assert all(source in COLUMNS["drawn"] for source in ("task", "block", "condition", "pool", "staircase", "full", "form"))


def test_a_new_luminances_color_realization_is_published_as_json():
    from wl_xpreproc.nwb.trial_record import COLUMNS, record_columns

    matched = {1: _rig(1, 0, color_realized=None), 2: _rig(2, 1, color_realized={"isohue": [{"luminance_cd_m2": 12.0}]})}
    columns, _notes = record_columns(_trials(1, 2, 3), matched, {})
    assert columns["color_realized"] == ["", '{"isohue": [{"luminance_cd_m2": 12.0}]}', ""]
    assert "light as drawn, at any saturation, is its" in COLUMNS["color_realized"] and "an earlier trial's" in COLUMNS["color_realized"]
    assert all(word in COLUMNS["color_realized"] for word in ("light_xyz_cd_m2", "light_xy", "macaque_row"))


def test_the_training_switch_is_a_column_where_lines_carry_it():
    from wl_xpreproc.nwb.trial_record import COLUMNS, record_columns

    matched = {1: _rig(1, 0, shaping="on"), 2: _rig(2, 1, shaping="full")}
    columns, _notes = record_columns(_trials(1, 2, 3), matched, {})
    assert columns["shaping"] == ["on", "full", ""]
    assert "shaping" not in record_columns(_trials(1), {1: _rig(1, 0)}, {})[0]
    assert all(word in COLUMNS["shaping"] for word in ('on', 'frozen', 'full'))


def test_kind_stepped_and_the_rigs_outcome_are_columns():
    """XC-543: a line's kind and whether it stepped, where some line carries
    them; and the rig's own word for the outcome beside the coded one, where
    any trial has a line (the requester's choice of 2026-11-29)."""
    from wl_xpreproc.nwb.trial_record import record_columns

    revised = RigTrial(number=1, index=0, outcome="correct_reject", block="main", condition="c", params={}, run=0,
                       trial_kind="target_absent", stepped=False, carries=frozenset({"trial_kind", "stepped"}))
    matched = {1: revised, 2: _rig(2, 1)}
    columns, notes = record_columns(_trials(1, 2, 3), matched, {})
    assert columns["trial_kind"] == ["target_absent", "", ""]
    assert columns["stepped"] == [0, -1, -1]
    assert columns["rig_outcome"] == ["correct_reject", "correct", ""]
    assert notes == []


def test_only_the_rigs_outcome_is_new_on_an_older_record():
    from wl_xpreproc.nwb.trial_record import record_columns

    columns, _ = record_columns(_trials(1, 2), {1: _rig(1, 0)}, {})
    assert columns == {"rig_outcome": ["correct", ""]}
    assert record_columns(_trials(1), {}, {}) == ({}, [])
