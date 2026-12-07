"""Behaviour jobs and their frozen results (design spec
`2026-12-07-behaviour-job-design.md`).

`dj.Manual`, filled by the daemon's bespoke behaviour stage
(`behaviour/stage.py`), by `POST /jobs` (`behaviour/accept.py`) and by `wlxpp
behaviour rerun`: a job runs `wlxe` for up to its time limit under a
configured root, which a `dj.Computed.make()` inside populate's transaction
can neither hold for that long nor be given (spec section 5.1, after
`schema/nwb.py`'s reason)."""

from __future__ import annotations

import datajoint as dj

from wl_xpreproc.schema import DEFAULT_PREFIX, request

schema = dj.Schema()


@schema
class BehaviourJob(dj.Manual):
    definition = """
    # One run of wl-xeval asked for: by wl.works (one task of a file) or by
    # this host (every task of a file). Spec sections 3 and 4. Key: (job_id).
    job_id : int unsigned auto_increment
    ---
    -> request.Activation
    origin : enum('wl_works','auto')
    task = null : varchar(255)           # the declared name asked for; null for 'auto'
    run_numbers = null : varchar(4096)   # a JSON list, as asked; null for 'auto'
    tree : enum('live','side')           # 'side': only some of the task's runs (ruling 4)
    state : enum('waiting','running','finished')
    requested_at : datetime(6)
    started_at = null : datetime(6)
    finished_at = null : datetime(6)
    """

    class Key(dj.Part):
        definition = """
        # Every request the job answers: wl.works' keys, or this host's own
        # for 'auto'. A new key joins a job still in flight (spec 3.3).
        # Key: (job_id, idempotency_key).
        -> master
        -> request.Request
        """


@schema
class BehaviourResult(dj.Manual):
    definition = """
    # One finished result, written once and never changed: one (file, task),
    # or a job's error before any task was read. `result_id` is the results
    # log's cursor (spec section 7). Key: (result_id).
    result_id : int unsigned auto_increment
    ---
    -> BehaviourJob
    task = null : varchar(255)
    outcome : enum('ok','not_analysed','error')
    status = null : varchar(32)          # wl-xeval's manifest status for 'not_analysed'
    reason : mediumtext   # up to 64 KiB of wlxe's stderr (design spec section 5.3); '' when none
    commit_wl_xeval = null : varchar(64)
    commit_wl_xtasks = null : varchar(64)
    commit_wl_xcon = null : varchar(64)
    commit_wl_xpreproc = null : varchar(64)
    finished_at : datetime(6)
    """

    class File(dj.Part):
        definition = """
        # One file of the frozen copy, by its path inside the result (spec 6).
        # Key: (result_id, path).
        -> master
        path : varchar(512)
        ---
        n_bytes : bigint unsigned
        sha256 : char(64)
        """

    class Refused(dj.Part):
        definition = """
        # A file the copy refused whole: over its bound, a PNG without its
        # signature, or a link (spec 6). Key: (result_id, path).
        -> master
        path : varchar(512)
        ---
        n_bytes : bigint unsigned
        bound : bigint unsigned
        reason : varchar(1024)
        """


def activate(prefix: str = DEFAULT_PREFIX) -> None:
    """Bind these tables to `{prefix}behaviour`. Idempotent."""
    request.activate(prefix=prefix)
    if not schema.is_activated():
        schema.activate(f"{prefix}behaviour", create_tables=True)
