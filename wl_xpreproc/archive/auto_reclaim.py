"""Automatic reclamation: which sessions the daemon may free, and freeing
them (design spec `2026-12-06-auto-reclaim-design.md`; the requester's
rulings of 2026-11-21 and 2026-12-06).

**Only what a person could free, and less.** A session is eligible when
every condition of `archive/reclaim.py::reclaim_conditions` passes on its own
merits (none overridden: a force, which lets a person free a tier-D session
or one without its canonical, never lets the daemon), and every current
montage's canonical was last published at least `AUTO_RECLAIM_GRACE_DAYS`
ago. At most `AUTO_RECLAIM_PER_PASS` are freed a pass, the longest-published
first. Each is freed by `archive/scratch.py::free_session`, the function
`wlxpp reclaim` uses, which checks the predicate, the artifact's proof and
the scratch copy against it again before anything is changed."""

from __future__ import annotations

import datetime
from pathlib import Path

from wl_xpreproc.schema import DEFAULT_PREFIX

AUTO_RECLAIM_GRACE_DAYS = 7
AUTO_RECLAIM_PER_PASS = 5


def published_since(session_key: dict) -> datetime.datetime | None:
    """When the session's canonicals were last published: the newest of each
    current montage's canonical's latest `published` change, naive UTC as
    stored. None where a current montage has no canonical, or one never
    published, or the session has no montage."""
    from wl_xpreproc.schema import core, request
    from wl_xpreproc.schema import nwb as nwb_schema

    live = (core.Montage & session_key) - core.RetiredMontage
    montages = sorted(int(m) for m in live.to_arrays("montage_id"))
    if not montages:
        return None
    times = []
    for montage_id in montages:
        current = request.current_canonical({**session_key, "montage_id": montage_id})
        if current is None:
            return None
        key = {k: current[k] for k in request.Activation.primary_key}
        rows = (nwb_schema.NwbChange & key & {"kind": "published"}).to_dicts(order_by="change_seq DESC", limit=1)
        if not rows:
            return None
        times.append(rows[0]["changed_at"])
    return max(times)


def _ready(*, prefix: str) -> list[tuple[datetime.datetime, dict]]:
    """Every session archived and not freed whose canonicals are published
    and every reclamation condition passes unforced, with when its grace
    starts, the longest-waiting first. The grace starts at its canonicals'
    latest publication, or at its latest rehydration where that is later: a
    session a person restored stays restored for a grace (the final review's
    I2)."""
    from wl_xpreproc.archive import reclaim
    from wl_xpreproc.archive.scratch import currently_freed
    from wl_xpreproc.schema import archive, pipeline

    archive.activate(prefix=prefix)
    freed = {(row["subject"], row["session_datetime"]) for row in currently_freed(prefix=prefix)}
    ready = []
    for key in (pipeline.Session & archive.ArchiveArtifact).proj().to_dicts():
        if (key["subject"], key["session_datetime"]) in freed:
            continue
        since = published_since(key)
        if since is None:
            continue
        predicate = reclaim.reclaim_conditions(key, len(archive.ArchiveVerification & key), prefix=prefix)
        if predicate.forced or not all(condition.passed for condition in predicate.conditions):
            continue
        rehydrated = (archive.ScratchRehydration & key).to_arrays("rehydrated_at")
        if len(rehydrated):
            since = max(since, max(rehydrated))
        ready.append((since, key))
    return sorted(ready, key=lambda pair: pair[0])


def _last_refusal(key: dict) -> dict | None:
    """The session's latest `AutoReclaimRefusal`, or None."""
    from wl_xpreproc.schema import archive

    rows = (archive.AutoReclaimRefusal & key).to_dicts(order_by="refused_at DESC", limit=1)
    return rows[0] if rows else None


def waiting(now: datetime.datetime, *, prefix: str = DEFAULT_PREFIX,
            grace_days: int = AUTO_RECLAIM_GRACE_DAYS) -> list[tuple[dict, datetime.datetime]]:
    """The sessions every condition clears that wait only on their grace, each
    with when it becomes free, for the daily report."""
    grace = datetime.timedelta(days=grace_days)
    return [(key, since + grace) for since, key in _ready(prefix=prefix) if now - since < grace]


def report_lines(freed: list[dict], waiting_rows: list[tuple[dict, datetime.datetime]],
                 due_rows: list[tuple[dict, str | None]] | None = None) -> list[str]:
    """The daily report's sections: the daemon's freeings of the last day
    (`ScratchReclamation` rows, `freed_by` `daemon`), the sessions waiting on
    their grace, and, where `due_rows` is given, those past it that a pass
    left (the final review's M4), each with its latest refusal."""
    lines = [f"## Freed automatically (24 h) — {len(freed)}", ""]
    lines += [f"- `{row['subject']}` @ {row['session_datetime']:%Y-%m-%d %H:%M} — "
              f"{row['bytes_freed'] / 1024**3:.1f} GiB, at {row['reclaimed_at']:%Y-%m-%d %H:%M}"
              for row in freed] or ["- none"]
    lines += ["", f"## Waiting on the grace before automatic freeing — {len(waiting_rows)}", ""]
    lines += [f"- `{key['subject']}` @ {key['session_datetime']:%Y-%m-%d %H:%M} — free from {free_on:%Y-%m-%d}"
              for key, free_on in waiting_rows] or ["- none"]
    if due_rows is not None:
        lines += ["", f"## Due for automatic freeing, not freed — {len(due_rows)}", ""]
        lines += [f"- `{key['subject']}` @ {key['session_datetime']:%Y-%m-%d %H:%M} — "
                  + (f"refused: {reason}" if reason else "waiting for a pass under the per-pass limit")
                  for key, reason in due_rows] or ["- none"]
    return lines


def _record_refusal(key: dict, now: datetime.datetime, reason: str) -> None:
    """Record that `free_session` refused the session at `now`."""
    from wl_xpreproc.schema import archive

    archive.AutoReclaimRefusal.insert1({**key, "refused_at": now, "reason": reason[:1000]})


def due(now: datetime.datetime, *, prefix: str = DEFAULT_PREFIX,
        grace_days: int = AUTO_RECLAIM_GRACE_DAYS) -> list[tuple[dict, str | None]]:
    """The sessions past their grace and not freed, each with the reason its
    latest refusal gave, or None: after a pass, these are what it left (over
    the per-pass limit, or refused), for the daily report."""
    grace = datetime.timedelta(days=grace_days)
    return [(key, (_last_refusal(key) or {}).get("reason"))
            for since, key in _ready(prefix=prefix) if now - since >= grace]


def eligible(now: datetime.datetime, *, prefix: str = DEFAULT_PREFIX, grace_days: int = AUTO_RECLAIM_GRACE_DAYS,
             limit: int | None = AUTO_RECLAIM_PER_PASS) -> list[dict]:
    """The sessions the daemon may free now (`now` naive UTC), the
    longest-waiting first, at most `limit` (None: all): archived, not freed,
    past their grace, every reclamation condition passing unforced, and not
    refused by `free_session` within a grace. Each condition is asked with the
    session's own verifications as its expected files; `free_session` counts
    them again from the scratch copy before freeing anything."""
    grace = datetime.timedelta(days=grace_days)
    keys = []
    for since, key in _ready(prefix=prefix):
        if now - since < grace:
            continue
        refusal = _last_refusal(key)
        if refusal is not None and now - refusal["refused_at"] < grace:
            continue
        keys.append(key)
    return keys if limit is None else keys[:limit]


def auto_reclaim(nas_root: Path, *, prefix: str = DEFAULT_PREFIX, now: datetime.datetime | None = None,
                 limit: int = AUTO_RECLAIM_PER_PASS) -> tuple[list[dict], list[str]]:
    """Free `eligible` sessions through `free_session`, recorded as the
    daemon's, walking the longest-waiting first until `limit` are freed.
    Returns what was freed (`{**key, "bytes_freed"}`) and a line per refusal
    or error. A session `free_session` refuses is recorded and skipped for a
    grace, so it never holds the queue, and the others are still freed. An
    unreachable share frees nothing, as archiving does not write to one.

    `nas_root` is the share root a person gives `wlxpp reclaim`: the artifact's
    recorded path already starts with its subject (the final review's C1)."""
    from wl_xpreproc.archive import stage
    from wl_xpreproc.archive.scratch import Refused, free_session, recorded_session_dir

    unreachable = stage.share_unreachable(nas_root)
    if unreachable is not None:
        return [], [f"auto-reclaim: {unreachable}; nothing freed"]
    now = now or datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    freed, errors = [], []
    for key in eligible(now, prefix=prefix, limit=None):
        if len(freed) >= limit:
            break
        where = f"auto-reclaim {key['subject']} {key['session_datetime']}"
        try:
            session_dir = Path(recorded_session_dir(key, prefix=prefix))
            bytes_freed = free_session(session_dir, key, nas_root, prefix=prefix, freed_by="daemon")
        except Refused as error:
            errors.append(f"{where}: refused: {error}")
            try:
                _record_refusal(key, now, str(error))
            except Exception as record_error:  # noqa: BLE001 -- the pass goes on; the refusal is still a line
                errors.append(f"{where}: refusal not recorded: {type(record_error).__name__}: {record_error}")
        except Exception as error:  # noqa: BLE001 -- one session's failure never stops the others
            errors.append(f"{where}: {type(error).__name__}: {error}")
        else:
            freed.append({**key, "bytes_freed": bytes_freed})
    return freed, errors
