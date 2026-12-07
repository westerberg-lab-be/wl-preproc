"""Each run's paradigm and config through the event stage, the session
listing and the NWB builder (design spec `2026-12-03-paradigms-design.md`
goals 5-8). Subject and date checked unclaimed across `tests/` on
2026-12-03; the date is in the PAST, since `nwbinspector` calls a future
`session_start_time` critical."""

from __future__ import annotations

import json

import pytest

from tests.schema.test_nwb_probes import _canonical, _position_each_probe
from tests.schema.test_spikeglx_restart import _session as _restart_session


@pytest.fixture(scope="module")
def daemon_module(dj_conn, prefix):
    from wl_xpreproc import daemon

    daemon.activate_all(prefix=prefix)
    return daemon


@pytest.fixture(scope="module")
def landed(daemon_module, prefix, tmp_path_factory):
    """A session of two runs whose rig record is the new form: run 1 started
    from the `standard` config, run 2 from none; landed, listed and built."""
    from wl_xpreproc.listing.entry import session_entry
    from wl_xpreproc.nwb.build import build

    recipe, key = _restart_session(tmp_path_factory, None, runs=True, subject="parad01",
                                   session_id="2025-07-07_01", rig_record={"paradigms": True})
    daemon_module.run_once(prefix=prefix)
    _position_each_probe(daemon_module, prefix, key)
    canonical = _canonical(daemon_module, prefix, key, "parad01-k1", [])
    return recipe, key, session_entry(key), build(canonical, tmp_path_factory.mktemp("nwb-paradigms"))


def test_the_listing_carries_each_runs_config_and_no_config(landed):
    _recipe, _key, entry, _built = landed
    first, second = entry["runs"]
    assert first["task_file"] == f"tasks/{first['task']}.py" and first["config"] == "standard"
    assert first["config_changed_at_start"] == [{"name": "reward_ml", "config": 0.2, "run": 0.25}]
    assert first["config_changed_at_end"] == [{"name": "reward_ml", "config": 0.2, "run": 0.3}]
    assert second["task_file"] == f"tasks/{second['task']}.py"
    assert (second["config"], second["config_changed_at_start"], second["config_changed_at_end"]) == (
        None, None, None)


def test_the_file_holds_each_runs_paradigm_and_config(landed):
    from pynwb import NWBHDF5IO

    _recipe, _key, _entry, built = landed
    assert built.status == "written", (built.reason, built.findings)
    with NWBHDF5IO(str(built.path), "r") as handle:
        runs = handle.read().intervals["runs"].to_dataframe()
    assert runs["config"].tolist() == ["standard", ""]
    assert json.loads(runs["config_changed_at_end"].tolist()[0]) == [
        {"name": "reward_ml", "config": 0.2, "run": 0.3}]
    assert runs["paradigm_home"].tolist() == ["synthetic", "synthetic"]


def test_the_file_names_each_run_by_its_declared_task(landed):
    recipe, _key, _entry, built = landed
    assert [run["task"]["name"] for run in built.description["runs"]] == [
        block.task_type.name.lower() for block in recipe.blocks]


def test_no_note_says_the_task_codes_disagree(landed):
    _recipe, _key, entry, built = landed
    assert not [flag for flag in entry["flags"] if "task code" in json.dumps(flag)]
    assert not [note for note in built.description["notes"] if "task code" in note]  # the cross-check holds (I2)
