"""Behaviour jobs and their frozen results (design spec
`2026-12-07-behaviour-job-design.md` sections 3.3, 5 and 7)."""

import datetime

import datajoint as dj
import pytest

from tests.behaviour.helpers import purged  # noqa: F401 -- autouse: planted rows go after each test

_NOW = datetime.datetime(2027, 1, 5, 12, 0)


def _activation(tmp_path, subject: str, prefix: str) -> dict:
    from tests.behaviour.helpers import placed_canonical

    return placed_canonical(subject, prefix=prefix, share_root=tmp_path, runs={1: "popout"})


def _job(key: dict) -> dict:
    from wl_xpreproc.schema import behaviour

    behaviour.BehaviourJob.insert1({**key, "origin": "auto", "tree": "live", "state": "waiting",
                                    "requested_at": _NOW})
    return {"job_id": max(behaviour.BehaviourJob.to_arrays("job_id"))}


def test_the_behaviour_schema_is_swept():
    from wl_xpreproc import daemon

    assert "behaviour" in {name for name, _schema in daemon._project_schemas()}


def test_a_result_belongs_to_one_job(dj_conn, prefix):
    from wl_xpreproc import daemon
    from wl_xpreproc.schema import behaviour

    daemon.activate_all(prefix=prefix)
    with pytest.raises(dj.errors.IntegrityError):
        behaviour.BehaviourResult.insert1({"job_id": 999999, "outcome": "error", "reason": "x",
                                           "finished_at": _NOW})


def test_result_ids_only_increase(dj_conn, prefix, tmp_path):
    from wl_xpreproc import daemon
    from wl_xpreproc.schema import behaviour

    daemon.activate_all(prefix=prefix)
    job = _job(_activation(tmp_path, "bhvtab1", prefix))
    ids = []
    for _ in range(2):
        behaviour.BehaviourResult.insert1({**job, "outcome": "error", "reason": "x", "finished_at": _NOW})
        ids.append(int(max(behaviour.BehaviourResult.to_arrays("result_id"))))
    assert ids[1] > ids[0]
    result = {"result_id": ids[1]}
    behaviour.BehaviourResult.File.insert1({**result, "path": "manifest.json", "n_bytes": 3, "sha256": "0" * 64})
    behaviour.BehaviourResult.Refused.insert1({**result, "path": "t/a.png", "n_bytes": 9, "bound": 2,
                                               "reason": "over its bound"})
    assert len(behaviour.BehaviourResult.File & result) == 1
