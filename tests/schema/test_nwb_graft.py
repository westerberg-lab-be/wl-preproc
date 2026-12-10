"""A grafted wl-xcon session lands, is processed and builds like any other
(design spec `2026-12-08-nwb-reader-design.md` section 7): its record read,
its eye recorded, and the file layout 1's."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.identities import new_animal
from tests.schema.test_nwb_probes import _canonical, _position_each_probe

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "xcon"


@pytest.fixture(scope="module")
def daemon_module(dj_conn, prefix):
    from wl_xpreproc import daemon

    daemon.activate_all(prefix=prefix)
    return daemon


def test_a_grafted_session_builds_with_its_record_and_its_pupils(daemon_module, prefix, tmp_path_factory):
    from tests.schema.test_eye_populate import _land
    from wl_xpreproc.nwb.build import build
    from wl_xpreproc.nwb.read import read_session
    from wl_xpreproc.nwb.read_layouts.declared import findings, load
    from wl_xpreproc.synth.graft import GRAFT_RECIPE, graft, subject_of
    from wl_xpreproc.synth.recipe import SessionRecipe

    # The record's own animal, on a day no other test lands it.
    source, session = FIXTURES / "reference" / "xcon", new_animal().session()
    recipe = SessionRecipe.model_validate(
        {**GRAFT_RECIPE.model_dump(), "subject": subject_of(source), "session_id": session.session_id})
    root = tmp_path_factory.mktemp("graft")
    graft(source, root, recipe)
    key = _land(root, recipe, session.session_datetime, acquisition_systems=recipe.systems)
    daemon_module.run_once(prefix=prefix)
    _position_each_probe(daemon_module, prefix, key)
    result = build(_canonical(daemon_module, prefix, key, f"{key['subject']}-g1", []),
                   tmp_path_factory.mktemp("graft-nwb"))

    assert result.status == "written", (result.reason, result.findings)
    assert findings(result.path, load(1)) == []
    read = read_session(result.path)
    assert read.stimuli is not None and len(read.stimuli["trial_id"]) > 0
    # The record names no fixation target, so the eye stays uncalibrated
    # (tests/fixtures/xcon/PROVENANCE.md): its pupils, not its gaze.
    assert set(read.series) == {"pupil_left", "pupil_right"}
    # wl-xcon's make_reference.py stopped at the run's 6th drain: 5 trials.
    assert len(read.trials["trial_id"]) == 5
    # Its times are wl-xcon's, off any grid: each run's own RUN_START and
    # RUN_END lie on its measured bounds and are in the file (the final
    # review's finding 1: bounds rounded to 0.1 ms dropped one).
    types = list(read.task_events["event_type"])
    assert types.count("RUN_START") == types.count("RUN_END") == len(read.runs["run_number"])
    assert types[0] == "RUN_START" and types[-1] == "RUN_END"


def test_a_wl_xcon_demo_lands_and_builds_marked_a_demo(daemon_module, prefix, tmp_path_factory):
    """A real `wlx demo` session (tests/fixtures/xcon/PROVENANCE.md) is an
    end-to-end test of the chain, so it lands and builds like any session and
    its file says it is a demo, with what stood in for the eye (the
    requester's ruling of 2026-11-14; design spec
    `2026-12-05-demo-marking-design.md`)."""
    from tests.schema.test_eye_populate import _land
    from wl_xpreproc.nwb.build import build
    from wl_xpreproc.nwb.read import read_identity, read_session
    from wl_xpreproc.nwb.read_layouts.declared import findings, load
    from wl_xpreproc.synth.graft import GRAFT_RECIPE, graft, subject_of
    from wl_xpreproc.synth.recipe import SessionRecipe

    source, session = FIXTURES / "demo-testmonk" / "xcon", new_animal().session()
    assert subject_of(source) == "testmonk"
    recipe = SessionRecipe.model_validate(
        {**GRAFT_RECIPE.model_dump(), "subject": subject_of(source), "session_id": session.session_id})
    root = tmp_path_factory.mktemp("graft-demo")
    graft(source, root, recipe)
    key = _land(root, recipe, session.session_datetime, acquisition_systems=recipe.systems)
    daemon_module.run_once(prefix=prefix)
    _position_each_probe(daemon_module, prefix, key)
    result = build(_canonical(daemon_module, prefix, key, f"{key['subject']}-d1", []),
                   tmp_path_factory.mktemp("graft-demo-nwb"))

    assert result.status == "written", (result.reason, result.findings)
    assert findings(result.path, load(1)) == []
    assert read_identity(result.path).demo == {"gaze": "mouse", "noise_deg": 0.02, "stand_in_housings": True}
    read = read_session(result.path)
    # The demo ran 5 trials of the pop-out task.
    assert len(read.trials["trial_id"]) == 5
    types = list(read.task_events["event_type"])
    assert types.count("RUN_START") == types.count("RUN_END") == len(read.runs["run_number"])


def test_a_wl_xcon_demo_with_eye_codes_pairs_its_holds_and_refuses_one_place(daemon_module, prefix,
                                                                             tmp_path_factory):
    """wl-xcon's eye codes end to end (its main from 57c99ec9): each hold's
    TARGET_POSITION, FIXATION_ACQUIRED and FIXATION_END reach the file, and
    calibration pairs the holds but refuses a fit from one place, saying the
    targets coincide. A 9-point calibration block will test the fit
    (tests/fixtures/xcon/PROVENANCE.md)."""
    from tests.schema.test_eye_populate import _land
    from wl_xpreproc.nwb.build import build
    from wl_xpreproc.nwb.read import read_identity, read_session
    from wl_xpreproc.nwb.read_layouts.declared import findings, load
    from wl_xpreproc.schema import eye
    from wl_xpreproc.synth.graft import GRAFT_RECIPE, graft, subject_of
    from wl_xpreproc.synth.recipe import SessionRecipe

    source, session = FIXTURES / "demo-testmonk-eyecodes" / "xcon", new_animal().session()
    recipe = SessionRecipe.model_validate(
        {**GRAFT_RECIPE.model_dump(), "subject": subject_of(source), "session_id": session.session_id})
    root = tmp_path_factory.mktemp("graft-eyecodes")
    graft(source, root, recipe)
    key = _land(root, recipe, session.session_datetime, acquisition_systems=recipe.systems)
    daemon_module.run_once(prefix=prefix)

    for side in ("left", "right"):
        row = (eye.EyeCalibration & {**key, "eye": side}).fetch1()
        assert row["calibration_source"] == "refused", row
        assert "coincident" in row["reason"] and "affine" in row["reason"], row["reason"]

    _position_each_probe(daemon_module, prefix, key)
    result = build(_canonical(daemon_module, prefix, key, f"{key['subject']}-e1", []),
                   tmp_path_factory.mktemp("graft-eyecodes-nwb"))
    assert result.status == "written", (result.reason, result.findings)
    assert findings(result.path, load(1)) == []
    assert read_identity(result.path).demo is not None
    read = read_session(result.path)
    assert len(read.trials["trial_id"]) == 8
    types = list(read.task_events["event_type"])
    codes = [int(code) for code in read.task_events["code"]]
    # TaskEvent's 256 and 257 are wl-xtasks' to name (ADR-0007), so the file
    # carries them as CODE_256 and CODE_257, each with its code.
    assert types.count("TARGET_POSITION") == codes.count(256) == codes.count(257) == 8
