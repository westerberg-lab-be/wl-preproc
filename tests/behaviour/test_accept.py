"""A behaviour request becomes a job (design spec
`2026-12-07-behaviour-job-design.md` sections 3.2 and 3.3)."""

import pytest

from tests.behaviour.helpers import placed_canonical

_RUNS = {1: "popout", 2: "popout", 3: "rf_map"}


def _request(key: dict, *, idempotency_key: str, task: str = "popout", run_numbers=(1, 2)):
    from wl_xpreproc.contracts.protocol import BehaviourRequest

    return BehaviourRequest.model_validate({
        "domain": "behaviour", "idempotency_key": idempotency_key, "task": task, "run_numbers": list(run_numbers),
        "activation": {**key, "session_datetime": key["session_datetime"].isoformat()}})


def _jobs(key: dict) -> list[dict]:
    from wl_xpreproc.schema import behaviour

    return (behaviour.BehaviourJob & key).to_dicts(order_by="job_id")


def test_a_request_becomes_a_waiting_job_with_no_name(dj_conn, prefix, tmp_path):
    from wl_xpreproc.behaviour.accept import accept_behaviour
    from wl_xpreproc.schema import request

    key = placed_canonical("bhvacc1", prefix=prefix, share_root=tmp_path, runs=_RUNS)
    answer = accept_behaviour(_request(key, idempotency_key="bhvacc1-a"), prefix=prefix)
    [job] = _jobs(key)
    assert answer == {"job": job["job_id"], "accepted": True}
    assert job["state"] == "waiting" and job["origin"] == "wl_works" and job["task"] == "popout"
    assert job["tree"] == "live"
    stored = (request.Request & {"idempotency_key": "bhvacc1-a"}).fetch1()
    assert stored["requested_by"] is None and stored["task_type"] == "behaviour"


@pytest.mark.parametrize("case", ["invalid", "derivative", "demo", "missing_run"])
def test_refusals_write_nothing(dj_conn, prefix, tmp_path, case):
    from wl_xpreproc.behaviour.accept import accept_behaviour
    from wl_xpreproc.schema import request

    subject = f"bhvref{['invalid', 'derivative', 'demo', 'missing_run'].index(case)}"
    key = placed_canonical(subject, prefix=prefix, share_root=tmp_path, runs=_RUNS,
                           status="invalid" if case == "invalid" else "written",
                           role="derivative" if case == "derivative" else "canonical", demo=case == "demo")
    before = len(request.Request())
    with pytest.raises(ValueError):
        accept_behaviour(_request(key, idempotency_key=f"{subject}-a",
                                  run_numbers=(1, 9) if case == "missing_run" else (1, 2)), prefix=prefix)
    assert len(request.Request()) == before
    assert _jobs(key) == []


def test_a_file_with_no_nwb_row_is_refused(dj_conn, prefix, tmp_path):
    from wl_xpreproc.behaviour.accept import accept_behaviour

    key = placed_canonical("bhvacc7", prefix=prefix, share_root=tmp_path, runs=_RUNS)
    with pytest.raises(ValueError, match="no NWB file"):
        accept_behaviour(_request({**key, "activation_id": 5}, idempotency_key="bhvacc7-a"), prefix=prefix)


def test_an_unplaced_file_is_accepted(dj_conn, prefix, tmp_path):
    from wl_xpreproc.behaviour.accept import accept_behaviour

    key = placed_canonical("bhvacc2", prefix=prefix, share_root=tmp_path, runs=_RUNS, placed=False)
    accept_behaviour(_request(key, idempotency_key="bhvacc2-a"), prefix=prefix)
    assert [job["state"] for job in _jobs(key)] == ["waiting"]


def test_retry_answers_are_identical_across_the_job_life(dj_conn, prefix, tmp_path):
    """Review Focus 3: a retry before and after the job finished gets the same answer; a new key joins a job in
    flight and starts a new one once it has finished."""
    from wl_xpreproc.behaviour.accept import accept_behaviour
    from wl_xpreproc.schema import behaviour

    key = placed_canonical("bhvacc3", prefix=prefix, share_root=tmp_path, runs=_RUNS)
    first = accept_behaviour(_request(key, idempotency_key="bhvacc3-a"), prefix=prefix)
    assert accept_behaviour(_request(key, idempotency_key="bhvacc3-a"), prefix=prefix) == first
    joined = accept_behaviour(_request(key, idempotency_key="bhvacc3-b"), prefix=prefix)
    assert joined == first
    assert len(behaviour.BehaviourJob.Key & {"job_id": first["job"]}) == 2
    behaviour.BehaviourJob.update1({"job_id": first["job"], "state": "finished"})
    assert accept_behaviour(_request(key, idempotency_key="bhvacc3-a"), prefix=prefix) == first
    assert accept_behaviour(_request(key, idempotency_key="bhvacc3-b"), prefix=prefix) == first
    rerun = accept_behaviour(_request(key, idempotency_key="bhvacc3-c"), prefix=prefix)
    assert rerun["job"] != first["job"]
    assert len(_jobs(key)) == 2


def test_a_reused_key_with_other_content_is_refused(dj_conn, prefix, tmp_path):
    from wl_xpreproc.behaviour.accept import accept_behaviour
    from wl_xpreproc.schema.request import KeyReuseError

    key = placed_canonical("bhvacc4", prefix=prefix, share_root=tmp_path, runs=_RUNS)
    accept_behaviour(_request(key, idempotency_key="bhvacc4-a"), prefix=prefix)
    with pytest.raises(KeyReuseError):
        accept_behaviour(_request(key, idempotency_key="bhvacc4-a", run_numbers=(1,)), prefix=prefix)


def test_a_subset_of_the_tasks_runs_is_a_side_job(dj_conn, prefix, tmp_path):
    from wl_xpreproc.behaviour.accept import accept_behaviour

    key = placed_canonical("bhvacc5", prefix=prefix, share_root=tmp_path, runs={1: None, 2: None, 3: "rf_map"},
                           task_files={1: "/rig/tasks/popout.toml", 2: "/rig/tasks/popout.toml"})
    side = accept_behaviour(_request(key, idempotency_key="bhvacc5-a", run_numbers=(1,)), prefix=prefix)
    live = accept_behaviour(_request(key, idempotency_key="bhvacc5-b", run_numbers=(2, 1)), prefix=prefix)
    trees = {job["job_id"]: job["tree"] for job in _jobs(key)}
    assert trees == {side["job"]: "side", live["job"]: "live"}


def test_a_task_no_run_records_is_live_and_left_to_wl_xeval(dj_conn, prefix, tmp_path):
    from wl_xpreproc.behaviour.accept import accept_behaviour

    key = placed_canonical("bhvacc6", prefix=prefix, share_root=tmp_path, runs=_RUNS)
    accept_behaviour(_request(key, idempotency_key="bhvacc6-a", task="search", run_numbers=(1,)), prefix=prefix)
    assert [job["tree"] for job in _jobs(key)] == ["live"]


def test_a_new_key_waits_for_a_finish_in_progress(dj_conn, prefix, tmp_path):
    """Minor 5: while the stage's transaction finishes a job, a new key
    waits for it, then sees the job finished and gets a job of its own,
    never one whose result is already listed."""
    import threading
    import time

    import datajoint as dj

    from wl_xpreproc.behaviour.accept import accept_behaviour
    from wl_xpreproc.schema import behaviour

    key = placed_canonical("bhvacc9", prefix=prefix, share_root=tmp_path, runs=_RUNS)
    first = accept_behaviour(_request(key, idempotency_key="bhvacc9-a"), prefix=prefix)
    behaviour.BehaviourJob.update1({"job_id": first["job"], "state": "running"})
    other = dj.Connection(dj.config["database.host"], dj.config["database.user"], dj.config["database.password"],
                          port=dj.config["database.port"])
    finishing = threading.Event()

    def finish():
        other.start_transaction()
        other.query(f"UPDATE {behaviour.BehaviourJob.full_table_name} SET state = 'finished' WHERE job_id = %s",
                    args=(first["job"],))
        finishing.set()
        time.sleep(1.0)
        other.commit_transaction()

    thread = threading.Thread(target=finish)
    thread.start()
    finishing.wait(10)
    answer = accept_behaviour(_request(key, idempotency_key="bhvacc9-b"), prefix=prefix)
    thread.join()
    other.close()
    assert answer["job"] != first["job"]
