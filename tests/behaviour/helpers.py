"""Rows for a canonical NWB file the behaviour job can analyse, planted
directly (no session generated): the database rows the job reads, and a small
stand-in file at its placement. A plain function, not a fixture, so
`tests/responder/` can import it too (ledger pre-flight ruling)."""

from __future__ import annotations

import datetime
from pathlib import Path

NOW = datetime.datetime(2027, 1, 5, 12, 0)


def placed_canonical(
    subject: str,
    *,
    prefix: str,
    share_root: Path,
    runs: dict[int, str | None],
    task_files: dict[int, str] | None = None,
    demo: bool = False,
    placed: bool = True,
    role: str = "canonical",
    status: str = "written",
    session_datetime: datetime.datetime | None = None,
) -> dict:
    """A file of `role` for a session whose runs record `runs` (run number ->
    the start row's `task`), with `task_files` (run number -> `task_file`)
    where given. Placed on the slow share under `share_root` unless
    `placed` is False. Returns the activation key."""
    from wl_xpreproc import daemon
    from wl_xpreproc.nwb.publish import insert_change
    from wl_xpreproc.schema import core, pipeline, request
    from wl_xpreproc.schema import nwb as nwb_schema

    daemon.activate_all(prefix=prefix)
    pipeline.lab.Lab.insert1({"lab": "wl", "lab_name": "Westerberg", "address": "y", "time_zone": "UTC"},
                             skip_duplicates=True)
    pipeline.subject.Subject.insert1({"subject": subject, "sex": "M", "subject_birth_date": datetime.date(2020, 1, 1),
                                      "subject_description": ""}, skip_duplicates=True)
    session = {"subject": subject, "session_datetime": session_datetime or datetime.datetime(2027, 1, 5, 9, 0)}
    pipeline.Session.insert1(session, skip_duplicates=True)
    for number, task in runs.items():
        core.Run.insert1({**session, "run_number": number, "task_type": 0, "run_start_time": 10.0 * number,
                          "run_stop_time": 10.0 * number + 9.0, "closed": 1}, skip_duplicates=True)
        core.RunRecord.insert1({**session, "run_number": number, "task": task}, skip_duplicates=True)
        if task_files and number in task_files:
            core.RunConfig.insert1({**session, "run_number": number, "task_file": task_files[number]},
                                   skip_duplicates=True)
    if demo:
        core.SessionDemo.insert1({**session, "gaze": "mouse"}, skip_duplicates=True)
    core.Montage.insert1({**session, "montage_id": 1, "start_s": 0.0, "end_s": 1000.0}, skip_duplicates=True)
    request.Request.insert1({"idempotency_key": f"{subject}-canonical", "task_type": "neural", "origin": "wl_works",
                             "payload": {}, "requested_at": NOW}, skip_duplicates=True)
    key = {**session, "montage_id": 1, "activation_id": 1}
    request.Activation.insert1({**key, "role": role, "request_key": f"{subject}-canonical", "created_at": NOW},
                               skip_duplicates=True)
    identifier = f"{subject}_2027-01-05_01_m1_a1"
    nwb_schema.NwbFile.insert1({**key, "status": status, "built_at": NOW, "nwb_identifier": identifier},
                               skip_duplicates=True)
    insert_change(key, "built")
    if placed:
        relative = f"nwb/{subject}/{identifier}.nwb"
        target = Path(share_root) / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"not an nwb file; the stand-in wlxe never opens it")
        insert_change(key, "published", {"tier": "slow", "host": "nas", "share": "slow", "path": relative,
                                         "n_bytes": target.stat().st_size})
    return key
