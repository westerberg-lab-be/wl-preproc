"""wl-xcon's training records as it writes them today: `xcon/parameter_changes.jsonl`
and `xcon/controls.jsonl` (design spec
`2026-10-18-training-records-and-backup-clock-design.md` section 3.1, amendment 2)."""

from __future__ import annotations

import json

MEMBER = {"kind": "member", "name": "J. W.", "account": "acct-1", "issuer": "https://wl.works", "token_id": "tok-1"}
BOX = {"kind": "box", "name": "rig-a"}


def _record(tmp_path, changes=None, controls=None):
    (tmp_path / "xcon").mkdir()
    for name, lines in (("parameter_changes.jsonl", changes), ("controls.jsonl", controls)):
        if lines is not None:
            (tmp_path / "xcon" / name).write_text("".join(line + "\n" for line in lines), encoding="utf-8")
    return tmp_path


def _change(name="reward_ml", was=0.2, now=0.25, **fields):
    return json.dumps({"sequence": 1, "name": name, "was": was, "now": now, "by": MEMBER, "run": 0,
                       "event_code": 4130, **fields}, sort_keys=True)


def _control(kind="pause", **fields):
    return json.dumps({"kind": kind, "by": BOX, "at": 1773478800.25, "at_local": "2027-03-14T10:00:00.250000+01:00",
                       "trial_index": 3, "event_code": 4131, "run": 0, **fields}, sort_keys=True)


def test_every_change_is_kept_as_written(tmp_path):
    """Its line as written, not as JSON would write it again; its values as
    JSON text; its actor as `core.AcceptedWarning` holds one."""
    from wl_xpreproc.events.rigrecords import read_rig_records

    line = _change(was=[1, 2.5], now={"x": None, "y": "ten"}).replace('": ', '":')
    (change,) = read_rig_records(_record(tmp_path, changes=[line])).changes
    assert (change.line, change.sequence, change.name, change.run_index, change.event_code, change.coded) == (
        1, 1, "reward_ml", 0, 4130, True)
    assert (json.loads(change.was), json.loads(change.now)) == ([1, 2.5], {"x": None, "y": "ten"})
    assert (change.by_kind, change.by_name, change.by_account, change.by_issuer, change.by_token_id) == (
        "member", "J. W.", "acct-1", "https://wl.works", "tok-1")
    assert change.row == line


def test_every_control_is_kept_with_its_own_fields_as_its_detail(tmp_path):
    """`detail` is what the row carries beyond a control's common fields: a
    manual reward's mL, a mark's frame and number."""
    from wl_xpreproc.events.rigrecords import read_rig_records

    line = _control("reward", event_code=4134, ml=0.1, entry="reward_ml", where="paused before trial 3")
    (control,) = read_rig_records(_record(tmp_path, controls=[line])).controls
    assert (control.line, control.kind, control.at, control.at_local, control.trial_index, control.run_index,
            control.event_code, control.coded) == (1, "reward", 1773478800.25, "2027-03-14T10:00:00.250000+01:00",
                                                    3, 0, 4134, True)
    assert json.loads(control.detail) == {"ml": 0.1, "entry": "reward_ml", "where": "paused before trial 3"}
    assert (control.by_kind, control.by_name, control.by_account) == ("box", "rig-a", None)
    assert control.row == line


def test_a_row_that_strobed_nothing_says_so_and_one_written_before_the_field_does_not_say(tmp_path):
    """Amendment 2: `null` is a row whose act strobed nothing; a row without
    the key was written before wl-xcon carried it, and is unknown, never
    null. A value that is not a code says nothing either."""
    from wl_xpreproc.events.rigrecords import read_rig_records

    lines = [_control("note", event_code=None),
             json.dumps({k: v for k, v in json.loads(_control()).items() if k != "event_code"}),
             _control(event_code="4131"), _control(event_code=0), _control(event_code=70000)]
    controls = read_rig_records(_record(tmp_path, controls=lines)).controls
    assert [(control.event_code, control.coded) for control in controls] == [
        (None, True), (None, False), (None, False), (None, False), (None, False)]


def test_a_control_by_nobody_has_no_actor(tmp_path):
    """wl-xcon writes `by: null` for a control nobody sent: a mark, a
    scheduled stop firing."""
    from wl_xpreproc.events.rigrecords import read_rig_records

    (control,) = read_rig_records(_record(tmp_path, controls=[_control("mark", by=None)])).controls
    assert (control.by_kind, control.by_name, control.by_account, control.by_issuer, control.by_token_id) == (
        None, None, None, None, None)


def test_an_unreadable_line_is_named_by_file_and_line_and_left_out(tmp_path):
    from wl_xpreproc.events.rigrecords import read_rig_records

    records = read_rig_records(_record(
        tmp_path, changes=[_change(), "{not json", json.dumps({"was": 1}), "", _change(name="seed")],
        controls=["[1, 2]", _control(), json.dumps({"kind": ""})]))
    assert [change.line for change in records.changes] == [1, 5]
    assert [control.line for control in records.controls] == [2]
    assert records.problems == (
        "parameter_changes.jsonl line 2: not JSON",
        "parameter_changes.jsonl line 3: not a change naming its setting",
        "controls.jsonl line 1: not a control naming its kind",
        "controls.jsonl line 3: not a control naming its kind",
    )


def test_a_line_torn_by_a_killed_process_is_named_and_the_rows_before_it_kept(tmp_path):
    """The plan's Review Focus 3: a process killed while appending leaves
    half a last line and no newline."""
    from wl_xpreproc.events.rigrecords import read_rig_records

    (tmp_path / "xcon").mkdir()
    (tmp_path / "xcon" / "parameter_changes.jsonl").write_text(
        _change() + "\n" + _change(name="seed") + "\n" + '{"sequence": 3, "na', encoding="utf-8")
    records = read_rig_records(tmp_path)
    assert [change.line for change in records.changes] == [1, 2]
    assert records.problems == ("parameter_changes.jsonl line 3: not JSON",)


def test_a_value_that_is_not_what_its_field_holds_is_read_as_none(tmp_path):
    """As `events/rigsession.py` reads one: a number that is not finite, a
    count that is not a whole number, read as none rather than failing the
    session's event stage on every pass."""
    from wl_xpreproc.events.rigrecords import read_rig_records

    records = read_rig_records(_record(
        tmp_path, changes=[_change(sequence="7", run="0")],
        controls=[_control(at=float("nan"), trial_index=2.5, run=True, at_local=5)]))
    (change,), (control,) = records.changes, records.controls
    assert (change.sequence, change.run_index) == (None, None)
    assert (control.at, control.trial_index, control.run_index, control.at_local) == (None, None, None, "5")
    assert records.problems == ()


def test_a_session_without_either_file_has_no_records_and_no_problem(tmp_path):
    from wl_xpreproc.events.rigrecords import RigRecords, read_rig_records

    assert read_rig_records(_record(tmp_path)) == RigRecords(changes=(), controls=(), problems=())


def test_since_c3_a_change_line_names_its_kind_its_act_and_its_instant(tmp_path):
    """Design spec `2026-11-07-rig-record-fields-design.md` section 7: read
    from the stored line, so no column is added; a line written before C3
    is a person's value with no act id."""
    import json

    from wl_xpreproc.events.rigrecords import ChangeFields, acts, change_fields, read_rig_records

    rows = [{"name": "contrast", "was": 0.5, "now": 0.4, "event_code": 4130},
            {"name": "contrast", "was": 0.4, "now": 0.5, "kind": "set", "change": 3, "at": 1773478800.5,
             "trial_number": 12, "meaning": {"went": "harder", "step": 0.1}, "event_code": 4130},
            {"name": "hold", "was": None, "now": None, "kind": "hand_back", "change": 4, "to": "draw",
             "event_code": 4130},
            {"name": "owed", "was": 2, "now": 0, "kind": "clear", "change": 5, "event_code": None,
             "at": 1773478801.0}]
    (tmp_path / "xcon").mkdir()
    (tmp_path / "xcon" / "parameter_changes.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
    records = read_rig_records(tmp_path)
    assert [change.at for change in records.changes] == [None, 1773478800.5, None, 1773478801.0]
    fields, problems = change_fields([change.row for change in records.changes])
    assert fields[0] == ChangeFields("set", None, None, None, None, None, None, None, None, False)
    assert (fields[1].change, fields[1].trial_number, fields[1].went, fields[1].step) == (3, 12, "harder", 0.1)
    assert (fields[2].kind, fields[2].to, fields[3].kind, fields[3].strobed_nothing) == ("hand_back", "draw",
                                                                                       "clear", True)
    assert problems == [] and acts(fields) == 3


def test_a_clear_and_a_switch_keep_their_own_fields_as_the_rows_detail():
    """wl-xcon's change row carries a kind's own fields as given
    (`wl_xcon/record.py`'s change row, read at engine-c3 `7ea7913`): a
    clear's and a switch's are its control row's, so the change log keeps
    them once wl-xcon stops writing them to `controls.jsonl` too (its
    XC-442); a row with none of its own, as every row before C3, keeps an
    empty object (the final review's I1)."""
    import json

    from wl_xpreproc.events.rigrecords import change_fields

    common = {"by": None, "at": 1773478801.0, "at_local": "2026-03-14T10:00:01+01:00", "trial_number": 7,
              "run": 0, "meaning": None, "offered": [], "odds": None, "event_code": None}
    rows = [{"name": "contrast", "was": 0.5, "now": 0.4, "event_code": 4130, "sequence": 1},
            {**common, "change": 2, "kind": "clear", "name": "owed", "was": 2, "now": 0, "condition": "c-50",
             "block": "easy", "rest": True, "cleared": 2},
            {**common, "change": 3, "kind": "drum", "name": "drumming", "was": None, "now": "block",
             "scope": "block"},
            {**common, "change": 4, "kind": "hand_back", "name": "hold", "was": 0.3, "now": None, "to": "draw",
             "event_code": 4130, "sequence": 2}]
    fields, problems = change_fields([json.dumps(row) for row in rows])
    assert [json.loads(field.detail) for field in fields] == [
        {}, {"block": "easy", "cleared": 2, "condition": "c-50", "rest": True}, {"scope": "block"}, {"to": "draw"}]
    assert fields[1].detail == json.dumps({"block": "easy", "cleared": 2, "condition": "c-50", "rest": True},
                                          sort_keys=True)
    assert problems == []


def test_an_appearance_in_a_change_is_kept_as_its_sorted_json_text(tmp_path):
    """wl-xcon's appearance ask (design spec
    `2026-11-07-rig-record-fields-design.md` section 9): a change of
    appearance's `was` and `now` are the objects' text, keys sorted, a
    setting it refers to kept as its reference."""
    import json

    from wl_xpreproc.events.rigrecords import read_rig_records

    disc = {"class": "Disc", "fields": {"size": 1.0, "color": {"class": "P", "fields": {"name": "lum"}}}}
    row = {"name": "target_appearance", "was": disc, "now": {**disc, "class": "Square"}, "event_code": 4130}
    (tmp_path / "xcon").mkdir()
    (tmp_path / "xcon" / "parameter_changes.jsonl").write_text(json.dumps(row) + "\n")
    (change,) = read_rig_records(tmp_path).changes
    assert change.was == json.dumps(disc, sort_keys=True)
    assert json.loads(change.now)["class"] == "Square"


def test_a_change_field_it_cannot_read_is_none_and_said_once():
    import json

    from wl_xpreproc.events.rigrecords import change_fields

    fields, problems = change_fields([json.dumps({"name": "a", "change": "3", "meaning": {"step": "big"}})])
    assert (fields[0].change, fields[0].step, fields[0].kind) == (None, None, "set")
    assert problems == ["1 change row: `change` is not a whole number or null, so it is read as none",
                        "1 change row: `meaning.step` is not a finite number or null, so it is read as none"]


def test_a_kind_it_cannot_read_or_does_not_know_is_published_as_read_and_counted_nowhere():
    """A row with no `kind` was written before C3 and is a set; a `kind` of
    the wrong type is read as none, published as '', and not counted, as its
    note says; a kind no build of wl-xcon writes is published as written,
    not counted, and said once (the rig record fields' final review, M2)."""
    import json

    from wl_xpreproc.events.rigrecords import acts, change_fields

    rows = [{"name": "a"}, {"name": "b", "kind": 5, "change": 2}, {"name": "c", "kind": "ease", "change": 3},
            {"name": "d", "kind": "ease", "change": 4}]
    fields, problems = change_fields([json.dumps(row) for row in rows])
    assert [field.kind for field in fields] == ["set", "", "ease", "ease"]
    assert acts(fields) == 1
    assert problems == [
        "1 change row: `kind` is not text or null, so it is read as none",
        "2 change rows: `kind` is 'ease', which no build of wl-xcon this reader knows writes, so it is published "
        "as written and not counted as a person's act"]


def test_the_pop_out_searchs_suggestions_and_declines_are_known_and_counted_nowhere():
    """wl-xcon's pop-out search (agreed 2026-11-07; its
    `docs/pending-wl-preproc-amendments.md` at `35a3d18`): the rig's
    suggestion of a move and a person's declining it are change rows of two
    kinds after `training`, unstrobed. Neither is a person's act on a
    setting, so neither is counted, and neither is an unknown kind; each
    keeps its own fields as its detail."""
    import json

    from wl_xpreproc.events.rigrecords import acts, change_fields

    # As wl-xcon's `taskd.py` writes them (`_logged`, read at `389a0e7`): named
    # "block", was and now the stages, the suggestion by nobody.
    common = {"at": 1773478801.0, "at_local": "2026-03-14T10:00:01+01:00", "trial_number": 9, "run": 0,
              "meaning": None, "offered": [], "odds": None, "event_code": None}
    rows = [{"name": "contrast", "kind": "set", "change": 1, "event_code": 4130, "sequence": 1},
            {**common, "change": 2, "kind": "suggested", "name": "block", "was": "Alone", "now": "Fade-in",
             "by": None, "move": "up", "block": "Alone", "bar": {"correct": 8, "of": 10}, "at_hardest": False},
            {**common, "change": 3, "kind": "declined", "name": "block", "was": "Alone", "now": "Alone",
             "by": {"kind": "member", "name": "jw"}, "suggestion": 2}]
    fields, problems = change_fields([json.dumps(row) for row in rows])
    assert [field.kind for field in fields] == ["set", "suggested", "declined"]
    assert problems == [] and acts(fields) == 1
    assert json.loads(fields[1].detail) == {"at_hardest": False, "bar": {"correct": 8, "of": 10}, "block": "Alone",
                                            "move": "up"}
    assert json.loads(fields[2].detail) == {"suggestion": 2}


def test_a_confirming_move_keeps_the_suggestion_it_answers(tmp_path):
    """A person's confirmation of the rig's suggestion is the next_block or
    back_block control it was before, its detail naming the suggestion it
    answers (the pop-out search, agreed with wl-xcon on 2026-11-07): kept,
    with the move's own fields, in the control's detail."""
    import json

    from wl_xpreproc.events.rigrecords import read_rig_records

    row = {"kind": "next_block", "by": {"kind": "member", "name": "jw"}, "at": 1773478801.0, "at_local": "x",
           "trial_index": 4, "event_code": None, "run": 0, "block": "Alone", "to": "Fade-in", "dropped": None,
           "suggestion": 7}
    (tmp_path / "xcon").mkdir()
    (tmp_path / "xcon" / "controls.jsonl").write_text(json.dumps(row) + "\n")
    (control,) = read_rig_records(tmp_path).controls
    assert json.loads(control.detail) == {"block": "Alone", "dropped": None, "suggestion": 7, "to": "Fade-in"}


def test_a_change_that_widens_the_pool_keeps_the_suggestion_it_answers():
    """wl-xcon's answer of 2026-11-14: the change that applies a pool adding a
    pairing names the standing widening it confirms; a re-offered suggestion
    names the one it remakes. Both stay in the row's detail."""
    import json

    from wl_xpreproc.events.rigrecords import acts, change_fields

    rows = [{"name": "pool", "kind": "set", "change": 9, "was": ["a"], "now": ["a", "b"], "event_code": 4130,
             "sequence": 3, "suggestion": 4},
            {"name": "block", "kind": "suggested", "change": 10, "was": "Fade-in", "now": "Fade-in", "by": None,
             "event_code": None, "move": "widen", "block": "Fade-in", "bar": {"correct": 8, "of": 10},
             "at_hardest": True, "remakes": 5}]
    fields, problems = change_fields([json.dumps(row) for row in rows])
    assert json.loads(fields[0].detail) == {"suggestion": 4}
    assert json.loads(fields[1].detail)["remakes"] == 5
    assert problems == [] and acts(fields) == 1


def test_the_console_settings_kinds_are_known():
    """wl-xcon's `form`, `shaping` and `withdrawn` (its `record.KINDS` at `293a66e1`): a form is a person's act, a
    shaping row is not, a withdrawal changes nothing, and its stager is published by kind only (D2)."""
    from wl_xpreproc.events.rigrecords import acts, change_fields

    common = {"at": 1773478801.0, "at_local": "2026-03-14T10:00:01+01:00", "run": 0, "by": MEMBER}
    staged_by = {"kind": "member", "name": "Ada Staged", "account": "ada@lab"}
    rows = [{**common, "change": 9, "kind": "form", "name": "search_size", "was": None,
             "now": {"class": "Scaled", "fields": {"factor": 0.3}}, "shape": "scaled", "event_code": 4130,
             "sequence": 1},
            {**common, "change": 10, "kind": "shaping", "name": "shaping", "was": "on", "now": "full",
             "event_code": None},
            *({**common, "change": 12, "kind": "withdrawn", "name": name, "was": 0.5, "now": 0.5, "event_code": None,
               "cid": "c-9f3a2b7e41", "withdrawn": {"kind": "set", "now": 0.8}, "staged_by": staged_by}
              for name in ("a", "b"))]
    fields, problems = change_fields([json.dumps(row) for row in rows])
    assert [field.kind for field in fields] == ["form", "shaping", "withdrawn", "withdrawn"]
    assert problems == []
    assert acts(fields) == 1
    assert fields[0].detail == '{"shape": "scaled"}'
    assert fields[2].detail == json.dumps({"cid": "c-9f3a2b7e41", "withdrawn": {"kind": "set", "now": 0.8}},
                                          sort_keys=True)
    assert all("Ada" not in field.detail and "ada@lab" not in field.detail for field in fields)
    assert [field.staged_by_kind for field in fields] == [None, None, "member", "member"]
    assert [field.strobed_nothing for field in fields] == [False, True, True, True]


def test_a_revert_of_the_switch_is_a_shaping_row_with_its_moment():
    from wl_xpreproc.events.rigrecords import acts, change_fields

    fields, problems = change_fields([json.dumps({"change": 11, "kind": "shaping", "name": "shaping", "moment": 0,
                                                  "was": "full", "now": "on", "event_code": None})])
    assert (fields[0].kind, fields[0].moment, acts(fields), problems) == ("shaping", 0, 0, [])


def test_a_staged_by_it_cannot_read_is_none_and_said_once():
    from wl_xpreproc.events.rigrecords import change_fields

    rows = [{"name": "a", "kind": "withdrawn", "staged_by": "Ada"}, {"name": "b", "kind": "withdrawn",
                                                                      "staged_by": "Ada"}]
    fields, problems = change_fields([json.dumps(row) for row in rows])
    assert [field.staged_by_kind for field in fields] == [None, None]
    assert problems == ["2 change rows: `staged_by` is not an object or null, so it is read as none"]
    assert all("Ada" not in field.detail for field in fields)


def test_a_form_is_counted_as_an_act_wherever_the_count_is_described():
    from wl_xpreproc.contracts.nwb_description import TrainingRecords
    from wl_xpreproc.contracts.protocol import ListedTrainingRecords

    assert "a form" in TrainingRecords.__doc__ and "a form" in ListedTrainingRecords.__doc__


_STAGED = {"kind": "member", "name": "Ada Staged", "account": "ada@lab"}


def test_an_unknown_kinds_actor_field_is_published_by_kind_only_in_a_change():
    """The no-names rule does not wait for each actor-bearing field to be named: any mapping value carrying a
    `name` or an `account`, in any kind's detail and at any depth, is reduced to `{"kind": ...}` (the final
    review's I2)."""
    from wl_xpreproc.events.rigrecords import change_fields

    rows = [{"name": "a", "kind": "mystery", "by2": _STAGED, "keep": {"x": 1}},
            {"name": "b", "kind": "form", "nested": {"deeper": [{"who": {"name": "Ada Staged"}}, _STAGED]}},
            {"name": "c", "kind": "mystery", "by2": {"account": "ada@lab"}}]
    fields, _ = change_fields([json.dumps(row) for row in rows])
    assert json.loads(fields[0].detail) == {"by2": {"kind": "member"}, "keep": {"x": 1}}
    assert json.loads(fields[1].detail) == {"nested": {"deeper": [{"who": {"kind": None}}, {"kind": "member"}]}}
    assert json.loads(fields[2].detail) == {"by2": {"kind": None}}
    assert all("Ada" not in field.detail and "ada@lab" not in field.detail for field in fields)


def test_an_unknown_kinds_actor_field_is_published_by_kind_only_in_a_control(tmp_path):
    from wl_xpreproc.events.rigrecords import read_rig_records

    line = _control("mystery", by2=_STAGED, where={"who": [_STAGED]}, ml=0.1)
    (control,) = read_rig_records(_record(tmp_path, controls=[line])).controls
    assert json.loads(control.detail) == {"by2": {"kind": "member"}, "where": {"who": [{"kind": "member"}]},
                                          "ml": 0.1}
    assert "Ada" not in control.detail and "ada@lab" not in control.detail
    assert "Ada Staged" in control.row  # the database keeps the line whole, as for every actor


def test_a_kind_that_is_null_or_empty_is_said_once():
    """The older minors' a1: a change row whose `kind` is null or empty is
    published as '' and counted nowhere, as the column's description says;
    one note says how many, beside the unknown-kind one."""
    import json

    from wl_xpreproc.events.rigrecords import change_fields

    rows = [{"name": "a", "kind": None, "change": 1}, {"name": "b", "kind": "", "change": 2},
            {"name": "c", "kind": "set", "change": 3}]
    fields, problems = change_fields([json.dumps(row) for row in rows])
    assert [field.kind for field in fields] == ["", "", "set"]
    assert problems == ["2 change rows: `kind` is null or empty, so they are published as '' and not counted as "
                        "a person's act"]
