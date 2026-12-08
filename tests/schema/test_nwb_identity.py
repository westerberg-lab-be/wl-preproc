"""A built file's identity record and its task events (design spec
`2026-12-08-nwb-reader-design.md` section 4). Subject checked unclaimed across
`tests/` on 2026-12-08."""

from __future__ import annotations

import datetime

import pytest

from tests.schema.test_nwb_probes import _canonical, _position_each_probe, _session
from tests.schema.test_nwb_trials import _no_task_file

SUBJECT = "rdnwb1"


@pytest.fixture(scope="module")
def daemon_module(dj_conn, prefix):
    from wl_xpreproc import daemon

    daemon.activate_all(prefix=prefix)
    return daemon


@pytest.fixture(scope="module")
def built(daemon_module, prefix, tmp_path_factory):
    from wl_xpreproc.nwb.build import build

    _recipe, key = _session(tmp_path_factory, _no_task_file, subject=SUBJECT, session_id="2025-06-29_01")
    daemon_module.run_once(prefix=prefix)
    _position_each_probe(daemon_module, prefix, key)
    activation = _canonical(daemon_module, prefix, key, f"{SUBJECT}-k1", [])
    return key, activation, build(activation, tmp_path_factory.mktemp("nwb-identity"))


def test_a_built_file_carries_its_identity(built):
    import h5py

    key, activation, result = built
    assert result.status == "written", (result.reason, result.findings)
    with h5py.File(result.path, "r") as handle:
        table = handle["/processing/wl_xpreproc/file_identity"]
        value = {name: table[name][0] for name in table if name != "id"}
    text = {name: item.decode() if isinstance(item, bytes) else item for name, item in value.items()}
    assert text["layout"] == 1
    assert text["activation_id"] == activation["activation_id"]
    assert text["montage_id"] == str(activation["montage_id"])
    stored = key["session_datetime"]
    if stored.tzinfo is None:
        stored = stored.replace(tzinfo=datetime.timezone.utc)
    assert datetime.datetime.fromisoformat(text["session_datetime"]) == stored
    assert "built_at" not in text and "pipeline_commit" not in text
    assert text["supersedes_activation_id"] == -1


def test_its_events_carry_their_code_trial_and_place(built):
    import h5py
    import numpy as np

    _key, _activation, result = built
    with h5py.File(result.path, "r") as handle:
        events = handle["/intervals/task_events"]
        start = events["start_time"][:]
        index = events["stream_index"][:]
        names = [name.decode() if isinstance(name, bytes) else name for name in events["event_type"][:]]
        trial_id, in_trial, code = events["trial_id"][:], events["in_trial"][:], events["code"][:]
    assert len(start) > 0
    # The table is ordered by time, then by the stream: within one time the
    # stream's order holds, and across the table each place appears once.
    order = np.lexsort((index, start))
    assert (order == np.arange(len(start))).all()
    assert len(set(index.tolist())) == len(index)
    numbered = [i for i, name in enumerate(names) if name == "TRIAL_NUMBER"]
    assert numbered and all(in_trial[i] == trial_id[i] for i in numbered)
    assert all(code[i] == 0x8001 for i in numbered)
