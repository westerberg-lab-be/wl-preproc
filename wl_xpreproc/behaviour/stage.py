"""The behaviour stage of `daemon.run_once` (design spec
`2026-12-07-behaviour-job-design.md` section 5.1).

One pass takes the host-wide behaviour lock (`<root>/.behaviour.lock`) without
waiting: a second `wlxpp` process finds it held and runs nothing. It sets back
to `waiting` any job a crash left `running`, then runs every waiting job whose
file is placed, oldest session first: fetch the code, run `wlxe`, record the
results, mark the job finished. A fetch that fails is an `error` result and
the job is finished; any other failure leaves the job waiting for the next
pass, named in the pass's errors.

With `--auto-analyse`, `queue_auto` first queues one `auto` job for every
written, placed canonical file that has none, demos included (the
requester's ruling 2). Freed sessions are analysed: a job reads only the
placed NWB file, never scratch."""

from __future__ import annotations

import datetime
import fcntl
import hashlib
import time
from pathlib import Path

from wl_xpreproc.behaviour.code import BehaviourConfig, CodeUnavailable, resolve
from wl_xpreproc.behaviour.run import kill_left, record_error, run_job
from wl_xpreproc.schema import DEFAULT_PREFIX

_ACTIVATION = ("subject", "session_datetime", "montage_id", "activation_id")
_KEY_MAX = 64
BUSY = "Behaviour: another wlxpp process holds the behaviour lock"


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


def auto_key(activation: dict, suffix: str = "") -> str:
    """`auto-behaviour-<subject>-<YYYYmmddTHHMMSS>-<montage_id>-<activation_id>`
    plus `suffix`; past 64 characters, cut to leave room for a 12-hex SHA-256
    of the whole, so two files never share one."""
    key = (f"auto-behaviour-{activation['subject']}-{activation['session_datetime']:%Y%m%dT%H%M%S}-"
           f"{activation['montage_id']}-{activation['activation_id']}{suffix}")
    if len(key) <= _KEY_MAX:
        return key
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]
    return f"{key[:_KEY_MAX - 13]}-{digest}"


def _insert_auto(activation: dict, key: str) -> int:
    """One waiting `auto` job for `activation` under `key`, inside the
    caller's transaction. Returns its id."""
    import datajoint as dj

    from wl_xpreproc.schema import behaviour, request

    now = _now()
    request.Request.insert1({"idempotency_key": key, "task_type": "behaviour", "origin": "auto",
                             "payload": {"activation": {k: str(activation[k]) for k in _ACTIVATION}},
                             "requested_by": None, "requested_at": now.replace(microsecond=0)})
    behaviour.BehaviourJob.insert1({**activation, "origin": "auto", "task": None, "run_numbers": None,
                                    "tree": "live", "state": "waiting", "requested_at": now})
    job_id = int(dj.conn().query("SELECT LAST_INSERT_ID()").fetchone()[0])
    behaviour.BehaviourJob.Key.insert1({"job_id": job_id, "idempotency_key": key})
    return job_id


def _placed(activations: list[dict]) -> list[dict]:
    """Those of `activations` whose file is placed on a share now."""
    from wl_xpreproc.nwb.publish import current_placement

    return [activation for activation in activations if current_placement(activation) is not None]


def queue_auto(prefix: str = DEFAULT_PREFIX) -> tuple[int, list[str]]:
    """One `auto` job for each written, placed canonical file that has no
    `auto` job yet. Returns how many it queued and, for each file that could
    not be queued, an error naming it: one file's failure stops no other
    (minor 6)."""
    import datajoint as dj

    from wl_xpreproc.schema import behaviour, request
    from wl_xpreproc.schema import nwb as nwb_schema

    behaviour.activate(prefix=prefix)
    nwb_schema.activate(prefix=prefix)
    canonical = {tuple(row[k] for k in _ACTIVATION)
                 for row in (request.Activation & {"role": "canonical"}).proj().to_dicts()}
    analysed = {tuple(row[k] for k in _ACTIVATION)
                for row in (behaviour.BehaviourJob & {"origin": "auto"}).to_dicts()}
    candidates = sorted(
        (tuple(row[k] for k in _ACTIVATION) for row in (nwb_schema.NwbFile & {"status": "written"}).to_dicts()),
        key=lambda a: (a[1], a[0], a[2], a[3]))
    queued = 0
    errors: list[str] = []
    fresh = [dict(zip(_ACTIVATION, a)) for a in candidates if a in canonical and a not in analysed]
    for activation in fresh:
        try:
            if not _placed([activation]):
                continue
            with dj.conn().transaction:
                _insert_auto(activation, auto_key(activation))
            queued += 1
        except Exception as exc:  # noqa: BLE001 -- named in the pass's errors; the next file is queued
            errors.append(f"Behaviour: queueing {activation['subject']} @ {activation['session_datetime']} failed: "
                          f"{type(exc).__name__}: {exc}")
    return queued, errors


def rerun(activation: dict, config: BehaviourConfig, prefix: str = DEFAULT_PREFIX) -> int:
    """A new waiting `auto` job for `activation`'s file, keyed `-r<n>` after
    its `n` earlier auto jobs. Returns its id. `ValueError` when the file is
    not a written canonical."""
    import datajoint as dj

    from wl_xpreproc.schema import behaviour, request
    from wl_xpreproc.schema import nwb as nwb_schema

    behaviour.activate(prefix=prefix)
    nwb_schema.activate(prefix=prefix)
    activation = {k: activation[k] for k in _ACTIVATION}
    files = (nwb_schema.NwbFile & activation).to_dicts()
    if not files or files[0]["status"] != "written":
        raise ValueError("this activation has no written NWB file on this host")
    if (request.Activation & activation).fetch1("role") != "canonical":
        raise ValueError("this activation is a derivative: behaviour analyses canonical files only")
    with dj.conn().transaction:
        earlier = len(behaviour.BehaviourJob & activation & {"origin": "auto"})
        return _insert_auto(activation, auto_key(activation, f"-r{earlier}"))


def run_stage(config: BehaviourConfig, prefix: str = DEFAULT_PREFIX) -> tuple[int, list[str]]:
    """Run every waiting job whose file is placed, under the host lock.
    Returns `(results written, errors)`."""
    from wl_xpreproc.schema import behaviour

    behaviour.activate(prefix=prefix)
    root = Path(config.root)
    root.mkdir(parents=True, exist_ok=True)
    (root / "results").mkdir(exist_ok=True)
    with open(root / ".behaviour.lock", "a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 0, [BUSY]
        try:
            return _run_waiting(config, prefix)
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def _run_waiting(config: BehaviourConfig, prefix: str) -> tuple[int, list[str]]:
    from wl_xpreproc.schema import behaviour

    # Review Focus 1: a job a crash left running is run again; under the
    # lock nothing else can be running it. One that already has results was
    # finished in the same transaction as them, so it is finished, never run
    # twice (the final review's I2).
    for job_id in (behaviour.BehaviourJob & {"state": "running"}).to_arrays("job_id"):
        # Minor 7: the wlxe a daemon killed outright left behind goes first.
        kill_left(Path(config.root), int(job_id))
        done = len(behaviour.BehaviourResult & {"job_id": int(job_id)}) > 0
        behaviour.BehaviourJob.update1({"job_id": int(job_id), "state": "finished" if done else "waiting",
                                        **({} if done else {"started_at": None})})
    waiting = (behaviour.BehaviourJob & {"state": "waiting"}).to_dicts(order_by=["session_datetime", "job_id"])
    placed = {tuple(a[k] for k in _ACTIVATION) for a in _placed([{k: j[k] for k in _ACTIVATION} for j in waiting])}
    written = 0
    errors: list[str] = []
    # Minor 12: once the pass has spent one time limit here it starts no new
    # job, so a backlog never holds up the next pass for hours.
    started = time.monotonic()
    for job in waiting:
        if tuple(job[k] for k in _ACTIVATION) not in placed:
            continue
        if time.monotonic() - started >= config.timeout_s:
            break
        behaviour.BehaviourJob.update1({"job_id": job["job_id"], "state": "running", "started_at": _now()})
        job = (behaviour.BehaviourJob & {"job_id": job["job_id"]}).fetch1()
        try:
            try:
                code = resolve(config)
            except CodeUnavailable as exc:
                # An error result, the job finished with it.
                written += record_error(job, str(exc), exc.commits, prefix)
                continue
            count = run_job(job, config, code, prefix)
            if count is None:
                # Its file left its share between the check and the run.
                behaviour.BehaviourJob.update1({"job_id": job["job_id"], "state": "waiting", "started_at": None})
                continue
            # `run_job` finished the job with its results.
            written += count
        except Exception as exc:  # noqa: BLE001 -- one job's failure must not stop the others
            behaviour.BehaviourJob.update1({"job_id": job["job_id"], "state": "waiting", "started_at": None})
            errors.append(f"Behaviour: job {job['job_id']} failed and waits for the next pass: "
                          f"{type(exc).__name__}: {exc}")
            continue
    return written, errors
