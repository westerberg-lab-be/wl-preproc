"""What wl-xcon's record says the session was: its kind and display
calibration, from `xcon/config.json`, and the warnings it accepted, from
`xcon/warnings.jsonl` (design spec `2026-10-14-session-kind-and-warnings-design.md`
sections 1 and 2)."""

from __future__ import annotations

import json

import pytest

CALIBRATION = {"id": "rig-a-2026-10-01", "standard": False, "measured_on": "2026-10-01",
               "cones": {"observer": {"name": "CIE2006_10"}, "via": "spectra", "luminance": None, "dkl": "unit"}}


def _record(tmp_path, config=None, warnings=None):
    (tmp_path / "xcon").mkdir()
    if config is not None:
        (tmp_path / "xcon" / "config.json").write_text(
            config if isinstance(config, str) else json.dumps(config), encoding="utf-8")
    if warnings is not None:
        (tmp_path / "xcon" / "warnings.jsonl").write_text("\n".join(warnings) + "\n", encoding="utf-8")
    return tmp_path


def _warning(code, run=None, **fields):
    row = {"code": code, "detail": f"the {code} sentence", "accepted_in": ["training", "piloting"],
           "session_kind": "training", "by": {"kind": "box", "name": "jw"}, "at": 1760000000.5,
           "at_local": "2026-10-09T09:00:00+02:00 Europe/Berlin", "how": "open", "run": run}
    return json.dumps({**row, **fields})


def test_the_kind_and_the_calibration_are_read_from_config(tmp_path):
    from wl_xpreproc.events.rigsession import RigCalibration, read_rig_session

    session = read_rig_session(_record(tmp_path, {"subject": "pico", "session_kind": "training",
                                                  "calibration": CALIBRATION}), "pico")
    assert session.kind == "training"
    assert session.calibration == RigCalibration(id="rig-a-2026-10-01", standard=False, measured_on="2026-10-01",
                                                 cones=CALIBRATION["cones"])
    assert (session.warnings, session.problems) == ((), ())


def test_a_config_written_before_build_b_has_no_kind_and_no_problem(tmp_path):
    """wl-xcon's engine build B added both fields; an older `config.json`
    has neither, which is not a problem: they were not recorded."""
    from wl_xpreproc.events.rigsession import read_rig_session

    session = read_rig_session(_record(tmp_path, {"subject": "pico", "session_id": "2026-09-01_01"}), "pico")
    assert (session.kind, session.calibration, session.problems) == (None, None, ())


def test_a_calibration_that_would_not_load_is_null(tmp_path):
    """wl-xcon writes `null` when the rig's record would not load."""
    from wl_xpreproc.events.rigsession import read_rig_session

    session = read_rig_session(_record(tmp_path, {"subject": "pico", "session_kind": "piloting",
                                                  "calibration": None}), "pico")
    assert (session.kind, session.calibration, session.problems) == ("piloting", None, ())


def test_a_kind_outside_the_three_is_a_problem_and_no_kind(tmp_path):
    from wl_xpreproc.events.rigsession import read_rig_session

    session = read_rig_session(_record(tmp_path, {"subject": "pico", "session_kind": "rehearsal"}), "pico")
    assert session.kind is None
    assert session.problems == ("config.json: session kind 'rehearsal' is not one of training, piloting, "
                                "recording",)


def test_a_calibration_that_is_not_an_object_is_a_problem(tmp_path):
    from wl_xpreproc.events.rigsession import read_rig_session

    session = read_rig_session(_record(tmp_path, {"subject": "pico", "calibration": "rig-a"}), "pico")
    assert session.calibration is None
    assert session.problems == ("config.json: calibration is neither an object nor null",)


def test_every_accepted_warning_is_read_as_written(tmp_path):
    from wl_xpreproc.events.rigsession import RigWarning, read_rig_session

    member = {"kind": "member", "name": "J. W.", "account": "acct-1", "issuer": "https://wl.works",
              "token_id": "tok-1"}
    session = read_rig_session(_record(tmp_path, {"subject": "pico", "session_kind": "training"}, [
        _warning("default-calibration"),
        _warning("luminance-step", run=1, how="start", by=member),
    ]), "pico")
    assert session.warnings == (
        RigWarning(code="default-calibration", detail="the default-calibration sentence",
                   accepted_in=("training", "piloting"), session_kind="training", how="open", run_index=None,
                   at=1760000000.5, at_local="2026-10-09T09:00:00+02:00 Europe/Berlin",
                   by_kind="box", by_name="jw", by_account=None, by_issuer=None, by_token_id=None, line=1),
        RigWarning(code="luminance-step", detail="the luminance-step sentence",
                   accepted_in=("training", "piloting"), session_kind="training", how="start", run_index=1,
                   at=1760000000.5, at_local="2026-10-09T09:00:00+02:00 Europe/Berlin",
                   by_kind="member", by_name="J. W.", by_account="acct-1", by_issuer="https://wl.works",
                   by_token_id="tok-1", line=2),
    )
    assert session.problems == ()


def test_a_warning_accepted_by_nobody_has_no_one(tmp_path):
    """`by` is null for a warning `wlx run` accepted with no name given."""
    from wl_xpreproc.events.rigsession import read_rig_session

    (warning,) = read_rig_session(_record(tmp_path, {"subject": "pico"}, [
        _warning("head-free", by=None, how="--accept-warnings")]), "pico").warnings
    assert (warning.by_kind, warning.by_name, warning.how) == (None, None, "--accept-warnings")


def test_a_warning_line_it_cannot_read_is_reported_by_file_and_line_and_left_out(tmp_path):
    from wl_xpreproc.events.rigsession import read_rig_session

    session = read_rig_session(_record(tmp_path, {"subject": "pico"}, [
        _warning("default-calibration"), "{not json", json.dumps({"detail": "no code"}), json.dumps([1]),
    ]), "pico")
    assert [warning.code for warning in session.warnings] == ["default-calibration"]
    assert session.problems == ("warnings.jsonl line 2: not JSON",
                                "warnings.jsonl line 3: not a warning naming its code",
                                "warnings.jsonl line 4: not a warning naming its code")


def test_a_record_of_another_animal_is_not_read(tmp_path):
    from wl_xpreproc.events.rigsession import read_rig_session

    session = read_rig_session(_record(tmp_path, {"subject": "zorro", "session_kind": "recording"},
                                       [_warning("default-calibration")]), "pico")
    assert (session.kind, session.calibration, session.warnings) == (None, None, ())
    # Not this session's, so nothing of it is kept but the problem (the
    # session kind's deferred minor 1).
    assert session.of_this_session is False
    assert session.problems == ("config.json names subject 'zorro', not 'pico', so its kind, calibration and "
                                "warnings are not this session's",)


def test_a_config_it_cannot_read_is_a_problem_and_its_warnings_are_still_read(tmp_path):
    """As the run record is read when `config.json` is not: nothing there
    says the record is another animal's."""
    from wl_xpreproc.events.rigsession import read_rig_session

    session = read_rig_session(_record(tmp_path, "{not json", [_warning("default-calibration")]), "pico")
    assert session.kind is None
    assert [warning.code for warning in session.warnings] == ["default-calibration"]
    assert session.problems == ("config.json: not a JSON object",)


def test_a_session_without_a_config_has_no_record(tmp_path):
    """The record is the session's `config.json`: without one, wl-xcon did
    not run the session, and its warnings, if any, are not read."""
    from wl_xpreproc.events.rigsession import read_rig_session

    assert read_rig_session(_record(tmp_path, warnings=[_warning("default-calibration")]), "pico") is None
    assert read_rig_session(tmp_path / "nowhere", "pico") is None


def test_a_config_naming_no_subject_is_read_as_this_sessions(tmp_path):
    """As the run record is (`events/rigruns.py`): only a subject that differs
    makes the record another animal's (Review Focus 2)."""
    from wl_xpreproc.events.rigsession import read_rig_session

    session = read_rig_session(_record(tmp_path, {"session_kind": "recording"}, [_warning("head-free")]), "pico")
    assert (session.kind, [warning.code for warning in session.warnings], session.problems) == (
        "recording", ["head-free"], ())


def test_a_warning_whose_kinds_are_not_a_list_is_acceptable_in_none(tmp_path):
    """Read, never repaired: `accepted_in` is kept only as wl-xcon writes it,
    a list (Review Focus 5)."""
    from wl_xpreproc.events.rigsession import read_rig_session

    (warning,) = read_rig_session(_record(tmp_path, {"subject": "pico"}, [
        _warning("head-free", accepted_in="training")]), "pico").warnings
    assert warning.accepted_in == ()


def test_a_record_naming_the_animals_folder_spelling_is_this_sessions(tmp_path):
    from wl_xpreproc.events.rigsession import read_rig_session

    session = read_rig_session(_record(tmp_path, {"subject": "Pico", "session_kind": "training"}), "pico")
    assert session.of_this_session is True and session.kind == "training"


def test_a_record_of_this_animal_is_this_sessions(tmp_path):
    from wl_xpreproc.events.rigsession import read_rig_session

    assert read_rig_session(_record(tmp_path, {"subject": "pico"}), "pico").of_this_session is True


def test_a_time_that_is_not_finite_is_none(tmp_path):
    """A non-finite `at` would fail the session's whole event stage on every
    pass (MySQL refuses it), so it is read as none, as a value too long is
    cut (the session kind's deferred minor 2)."""
    from wl_xpreproc.events.rigsession import read_rig_session

    warnings = read_rig_session(_record(tmp_path, {"subject": "pico"}, [
        _warning("head-free", at=float("inf")), _warning("head-free", at=float("nan"))]), "pico").warnings
    assert [warning.at for warning in warnings] == [None, None]


def test_each_warning_keeps_its_line_in_the_file(tmp_path):
    """So a problem about one can name its line, as every other problem
    with the file does (the minors' review, Minor 1)."""
    from wl_xpreproc.events.rigsession import read_rig_session

    warnings = read_rig_session(_record(tmp_path, {"subject": "pico"}, [
        _warning("default-calibration"), "{not json", _warning("head-free")]), "pico").warnings
    assert [(warning.code, warning.line) for warning in warnings] == [("default-calibration", 1), ("head-free", 3)]


#: `config.json`'s `setup` as wl-xcon's `taskd.Session._fixed_config` writes it
#: (its `main` at `957ec98`), this rig in direct view.
SETUP = {"view": "direct", "viewing_distance_cm": 50.0, "half_field_deg": [30.54, 18.41], "mask_deg": None}


def test_the_display_setup_is_read_from_config(tmp_path):
    """Each eye's visible field, from which the validity mask's screen region
    comes (design spec `2026-11-06-eye-lost-data-and-region-design.md`
    section 7)."""
    from wl_xpreproc.events.rigsession import RigSetup, read_rig_session

    session = read_rig_session(_record(tmp_path, {"subject": "pico", "setup": SETUP}), "pico")

    assert session.setup == RigSetup(view="direct", half_field_deg=(30.54, 18.41))
    assert session.problems == ()


def test_a_config_written_before_the_setup_has_none_and_no_problem(tmp_path):
    """wl-xcon writes it since its `c634749`, 2026-09-29."""
    from wl_xpreproc.events.rigsession import read_rig_session

    session = read_rig_session(_record(tmp_path, {"subject": "pico"}), "pico")

    assert (session.setup, session.problems) == (None, ())


@pytest.mark.parametrize("field", [None, [30.0], [30.0, "wide"], [30.0, -1.0], [30.0, float("inf")]])
def test_a_setup_naming_no_visible_field_is_a_problem_and_none(tmp_path, field):
    from wl_xpreproc.events.rigsession import read_rig_session

    session = read_rig_session(_record(tmp_path, {"subject": "pico", "setup": {**SETUP, "half_field_deg": field}}),
                               "pico")

    assert session.setup is None
    assert session.problems == (
        "config.json: setup names no visible field, [horizontal, vertical] half-angles in degrees",)


# --- The demo marking (design spec `2026-12-05-demo-marking-design.md` goal 1) ---

DEMO = {"gaze": "mouse", "noise_deg": 0.02, "stand_in_housings": True}


def test_a_demo_is_read_from_config(tmp_path):
    from wl_xpreproc.events.rigsession import RigDemo, read_rig_session

    session = read_rig_session(_record(tmp_path, {"subject": "REFERENCE", "session_kind": "training",
                                                  "demo": DEMO}), "REFERENCE")
    assert session.demo == RigDemo(gaze="mouse", noise_deg=0.02, stand_in_housings=True)
    assert session.problems == ()


def test_a_session_without_demo_is_no_demo(tmp_path):
    from wl_xpreproc.events.rigsession import read_rig_session

    assert read_rig_session(_record(tmp_path, {"subject": "pico", "session_kind": "training"}), "pico").demo is None


@pytest.mark.parametrize("value", [True, None, []])
def test_a_demo_that_is_not_an_object_is_still_a_demo_and_said(tmp_path, value):
    """The key's presence marks a demo; what it holds cannot unmark it."""
    from wl_xpreproc.events.rigsession import RigDemo, read_rig_session

    session = read_rig_session(_record(tmp_path, {"subject": "REFERENCE", "demo": value}), "REFERENCE")
    assert session.demo == RigDemo(gaze=None, noise_deg=None, stand_in_housings=None)
    assert session.problems == ("config.json: `demo` is not an object, so the session is a demo whose parts are "
                                "not recorded",)


def test_a_demo_part_it_cannot_read_is_null_and_said(tmp_path):
    from wl_xpreproc.events.rigsession import RigDemo, read_rig_session

    session = read_rig_session(_record(tmp_path, {"subject": "REFERENCE", "demo": {
        "gaze": 3, "noise_deg": float("nan"), "stand_in_housings": "yes"}}), "REFERENCE")
    assert session.demo == RigDemo(gaze=None, noise_deg=None, stand_in_housings=None)
    assert session.problems == (
        "config.json: `demo.gaze` is not non-empty text, so it is read as null",
        "config.json: `demo.noise_deg` is not a finite number, so it is read as null",
        "config.json: `demo.stand_in_housings` is not true or false, so it is read as null")


def test_another_animals_demo_is_not_kept(tmp_path):
    from wl_xpreproc.events.rigsession import read_rig_session

    session = read_rig_session(_record(tmp_path, {"subject": "REFERENCE", "demo": DEMO}), "pico")
    assert not session.of_this_session and session.demo is None


def test_an_empty_gaze_is_null_and_said(tmp_path):
    """The final review's M2: '' would disagree between the file's sentence
    and the listing; it is not recorded."""
    from wl_xpreproc.events.rigsession import read_rig_session

    session = read_rig_session(_record(tmp_path, {"subject": "REFERENCE", "demo": {**DEMO, "gaze": ""}}), "REFERENCE")
    assert session.demo.gaze is None
    assert session.problems == ("config.json: `demo.gaze` is not non-empty text, so it is read as null",)
