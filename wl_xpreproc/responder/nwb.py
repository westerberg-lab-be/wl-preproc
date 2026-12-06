"""What `GET /nwb` and `PUT /nwb/active` do (design spec
`2026-09-29-nwb-publishing-design.md` sections 5 and 6).

`handler.py` owns HTTP and imports no DataJoint; this module owns the
database, as `jobs.py` does for `POST /jobs`, and `server.py` wires the two
together under the responder's one lock."""

from __future__ import annotations

import datetime

from wl_xpreproc.contracts.protocol import ActiveSetRequest, ActiveSetResponse, NwbListing
from wl_xpreproc.schema import DEFAULT_PREFIX

_KEY = ("subject", "session_datetime", "montage_id", "activation_id")


def _key_json(key: dict) -> dict:
    moment = key["session_datetime"]
    if isinstance(moment, datetime.datetime) and moment.tzinfo is not None:
        moment = moment.astimezone(datetime.timezone.utc).replace(tzinfo=None)
    return {"subject": key["subject"], "session_datetime": moment.isoformat(),
            "montage_id": int(key["montage_id"]), "activation_id": int(key["activation_id"])}


def list_files(since: int | None, limit: int | None = None, prefix: str = DEFAULT_PREFIX) -> dict:
    """Every activation whose file changed after `since` (all of them when
    None): its status, where its file is now, and its description. Ordered by
    each file's latest change; `limit` keeps the first of them, and the cursor
    is the latest `change_seq` on the page (`since`, or 0, on an empty one)."""
    from wl_xpreproc.nwb.publish import activation_tuple, key_of, placement_history
    from wl_xpreproc.schema import core
    from wl_xpreproc.schema import nwb as nwb_schema
    from wl_xpreproc.schema import request as request_schema

    nwb_schema.activate(prefix=prefix)
    changes = nwb_schema.NwbChange.proj(*_KEY).to_dicts() if since is None else \
        (nwb_schema.NwbChange & f"change_seq > {int(since)}").proj(*_KEY).to_dicts()
    latest_seq: dict[tuple, int] = {}
    for change in changes:
        moment = activation_tuple(change)
        latest_seq[moment] = max(latest_seq.get(moment, 0), change["change_seq"])
    page = sorted(latest_seq, key=latest_seq.get)[:limit]
    cursor = max((latest_seq[moment] for moment in page), default=since or 0)
    on_page = set(page)
    keys = list({activation_tuple(change): key_of(change) for change in changes
                 if activation_tuple(change) in on_page}.values())
    # Two queries for the whole listing, not two per file, and only the
    # columns it returns (the final review's M2).
    rows = {activation_tuple(row): row for row in (nwb_schema.NwbFile & keys).proj(
        "nwb_identifier", "status", "reason", "description").to_dicts()} if keys else {}
    # Which activation supersedes which: the old file stays, marked.
    successor = {}
    montages = list({(k["subject"], k["session_datetime"], k["montage_id"]): {
        "subject": k["subject"], "session_datetime": k["session_datetime"], "montage_id": k["montage_id"]}
        for k in keys}.values())
    if montages:
        for row in (request_schema.Activation & montages & "supersedes IS NOT NULL").to_dicts():
            successor[(row["subject"], row["session_datetime"], row["montage_id"], row["supersedes"])] = \
                row["activation_id"]
    # Which montages a positions reopen retired, and at which seq: each of
    # their files is superseded by that correction (reopen-positions spec
    # 2026-11-28 section 4.3; plan decision D13). Once for the page.
    retired = {(row["subject"], row["session_datetime"], row["montage_id"]): int(row["positions_seq"])
               for row in (core.RetiredMontage & montages).to_dicts()} if montages else {}
    latest = {activation: history[-1] for activation, history in placement_history(keys).items()}
    files = []
    for moment in page:
        row, placement, key = rows[moment], latest.get(moment), key_of(rows[moment])
        files.append({
            "activation": _key_json(key),
            "identifier": row["nwb_identifier"],
            "status": row["status"],
            "reason": row["reason"],
            "placement": None if placement is None else {
                field: placement[field] for field in ("tier", "host", "share", "path", "n_bytes")},
            "description": row["description"],
            "superseded_by": successor.get((key["subject"], key["session_datetime"], key["montage_id"],
                                            key["activation_id"])),
            "superseded_by_positions_seq": retired.get((key["subject"], key["session_datetime"],
                                                        key["montage_id"])),
        })
    return NwbListing.model_validate({"cursor": cursor, "files": files}).model_dump(mode="json")


def set_active(request: ActiveSetRequest, prefix: str = DEFAULT_PREFIX) -> dict:
    """Record the whole active set as received; name the activations this
    host has no row for yet. The placement stage acts on it next pass."""
    from wl_xpreproc.schema import nwb as nwb_schema
    from wl_xpreproc.schema import request as request_schema

    nwb_schema.activate(prefix=prefix)
    activations = [_key_json(key.model_dump()) for key in request.activations]
    nwb_schema.ActiveSet.insert1({
        "received_at": datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None),
        "requested_by": request.requested_by,
        "activations": activations,
    })
    unknown = [key for key in activations
               if not request_schema.Activation & {**key, "session_datetime": datetime.datetime.fromisoformat(
                   key["session_datetime"])}]
    return ActiveSetResponse.model_validate({"accepted": len(activations), "unknown": unknown}).model_dump(mode="json")
