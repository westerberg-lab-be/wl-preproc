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
