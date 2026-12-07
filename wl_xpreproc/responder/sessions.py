"""What `GET /sessions` does (design spec
`2026-10-01-session-listing-and-run-requests-design.md` section 2.1).

`handler.py` owns HTTP and imports no DataJoint; this module owns the
database, as `nwb.py` does for `GET /nwb`. **It never writes**: the daemon's
listing stage is `ingest.SessionChange`'s one writer. An entry is the session
as it stands now, assembled as the stage assembles the entries it hashes:
each table read once for every session listed, then one entry per session.
"""

from __future__ import annotations

from wl_xpreproc.contracts.protocol import SessionListing
from wl_xpreproc.schema import DEFAULT_PREFIX


def list_sessions(since: int | None, limit: int | None = None, prefix: str = DEFAULT_PREFIX) -> dict:
    """Every session whose entry changed after `since` (all of them when
    None), in the order of their latest change, and the cursor to send next:
    the first `limit` of them when `limit` is given, and the cursor is then the
    latest `change_seq` on the page (`since`, or 0, on an empty one)."""
    from wl_xpreproc.listing import entry
    from wl_xpreproc.schema import core, ephys, ingest, timebase

    for module in (ingest, core, ephys, timebase):
        module.activate(prefix=prefix)
    changes = ingest.SessionChange if since is None else ingest.SessionChange & f"change_seq > {int(since)}"
    latest: dict[tuple, int] = {}
    for change in changes.proj("subject", "session_datetime").to_dicts():
        session = (change["subject"], change["session_datetime"])
        latest[session] = max(latest.get(session, 0), change["change_seq"])
    page = sorted(latest.items(), key=lambda item: item[1])[:limit]
    cursor = max((seq for _session, seq in page), default=since or 0)
    facts = entry.gather_all([{"subject": subject, "session_datetime": moment} for (subject, moment), _seq in page])
    sessions = []
    for (subject, moment), _seq in page:
        try:
            sessions.append(entry.build_entry(facts[(subject, moment)]))
        except Exception as exc:
            # Still a 500, which wl.works retries; naming the session is what
            # lets someone fix it (final review M5).
            raise RuntimeError(f"session {subject} at {moment.isoformat()}: {type(exc).__name__}: {exc}") from exc
    return SessionListing.model_validate({"cursor": cursor, "sessions": sessions}).model_dump(mode="json")
