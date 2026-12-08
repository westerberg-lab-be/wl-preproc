"""A `BehaviourRequest` becomes a `BehaviourJob` (design spec
`2026-12-07-behaviour-job-design.md` sections 3.2 and 3.3).

In order: a retry (the same key, the same content) is answered with its job,
whatever that job's state, before any check; a key reused for other content is
`KeyReuseError`; then the refusals, each a `ValueError` (the handler's 422)
written before anything is; a request whose (file, task, runs) is already
waiting or running joins that job; otherwise a new job waits. A request is
recorded with no requester: a behaviour request carries no person's name.
"""

from __future__ import annotations

import datetime
import json
import re
from pathlib import PurePosixPath

from wl_xpreproc.contracts.protocol import BehaviourRequest
from wl_xpreproc.schema import DEFAULT_PREFIX

_TASK_TYPE = "behaviour"
_ORIGIN = "wl_works"

# wl-xcon's one name rule for paradigms, tasks and configs, as wl-xeval reads
# it (`wl_xeval/session.py` `NAME_RULE`, `NAME_MIN`, `NAME_MAX` at wl-xeval
# `ea73276`, its `build-1`).
_NAME_RULE = re.compile(r"^[a-z][a-z0-9]*(_[a-z0-9]+)*$")
_NAME_MIN, _NAME_MAX = 2, 48


def _declared_task(task: str | None, task_file: str | None) -> str | None:
    """A run's task as its declared name, as wl-xeval reads it
    (`wl_xeval/session.py::task_name` at wl-xeval `ea73276`): a `task` that
    keeps the name rule is itself; any other is the stem of its `task_file`,
    or of `task` itself, as an older record's path is. None where the run
    names neither. Used only to tell a side request from a live one: what a
    task is stays wl-xeval's to decide when it runs (spec section 3.2)."""
    if isinstance(task, str) and _NAME_MIN <= len(task) <= _NAME_MAX and _NAME_RULE.fullmatch(task):
        return task
    where = next((text for text in (task_file, task) if isinstance(text, str) and text), None)
    return None if where is None else PurePosixPath(where).stem


def _answer(job_id: int) -> dict:
    return {"job": int(job_id), "accepted": True}


def _activation_key(request: BehaviourRequest) -> dict:
    from wl_xpreproc.ingest import landing

    activation = request.activation
    return {"subject": activation.subject, "session_datetime": landing.to_naive_utc(activation.session_datetime),
            "montage_id": activation.montage_id, "activation_id": activation.activation_id}


def _refuse(key: dict, run_numbers: list[int]) -> None:
    """Spec section 3.2's refusals, each a `ValueError` naming which."""
    from wl_xpreproc.schema import core, request
    from wl_xpreproc.schema import nwb as nwb_schema

    session = {k: key[k] for k in ("subject", "session_datetime")}
    files = (nwb_schema.NwbFile & key).to_dicts()
    if not files:
        raise ValueError(f"activation {key['activation_id']} of montage {key['montage_id']} has no NWB file on this "
                         "host: a behaviour request analyses a written canonical file")
    if files[0]["status"] != "written":
        raise ValueError(f"activation {key['activation_id']}'s NWB file is {files[0]['status']}, not written")
    if (request.Activation & key).fetch1("role") != "canonical":
        raise ValueError(f"activation {key['activation_id']} is a derivative: a behaviour request analyses "
                         "canonical files only")
    if core.SessionDemo & session:
        raise ValueError("this file is a wl-xcon demo's: wl.works never fires a demo, so a behaviour request "
                         "naming one is a mistake")
    measured = set((core.Run & session).to_arrays("run_number").tolist())
    missing = sorted(set(run_numbers) - measured)
    if missing:
        raise ValueError(f"run_numbers {missing} are not runs of this session; its runs are {sorted(measured)}")


def _tree(key: dict, task: str, run_numbers: list[int]) -> str:
    """'side' when the request leaves out a run of the session that records
    `task`; 'live' otherwise, and when no run records it, which wl-xeval then
    reports (the requester's ruling 4)."""
    from wl_xpreproc.schema import core

    session = {k: key[k] for k in ("subject", "session_datetime")}
    tasks = {row["run_number"]: row["task"] for row in (core.RunRecord & session).to_dicts()}
    files = {row["run_number"]: row["task_file"] for row in (core.RunConfig & session).to_dicts()}
    numbers = set(tasks) | set(files)
    task_runs = {number for number in numbers if _declared_task(tasks.get(number), files.get(number)) == task}
    return "live" if task_runs <= set(run_numbers) else "side"


def accept_behaviour(request: BehaviourRequest, prefix: str = DEFAULT_PREFIX) -> dict:
    """A validated `BehaviourRequest` becomes a waiting `BehaviourJob`, or
    joins one already waiting or running for the same file, task and runs.
    Returns `{"job": <job_id>, "accepted": True}`; a retry gets the same.

    Raises `ValueError` for a file this host has not written, a derivative's,
    a demo's, or run numbers the session lacks (spec section 3.2), and
    `request.KeyReuseError` for a key recorded against other content. An
    unplaced written file is accepted: its job waits for the placement."""
    import datajoint as dj

    from wl_xpreproc.schema import behaviour, core
    from wl_xpreproc.schema import nwb as nwb_schema
    from wl_xpreproc.schema import request as request_schema

    behaviour.activate(prefix=prefix)
    nwb_schema.activate(prefix=prefix)
    core.activate(prefix=prefix)

    payload = request.model_dump(mode="json")
    prior = (request_schema.Request & {"idempotency_key": request.idempotency_key}).to_dicts()
    if prior:
        conflicts = request_schema._content_conflicts(prior[0], task_type=_TASK_TYPE, origin=_ORIGIN,
                                                      payload=payload, requested_by=None)
        jobs = (behaviour.BehaviourJob.Key & {"idempotency_key": request.idempotency_key}).to_arrays("job_id")
        if not conflicts and len(jobs):
            return _answer(jobs[0])
        raise request_schema.KeyReuseError(
            f"idempotency key {request.idempotency_key!r} is already recorded against a different request, so "
            f"this is key reuse rather than a retry: {'; '.join(conflicts) or 'it is not a behaviour request'}. "
            "Mint a new idempotency key.")

    key = _activation_key(request)
    run_numbers = sorted(set(request.run_numbers))
    _refuse(key, run_numbers)
    tree = _tree(key, request.task, run_numbers)
    stored_runs = json.dumps(run_numbers)
    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)

    with dj.conn().transaction:
        request_schema.Request.insert1({"idempotency_key": request.idempotency_key, "task_type": _TASK_TYPE,
                                        "origin": _ORIGIN, "payload": payload, "requested_by": None,
                                        "requested_at": now.replace(microsecond=0)})
        # A locking read (minor 5): a job the stage is finishing is waited
        # for and then seen finished, so a new key never joins a job whose
        # result is already listed.
        in_flight = [row[0] for row in dj.conn().query(
            f"SELECT job_id FROM {behaviour.BehaviourJob.full_table_name} WHERE subject = %s AND "
            "session_datetime = %s AND montage_id = %s AND activation_id = %s AND origin = %s AND task = %s AND "
            "run_numbers = %s AND state IN ('waiting', 'running') FOR UPDATE",
            args=(key["subject"], key["session_datetime"], key["montage_id"], key["activation_id"], _ORIGIN,
                  request.task, stored_runs)).fetchall()]
        if len(in_flight):
            job_id = int(min(in_flight))
        else:
            behaviour.BehaviourJob.insert1({**key, "origin": _ORIGIN, "task": request.task,
                                            "run_numbers": stored_runs, "tree": tree, "state": "waiting",
                                            "requested_at": now})
            job_id = int(dj.conn().query("SELECT LAST_INSERT_ID()").fetchone()[0])
        behaviour.BehaviourJob.Key.insert1({"job_id": job_id, "idempotency_key": request.idempotency_key})
    return _answer(job_id)
