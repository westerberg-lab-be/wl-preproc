"""What `GET /behaviour/results` and `GET /behaviour/results/<id>/<path>` do
(design spec `2026-12-07-behaviour-job-design.md` section 7).

`handler.py` owns HTTP and imports no DataJoint; this module owns the
database, as `nwb.py` does for `GET /nwb`. A result is listed once it is
finished and never changes after, so the log's cursor is its `result_id`.
A file is served only when the result lists it, only from inside that
result's own folder, and only while its bytes still hash as recorded."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from wl_xpreproc.contracts.protocol import BehaviourResults
from wl_xpreproc.responder.nwb import _key_json
from wl_xpreproc.schema import DEFAULT_PREFIX

_TYPES = {".json": "application/json", ".png": "image/png"}
_NOT_FOUND = (404, "application/json", b'{"error": "not found"}')


def _iso(moment):
    return None if moment is None else moment.isoformat()


def list_results(since: int | None, limit: int | None = None, prefix: str = DEFAULT_PREFIX) -> dict:
    """Every result after `since` (all when None), oldest first; `limit`
    keeps the first of them, and the cursor is the page's last id (`since`,
    or 0, on an empty page). A few queries for the page, never one a row."""
    from wl_xpreproc.schema import behaviour
    from wl_xpreproc.schema import nwb as nwb_schema

    behaviour.activate(prefix=prefix)
    nwb_schema.activate(prefix=prefix)
    restriction = "TRUE" if since is None else f"result_id > {int(since)}"
    rows = (behaviour.BehaviourResult & restriction).to_dicts(order_by="result_id")
    if limit is not None:
        rows = rows[:limit]
    if not rows:
        return BehaviourResults.model_validate({"cursor": since or 0, "results": []}).model_dump(mode="json")
    job_keys = [{"job_id": job_id} for job_id in {row["job_id"] for row in rows}]
    result_keys = [{"result_id": row["result_id"]} for row in rows]
    jobs = {job["job_id"]: job for job in (behaviour.BehaviourJob & job_keys).to_dicts()}
    keys: dict[int, list[str]] = {}
    for row in (behaviour.BehaviourJob.Key & job_keys).to_dicts(order_by="idempotency_key"):
        keys.setdefault(row["job_id"], []).append(row["idempotency_key"])
    files: dict[int, list[dict]] = {}
    for row in (behaviour.BehaviourResult.File & result_keys).to_dicts(order_by="path"):
        files.setdefault(row["result_id"], []).append({k: row[k] for k in ("path", "n_bytes", "sha256")})
    refused: dict[int, list[dict]] = {}
    for row in (behaviour.BehaviourResult.Refused & result_keys).to_dicts(order_by="path"):
        refused.setdefault(row["result_id"], []).append({k: row[k] for k in ("path", "n_bytes", "bound", "reason")})
    activation_fields = ("subject", "session_datetime", "montage_id", "activation_id")
    activations = [{k: job[k] for k in activation_fields} for job in jobs.values()]
    identifiers = {tuple(row[k] for k in activation_fields): row["nwb_identifier"]
                   for row in (nwb_schema.NwbFile & activations).proj("nwb_identifier").to_dicts()}
    results = []
    for row in rows:
        job = jobs[row["job_id"]]
        activation = {k: job[k] for k in activation_fields}
        results.append({
            "result_id": row["result_id"], "job_id": row["job_id"], "origin": job["origin"],
            "idempotency_keys": keys.get(row["job_id"], []) if job["origin"] == "wl_works" else [],
            "activation": _key_json(activation),
            "identifier": identifiers.get(tuple(activation[k] for k in activation_fields), ""),
            "task": row["task"],
            "run_numbers": None if job["run_numbers"] is None else json.loads(job["run_numbers"]),
            "tree": job["tree"], "outcome": row["outcome"], "status": row["status"], "reason": row["reason"],
            "commits": {name: row[f"commit_{name}"] for name in ("wl_xeval", "wl_xtasks", "wl_xcon", "wl_xpreproc")},
            "started_at": _iso(job["started_at"]), "finished_at": _iso(row["finished_at"]),
            "files": files.get(row["result_id"], []), "refused": refused.get(row["result_id"], []),
        })
    return BehaviourResults.model_validate({"cursor": rows[-1]["result_id"], "results": results}).model_dump(
        mode="json")


def result_file(root: Path, result_id: int, path: str, prefix: str = DEFAULT_PREFIX) -> tuple[int, str, bytes]:
    """`(status, content type, body)` for one file of a result. A path the
    result does not list is a 404, checked before the filesystem is touched;
    a refused one a 404 carrying the refusal's reason; one that resolves
    outside the result's folder a 404; one whose bytes no longer hash as
    recorded a 500, never served."""
    from wl_xpreproc.schema import behaviour

    behaviour.activate(prefix=prefix)
    where = {"result_id": int(result_id), "path": path}
    listed = (behaviour.BehaviourResult.File & where).to_dicts()
    if not listed:
        refusals = (behaviour.BehaviourResult.Refused & where).to_dicts()
        if refusals:
            body = {"error": f"result {result_id}'s {path} was refused: {refusals[0]['reason']}"}
            return 404, "application/json", json.dumps(body).encode("utf-8")
        return _NOT_FOUND
    content_type = _TYPES.get(Path(path).suffix)
    folder = (Path(root) / "results" / str(int(result_id))).resolve()
    target = (folder / path).resolve()
    if content_type is None or not target.is_relative_to(folder) or not target.is_file():
        return _NOT_FOUND
    body = target.read_bytes()
    if hashlib.sha256(body).hexdigest() != listed[0]["sha256"]:
        error = {"error": f"result {result_id}'s {path} changed on disk"}
        return 500, "application/json", json.dumps(error).encode("utf-8")
    return 200, content_type, body
