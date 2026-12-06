"""A demo is processed as any session and says it is one (design spec
`2026-12-05-demo-marking-design.md`). Subject and date checked unclaimed
across `tests/` on 2026-12-05; the date is in the PAST, since `nwbinspector`
calls a future `session_start_time` critical."""

from __future__ import annotations

import pytest

from tests.schema.test_nwb_probes import _canonical, _position_each_probe
from tests.schema.test_spikeglx_restart import _session as _restart_session

DEMO = {"gaze": "mouse", "noise_deg": 0.02, "stand_in_housings": True}


@pytest.fixture(scope="module")
def daemon_module(dj_conn, prefix):
    from wl_xpreproc import daemon

    daemon.activate_all(prefix=prefix)
    return daemon


@pytest.fixture(scope="module")
def built(daemon_module, prefix, tmp_path_factory):
    """A demo, landed, listed and built."""
    from wl_xpreproc.listing.entry import session_entry
    from wl_xpreproc.nwb.build import build

    _recipe, key = _restart_session(tmp_path_factory, None, runs=True, subject="dmnwb1",
                                    session_id="2025-07-13_01", rig_record={"demo": True})
    daemon_module.run_once(prefix=prefix)
    _position_each_probe(daemon_module, prefix, key)
    canonical = _canonical(daemon_module, prefix, key, "dmnwb1-k1", [])
    return session_entry(key), build(canonical, tmp_path_factory.mktemp("nwb-demo"))


def test_a_demo_is_listed_as_one(built):
    entry, _result = built
    assert entry["demo"] == DEMO


def test_a_demos_file_says_it_is_a_demo(built):
    from pynwb import NWBHDF5IO

    _entry, result = built
    assert result.status == "written", (result.reason, result.findings)
    with NWBHDF5IO(str(result.path), "r") as handle:
        description = handle.read().session_description
    assert description.endswith("This session is a wl-xcon demo, not an animal's data: a mouse stood in for the "
                                "eye, 0.02 deg of noise was added to each of its samples, and the light sensors' "
                                "housings were stand-ins.")
    assert result.description["demo"] == DEMO
