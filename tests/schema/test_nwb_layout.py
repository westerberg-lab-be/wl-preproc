"""Every file the builder writes matches layout 1's declaration (design spec
`2026-12-08-nwb-reader-design.md` section 6, guard test 1): an eye session
with every detector, a session whose rig wrote every field, and a session
with two montages, both its files. A writer change to anything the builder
writes fails here until the layout number moves."""

from __future__ import annotations

import pytest

from tests.identities import new_animal, new_serial
from tests.positions import before_t0
from tests.schema.test_nwb_probes import _canonical, _new_session, _position, _position_each_probe, _positioned
from tests.schema.test_spikeglx_restart import RESTART
from tests.schema.test_spikeglx_restart import _session as _restart_session
from tests.synth.test_peripherals import CONSOLE_RIG, MIX_BLOCKS, MIX_MONTAGES


@pytest.fixture(scope="module")
def daemon_module(dj_conn, prefix):
    from wl_xpreproc import daemon

    daemon.activate_all(prefix=prefix)
    return daemon


def _eye_file(daemon_module, prefix, tmp_path_factory):
    """`test_nwb_build.py`'s eye session: every detector, two runs."""
    from tests.schema.test_detect_populate import TRIAL_DURATION_S, _build_stepped_session
    from tests.schema.test_nwb_build import _montage, _request
    from wl_xpreproc.nwb.build import build
    from wl_xpreproc.responder.jobs import accept
    from wl_xpreproc.schema import core
    from wl_xpreproc.synth.recipe import SyntheticTask

    session = new_animal().session()
    split = [{"task_type": SyntheticTask.RF_MAP, "n_trials": n, "trial_duration_s": TRIAL_DURATION_S} for n in (3, 2)]
    session_key, _segment, _onsets = _build_stepped_session(
        tmp_path_factory, dirname="layout-eye", session_id=session.session_id, subject=session.subject,
        session_datetime=session.session_datetime, seed=1208, recipe_update={"runs": True, "blocks": split})
    daemon_module.run_once(prefix=prefix)
    runs = [{"run_number": row["run_number"], "start_s": row["run_start_time"], "end_s": row["run_stop_time"],
             "works_run_id": f"wr-{row['run_number']}"}
            for row in (core.Run & session_key).to_dicts(order_by="run_number")]
    key = accept(_request(session_key, f"{session.subject}-canonical", _montage(runs), runs), prefix=prefix)
    daemon_module.run_once(prefix=prefix)
    return [build(key, tmp_path_factory.mktemp("layout-eye"))]


def _rig_file(daemon_module, prefix, tmp_path_factory):
    """`test_nwb_console_settings.py`'s session, every field of wl-xcon's
    record with the console's shapes, in the paradigm build's form, with two
    accepted warnings (`test_nwb_rig_record.py`'s)."""
    from wl_xpreproc.nwb.build import build

    session = new_animal().session()
    record = {**CONSOLE_RIG, "paradigms": True, "warnings": [
        {"code": "default-calibration", "by": {"kind": "box", "name": "Typed Name"}},
        {"code": "luminance-step", "run": 1, "how": "start"}]}
    _recipe, key = _restart_session(tmp_path_factory, None, runs=True, subject=session.subject,
                                    session_id=session.session_id, session_datetime=session.session_datetime,
                                    blocks=MIX_BLOCKS, montages=MIX_MONTAGES, rig_record=record)
    daemon_module.run_once(prefix=prefix)
    _position_each_probe(daemon_module, prefix, key)
    return [build(_canonical(daemon_module, prefix, key, f"{key['subject']}-k1", []),
                  tmp_path_factory.mktemp("layout-rig"))]


def _montage_files(daemon_module, prefix, tmp_path_factory):
    """`test_nwb_probes.py`'s bank change inside run 1: two montages."""
    from wl_xpreproc.nwb.build import build

    serial = new_serial()
    _recipe, key = _new_session(tmp_path_factory, probe_serial=serial,
                                spikeglx_restart={**RESTART, "at_s": 4.0, "probe_bank": 1})
    daemon_module.run_once(prefix=prefix)
    _positioned(daemon_module, prefix, key, [_position(serial, 1, before_t0(key))])
    return [build(_canonical(daemon_module, prefix, key, f"{key['subject']}-m{montage}", [], montage_id=montage),
                  tmp_path_factory.mktemp(f"layout-m{montage}")) for montage in (1, 2)]


@pytest.fixture(scope="module")
def built(daemon_module, prefix, tmp_path_factory):
    return {"eye": _eye_file(daemon_module, prefix, tmp_path_factory),
            "rig": _rig_file(daemon_module, prefix, tmp_path_factory),
            "montages": _montage_files(daemon_module, prefix, tmp_path_factory)}


@pytest.mark.parametrize("case", ["eye", "rig", "montages"])
def test_every_built_file_matches_layout_1(built, case):
    from wl_xpreproc.nwb.read_layouts.declared import findings, load

    for result in built[case]:
        assert result.status == "written", (result.reason, result.findings)
        assert findings(result.path, load(1)) == []
