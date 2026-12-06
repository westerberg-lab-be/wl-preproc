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
`wlpp reclaim` uses, which checks the predicate, the artifact's proof and
the scratch copy against it again before anything is changed."""

from __future__ import annotations

import datetime
from pathlib import Path

from wl_preproc.schema import DEFAULT_PREFIX

AUTO_RECLAIM_GRACE_DAYS = 7
AUTO_RECLAIM_PER_PASS = 5


def published_since(session_key: dict) -> datetime.datetime | None:
    """When the session's canonicals were last published: the newest of each
    current montage's canonical's latest `published` change, naive UTC as
    stored. None where a current montage has no canonical, or one never
    published, or the session has no montage."""
    from wl_preproc.schema import core, request
    from wl_preproc.schema import nwb as nwb_schema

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


def eligible(now: datetime.datetime, *, prefix: str = DEFAULT_PREFIX, grace_days: int = AUTO_RECLAIM_GRACE_DAYS,
             limit: int = AUTO_RECLAIM_PER_PASS) -> list[dict]:
    """The sessions the daemon may free now (`now` naive UTC), the
    longest-published first, at most `limit`: archived, not freed, published
    `grace_days` ago, and every reclamation condition passing unforced. Each
    condition is asked with the session's own verifications as its expected
    files; `free_session` counts them again from the scratch copy before
    freeing anything."""
    from wl_preproc.archive import reclaim
    from wl_preproc.archive.scratch import currently_freed
    from wl_preproc.schema import archive, pipeline

    archive.activate(prefix=prefix)
    freed = {(row["subject"], row["session_datetime"]) for row in currently_freed(prefix=prefix)}
    ready = []
    for key in (pipeline.Session & archive.ArchiveArtifact).proj().to_dicts():
        if (key["subject"], key["session_datetime"]) in freed:
            continue
        since = published_since(key)
        if since is None or now - since < datetime.timedelta(days=grace_days):
            continue
        predicate = reclaim.reclaim_conditions(key, len(archive.ArchiveVerification & key), prefix=prefix)
        if predicate.forced or not all(condition.passed for condition in predicate.conditions):
            continue
        ready.append((since, key))
    return [key for _since, key in sorted(ready, key=lambda pair: pair[0])[:limit]]


def auto_reclaim(nas_root: Path, *, prefix: str = DEFAULT_PREFIX,
                 now: datetime.datetime | None = None) -> tuple[list[dict], list[str]]:
    """Free each `eligible` session through `free_session`, recorded as the
    daemon's. Returns what was freed (`{**key, "bytes_freed"}`) and a line per
    refusal or error: a session `free_session` refuses is left for the next
    pass, and the others are still freed."""
    from wl_preproc.archive.scratch import Refused, free_session, recorded_session_dir
    from wl_preproc.archive.stage import nas_root_for_subject

    now = now or datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    freed, errors = [], []
    for key in eligible(now, prefix=prefix):
        try:
            session_dir = Path(recorded_session_dir(key, prefix=prefix))
            bytes_freed = free_session(session_dir, key, nas_root_for_subject(nas_root, key), prefix=prefix,
                                       freed_by="daemon")
        except Refused as error:
            errors.append(f"auto-reclaim {key['subject']} {key['session_datetime']}: refused: {error}")
        except Exception as error:  # noqa: BLE001 -- one session's failure never stops the others
            errors.append(f"auto-reclaim {key['subject']} {key['session_datetime']}: {type(error).__name__}: {error}")
        else:
            freed.append({**key, "bytes_freed": bytes_freed})
    return freed, errors
