"""The daily status report, per spec section 11.

Writes a dated file and prints it. Both, so a future `cron ... | mail` needs no
change here and the accumulating history answers "when did scratch start
filling up?" without anyone having planned for the question — a question this
file could not actually answer until the disk line below started measuring the
storage root it was handed instead of `/`. See the `scratch_headroom` call.

Reads and never writes.
"""

from __future__ import annotations

import dataclasses
import datetime
from pathlib import Path

from wl_sync.clock import BARCODE_EPOCH

from wl_xpreproc.cli.doctor import scratch_headroom
from wl_xpreproc.eye.detect.geometry import PER_AXIS, TRUE_ANGLE, UNSTATED_GEOMETRY
from wl_xpreproc.schema import DEFAULT_PREFIX
from wl_xpreproc.timebase.bridges import BRIDGE_SOURCES
from wl_xpreproc.timebase.segments import (
    ONE_RATE_TIMEBASES,
    SEGMENT_BRIDGED_DEVICE,
    SEGMENT_BRIDGED_TASK_PC,
    SEGMENT_SESSION_TIME,
    SPLIT_CLOCK_PPM,
)

#: The roles of a sync box segment placed in session time: session time's
#: own clock's, and a clock a bridge placed (design spec
#: `2026-12-01-syncbox-bridges-design.md` section 5.1).
_PLACED_ROLES = (SEGMENT_SESSION_TIME, SEGMENT_BRIDGED_DEVICE, SEGMENT_BRIDGED_TASK_PC)

# Ingested is windowed to 24 h because "what landed since yesterday's report"
# is the question that section answers. Quarantine is not the same question and
# does not get the same window.
#
# Unwindowed was wrong: the section rendered the entire table forever, so a
# `failed_at` from two years ago was still listed as though it were news, and
# the section only ever grew. 24 h is wrong in the other direction: a session
# that fails late on a Friday would drop off Monday's report -- the exact case
# where the row most needs a human, since nobody was there to act on it when it
# was fresh. Seven days covers a weekend plus the working days either side of
# it, which is the real latency of someone noticing a quarantine and doing
# something about it.
#
# Rows older than the window are counted on their own line rather than silently
# dropped, the same reason `_NOT_YET_REPORTED` exists: "the table holds nothing
# older" and "you are not being shown what is older" must never render
# identically.
_QUARANTINE_WINDOW_DAYS = 7

# Spec section 9 rules that a quarantine row is history: a session that was
# quarantined, fixed, and re-ingested keeps its row, with nothing marking it
# resolved -- deliberately, because there is nothing to clean up. That is also
# why that session legitimately appears under BOTH Ingested and Quarantined in
# one report, which without a recency mark reads as a contradiction rather than
# as the repair story it is. So this does not invent a resolution mechanism it
# was told not to invent; it makes age visible, so an entry from six days ago
# sitting beside an Ingested line for the same session reads as "that is the
# one that got fixed". Rows are printed newest first for the same reason.
_QUARANTINE_NEW_HOURS = 24

# `detail` is the column that makes a quarantine row actionable -- for
# `checksum_mismatch` it holds the offending file paths, which is the whole
# point of spec section 5.4 -- and it was not rendered at all. It is a blob,
# so it can hold anything a caller put there, including a real NumPy array:
# this project's own shared test database has exactly one such row in
# `Quarantine.detail`, planted on purpose by
# `tests/schema/test_guardrails.py::test_every_blob_attribute_round_trips_
# an_array`. `_compact`/`_detail_summary` below are written to be safe
# against it regardless -- see their own docstrings -- but no test
# currently exercises the renderer against that row: its `failed_at` is
# fixed at 2026-01-01, which ages out of `_QUARANTINE_WINDOW_DAYS` above
# long before this function ever queries `Quarantine`, in any test
# collection order. These bound what one row can do to the report either
# way: a summary an operator can act on, never the whole payload.
_DETAIL_MAX_CHARS = 400
_DETAIL_MAX_ITEMS = 6

# Categories spec section 10 names that nothing can count yet. Listed rather
# than omitted: a silently missing section is indistinguishable from an empty
# one, and "no failures" must never render the same as "failures are not
# counted".
_NOT_YET_REPORTED = (
    ("Populated / failed", "1c-4 — nothing computes until the timebase stage exists"),
    ("Tier-D sessions", "1c-4 — the tier is derived from fit residuals"),
    ("Eye-detector outliers", "Phase 3 — the eye branch"),
)

# `Outcome.DEFERRED` (wl_xpreproc/ingest/watcher.py) postdates this report's own
# spec section and writes no row anywhere -- not `Ingestion`, not `Quarantine`
# -- when a session's paramset registration hits genuine database contention
# (`paramset.ContentionExhausted`: `paramset.register`'s own bounded retry
# loop exhausting every attempt to allocate a fresh index under real
# concurrent writers). It is not a stalled transfer either: the session IS
# complete, so `is_stalled` (wl_xpreproc/ingest/sentinel.py) reports it as not
# stalled on that basis alone, before the quiet-for-`STALL_AFTER_S` check ever
# runs -- confirmed directly from that function's own short-circuit. So a
# deferred session is invisible to every section above built from durable
# state, structurally, not by omission, and is named here for the identical
# reason `_NOT_YET_REPORTED` is: silence would read as "nothing happened", or
# worse, as "ingested", to a reader with no way to tell the difference from
# the report's own text.
#
# This is safe only because the catch that produces DEFERRED is narrow
# (`ContentionExhausted` specifically, never DataJoint's whole error tree --
# see that exception's own docstring in wl_xpreproc/schema/paramset.py) and
# genuine contention is transient by construction: the session is retried
# from scratch on the next `wlxpp ingest` scan and ordinarily clears on its
# own. Unlike the three placeholders above, no future sub-project makes this
# section countable from what this report reads -- there is no row for one to
# eventually query, by design (spec section 13 excludes a lock, which is why
# registration can race at all) -- so this stays prose rather than a
# placeholder waiting on a task number.
_DEFERRED_NOTE = (
    "Not counted above, on purpose. `wlxpp ingest` can set a session aside for "
    "one scan pass (`Outcome.DEFERRED`) when registering its parameters hits "
    "genuine database contention -- its own bounded retry loop exhausting "
    "every attempt to claim a fresh index under real concurrent writers. "
    "That is a database condition, not a defect in the session's own files, "
    "so it writes **no row anywhere**: not `Ingestion`, not `Quarantine`. It "
    "is not a stalled transfer either -- the session itself is complete, "
    "which is exactly why it reports as not stalled rather than stalled.\n\n"
    "A deferred session is not lost: it is retried from scratch on the next "
    "`wlxpp ingest` scan and ordinarily clears on its own, since the "
    "condition this report can name (`paramset.ContentionExhausted`) is "
    "narrow and transient by construction. If a session seems to be missing "
    "from every section above, check that scan's own stdout for a "
    "`[deferred]` line naming it directly -- this report has no durable "
    "record of a pass that deferred rather than landed or quarantined."
)

# Task-11 brief, Controller ruling D: a persistent step-2 skip (design spec
# `docs/superpowers/specs/2026-08-30-eye-ohdpi-calibration-and-gaze-design.md`
# section 8, and that same document's section 10 open question 3) is worth
# noticing precisely because no individual session reveals it -- but nothing
# in `schema/eye.py::EyeCalibration` records whether a `.bhv2` was even
# found. `read_online_map`'s own `None` return (`eye/calibration.py`)
# already collapses every step-2 non-outcome -- no `.bhv2` found, one found
# but unreadable, one found but with no usable calibration inside it -- into
# a single `None` signal upstream of this report (that function's own
# docstring: absence and a present-but-unusable `Bhv2Calibration` reach
# `None` from `as_calibration_map` by two different mechanisms -- `a is None` for
# the first, a non-six-element `a` for the second, per `bhv2.py`'s own
# `present = a is not None`; "Unparseable is different in kind... caught
# here"), and
# `resolve_calibration`'s reason text never names which fallback source was
# tried and rejected versus never offered at all -- so the
# `calibration_source` breakdown below cannot tell any of those apart
# either. Named here rather than silently rendered as though the breakdown
# were complete: the same "a missing distinction must never render
# identically" principle this module's own docstring states one level up
# for a missing vs. empty section, applied to a single line within one
# instead of a whole section.
_EYE_ONLINE_GAP_NOTE = (
    "this breakdown cannot separate a session whose online calibration was "
    "tried and rejected from one where no `.bhv2` was ever found -- "
    "nothing in `EyeCalibration` records whether a `.bhv2` was found at all, "
    "so both render identically here, folded into whichever source the "
    "session actually resolved to"
)

# Task-9 brief: `_unusable_fractions`' own docstring has the full reasoning;
# this is the sentence rendered beside the numbers themselves, the same
# "name the gap rather than let a heading alone imply it is closed" move
# `_EYE_ONLINE_GAP_NOTE` above makes for a different one.
_DETECTION_LOWER_BOUND_NOTE = (
    "these are OpenIrisDPI's own signal-quality checks, not a correctness "
    "check on what the tracker reported -- a sample the tracker mis-measured "
    "but did not itself flag stays eligible for detection, so the true "
    "unusable fraction can only be higher than what is shown here"
)


def _compact(value) -> str:
    """One `detail` value as a single line, bounded, never raising.

    Whitespace is collapsed rather than preserved: a `detail["error"]` holding
    a multi-line pydantic ValidationError would otherwise break out of the
    markdown bullet it sits in and silently reformat the rest of the section.

    Nothing here tests truthiness of a value or compares it -- `bool(array)`
    and `array == x` are exactly what a NumPy value in this column makes
    unsafe (see `_DETAIL_MAX_CHARS`). `str()` of an oversized array is
    summarized by NumPy itself and then bounded again here regardless.
    """
    if isinstance(value, dict):
        return "{" + " ".join(f"{k}={_compact(v)}" for k, v in value.items()) + "}"
    if isinstance(value, list | tuple):
        shown = [_compact(item) for item in value[:_DETAIL_MAX_ITEMS]]
        rest = len(value) - len(shown)
        return "; ".join(shown) + (f" (+{rest} more)" if rest > 0 else "")
    text = " ".join(str(value).split())
    return text if len(text) <= _DETAIL_MAX_CHARS else text[: _DETAIL_MAX_CHARS - 1] + "…"


def _detail_summary(detail) -> str:
    """Enough of a `Quarantine.detail` blob to act on, on one line."""
    if detail is None:
        return ""
    if isinstance(detail, dict):
        if not detail:
            return ""
        text = ", ".join(f"{key}={_compact(value)}" for key, value in detail.items())
    else:
        text = _compact(detail)
    return text if len(text) <= _DETAIL_MAX_CHARS else text[: _DETAIL_MAX_CHARS - 1] + "…"


def _quarantine_lines(row: dict, new_since: datetime.datetime) -> list[str]:
    """One quarantine row: what failed, whose session it was, and why.

    `subject`/`session_dt` are nullable by design (spec section 9: best
    effort, since the worst failure this pipeline has is the unparseable
    manifest that would have yielded them) and are shown when they are there,
    because "a quarantine report naming an animal and a date is far more
    useful than one naming a path" -- that section's own words, and the
    justification it gives for the two columns existing at all.
    """
    who = ""
    if row.get("subject") and row.get("session_dt"):
        who = f" — `{row['subject']}` @ {row['session_dt']:%Y-%m-%d %H:%M}"
    elif row.get("subject"):
        who = f" — `{row['subject']}`"
    elif row.get("session_dt"):
        who = f" — session {row['session_dt']:%Y-%m-%d %H:%M}"
    new = " **(new)**" if row["failed_at"] > new_since else ""
    head = (
        f"- `{row['session_dir']}` — **{row['reason']}**{who} — "
        f"failed {row['failed_at']:%Y-%m-%d %H:%M}{new}"
    )
    detail = _detail_summary(row["detail"])
    return [head, f"  - {detail}"] if detail else [head]


def _verified_archives(
    prefix: str = DEFAULT_PREFIX, nas_root: Path | None = None
) -> list[dict] | None:
    """Every archived session whose every RECORDED `ArchiveVerification` row
    matched AND whose completion sentinel is confirmed present on the NAS
    itself -- an approximation of design spec section 5.2 condition 2, not
    that condition itself, and the difference is worth stating precisely
    (review round: an earlier version of this docstring overclaimed the two
    were the same thing). Condition 2, as `archive/reclaim.py`'s own
    `reclaim_conditions` implements it, compares `len(matched)` against
    `expected_file_count` -- a count read fresh from the session's DONE
    markers on every call. This function compares `len(matched)` against
    `len(verifications)`, the row count ALREADY on record, and reads no
    marker at all. The two agree whenever verification ran to completion and
    the session's file set has not changed since -- true of every session
    this codebase can currently produce -- and diverge only if a session's
    DONE markers gained files after its `ArchiveVerification` rows were
    written, a case nothing in this design currently creates. That gap is
    accepted deliberately here: this function is called from `build_report`
    (see below) and from `cli/main.py`'s `_staged_entries` (`wlxpp
    tape-manifest`), and re-reading every archived session's DONE markers
    from disk for a rows-only "is this staged for a cartridge" question would
    reintroduce the exact per-session filesystem cost review moved OUT of
    the responder's hot path for `_unreclaimed_sessions` below -- see that
    function's own docstring.

    **The sentinel check is not the same accepted gap.** Found in review
    (Task 10 whole-branch pass, part of the BLOCKING finding): this function
    used to read only DATABASE rows, never the filesystem, so a partial NAS
    publish -- `copytree`/`manifest_digest` raising mid-`archive_session`,
    the exact failure this design most expects -- that left a STALE prior
    row in place (fixed separately, in `archive/stage.py::archive_session`)
    would still have been reported here as verified even after that fix,
    for a session `archive_session` had never actually gotten to insert a
    fresh row for at all: a row-only read cannot distinguish "confirmed
    whole" from "a write that never finished", which is `SENTINEL_NAME`'s
    entire declared purpose (`archive/stage.py`'s own module docstring:
    "a half-copied artifact and a finished one are the same observation"
    without it) -- and before this fix NOTHING outside tests ever read it.
    `nas_root` is `None`-able and FAILS CLOSED: absent, no row can ever
    verify (see the `is None` branch below), because "not checked" must
    never render as "checked, and it passed" -- the identical reasoning
    `daemon.run_once`'s `archived: None` already applies to the archival
    stage itself. Returns `None` outright (not `[]`) in that case, so a
    caller can render "not checked" instead of a fabricated "0 verified" --
    the same `count_stale_jobs`-style distinction, applied here.

    An `ArchiveArtifact` row with ZERO `ArchiveVerification` children is not
    verified -- the same `len(matched) > 0` trap `archive/reclaim.py`'s own
    `every_file_verified` condition guards against (task-7 Controller ruling
    B) -- so an artifact nothing has checked yet never reads as though it had.

    Shared by two callers that must never define "verified" two different
    ways: `cli/main.py`'s `_staged_entries` (`wlxpp tape-manifest` -- a session
    staged for a cartridge and a session whose rig may clear its copy are the
    identical fact, design spec section 3.2's own words, "the same list
    section 5.2 already computes, read for a different purpose") and
    `build_report` below. Living here rather than in a third module: this
    file's whole job is already "read state, never write" (see this module's
    own docstring), and this predicate reads, nothing else -- reading the
    sentinel's mere presence is still reading, not writing. Underscored and
    imported across a module boundary anyway, the same as `_candidate_dirs`
    below in `gather_readings` -- package-internal, not public API, and this
    docstring is what names both callers.

    Not called from `gather_readings`/`Readings` (moved out in review, along
    with `_unreclaimed_sessions` below -- see that function's own docstring
    for the reason: this predicate is cheap on its own, but living beside
    the other one inside `gather_readings` put both on `build_health`'s
    hot, lock-held polling path for no reason, since `build_health` never
    reads either result).
    """
    if nas_root is None:
        return None

    from wl_xpreproc.archive.stage import SENTINEL_NAME
    from wl_xpreproc.schema import archive as archive_schema

    archive_schema.activate(prefix=prefix)
    verified = []
    for row in archive_schema.ArchiveArtifact.to_dicts():
        key = {"subject": row["subject"], "session_datetime": row["session_datetime"]}
        verifications = archive_schema.ArchiveVerification & key
        matched = verifications & "matched = 1"
        if len(verifications) == 0 or len(matched) != len(verifications):
            continue
        # `.is_file()`, guarded: a permission fault on a NAS mount (EACCES,
        # not swallowed by pathlib's own ignored-errno set -- see `ingest/
        # watcher.py::_candidate_dirs`'s own extensively-verified reasoning
        # for the identical guard) must read as "not confirmed", the same
        # fail-closed direction as `nas_root is None` above, not crash the
        # whole daily report over one unreadable mount.
        try:
            confirmed = (nas_root / row["archive_path"] / SENTINEL_NAME).is_file()
        except OSError:
            confirmed = False
        if not confirmed:
            continue
        verified.append(
            {
                "subject": row["subject"],
                "session_datetime": row["session_datetime"],
                "archive_host": row["archive_host"],
                "archive_share": row["archive_share"],
                "archive_path": row["archive_path"],
                "compressed_bytes": row["compressed_bytes"],
                "manifest_digest": row["manifest_digest"],
            }
        )
    return verified


def _interrupted_staging_dirs(root: Path) -> list[Path]:
    """`.<session>.reclaiming` and `.<session>.rehydrating` directories left by
    an interrupted `wlxpp reclaim` or `wlxpp rehydrate` (`archive/scratch.py::
    staging_dir`). Either can hold a whole session in a directory the watcher
    never looks at, and both commands refuse while one exists -- so, like the
    `.archiving` directories below, it is named in the report rather than
    left for someone to discover (the rehydration handoff's parked follow-up
    1). Best-effort in exactly the way `_orphaned_archiving_dirs` is."""
    from wl_xpreproc.archive.scratch import RECLAIMING, REHYDRATING

    found = []
    for suffix in (RECLAIMING, REHYDRATING):
        try:
            candidates = list(root.glob(f".*{suffix}"))
        except OSError:
            continue
        for path in candidates:
            try:
                # A dangling symlink counts too, as it does for
                # `archive/scratch.py::refuse_leftovers`, which refuses on it.
                if path.is_dir() or path.is_symlink():
                    found.append(path)
            except OSError:
                continue
    return sorted(found)


def _orphaned_archiving_dirs(root: Path) -> list[Path]:
    """`.{session_id}.archiving` scratch directories `archive_session`
    created and never reclaimed. `archive/stage.py`'s own `scratch =
    session_dir.parent / f".{session_dir.name}.archiving"` is removed only
    when `all_matched` (that module's own docstring: "Scratch is reclaimed
    only once the artifact is known-good"). A session whose most recent
    archive attempt failed verification leaves one behind -- a full-size
    compressed copy parked on the very scratch disk `refuses_new_sessions`
    (parent spec section 8.4's "Backpressure at ingest") exists to protect
    -- and before this, nothing named it anywhere (Task 10 whole-branch
    review).

    Best-effort, matching every other filesystem read in this module: a
    glob that cannot run at all (an unreadable or missing `root`) reports
    zero rather than crashing the whole report over it, and a fault
    checking one candidate is skipped rather than fatal to the rest --
    the same asymmetry `ingest/watcher.py::_candidate_dirs` documents at
    length for the identical class of call.
    """
    try:
        candidates = list(root.glob(".*.archiving"))
    except OSError:
        return []
    orphaned = []
    for path in candidates:
        try:
            if path.is_dir():
                orphaned.append(path)
        except OSError:
            continue
    return sorted(orphaned)


def _unreclaimed_sessions(
    root: Path, prefix: str = DEFAULT_PREFIX
) -> tuple[list[dict], int]:
    """`(blocked, unarchived_count)` -- parent spec §8.5, quoted by THIS
    design document's own section 5.2: "since an ungated session is what
    will eventually fill scratch". `blocked` is one dict per archived
    session that `reclaim.blocking()` finds at least one failing condition
    for, `session_dir` and all. `unarchived_count` is how many sessions this
    walk finds landed (an `ingest.Ingestion` row exists) with no
    `ArchiveArtifact` row at all -- see `build_report`'s own comment on why
    that number is rendered too, not just `blocked`.

    Called directly by `build_report`, NOT threaded through `Readings`/
    `gather_readings` (review round -- Task 9 first put this inside
    `gather_readings`, which `build_health` also calls, on every `GET
    /health` poll the responder answers, UNDER THE SAME PROCESS-WIDE LOCK
    THAT ALSO SERIALISES JOB ACCEPTS (`responder/server.py`'s own
    docstring). `build_health` never reads this function's result --
    grepped, no hit for "unreclaimed" anywhere in `responder/health.py` --
    so every poll was walking every candidate session directory (an
    `rglob` plus a YAML parse per session) and running `reclaim_conditions`
    (several more DataJoint queries) against every archived one, for
    nothing, forever, with the cost growing as archive history grows. Moved
    here so only `wlxpp report` -- a periodic batch job, not a per-request
    hot path -- pays for it. This does mean `root` gets walked twice when
    `build_report` runs (`gather_readings` above walks it once already, for
    `stalled`) rather than once; accepted deliberately, since a report run
    once a day paying for a second directory walk is a complete non-issue
    next to a responder poll that blocks job acceptance.

    Scoped to sessions that already have an `ArchiveArtifact` row for
    `blocked` (not every session under `root`): a session never archived at
    all is not a reclamation candidate in any actionable sense yet -- it has
    no NAS copy to make scratch a mere cache of -- and `Stalled transfers`
    already covers a session still landing. That scoping is exactly why
    `unarchived_count` exists alongside it: `build_report`'s own module
    docstring states the principle one level up already, "a missing section
    and an empty one must never render identically" -- and in a build where
    nothing archives automatically yet (Task 10, not this one), EVERY
    landed session sits unarchived by default, so `blocked` reading `0`
    would otherwise read as "nothing is holding scratch" when the true state
    is "nothing on scratch has been checked into this list at all" (review
    round finding).
    """
    from wl_xpreproc.archive import reclaim as archive_reclaim
    from wl_xpreproc.archive.verify import _expected_digests
    from wl_xpreproc.contracts.manifest import SessionManifest
    from wl_xpreproc.contracts.paths import MANIFEST_FILENAME
    from wl_xpreproc.ingest import landing
    from wl_xpreproc.ingest.watcher import _candidate_dirs
    from wl_xpreproc.schema import archive as archive_schema
    from wl_xpreproc.schema import ingest as ingest_schema

    ingest_schema.activate(prefix=prefix)
    archive_schema.activate(prefix=prefix)

    # `(subject, session_datetime) -> its scratch directory`, the same
    # derivation `land_session` used to write the row in the first place
    # (`ingest/landing.py::manifest_session_key`), so a directory found here
    # and an `ArchiveArtifact` row queried below resolve to the same key
    # whenever they describe the same session.
    candidates, _root_fault = _candidate_dirs(Path(root))
    dir_by_key: dict[tuple, Path] = {}
    for child in candidates:
        try:
            manifest = SessionManifest.from_yaml((child / MANIFEST_FILENAME).read_text())
        except Exception:
            continue  # already a quarantine row; not this function's to report
        session_key = landing.manifest_session_key(manifest)
        dir_by_key[(session_key["subject"], session_key["session_datetime"])] = child

    archived_rows = archive_schema.ArchiveArtifact.to_dicts()
    archived_keys = {(row["subject"], row["session_datetime"]) for row in archived_rows}
    landed_keys = {
        (row["subject"], row["session_datetime"])
        for row in ingest_schema.Ingestion.to_dicts()
    }
    unarchived_count = len(landed_keys - archived_keys)

    blocked: list[dict] = []
    for row in archived_rows:
        session_key = {"subject": row["subject"], "session_datetime": row["session_datetime"]}
        session_dir = dir_by_key.get((row["subject"], row["session_datetime"]))
        if session_dir is None:
            # The archived session's own scratch directory is not among this
            # walk's candidates -- root does not hold it (or holds it under a
            # name/subject this walk could not parse). `expected_file_count`
            # comes only from the DONE markers under that directory (see
            # `archive/verify.py::_expected_digests`), and there is no second
            # way to derive it -- do not fake a count to make this row render.
            continue
        try:
            # Reused, not re-derived: `_expected_digests` is `archive/
            # verify.py`'s own count of a session's expected files, and
            # `reclaim_conditions` below needs the identical number
            # `verify_store` used, not a second, independently-walked one
            # that could silently disagree with it.
            expected_file_count = len(_expected_digests(session_dir,
                                                        landing.waived_systems(session_key, prefix=prefix)))
        except Exception:
            # A session archived once can still be MID a second, not-yet-
            # complete transfer of new files, or its markers can be
            # genuinely unreadable -- either way `_expected_digests`'
            # own "nothing to check" case (see its docstring), not a reason
            # to crash a daily report over one session.
            continue
        predicate = archive_reclaim.reclaim_conditions(
            session_key, expected_file_count, prefix=prefix
        )
        blocking = archive_reclaim.blocking(predicate)
        if blocking:
            blocked.append({**session_key, "session_dir": session_dir, "blocking": blocking})

    return blocked, unarchived_count


def _eye_rows(prefix: str = DEFAULT_PREFIX) -> tuple[list[dict], list[dict]]:
    """Every `EyeQuality` and `EyeCalibration` row on record: `(quality_rows,
    calibration_rows)`. Query only, no rendering -- `build_report` below
    does that itself, the same split `_unreclaimed_sessions`/`_verified_
    archives` above use.

    **Not part of `Readings`/`gather_readings` (task-11 brief, Controller
    ruling A).** `gather_readings` is called by `responder/health.py::
    build_health` on every wl.works poll, under the single global lock that
    also serialises job accepts (`responder/server.py`'s own docstring), and
    the responder reads none of the values this function returns --
    `EyeQuality`/`EyeCalibration` name nothing `contracts/protocol.py`
    defines a wire shape for. This exact mistake was made and fixed once
    already in this project, for `_unreclaimed_sessions`/`_verified_
    archives` themselves (see each one's own docstring): putting a report-
    only computation inside `gather_readings` adds its full cost -- here,
    two more `to_dicts()` calls -- to a hot, lock-held path for nothing,
    forever, growing as this pipeline's session count grows. Kept here
    instead, called directly by `build_report`, so only `wlxpp report` -- a
    periodic batch job -- ever pays for it.

    **This function itself is unwindowed, and stays that way -- `build_report`
    below applies windowing, not this query.** Neither table carries a
    timestamp of when ITS OWN row was computed -- `schema/eye.py`'s
    `EyeCalibration`/`EyeQuality` are both keyed `(subject, session_datetime,
    eye)` with no such column -- so there is no column here to filter on the
    way `gather_readings` filters `ingest.Ingestion` on `ingested_at`. That
    is not a gap: the two rows this function returns feed THREE different
    renderings in `build_report`, and each rendering picks its own scope
    from the SAME unfiltered rows rather than this function guessing at one.

    **Only the `calibration_source` breakdown is a true all-time running
    total (task-11 fix round, second Controller review).** It is four
    numbers that cannot grow without bound, and Controller ruling D's
    persistent-skip detection needs a ratio across all history, not one
    night's rows or one week's. The other two renderings ARE windowed, at
    two different widths, and the first fix round's own analogy to
    `_unreclaimed_sessions`' unwindowed "Archived sessions blocked from
    reclamation" list turned out to hold for neither: that list is a LIVE,
    re-evaluated predicate -- `archive_reclaim.blocking()` runs fresh on
    every report, so a session that clears every condition simply stops
    appearing, and no row there is permanent. A refused `EyeCalibration` row
    is the opposite -- `EyeCalibration.key_source`'s own docstring: "once
    written, that row is PERMANENT: DataJoint never recomputes an already-
    populated key" -- so it is `Quarantine`-shaped, not "Archived sessions"-
    shaped, and both the per-session listing and the "No canonical gaze"
    list are windowed accordingly: the per-session-per-eye listing to the
    same 24 hours `readings.ingested` already covers (reusing that row set
    rather than computing a second, independently-derived boundary -- it
    answers "what did the pipeline calibrate overnight, and what went
    wrong"), and "No canonical gaze" to the same 7 days `_QUARANTINE_
    WINDOW_DAYS` gives `Quarantine` -- see that constant's own comment for
    why 7 beats 24 h for a list of PERMANENT rows: "a session that fails
    late on a Friday would drop off Monday's report -- the exact case where
    the row most needs a human." Windowed at 7 days rather than left
    unwindowed for a sharper reason than that comment gives, too: under the
    exact scenario ruling D exists to detect -- MonkeyLogic's map never
    validating, the refusal rate climbing toward 100% -- this list grows at
    the same unbounded rate the per-session listing's own windowing was
    written to prevent, precisely during the incident the report most needs
    to stay readable for. Nothing is lost either way: `no_gaze`/`source_
    counts["refused"]` in `build_report` below are the identical predicate
    over these same unfiltered rows, so the all-time count the breakdown
    carries is never a second, independently-computed figure that could
    silently disagree with what the windowed list is a subset of.
    """
    from wl_xpreproc.schema import eye as eye_schema

    eye_schema.activate(prefix=prefix)
    return eye_schema.EyeQuality.to_dicts(), eye_schema.EyeCalibration.to_dicts()


def _eye_row_line(
    subject: str,
    session_datetime: datetime.datetime,
    eye_value: str,
    quality: dict | None,
    calibration: dict | None,
) -> str:
    """One `(subject, session_datetime, eye)` line for the Eye section's
    "Calibration and quality" list -- design spec section 8's first two
    asks ("tracking-loss percentage and blink rate", "validation_error_deg,
    and the residual for a fitted map") combined into one place, the same
    "everything needed to act on it" reasoning `_quarantine_lines` gives for
    combining `who`/`detail` rather than spreading one session's own facts
    across two lists a reader has to cross-reference.

    `quality`/`calibration` are `None` when that table has no row for this
    key YET -- a real state, not a bug. The two tables' `key_source`s
    differ on purpose: `EyeQuality` needs only an aligned ohDPI recording,
    while `EyeCalibration` also needs assembled events (`schema/eye.py`'s
    own `EyeQuality.key_source` docstring states the difference directly:
    "tracking loss and blink rate need only an ohDPI recording, not
    assembled events"), and `EyeCalibration`'s own gate is coarser still in
    the OTHER direction for its "no ohDPI recording could be aligned" branch
    (that table's own `key_source` docstring) -- a session can have either
    row well before, or entirely without, the other. `build_report` below
    calls this once per key in the UNION of both tables, never their
    intersection, so a row missing from one table is rendered as "not yet
    computed" rather than silently dropping the whole line -- the same "a
    missing section and an empty one must never render identically"
    principle this module's own docstring states one level up, applied to
    one row's own two halves.
    """
    who = f"`{subject}` @ {session_datetime:%Y-%m-%d %H:%M} — {eye_value}"

    if quality is None:
        quality_bit = "tracking loss/blink rate: not yet computed"
    else:
        quality_bit = (
            f"tracking loss {quality['tracking_loss_fraction'] * 100:.1f}%, "
            f"blink rate {quality['blink_rate_hz']:.2f} Hz"
        )

    if calibration is None:
        calibration_bit = "calibration: not yet computed"
    elif calibration["calibration_source"] == "refused":
        # The reason itself is not repeated here -- it has its own section
        # below ("No canonical gaze"). Controller ruling B's "never render a
        # single 'no gaze: N' count" is about THAT list, not this one; this
        # line still names the row as refused so the per-session list stays
        # a complete UNION (every key that exists in either table), without
        # printing a possibly-long reason string twice.
        calibration_bit = 'source: refused (see "No canonical gaze" below)'
    else:
        source = calibration["calibration_source"]
        calibration_bit = f"source: {source}"
        if source == "carried_forward" and calibration["carried_from_session_datetime"] is not None:
            calibration_bit += (
                f" (from {calibration['carried_from_session_datetime']:%Y-%m-%d %H:%M})"
            )
        if calibration["validation_error_deg"] is not None:
            calibration_bit += f", validation error {calibration['validation_error_deg']:.2f} deg"
        if source == "fitted" and calibration["residual_deg_rms"] is not None:
            calibration_bit += (
                f", residual {calibration['residual_deg_rms']:.2f}/"
                f"{calibration['residual_deg_max']:.2f} deg (rms/max)"
            )
        if calibration["reason"]:
            # A session can SUCCEED and still carry a note: `schema/eye.py::
            # EyeCalibration.make()`'s own `_combine_reason` stores a
            # note of dropped holds in `reason` even when
            # `calibration_source` is not `refused` -- `resolve_calibration`
            # returns `reason=""` on every successful outcome, so a non-
            # empty `reason` reaching here is purely that method's own
            # drop note: holds without ohDPI coverage, holds that lost more
            # than half their frames, or both (`_dropped_note`). Its comment
            # on coverage: ("a coverage gap that happens not to change the
            # verdict this time is still worth knowing about before it
            # grows into one that does" -- that method's own comment).
            # Skipping this because the row is not `refused` would drop
            # exactly the signal that comment calls out.
            calibration_bit += f" (note: {calibration['reason']})"

    return f"- {who} — {quality_bit} — {calibration_bit}"


# One `EyeValidity.Run`'s rows inside its mask's covered span, `[span_row_start,
# span_row_stop)`, a bound that is NULL being the run's own end. Signed, since
# MySQL refuses an unsigned difference below zero, and a run wholly outside the
# span gives one before `GREATEST` floors it.
_IN_SPAN_ROWS = (
    "GREATEST(0, CAST(LEAST(run_stop, COALESCE(span_row_stop, run_stop)) AS SIGNED)"
    " - CAST(GREATEST(run_start, COALESCE(span_row_start, run_start)) AS SIGNED))"
)


def _detection_rows(prefix: str = DEFAULT_PREFIX) -> tuple[list[dict], list[dict]]:
    """Every `EyeDetection` row on record, and one row per `(subject,
    session_datetime, eye, validity paramset, label)` carrying how many
    samples `EyeValidity.Run` holds under that label: `(detection_rows,
    validity_label_totals)`. Query only, no rendering -- `build_report` below
    does that, the same split `_eye_rows` above uses.

    **Not part of `Readings`/`gather_readings` (task-9 brief, following the
    Eye section's own Controller ruling A above).** The responder reads none
    of these values -- `EyeValidity`/`EyeDetection` name nothing `contracts/
    protocol.py` defines a wire shape for -- and `gather_readings` runs on
    every wl.works poll under the single global lock that also serialises
    job accepts (`responder/server.py`'s own docstring). Putting either
    query there would add its cost to that hot, lock-held path for nothing,
    forever, growing as this pipeline's session count grows -- the exact
    mistake `_eye_rows`' own docstring records being made and fixed once
    already, for `_unreclaimed_sessions`/`_verified_archives`.

    **`EyeValidity.Run` rows, not `EyeValidity`'s own master rows -- and
    that stays true now that every master fraction is populated.** The
    criterion columns, every `frac_*` but `frac_glitch_repaired` (five, six
    since `non_finite` joined on 2026-09-27, seven since `feature_lost` did
    on 2026-10-11), are
    RAW PER-CRITERION counts (`eye/detect/validity.py::ValidityMask`): they
    overlap, and all but `short_epoch` are taken before dilation grows each
    rejected region, so they sum to the fraction
    of samples the mask rejected from neither direction. What
    `_unusable_fractions` below reports is a different quantity entirely --
    the fraction of samples carrying each STORED LABEL, where `invalid` is
    every criterion, plus the dilation halo, plus each blink's pads, plus
    the dropped short epochs,
    collapsed into one verdict. No arithmetic on those columns produces
    it. The stored runs are the exact per-sample verdicts `EyeValidity.
    make()` wrote, and they remain its only honest source.

    **Aggregated by the database, not scanned in Python (finding M8).** This
    used to fetch the WHOLE of `EyeValidity.Run` and sum it in a Python loop
    on every `build_report`. Design spec section 5's second argument for
    rows over a blob is that queries like this become "`WHERE` clauses
    instead of a full-table scan and a decode" -- and the first consumer of
    that storage shape did the scan anyway. The whole-branch review's own
    finding M8 measured one eye's mask at 1,941 `EyeValidity.Run` rows
    against the reference recording -- a figure from that review, not from
    the spec, whose section 5 counts `EyeDetection.Run` rows and not these
    -- so a year of daily sessions is on the order of 1.4M rows fetched to
    produce two numbers.

    `SUM(run_stop - run_start)` grouped by key AND by `label` is the query
    the runs-as-rows decision was taken to make possible. Grouping by label
    rather than folding the labels into conditional sums keeps the SQL to
    one plain aggregate and leaves the arithmetic where it already lived, in
    `_unusable_fractions` below; it also answers at most one row per label
    per trace -- a handful, against the same year's 1.4M.

    `dj.U(...).aggr(...)` is DataJoint's own aggregation idiom and this
    codebase had no prior use of it to follow: `dj.U(...)` appears here once
    before, in `schema/detect.py::EyeDetection.key_source`, but as a
    projection that drops `eye`, never as a grouping. `label` is a SECONDARY
    attribute of `EyeValidity.Run`, which `dj.U` groups by exactly as it
    groups by a primary one.

    **Inside the covered span alone (the final review's I1).** Under the NI
    with a sync box that stopped partway, `EyeValidity` stores every row
    outside the span as `invalid` by no criterion, and the span's rows in
    `span_row_start`/`span_row_stop`. Each run is clipped to them here
    (`_IN_SPAN_ROWS`), since one run outside can merge with an `invalid` one
    inside and so cannot be split after the fact. `samples` is a label's
    rows inside the span and `outside` its rows outside, which no fraction
    counts and `build_report` names. Both bounds are NULL where the span is
    every row, as under the sync box, and there `samples` is the run's whole
    length and `outside` 0, as before.
    """
    import datajoint as dj

    from wl_xpreproc.schema import detect as detect_schema

    detect_schema.activate(prefix=prefix)
    runs = detect_schema.EyeValidity.Run * detect_schema.EyeValidity.proj("span_row_start", "span_row_stop")
    label_totals = dj.U(
        "subject", "session_datetime", "eye", "paramset_type",
        "validity_paramset_idx", "label",
    ).aggr(
        runs, samples=f"SUM({_IN_SPAN_ROWS})",
        outside=f"SUM(CAST(run_stop AS SIGNED) - CAST(run_start AS SIGNED) - {_IN_SPAN_ROWS})",
    ).to_dicts()
    return detect_schema.EyeDetection.to_dicts(), [
        # MySQL answers `SUM()` over an integer expression with a DECIMAL,
        # which the connector hands back as `decimal.Decimal`. Normalised to
        # `int` once, here, so `_unusable_fractions` below stays the plain
        # arithmetic it was over a type the row-by-row version never
        # produced -- and so the equivalence test that compares the two can
        # compare values rather than types.
        {**row, "samples": int(row["samples"]), "outside": int(row["outside"])}
        for row in label_totals
    ]


def _placeholder_region_lines(ingested_keys: set, prefix: str = DEFAULT_PREFIX) -> list[str] | None:
    """Each eye of a session ingested in the last 24 h whose validity mask
    took the paramset's placeholder screen region, its session having
    recorded no display setup (design spec
    `2026-11-06-eye-lost-data-and-region-design.md` sections 7 and 10).
    None on a database declared before 2026-11-06, whose `EyeValidity` this
    process reads without the region columns (`detect._lacks_region`):
    nothing of them can be read, and `build_report` names the statements."""
    from wl_xpreproc.schema import detect as detect_schema

    detect_schema.activate(prefix=prefix)
    if detect_schema._lacks_region():
        return None
    rows = (detect_schema.EyeValidity & {"status": "computed", "region_from_setup": 0}).to_dicts(
        order_by=["subject", "session_datetime", "eye", "validity_paramset_idx"])
    return [f"- `{row['subject']}` @ {row['session_datetime']:%Y-%m-%d %H:%M} — {row['eye']} (validity paramset "
            f"{row['validity_paramset_idx']}): no display setup recorded, so the screen region is the placeholder, "
            f"±{row['region_half_width_deg']:g} × ±{row['region_half_height_deg']:g} degrees"
            for row in rows if (row["subject"], row["session_datetime"]) in ingested_keys]


def _unusable_fractions(label_totals: list[dict]) -> dict[str, float]:
    """`{"blink": fraction, "invalid": fraction}` of the samples covered by
    whatever `_detection_rows` rows it is handed -- every one of them for
    the running total, or one trace's own handful for that trace. Pre-seeded
    at `0.0` rather than built from whatever labels happen to appear, the
    same reason `source_counts`/`model_counts` above pre-seed every key:
    zero real unusable samples so far must read `0.0%`, not vanish from the
    section entirely.

    **Scope is the caller's, deliberately.** `build_report` calls this twice
    -- once per trace via `_unusable_per_eye` below, once over everything --
    rather than there being two functions computing the same ratio at two
    grains, free to drift from one another.

    **A LOWER bound, stated as one wherever this is rendered
    (`_DETECTION_LOWER_BOUND_NOTE`), never the whole truth.** `validity_
    labels`' five criteria (design spec section 2) are OpenIrisDPI's own
    signal-quality checks -- did the tracker itself report trouble, did gaze
    leave a plausible screen region, and so on -- and its sixth, added
    2026-09-27, only asks whether a value is a finite number. None of them
    asks whether a SURVIVING sample is actually correct, so a sample the
    tracker mis-measured but never flagged reads as usable here exactly as
    a genuinely good one does.

    **The running total this used to be, ALONE, is not what design spec
    section 9 asks for (finding M7).** That section wants "the fraction of
    each session's samples labelled `invalid` or `blink`", and a lifetime
    total across every eye of every session ever masked hides exactly the
    session it exists to surface: a single 90%-blink night is invisible
    inside a year. `build_report` renders `_unusable_per_eye` below first
    and this total second, each under a heading stating its own scope. The
    total is kept because it answers a question no 24 h slice can -- is this
    rig's tracking degrading across months -- not because it answers
    section 9's.
    """
    total = sum(row["samples"] for row in label_totals)
    counts = {"blink": 0, "invalid": 0, "lost": 0}
    for row in label_totals:
        if row["label"] in counts:
            counts[row["label"]] += row["samples"]
    return {label: (counts[label] / total if total else 0.0) for label in counts}


def _unusable_per_eye(label_totals: list[dict]) -> list[dict]:
    """One entry per `(subject, session_datetime, eye, validity paramset)`:
    that trace's own `blink`/`invalid` fractions, the sample count they
    are fractions of, and the samples outside a sync box's covered span that
    none counts (`n_outside`, `_detection_rows`), sorted the way
    `build_report` renders them.

    **Per EYE, never pooled into one number per session.** Design spec
    section 9 asks for each session's fraction, and `EyeValidity`'s own
    grain is per eye; pooling the two eyes would let a blown eye hide behind
    a good one, which is finding M7's own dilution one level down.

    **The validity paramset is part of the key, and the caller renders it.**
    Two registered `eye_validity` paramsets are two genuinely different
    masks over the same samples, so two entries differing only in a number
    that never reached the page would read as a duplicated line.

    Grouping happens here rather than in SQL because `_detection_rows`
    already returns one row per key per label -- a handful per trace, not a
    table scan -- and the ratio is `_unusable_fractions`' above either way.
    """
    by_key: dict[tuple, list[dict]] = {}
    for row in label_totals:
        by_key.setdefault(
            (row["subject"], row["session_datetime"], row["eye"],
             row["paramset_type"], row["validity_paramset_idx"]),
            [],
        ).append(row)
    return [
        {
            "subject": subject,
            "session_datetime": session_datetime,
            "eye": eye_value,
            "paramset_type": paramset_type,
            "validity_paramset_idx": paramset_idx,
            "n_samples": sum(row["samples"] for row in rows),
            "n_outside": sum(row.get("outside", 0) for row in rows),
            **_unusable_fractions(rows),
        }
        for (subject, session_datetime, eye_value, paramset_type, paramset_idx), rows
        in sorted(by_key.items())
    ]


def _agreement_rows(prefix: str = DEFAULT_PREFIX) -> tuple[list[dict], dict[int, str]]:
    """`DetectorAgreement` collapsed to one row per `(paramset_a, paramset_b,
    metric, vocabulary, pso_as)`, plus `{paramset_idx: detector name}` for the
    `eye_detection` paramsets those indices name: `(agreement_rows,
    detector_names)`. Query only, no rendering -- `build_report` below does
    that, the same split `_eye_rows`/`_detection_rows` above use.

    **Not part of `Readings`/`gather_readings`, for `_detection_rows`' own
    reason** -- design spec section 9 states it directly for this section too
    ("Computed in `build_report`, never `gather_readings` -- that runs on
    every wl.works poll under the lock that also serialises job accepts, and
    the responder reads none of these"). Nothing here has a `contracts/
    protocol.py` wire shape, and this query would otherwise be paid on every
    `GET /health` poll forever.

    **Grouped by the vocabulary, never across it.** Design spec section 6.1:
    "a pair scored in a coarse vocabulary is not comparable to a pair scored
    in a fine one, so the vocabulary is in the row and any report that
    aggregates across pairs must group by it". This is that report and this
    is that grouping -- the `GROUP BY` is what makes the sentence true rather
    than a comment claiming it. `pso_as` is in the grouping for the same
    reason one level down: section 2.5 forbids defaulting the glissade
    assignment, and averaging the two conventions together would default it
    silently, to their mean.

    **Aggregated by the database, not scanned in Python (finding M8's own
    lesson, one table over).** `DetectorAgreement` holds
    `metrics x conventions` rows per pair per trace per session -- four today,
    growing with `CONSENSUS_METRICS` and with every detector registered (seven
    detectors is 21 pairs) -- so `to_dicts()` here would fetch a table that
    grows with session count to render a handful of lines. The grouping key
    is bounded by the registries instead: pairs x metrics x reachable
    vocabularies x two conventions, none of which grows with how long this
    pipeline runs. That boundedness is also why this section is UNWINDOWED,
    the same argument the Eye section's own "Calibration source" breakdown
    makes: it cannot grow without bound, so there is nothing for a window to
    protect against, and one night of sessions is too few comparisons to read
    an agreement figure off.

    **Five aggregates, not one, and `AVG` alone would have been wrong twice
    over.**

    - `n_defined` beside `n_comparisons`, because SQL's `AVG` and `MIN` SKIP
      NULLs while `count(*)` does not. `value` is NULL exactly where a metric
      is undefined over a comparison (`schema/consensus.py`'s own column
      comment: nothing comparable at all, or every kept sample carrying one
      constant label on both sides), so "mean 0.94 over 12 comparisons" would
      be a false sentence the moment any of the twelve were NULL -- the mean
      is over the ones that were defined, and the renderer says which.
    - `lowest_value` beside `mean_value`, because a mean across every session
      ever compared is finding M7's dilution in a new place: the one session
      where two detectors wildly disagreed is exactly what this section exists
      to surface, and it is invisible inside the average of twenty that
      agreed. `MIN`, not "worst": `Metric` (`eye/detect/consensus.py`)
      declares no direction, and both shipped metrics happen to run
      higher-is-better, so calling the minimum the worst would be a claim
      about metrics the registry has not been asked to accept yet.

    The mean is UNWEIGHTED across comparisons, and `samples_compared` is
    rendered beside it rather than folded into it. Weighting by
    `n_samples_compared` would be defensible for `cohen_kappa`, which is
    per-sample; it is not for `event_f1`, which counts EVENTS matched within
    a tolerance window and whose denominator has nothing to do with how many
    samples the trace held. One weighting cannot be right for both, and the
    registry exists to grow past both, so neither is applied and the count
    the reader would need to apply their own is shown.

    **Sorted here, not left to the database.** Two consecutive days' reports
    are read by diffing them, and a section whose line order is unspecified
    diffs as changed every day. The two orders genuinely differ, measured
    against this project's MySQL 8: the grouped query answers `pso_as` in the
    ENUM's DECLARATION order (`saccade` then `fixation` --
    `schema/consensus.py::PSO_AS_VALUES`), while sorting the strings puts
    `fixation` first. `tests/cli/test_consensus_report.py::
    test_the_two_conventions_are_shown_side_by_side_rather_than_averaged`
    pins that, and is what fails if this `sorted` is ever dropped.

    `detector_names` is a second query over `ParamSet` and not a join,
    because `params` is a `<blob>`: the detector's name lives INSIDE it
    (`schema/detect.py::register_default_paramsets` writes `{"detector":
    name, ...}`), so no SQL can reach it. The table is bounded by the number
    of registered paramsets -- two today -- and every `eye_detection` row has
    that key by construction, so this is a `[...]` lookup with no fallback
    rather than a `.get`: an unexercised fallback is this project's own
    recorded defect three times over, and a paramset index reaching here
    comes through two foreign keys to `EyeDetection`, which has one to
    `ParamSet`.
    """
    import datajoint as dj

    from wl_xpreproc.schema import consensus as consensus_schema
    from wl_xpreproc.schema import paramset as paramset_schema

    consensus_schema.activate(prefix=prefix)
    grouped = dj.U(
        "paramset_a", "paramset_b", "metric", "vocabulary", "pso_as",
    ).aggr(
        consensus_schema.DetectorAgreement,
        # Aliases deliberately unequal to any column of the table being
        # grouped: `dj.U(...).aggr` ends in `result.proj(**named_attributes)`
        # (datajoint 2.3.2, `expression.py`), and a projection whose alias
        # collides with a real attribute of its own operand is a rename
        # rather than a calculation.
        mean_value="AVG(value)",
        lowest_value="MIN(value)",
        samples_compared="SUM(n_samples_compared)",
        n_comparisons="count(*)",
        n_defined="count(value)",
    ).to_dicts()
    detector_names = {
        # No `int()` here: `paramset_idx` is a plain `int` column and the
        # connector answers it as a Python `int`, so a cast would be a no-op
        # no mutation could kill -- the unexercised-defence shape this
        # project's checkpoint records three times over. See the return
        # below for which value does need one, and the measurement that
        # settled which.
        row["paramset_idx"]: row["params"]["detector"]
        for row in (
            paramset_schema.ParamSet & {"paramset_type": "eye_detection"}
        ).to_dicts()
    }
    return (
        sorted(
            (
                {
                    **row,
                    # ONE cast, and which one is measured rather than
                    # assumed. MySQL answers `SUM()` over an integer
                    # expression with a DECIMAL, which the connector hands
                    # back as `decimal.Decimal` -- normalised once, here,
                    # exactly as `_detection_rows` above normalises its own
                    # `SUM`. `count(*)` and `count(value)` are BIGINT and
                    # arrive as Python `int` already, so casting them would
                    # be two more no-ops; the first draft of this line cast
                    # all three and said `count()` "likewise" returned a
                    # DECIMAL, which is simply not true of MySQL 8.
                    # `mean_value`/`lowest_value` stay whatever the driver
                    # returned, including `None`: they are NULL wherever
                    # every value in the group was.
                    # `tests/cli/test_consensus_report.py::
                    # test_the_counts_come_back_as_ints_rather_than_as_decimals`
                    # pins all four types, so this comment is checkable.
                    "samples_compared": int(row["samples_compared"]),
                }
                for row in grouped
            ),
            key=lambda row: (
                row["paramset_a"], row["paramset_b"], row["metric"],
                row["vocabulary"], row["pso_as"],
            ),
        ),
        detector_names,
    )


def _agreement_line(row: dict, detector_names: dict[int, str]) -> str:
    """One `### Detector agreement` line, from one `_agreement_rows` row.

    Split out for `_eye_row_line`'s reason: the branch below (every
    comparison undefined, some undefined, none undefined) is the part worth
    reading on its own, and it was the part that could quietly print a mean
    over a set it was not the mean of.

    The vocabulary is on EVERY line, never hoisted into the heading or
    implied by position, because two lines of this section can legitimately
    differ in nothing else -- design spec section 6.1's own consequence, and
    the reason `vocabulary` is a key column rather than a secondary one.
    """
    who = (
        f"`{detector_names[row['paramset_a']]}` (paramset {row['paramset_a']})"
        f" vs `{detector_names[row['paramset_b']]}` (paramset {row['paramset_b']})"
    )
    n_comparisons = row["n_comparisons"]
    undefined = n_comparisons - row["n_defined"]
    if row["n_defined"] == 0:
        # Never `0.00`. `schema/consensus.py` stores NULL rather than a
        # number exactly so that "the metric is undefined here" and "the
        # detectors agreed about nothing" cannot render identically, and
        # formatting `None` as a float here would throw that away at the
        # last step.
        score = f"{row['metric']}: undefined in all {n_comparisons} comparison(s)"
    else:
        score = (
            f"{row['metric']}: mean {row['mean_value']:.3f}, "
            f"lowest {row['lowest_value']:.3f} over {row['n_defined']} comparison(s)"
        )
        if undefined:
            score += f" ({undefined} undefined, excluded from both)"
    return (
        f"- {who} — {score} — vocabulary `{row['vocabulary']}`, "
        f"pso as `{row['pso_as']}` — {row['samples_compared']} samples compared"
    )


# How a figure names the geometry its sizes were measured in.
_GEOMETRY_TEXT = {TRUE_ANGLE: "true angle", PER_AXIS: "per axis"}


def _geometry_text(params: dict) -> str:
    """A paramset's geometry in words; a value neither setting names, as
    given, so one odd paramset cannot take the report down (detection
    refuses it: `schema/detect.py::_geometry_of`)."""
    geometry = params.get("geometry", UNSTATED_GEOMETRY)
    return _GEOMETRY_TEXT.get(geometry, geometry)


def _vigor_lines(ingested_keys: set, prefix: str = DEFAULT_PREFIX) -> list[str]:
    """`### Saccade vigor per session per eye (24 h)`'s lines (main-sequence
    design spec `2026-10-07-main-sequence-design.md` section 5): for each
    session in `ingested_keys`, each eye and each validity and fit paramset,
    every detector's vigor against the same animal's earlier sessions.

    **Computed here, never stored**: the history grows with every session.
    Not in `gather_readings`, for `_detection_rows`' reason.

    A detector's figure is `main_sequence.vigor` over this session's saccades,
    picked as its fit picked them (`schema/main_sequence.py::selected_runs`,
    with the row's own `fs_hz`), against the earlier sessions' computed fits.
    In its place: "detection refused", "not computed yet" where no row exists,
    or `vigor`'s own reason. The both-eyes trace is left out (the requester's
    decision of 2026-10-07)."""
    from wl_xpreproc.eye.detect.main_sequence import Curve, MainSequenceParams, SessionFit, vigor
    from wl_xpreproc.schema import detect as detect_schema
    from wl_xpreproc.schema import main_sequence
    from wl_xpreproc.schema import paramset as paramset_schema

    main_sequence.activate(prefix=prefix)
    table = main_sequence.SaccadeMainSequence
    # Each figure names the geometry its paramset measured sizes in (true-angle
    # spec section 7): a per-axis paramset's vigor is not comparable with a
    # true-angle one's. A paramset without the key was detected per axis.
    names = {row["paramset_idx"]: f"`{row['params']['detector']}` ({_geometry_text(row['params'])})"
             for row in (paramset_schema.ParamSet & {"paramset_type": "eye_detection"}).to_dicts()}
    fit_params = {row["paramset_idx"]: MainSequenceParams(**row["params"])
                  for row in (paramset_schema.ParamSet & {"paramset_type": "main_sequence"}).to_dicts()}

    def figure(detection: dict, fit_idx: int) -> str:
        if detection["status"] == "refused":
            return "detection refused"
        key = {**{name: detection[name] for name in detect_schema.EyeDetection.primary_key},
               "fit_paramset_type": "main_sequence", "fit_paramset_idx": fit_idx}
        rows = (table & key).to_dicts()
        if not rows:
            return "not computed yet"
        params = fit_params[fit_idx]
        every = (detect_schema.EyeDetection.Run
                 & {name: detection[name] for name in detect_schema.EyeDetection.primary_key}
                 & 'label in ("saccade", "microsaccade")').to_dicts(order_by="run_index")
        runs = main_sequence.selected_runs(every, rows[0]["fs_hz"], params)
        earlier = (table & {name: value for name, value in key.items() if name != "session_datetime"}
                   & f"session_datetime < '{detection['session_datetime']:%Y-%m-%d %H:%M:%S}'"
                   & 'fit_status = "computed"').to_dicts()
        history = [SessionFit(Curve(row["v_max_deg_s"], row["saturation_deg"]), row["n_saccades"],
                              row["amplitude_min_deg"], row["amplitude_max_deg"], row["v_max_se_deg_s"],
                              row["saturation_se_deg"], row["r_squared"], "") for row in earlier]
        result = vigor([run["amplitude_deg"] for run in runs], [run["peak_velocity_deg_s"] for run in runs],
                       history, params)
        text = result.reason if result.value is None else f"{result.value:.0%} ({result.n_history} earlier)"
        # Flagged saccades are left out of the fits (design spec
        # `2026-11-06-eye-lost-data-and-region-design.md` section 6).
        left_out = main_sequence.flagged_left_out(every, rows[0]["fs_hz"], params)
        return text + (f"; {left_out} flagged saccade{'' if left_out == 1 else 's'} left out" if left_out else "")

    lines = []
    for subject, session_datetime in sorted(ingested_keys):
        detections = (detect_schema.EyeDetection & {"subject": subject, "session_datetime": session_datetime}
                      & 'trace in ("left", "right")').to_dicts()
        groups: dict = {}
        for detection in detections:
            for fit_idx in sorted(fit_params):
                groups.setdefault((detection["trace"], detection["validity_paramset_idx"], fit_idx), []).append(
                    detection)
        for (trace, validity_idx, fit_idx), members in sorted(groups.items()):
            figures = ", ".join(f"{names[detection['paramset_idx']]} {figure(detection, fit_idx)}"
                                for detection in sorted(members, key=lambda row: row["paramset_idx"]))
            lines.append(f"- `{subject}` @ {session_datetime:%Y-%m-%d %H:%M} — {trace} (validity paramset "
                         f"{validity_idx}, fit paramset {fit_idx}): {figures}")
    return lines


# The fewest earlier sessions a seven-way median is shown over (seven-way
# agreement design spec `2026-10-08-seven-way-agreement-design.md` section 5).
_QUALITY_MIN_HISTORY = 3


def _quality_lines(ingested_keys: set, prefix: str = DEFAULT_PREFIX) -> list[str]:
    """`### Agreement across the detectors that ran, per session per eye (24 h)`'s lines (design
    spec `2026-10-08-seven-way-agreement-design.md` section 5): for each
    session in `ingested_keys`, each eye and each validity paramset, the
    session's `DetectionQuality` score under each glissade convention beside
    the median of the same animal's earlier sessions.

    **Computed here, never stored**, for `_vigor_lines`' reason. The history
    is the earlier sessions with the same trace, validity paramset, metric,
    vocabulary and `detectors`, and a defined score: another set of detectors
    is another score (the spec's amendment 2). A line per metric, and the
    line does not name it: `BLENDED_METRICS` holds one, and a second would
    need its name on the line. Both NULL, in place of the session's figure:
    "undefined" where every compared sample carried one label, and "0
    samples compared" where no sample was rated twice. In place of the
    figures: "detection refused" where a detector's detection of the trace
    was, "not computed yet" where no row exists. The both-eyes trace is left
    out, as vigor's is."""
    import statistics

    from wl_xpreproc.schema import consensus
    from wl_xpreproc.schema import detect as detect_schema

    consensus.activate(prefix=prefix)
    table = consensus.DetectionQuality

    def figure(row: dict) -> str:
        if row["n_samples_compared"] == 0:
            value = "0 samples compared"
        else:
            value = "undefined" if row["value"] is None else f"{row['value']:.2f}"
        like = {name: row[name] for name in ("subject", "trace", "validity_paramset_type", "validity_paramset_idx",
                                               "metric", "vocabulary", "pso_as", "detectors")}
        before = f"session_datetime < '{row['session_datetime']:%Y-%m-%d %H:%M:%S}'"
        earlier = [past["value"] for past in (table & like & before).to_dicts() if past["value"] is not None]
        if len(earlier) < _QUALITY_MIN_HISTORY:
            return f"{value} (no history yet, {len(earlier)} earlier)"
        return f"{value} (usual {statistics.median(earlier):.2f}, {len(earlier)} earlier)"

    lines = []
    for subject, session_datetime in sorted(ingested_keys):
        session_key = {"subject": subject, "session_datetime": session_datetime}
        detections = (detect_schema.EyeDetection & session_key & {"paramset_type": "eye_detection"}
                      & 'trace in ("left", "right")').to_dicts()
        groups: dict = {}
        for detection in detections:
            groups.setdefault((detection["trace"], detection["validity_paramset_idx"]), []).append(detection)
        for (trace, validity_idx), members in sorted(groups.items()):
            by_metric: dict = {}
            for row in (table & session_key & {"trace": trace, "validity_paramset_idx": validity_idx}).to_dicts():
                by_metric.setdefault(row["metric"], {})[row["pso_as"]] = row
            if by_metric:
                texts = ["glissades " + "; ".join(f"as {pso_as} {figure(conventions[pso_as])}"
                                                  for pso_as in consensus.PSO_AS_VALUES if pso_as in conventions)
                         for _metric, conventions in sorted(by_metric.items())]
            elif any(member["status"] == "refused" for member in members):
                texts = ["detection refused"]
            else:
                texts = ["not computed yet"]
            lines += [f"- `{subject}` @ {session_datetime:%Y-%m-%d %H:%M} — {trace} (validity paramset "
                      f"{validity_idx}): {text}" for text in texts]
    return lines


@dataclasses.dataclass(frozen=True, slots=True)
class Readings:
    """Everything both renderings need, computed once.

    `build_report` turns this into Markdown; the responder turns it into
    `protocol.Reading` rows. Neither computes anything itself -- that is the
    entire reason this type exists rather than each caller doing its own
    queries, and it is the same move that pulled `scratch_headroom` out of
    `doctor.run_checks()` when the report needed the same number.
    """

    at: datetime.datetime
    ingested: list[dict]
    quarantined: list[dict]
    stalled: list[tuple[Path, list[str]]]
    walk_error: str | None
    stale_jobs: int | None
    free_gib: int
    headroom_ok: bool
    disk_error: str | None
    # No archival-state fields here (Task 9 first added two, `unreclaimed`
    # and `verified_archives`; review moved them back out). `Readings`
    # exists so `build_report` and the responder's `build_health` never
    # compute anything twice -- but `gather_readings` is also what every
    # `GET /health` poll calls, UNDER THE SAME PROCESS-WIDE LOCK THAT
    # SERIALISES JOB ACCEPTS (`responder/server.py`'s own docstring:
    # "GET /health's reads take the same lock as POST /jobs's writes"), and
    # `build_health` never read either field -- grepped, no hit for
    # "unreclaimed" or "verified_archives" anywhere in `responder/health.py`.
    # So the two Task 9 sections' whole cost (a per-session filesystem walk
    # plus several DataJoint queries each, apiece, growing with archive
    # history) was paid on every poll for nothing every time. Both are
    # computed by `build_report` directly instead -- see `_unreclaimed_
    # sessions` and `_verified_archives` above -- the identical move this
    # function already made once, for `q_new_since`/`older_quarantines`
    # (see that comment in `build_report`: "neither is a status number the
    # responder needs").


def gather_readings(
    root: Path,
    prefix: str = DEFAULT_PREFIX,
    now: datetime.datetime | None = None,
) -> Readings:
    """The numbers. `build_report` and the responder's `build_health` both
    render this rather than querying anything themselves -- see `Readings`.

    Reads and never writes, the same guarantee `build_report` has always
    carried (`test_the_report_opens_no_write_transaction`,
    `test_gather_readings_does_not_write`).
    """
    from wl_xpreproc.contracts.manifest import SessionManifest
    from wl_xpreproc.contracts.paths import MANIFEST_FILENAME, SessionLayout
    from wl_xpreproc.daemon import count_stale_jobs
    from wl_xpreproc.ingest import landing
    from wl_xpreproc.ingest.sentinel import is_stalled, missing_systems

    # The one guarded walk, imported rather than reimplemented. This function
    # had its own copy of `sorted(root.iterdir())` plus the two per-child
    # checks and none of the guards that make them survivable, so `wlxpp
    # ingest` returned 0 on a root `wlxpp report` then crashed on -- no dated
    # file written and the stalled alarm lost, with a genuinely stalled
    # session sitting under that same root. A second copy of a walk whose
    # every failure mode is documented in one long docstring somewhere else
    # is how that happened; importing it is how it stays fixed. Underscored
    # and imported anyway: it is package-internal, not public API, and its
    # docstring names this caller.
    from wl_xpreproc.ingest.watcher import _candidate_dirs
    from wl_xpreproc.schema import ingest

    at = now or datetime.datetime.now(datetime.UTC)
    if at.tzinfo is None or at.utcoffset() is None:
        # Identical coercion to `scan_once`'s own (wl_xpreproc/ingest/watcher.py),
        # and needed for the identical reason: the stalled-transfers loop below
        # passes `at` straight through to `is_stalled`, which subtracts it from
        # `last_change_at`'s always-aware return -- raising `TypeError: can't
        # subtract offset-naive and offset-aware datetimes` the moment any
        # INCOMPLETE session sits under `root`, not merely a stalled one
        # (`is_stalled` only short-circuits before that subtraction for a
        # COMPLETE session). Found in review: this report's own shipped test
        # suite already passed a naive `now`
        # (`test_it_writes_a_dated_file_and_returns_its_path`) and stayed
        # green only because that fixture's `root` happened to hold no
        # incomplete session at the time -- a gap in the fixture, not proof
        # the crash could not happen. `.replace`, not `.astimezone()`:
        # `.astimezone()` on a naive input assumes the *system* timezone, not
        # UTC, silently shifting the caller's intended instant -- the same
        # warning `landing.to_naive_utc`'s own docstring gives for the
        # opposite direction.
        at = at.replace(tzinfo=datetime.UTC)
    ingest.activate(prefix=prefix)

    # Every window boundary below goes through `landing.to_naive_utc`, the one
    # place this codebase converts an aware datetime into the naive UTC value
    # DataJoint's `datetime` columns actually store -- which is what
    # `ingested_at` and `failed_at` both hold. `%Y-%m-%d %H:%M:%S` drops the
    # offset without applying it, so an aware `now` at, say, +13:00 formatted
    # directly used to move the boundary by the caller's whole offset: the
    # "24 h" window became 11 h there and 35 h at -11:00, and a 12-hour-old
    # session simply vanished from a report generated in New Zealand. Nothing
    # about the conversion is specific to this file, which is exactly why it
    # is imported rather than re-derived here.
    since = landing.to_naive_utc(at - datetime.timedelta(hours=24))
    # .to_dicts(), not .fetch(as_dict=True): DataJoint 2.3.2 deprecates bare
    # fetch() outright -- it warns on every call -- and this project's suite
    # must stay at zero warnings. `.fetch1()` is unaffected by that
    # deprecation and is used unchanged elsewhere in this codebase.
    recent = (ingest.Ingestion & f"ingested_at > '{since:%Y-%m-%d %H:%M:%S}'").to_dicts()

    q_since = landing.to_naive_utc(at - datetime.timedelta(days=_QUARANTINE_WINDOW_DAYS))
    q_window = f"failed_at > '{q_since:%Y-%m-%d %H:%M:%S}'"
    quarantined = sorted(
        (ingest.Quarantine & q_window).to_dicts(),
        key=lambda row: row["failed_at"],
        reverse=True,
    )

    candidates, root_fault = _candidate_dirs(Path(root))
    stalled: list[tuple[Path, list[str]]] = []
    # What a person landed each session without (`wlxpp land-without`) is not
    # waited for, so not stalled for (design spec
    # `2026-10-18-training-records-and-backup-clock-design.md` section 5).
    # One small table, read once.
    without: dict[tuple, set[str]] = {}
    for row in ingest.LandedWithout.proj("system").to_dicts():
        without.setdefault((row["subject"], row["session_datetime"]), set()).add(row["system"])
    for child in candidates:
        try:
            manifest = SessionManifest.from_yaml((child / MANIFEST_FILENAME).read_text())
        except Exception:
            continue  # already a quarantine row; not also a stall
        # `child.name`, not `manifest.session_id`: those two are equal for
        # every session `wlxpp ingest` would land, because a mismatch is a
        # `session_id_mismatch` quarantine before anything else looks at the
        # directory -- but this walk deliberately does not filter on
        # quarantine state, so a mismatching session reaching here used to be
        # stall-checked against `root / <manifest's id>`, a path that does not
        # exist. `last_change_at` on a missing directory falls back to
        # `datetime.min` by design, so that session reported as stalled
        # unconditionally, forever, naming a directory nobody could go look at.
        layout = SessionLayout(child.parent, child.name)
        key = landing.manifest_session_key(manifest)
        waived = without.get((key["subject"], key["session_datetime"]), set())
        if is_stalled(layout, manifest, now=at, waived=waived):
            # `missing_systems`' first real consumer. Design section 4.3 asks
            # for stalled transfers "with the systems still missing" and the
            # report printed only the path, so two stalled sessions missing
            # different systems rendered identically -- with five possible
            # systems that is the difference between knowing a transfer
            # stalled and knowing which rig to go look at.
            stalled.append((child, missing_systems(layout, manifest, waived)))

    # `walk_error` mirrors `ScanResult.root_error` (wl_xpreproc/ingest/watcher.py)
    # exactly -- same construction, `f"{type}: {message}"` or `None` -- for the
    # identical reason: "this root is genuinely empty/fine" and "this root
    # could not be read at all" must never render identically.
    #
    # Kept as its own field rather than merged with the disk fault below (an
    # earlier version of this function did merge them into one `root_error`,
    # and review caught it by direct before/after comparison): `_candidate_
    # dirs` needs to list `root`'s own entries (`iterdir`, which needs
    # execute permission on `root` itself), while `scratch_headroom`'s
    # `statvfs` needs only search permission on `root`'s PARENT to reach it
    # -- not on `root` itself. So a `chmod 000` root fails the walk while the
    # disk still reads fine, and the merged version rendered that real
    # reading as "not measured", using the WALK's `PermissionError` for a
    # disk probe that had, in fact, succeeded. That is the exact inversion
    # `scratch_headroom`'s own docstring forbids ("must never fall back to a
    # number" runs the other way here too: a measured disk must never fall
    # back to looking unmeasured because of an unrelated fault). See
    # `test_a_walk_fault_does_not_suppress_a_real_disk_reading`.
    walk_error = f"{type(root_fault).__name__}: {root_fault}" if root_fault is not None else None
    try:
        # `root`, not `/`. `doctor.py` justifies the `/` proxy with "there is
        # no scratch-root configuration to check instead", which is true of
        # `wlxpp doctor` -- it is handed nothing -- and false here: this
        # function's own first argument is the storage root. Reporting `/`'s
        # free space under a heading this file's docstring uses to claim it
        # answers "when did scratch start filling up?" was measuring a
        # different disk than the one the question is about, on any host where
        # scratch is its own mount. `doctor`'s behaviour is unchanged.
        free_gib, headroom_ok = scratch_headroom(str(root))
        disk_error = None
    except OSError as exc:
        # A missing, unreadable, or unsearchable root reaches `statvfs` too,
        # and the whole point of the guarded walk above is that such a root
        # still produces a report. An unmeasurable disk says so; it must never
        # fall back to a number, and least of all to one reading "(ok)" --
        # `free_gib=0, headroom_ok=False` are placeholders `build_report`
        # never renders on their own, only ever behind `disk_error`. Set
        # independently of `walk_error`, never as a fallback for it -- see
        # the comment above.
        free_gib, headroom_ok = 0, False
        disk_error = f"{type(exc).__name__}: {exc}"

    return Readings(
        at=at,
        ingested=recent,
        quarantined=quarantined,
        stalled=stalled,
        walk_error=walk_error,
        stale_jobs=count_stale_jobs(),
        free_gib=free_gib,
        headroom_ok=headroom_ok,
        disk_error=disk_error,
    )


def _landed_without(session: dict) -> str:
    """Who landed the session without which system, when and why
    (`ingest.LandedWithout`; design spec
    `2026-10-18-training-records-and-backup-clock-design.md` section 5), or
    nothing."""
    from wl_xpreproc.schema import ingest

    rows = (ingest.LandedWithout & {"subject": session["subject"],
                                    "session_datetime": session["session_datetime"]}).to_dicts(order_by="system")
    return "".join(f" — landed without {row['system']} by {row['actor']} at {row['recorded_at']:%Y-%m-%d %H:%M} "
                   f"UTC: {row['reason']}" for row in rows)


def _syncbox_losses(ingested_keys: set, prefix: str = DEFAULT_PREFIX) -> list[dict]:
    """Every loss of the sync box's records in a session ingested in the last
    24 h, as `timebase.SyncBoxSegment.Loss` keeps it, with its segment's file
    and role and whether it fails the session's timing check against the
    session's measured runs (`timebase/segments.py::timing_check_fails`;
    design spec `2026-11-04-syncbox-header-design.md` section 6). Windowed as
    the per-session lists are: a loss is a fact of its session, not a state
    that clears.

    One entry per loss, but a segment's losses of edges on one line by one
    cause are one: a chattering line writes a `coalesced` record for each
    pair of edges it garbles. Its `records` counts them, and its window runs
    from the first one's start to the last one's end. Their counts are not
    added, as wl-sync's counts do not add across records."""
    from wl_xpreproc.schema import ingest, timebase
    from wl_xpreproc.timebase.segments import timing_check_fails

    timebase.activate(prefix=prefix)
    if not ingested_keys:
        return []
    sessions = [{"subject": subject, "session_datetime": at} for subject, at in ingested_keys]
    rows = ((timebase.SyncBoxSegment.Loss & sessions) * timebase.SyncBoxSegment.proj("file_path", "role")
            * ingest.Ingestion.proj("session_dir")).to_dicts(
        order_by=["subject", "session_datetime", "segment_index", "loss_number"])
    runs: dict[tuple, list] = {}
    edges: dict[tuple, dict] = {}
    out = []
    for row in rows:
        session = (row["subject"], row["session_datetime"])
        if session not in runs:
            runs[session] = timebase.measured_runs({"subject": row["subject"],
                                                    "session_datetime": row["session_datetime"]})
        fails = row["role"] in _PLACED_ROLES and timing_check_fails(
            row["path"], row["cause"], row["start_s"], row["stop_s"], runs[session])
        if row["path"] == "E":
            line = (session, row["segment_index"], row["gpio"], row["cause"])
            if line in edges:
                edges[line]["records"] += 1
                edges[line]["stop_s"] = row["stop_s"]
                continue
            edges[line] = {**row, "fails": fails, "records": 1}
            out.append(edges[line])
            continue
        out.append({**row, "fails": fails, "records": 1})
    return out


def _loss_line(row: dict) -> str:
    """One loss, as a person reading the report needs it: what was lost, when
    in session time, and what it did to the session."""
    if row["cause"] == "gap":
        what = "the box recorded elsewhere, and the code words of that stretch are not in this folder"
    elif row["cause"] == "restart":
        what = ("the box was down, and its code words of that stretch are lost"
                + (f" ({row['why']})" if row.get("why") else ""))
    elif row["records"] > 1:
        line = "" if row["gpio"] is None else f" on GPIO{row['gpio']}"
        what = f"{row['records']} records of edges lost{line} ({row['cause']})"
    else:
        amount = f"{'at least ' if row['bound'] == 'at_least' else ''}{row['lost']}"
        kind = "code word" if row["path"] == "W" else "edge"
        line = "" if row["gpio"] is None else f" on GPIO{row['gpio']}"
        what = f"{amount} {kind}{'' if row['lost'] == 1 else 's'} lost{line} ({row['cause']})"
    if row["role"] not in _PLACED_ROLES:
        when = "on a clock of its own"
    elif row["start_s"] is None and row["stop_s"] is None:
        when = "at no known time"
    elif row["stop_s"] is None:
        when = f"from {row['start_s']:.3f} s on"
    elif row["start_s"] is None:
        when = f"until {row['stop_s']:.3f} s"
    else:
        when = f"from {row['start_s']:.3f} s to {row['stop_s']:.3f} s"
    verdict = "fails the session's timing check (tier D)" if row["fails"] else "reported only"
    return (f"- `{Path(row['session_dir']).name}` — `{row['subject']}` @ {row['session_datetime']:%Y-%m-%d %H:%M} — "
            f"`{row['file_path']}`: {what}, {when}; {verdict}")


def _syncbox_header_statement(prefix: str = DEFAULT_PREFIX) -> str | None:
    """The statement that alters `timebase.SyncBoxSegment` when this process
    reads it without the columns of the sync box's header of 2026-10-30, a
    database declared before them (`timebase._lacks_header_columns`); None
    when it has them. Its rows then lack those columns, so nothing that reads
    them can be reported (design spec `2026-11-04-syncbox-header-design.md`
    section 8)."""
    from wl_xpreproc.schema import timebase

    timebase.activate(prefix=prefix)
    return timebase._header_statement() if timebase._lacks_header_columns() else None


def _split_clocks(ingested_keys: set, prefix: str = DEFAULT_PREFIX) -> list[dict]:
    """Each session ingested in the last 24 h whose code words came from a
    clock not known to share one rate with its barcodes: its placed segments,
    of session time's clock or of one a bridge placed (`_PLACED_ROLES`),
    naming a `timebase` other than `ONE_RATE_TIMEBASES`, or none.
    With the most its code words can have drifted from its barcodes at
    `SPLIT_CLOCK_PPM`, its latest code word's tick being the time since its
    process's capture began (wl-sync's box clock reads 0 then). Recorded and
    reported, never corrected (design spec
    `2026-11-04-syncbox-header-design.md` section 7, decision 6)."""
    from wl_xpreproc.schema import ingest, timebase

    timebase.activate(prefix=prefix)
    sessions: dict = {}
    for row in ((timebase.SyncBoxSegment & [{"role": role} for role in _PLACED_ROLES])
                * ingest.Ingestion.proj("session_dir")
                ).to_dicts(order_by=["subject", "session_datetime", "segment_index"]):
        key = (row["subject"], row["session_datetime"])
        if key not in ingested_keys or row["timebase"] in ONE_RATE_TIMEBASES:
            continue
        entry = sessions.setdefault(key, {**row, "timebases": [], "drift_s": 0.0})
        if row["timebase"] not in entry["timebases"]:
            entry["timebases"].append(row["timebase"])
        if row["last_code_tick_us"] is not None:
            entry["drift_s"] = max(entry["drift_s"], SPLIT_CLOCK_PPM * 1e-6 * row["last_code_tick_us"] / 1e6)
    return list(sessions.values())


def _split_clock_line(row: dict) -> str:
    named = ", ".join("not named" if value is None else f"`{value}`" for value in row["timebases"])
    return (f"- `{Path(row['session_dir']).name}` — `{row['subject']}` @ {row['session_datetime']:%Y-%m-%d %H:%M} — "
            f"timebase {named}: its code words can lie up to {row['drift_s']:.3f} s from its barcodes at "
            f"{SPLIT_CLOCK_PPM:g} ppm, the rate unmeasured; nothing is corrected")


def _copy_rows(ingested_keys: set, prefix: str = DEFAULT_PREFIX) -> tuple[list[dict], list[dict]]:
    """`(rows, history)`: the eye tracker's `SystemTimebase.Copy` row of each
    session ingested in the last 24 h that has one, with its session's folder,
    the eye system's rate, fit and time source and the barcodes that measured
    its lag; and every row of the rigs they name that placed with a lag
    measured, for `_copy_lines` to compare against. Windowed as the other
    per-session lists are: a refusal is a fact of its session."""
    from wl_xpreproc.schema import ingest, timebase

    timebase.activate(prefix=prefix)
    if not ingested_keys:
        return [], []
    sessions = [{"subject": subject, "session_datetime": at} for subject, at in ingested_keys]
    system = timebase.SystemTimebase.proj("nominal_rate_hz", "fit_status", "time_source", "n_barcodes_matched")
    rows = ((timebase.SystemTimebase.Copy & sessions & {"system": "ohdpi"}) * system
            * ingest.Ingestion.proj("session_dir")).to_dicts(order_by=["subject", "session_datetime"])
    rigs = [{"rig": rig} for rig in sorted({row["rig"] for row in rows if row["rig"]})]
    history = [] if not rigs else ((timebase.SystemTimebase.Copy & rigs & {"system": "ohdpi", "outcome": "placed"})
                                   * system * ingest.Ingestion.proj("session_dir")).to_dicts()
    return rows, history


def _copy_lines(rows: list[dict], history: list[dict]) -> list[str]:
    """What a person reading the report needs of the eye's analog copy
    (amendments 77-80 and 85): each copy refused, with the matcher's own
    refusal and what placed the file instead; each absent copy whose channel
    search the two files' clocks did not aim (`search_unaimed`), and so could
    not reach an eye file started far from the NI; each copy whose lag,
    measured here, fails its checks (`timebase.copy_fails`), which makes the
    session D, with no NWB file to say why; and each lag measured in its own
    session that is more than one frame period (`1 / nominal_rate_hz`) from
    the one the same rig measured before it. The previous is the carry's
    (`timebase._carried_lag`): the rig's latest lag measured in a session at
    or before this one, in `(session_datetime, subject)` order, whose copy
    passed its own checks. A lag carried from another session, or none, is
    never compared; nor is one that fails its checks, named for that alone.
    An absent copy whose search was aimed is not named."""
    from wl_xpreproc.schema.timebase import copy_fails
    from wl_xpreproc.timebase.analog_copy import CLOCK_SLACK_S, LAG_CEILING_S, MIN_PAIRS, SEARCH_PREFIX_S, STEP_S

    def order(row):
        return (row["session_datetime"], row["subject"])

    lines = []
    for row in sorted(rows, key=order):
        head = (f"- `{Path(row['session_dir']).name}` — `{row['subject']}` @ "
                f"{row['session_datetime']:%Y-%m-%d %H:%M} — ")
        if row["outcome"] == "failed":
            placed = ("the NI's own barcodes placed the eye file over the covered span"
                      if (row["fit_status"], row["time_source"]) == ("fitted", "barcode") else
                      "no barcode placed the eye file, so it is rejected `no_analog_match`, which fails the session "
                      "(tier D)")
            lines.append(f"{head}the eye tracker's analog copy was refused: {row['refusal']}; {placed}")
            continue
        if row["outcome"] == "absent":
            if row["search_unaimed"]:
                before_s = SEARCH_PREFIX_S - MIN_PAIRS * STEP_S
                lines.append(
                    f"{head}no copy was found on the NI, but the search was not aimed by the two files' clocks "
                    f"({row['search_unaimed']}), so a copy in an eye file started more than about {before_s:.0f} s "
                    f"before the NI, or {before_s + CLOCK_SLACK_S:.0f} s after it, would not have been found")
            continue
        if copy_fails(row, row["nominal_rate_hz"]):
            lag_ms, ceiling_ms = row["lag_s"] * 1e3, LAG_CEILING_S * 1e3
            bound = ("is below 0, and a copy cannot lead its frame" if row["lag_s"] < 0.0 else
                     f"is above the ceiling of {ceiling_ms:.2f} ms" if row["lag_s"] > LAG_CEILING_S else
                     f"is within its bounds, 0 to {ceiling_ms:.2f} ms")
            agreement = ""
            if row["agreement_us"] is not None:
                frame_us = 1e6 / row["nominal_rate_hz"]
                relation = "more than" if row["agreement_us"] > frame_us else "within"
                agreement = (f"; the corrected copy is {row['agreement_us'] / 1e3:.2f} ms from the eye file's "
                             f"barcodes at worst, {relation} one frame, {frame_us / 1e3:.2f} ms")
            lines.append(f"{head}the copy's lag, {lag_ms:.2f} ms measured here, {bound}{agreement}; "
                         "so the session is tier D")
            continue
        if row["outcome"] != "placed" or not row["lag_measured"] or row["agreement_us"] is None or not row["rig"]:
            continue
        earlier = [other for other in history
                   if other["rig"] == row["rig"] and other["lag_measured"] and other["agreement_us"] is not None
                   and order(other) < order(row) and not copy_fails(other, other["nominal_rate_hz"])]
        if not earlier:
            continue
        previous = max(earlier, key=order)
        jump_s, frame_s = abs(row["lag_s"] - previous["lag_s"]), 1.0 / row["nominal_rate_hz"]
        if jump_s - frame_s <= 1e-9:
            continue
        lines.append(
            f"{head}the lag, {row['lag_s'] * 1e3:.2f} ms measured here, is {jump_s * 1e3:.2f} ms from the "
            f"{previous['lag_s'] * 1e3:.2f} ms measured in session {previous['session_datetime'].isoformat()} on rig "
            f"`{row['rig']}`, more than one frame period, {frame_s * 1e3:.2f} ms (placed by its copy; "
            f"{row['n_barcodes_matched']} barcodes measured the lag)")
    return lines


def _syncbox_restarts(prefix: str = DEFAULT_PREFIX) -> list[dict]:
    """Every sync box segment other than session time's, with its session's
    folder: each came from a restart of the box, or contradicted its process's
    one clock and is read as one (`timebase.SyncBoxSegment`; design specs
    `2026-10-22-syncbox-records-and-segments-design.md` sections 4 and 6 and
    `2026-11-04-syncbox-header-design.md` section 4), whether a bridge placed
    its clock, none did, or it logged no barcode, as a box that crash-looped
    does (design spec `2026-12-01-syncbox-bridges-design.md` section 5.5).
    Live, as the reclamation list is. Not part of `Readings`, for
    `_eye_rows`' reason: only `wlxpp report` pays for it."""
    from wl_xpreproc.schema import ingest, timebase
    from wl_xpreproc.timebase.segments import SEGMENT_AFTER_RESTART, SEGMENT_NO_BARCODE

    timebase.activate(prefix=prefix)
    roles = (SEGMENT_AFTER_RESTART, SEGMENT_NO_BARCODE, SEGMENT_BRIDGED_DEVICE, SEGMENT_BRIDGED_TASK_PC)
    rows = (timebase.SyncBoxSegment & [{"role": role} for role in roles]) * ingest.Ingestion.proj("session_dir")
    out = rows.to_dicts(order_by=["subject", "session_datetime", "segment_index"])
    # A downtime belongs to its later clock's first segment (ruling R6), so
    # its fill or restart loss joins that row alone (ruling R18).
    sessions = [{"subject": row["subject"], "session_datetime": row["session_datetime"]} for row in out]
    fills = {(row["subject"], row["session_datetime"], row["segment_index"]): row
             for row in (timebase.SyncBoxSegment.Fill & sessions).to_dicts()} if sessions else {}
    lost = {(row["subject"], row["session_datetime"], row["segment_index"]): row
            for row in (timebase.SyncBoxSegment.Loss & sessions & {"cause": "restart"}).to_dicts()} if sessions else {}
    for row in out:
        at = (row["subject"], row["session_datetime"], row["segment_index"])
        row["fill"], row["restart_loss"] = fills.get(at), lost.get(at)
    return out


def _bridge_clause(row: dict) -> str:
    """What the daily report says of a later clock's placement, after its
    head: which bridge placed it and how well, or why none did, then its
    downtime where this segment is its clock's first (design spec
    `2026-12-01-syncbox-bridges-design.md` section 5.5, rulings R6 and R18)."""
    if row["role"] in (SEGMENT_BRIDGED_DEVICE, SEGMENT_BRIDGED_TASK_PC):
        clause = (f", placed on session time by {BRIDGE_SOURCES.get(row['bridge_through'], row['bridge_through'])} "
                  f"over {row['bridge_pairs']} pairs, to {row['bridge_residual_ms_rms']:.3f} ms RMS and "
                  f"{row['bridge_residual_ms_max']:.3f} ms at most")
    else:
        clause = ", and no bridge placed it" + (f": {row['bridge_through']}" if row.get("bridge_through") else "")
    if row.get("fill") is not None:
        fill = row["fill"]
        clause += (f"; its downtime, {fill['start_s']:.3f} s to {fill['stop_s']:.3f} s, filled from the NI with "
                   f"{fill['n_words']} code words")
    elif row.get("restart_loss") is not None:
        loss = row["restart_loss"]
        clause += (f"; its downtime, {loss['start_s']:.3f} s to {loss['stop_s']:.3f} s, lost its code words"
                   + (f": {loss['why']}" if loss["why"] else ""))
    return clause


def _restart_line(row: dict) -> str:
    """The daily report's line for one segment after a sync box restart.

    A segment of a placed clock is timed through its clock's bridge whether
    or not it logged a barcode itself, so its line gives that bridge either
    way. Only a segment of no placed clock that logged none is untimed."""
    head = (
        f"- `{Path(row['session_dir']).name}` — `{row['subject']}` @ {row['session_datetime']:%Y-%m-%d %H:%M} — "
        + (f"the sync box's `{row['file_path']}` names the process of an earlier segment, but "
           f"{row['follows'].split(': ', 1)[1]}, so it is read as after a restart: "
           if (row.get("follows") or "").startswith("contradiction") else
           f"the sync box restarted: `{row['file_path']}` ")
    )
    if row["first_barcode"] is not None:
        return (head + f"resumed at barcode {row['first_barcode']} "
                f"({BARCODE_EPOCH + datetime.timedelta(seconds=row['first_barcode']):%Y-%m-%d %H:%M:%S} UTC by "
                "the box's clock), on a clock of its own" + _bridge_clause(row))
    if row["role"] in (SEGMENT_BRIDGED_DEVICE, SEGMENT_BRIDGED_TASK_PC):
        return head + "logged no barcode, on a clock of its own" + _bridge_clause(row)
    return head + "logged no barcode, so nothing in it is timed"


def _auto_reclaim_lines(at: datetime.datetime, *, prefix: str = DEFAULT_PREFIX) -> list[str]:
    """Automatic reclamation's sections (design spec
    `2026-12-06-auto-reclaim-design.md` goal 5): what the daemon freed in the
    last day, what waits on its grace, with the day each becomes free, and
    what is due but was not freed, with its latest refusal."""
    from wl_xpreproc.archive.auto_reclaim import due, report_lines, waiting
    from wl_xpreproc.ingest import landing
    from wl_xpreproc.schema import archive

    archive.activate(prefix=prefix)
    since = landing.to_naive_utc(at - datetime.timedelta(hours=24))
    freed = (archive.ScratchReclamation & {"freed_by": "daemon"}
             & f"reclaimed_at > '{since:%Y-%m-%d %H:%M:%S}'").to_dicts(order_by="reclaimed_at")
    now = landing.to_naive_utc(at)
    return report_lines(freed, waiting(now, prefix=prefix), due(now, prefix=prefix))


def _behaviour_lines(at: datetime.datetime, *, prefix: str = DEFAULT_PREFIX) -> list[str]:
    """`## Behaviour (24 h)` (design spec `2026-12-07-behaviour-job-design.md`
    section 5.1): how many results each outcome had in the last day, and one
    line per error, naming the result, its file and its reason's first line."""
    from wl_xpreproc.schema import behaviour
    from wl_xpreproc.schema import nwb as nwb_schema

    behaviour.activate(prefix=prefix)
    nwb_schema.activate(prefix=prefix)
    if at.tzinfo is not None:
        at = at.astimezone(datetime.timezone.utc).replace(tzinfo=None)
    since = at - datetime.timedelta(hours=24)
    rows = (behaviour.BehaviourResult * behaviour.BehaviourJob.proj(
        "subject", "session_datetime", "montage_id", "activation_id", "origin")
        & f"finished_at > '{since:%Y-%m-%d %H:%M:%S}'" & f"finished_at <= '{at:%Y-%m-%d %H:%M:%S}'").to_dicts(
        order_by="result_id")
    counts = {outcome: sum(row["outcome"] == outcome for row in rows) for outcome in ("ok", "not_analysed", "error")}
    lines = [f"## Behaviour (24 h) — {len(rows)}", ""]
    if not rows:
        return lines + ["- none"]
    lines.append("- " + ", ".join(f"{outcome} {count}" for outcome, count in counts.items()))
    keys = ("subject", "session_datetime", "montage_id", "activation_id")
    for row in rows:
        if row["outcome"] != "error":
            continue
        files = (nwb_schema.NwbFile & {k: row[k] for k in keys}).to_arrays("nwb_identifier")
        identifier = files[0] if len(files) else row["subject"]
        first = (row["reason"] or "").splitlines()[0] if row["reason"] else "no reason recorded"
        task = f" {row['task']}" if row["task"] else ""
        lines.append(f"- error: result {row['result_id']} (job {row['job_id']}, {row['origin']}) {identifier}{task}: "
                     f"{first}")
    return lines


def build_report(
    root: Path,
    prefix: str = DEFAULT_PREFIX,
    now: datetime.datetime | None = None,
    nas_root: Path | None = None,
) -> str:
    from wl_xpreproc.ingest import landing
    from wl_xpreproc.schema import ingest

    readings = gather_readings(root, prefix=prefix, now=now)
    at = readings.at

    # Not part of `Readings` -- see `_unreclaimed_sessions`' and
    # `_verified_archives`' own docstrings for why: both are cheap enough
    # for `wlxpp report` alone to pay for, but neither belongs on
    # `gather_readings`' path, since `build_health` (the responder) also
    # calls that function on every poll and reads neither result.
    unreclaimed, unarchived_count = _unreclaimed_sessions(root, prefix=prefix)
    # `None` when `nas_root` is not given -- `_verified_archives`' own
    # fail-closed contract (Task 10 whole-branch review, BLOCKING fix 2).
    # Rendered as its own, explicitly-named state below, not silently
    # treated as zero.
    verified_archives = _verified_archives(prefix=prefix, nas_root=nas_root)
    orphaned_archiving = _orphaned_archiving_dirs(root)
    interrupted_staging = _interrupted_staging_dirs(root)
    # Task-11 brief, Controller ruling A: computed here, not inside
    # `gather_readings` -- see `_eye_rows`' own docstring for why.
    eye_quality_rows, eye_calibration_rows = _eye_rows(prefix=prefix)

    # Two things `gather_readings` deliberately does not compute, because
    # neither is a status number the responder needs -- both are markdown-
    # display concerns of this renderer alone: `q_new_since` decides which of
    # the ALREADY-FETCHED `readings.quarantined` rows get the "(new)" mark,
    # and `older_quarantines` counts rows the window already excluded from
    # that same list. Both are cheap and derived straight from `readings.at`
    # (the second with one small COUNT query) -- neither is a second
    # definition of anything `gather_readings` already answered.
    q_since = landing.to_naive_utc(at - datetime.timedelta(days=_QUARANTINE_WINDOW_DAYS))
    q_new_since = landing.to_naive_utc(at - datetime.timedelta(hours=_QUARANTINE_NEW_HOURS))
    older_quarantines = len(ingest.Quarantine & f"failed_at <= '{q_since:%Y-%m-%d %H:%M:%S}'")

    if readings.disk_error is not None:
        disk = f"- scratch (`{root}`): **not measured** — {readings.disk_error}"
    else:
        disk = (
            f"- scratch (`{root}`): {readings.free_gib} GiB free "
            f"{'(ok)' if readings.headroom_ok else '(LOW)'}"
        )

    lines = [f"# wl-xpreproc daily — {at:%Y-%m-%d}", ""]

    lines += [f"## Ingested (24 h) — {len(readings.ingested)}", ""]
    lines += [
        f"- `{row['session_dir']}` ({row['integrity']})" + _landed_without(row) for row in readings.ingested
    ] or ["- none"]

    lines += ["", f"## Quarantined ({_QUARANTINE_WINDOW_DAYS} d) — {len(readings.quarantined)}", ""]
    if readings.quarantined:
        for row in readings.quarantined:
            lines += _quarantine_lines(row, q_new_since)
    else:
        lines += ["- none"]
    if older_quarantines:
        lines += [
            f"- _{older_quarantines} older row(s) not shown — "
            f"quarantine rows are history (spec section 9) and are never cleared, "
            f"so this section shows the last {_QUARANTINE_WINDOW_DAYS} days only._"
        ]

    lines += ["", f"## Stalled transfers — {len(readings.stalled)}", ""]
    if readings.walk_error is not None:
        # `_candidate_dirs` separates a per-child fault from one that
        # stopped it listing `root` at all -- only the second kind reaches
        # here (as `readings.walk_error`). The first kind is a known gap,
        # not a covered one: a session directory that cannot be read is
        # skipped silently inside `_candidate_dirs` itself, by both `wlxpp
        # ingest` (via `scan_once`) and `wlxpp report` (via this same walk)
        # -- no `Quarantine` row, no `Ingestion` row, no line anywhere in
        # this report naming it. That is exactly the failure design section
        # 4.3 built the whole stalled-transfer alarm to catch -- "a
        # weekend's recording simply never appears, with nothing anywhere
        # saying so" -- still true of this one path. The silence is
        # `_candidate_dirs`'s own to fix, not this function's; named here
        # rather than fixed here, so the next reader does not mistake it
        # for handled.
        #
        # The second kind -- handled below -- means this count is whatever
        # could be read, not the whole root, and saying nothing would
        # render a storage root that could not be opened identically to one
        # holding no stalled transfer -- the same silence
        # `ScanResult.root_error` exists to break for the scan.
        lines += [
            f"- **`{root}` was not fully scanned: {readings.walk_error}** — "
            "the count above covers only what could be read.",
        ]
    lines += [
        f"- `{path}` — missing: "
        + (", ".join(missing) if missing else "none (markers landed mid-scan)")
        for path, missing in readings.stalled
    ] or ["- none"]

    restarts = _syncbox_restarts(prefix)
    lines += ["", f"## Sync box restarts — {len(restarts)}", ""]
    lines += [_restart_line(row) for row in restarts] or ["- none"]

    # Design spec `2026-11-04-syncbox-header-design.md` sections 6 and 7.
    recent = {(row["subject"], row["session_datetime"]) for row in readings.ingested}
    losses = _syncbox_losses(recent, prefix)
    lines += ["", f"## Sync box losses (24 h) — {len(losses)}", ""]
    lines += [_loss_line(row) for row in losses] or ["- none"]
    unaltered = _syncbox_header_statement(prefix)
    if unaltered is None:
        split = _split_clocks(recent, prefix)
        lines += ["", f"## Code words on a split clock (24 h) — {len(split)}", ""]
        lines += [_split_clock_line(row) for row in split] or ["- none"]
    else:
        lines += ["", "## Code words on a split clock (24 h) — not read", "",
                  "- **The sync box's segments were declared before its header named the clocks its ticks count, "
                  "so which sessions' code words are on a split clock cannot be read, and no segment is recorded "
                  f"until the table is altered and the daemon restarted:** `{unaltered}`"]

    # Amendments 77-80: the eye tracker's analog copy, where it was refused or
    # its lag jumped. Under `## Eye placed by its analog copy`, since a copy
    # that placed the file without remark is the ordinary case and not listed.
    copy_lines = _copy_lines(*_copy_rows(recent, prefix))
    lines += ["", f"## Eye placed by its analog copy (24 h) — {len(copy_lines)}", ""]
    lines += copy_lines or ["- none"]

    # Design spec section 5.2 (quoting parent spec §8.5): the reclamation
    # gate, surfaced here "since an ungated session is what will eventually
    # fill scratch" -- see `_unreclaimed_sessions`' own docstring for the
    # exact chain (that phrase is THIS design document's own section 5.2,
    # which is itself quoting the parent spec's §8.5; this document's own
    # `## 8` is "Schema", with no subsections, and an earlier version of
    # this comment wrongly cited "design spec section 8.5" as if that were
    # a section of THIS document -- review round). Only ARCHIVED sessions
    # `reclaim.blocking()` finds at least one failing condition for -- named
    # precisely in the heading below, because nothing archives automatically
    # in this build (Task 10, not this one) and a heading that just said
    # "Unreclaimed sessions" would read "0" for a scratch disk on which
    # NOTHING can currently be freed, for the same reason `build_report`'s
    # own module docstring gives one level up: "a missing section and an
    # empty one must never render identically" (review round finding). The
    # `unarchived_count` line below exists for the identical reason: a
    # fully reclaimable, already-archived session (every condition already
    # passing) has nothing here to act on and is silent on purpose, same as
    # the sections above reading "- none" rather than listing what is FINE
    # -- but an UN-archived session must not read the same as a fine one.
    lines += ["", f"## Archived sessions blocked from reclamation — {len(unreclaimed)}", ""]
    lines += [
        f"- `{row['session_dir'].name}` — `{row['subject']}` @ "
        f"{row['session_datetime']:%Y-%m-%d %H:%M} — blocked on: "
        + ", ".join(row["blocking"])
        for row in unreclaimed
    ] or ["- none"]
    if unarchived_count:
        lines += [
            f"- _{unarchived_count} landed session(s) have never been archived and "
            "are not counted above -- nothing on scratch is checked into this list "
            "until `wlxpp archive` runs on it._"
        ]
    # Automatic reclamation's sections follow the blocked list and its note
    # (design spec `2026-12-06-auto-reclaim-design.md` goal 5).
    lines += [""] + _auto_reclaim_lines(at, prefix=prefix)
    lines += [""] + _behaviour_lines(at, prefix=prefix)

    # Design spec section 3.2: "somebody has to tell the rig it is safe" --
    # the rig holds its own copy until THIS line says the archive verified,
    # because this pipeline cannot reach the rig (transport is pull-only)
    # and a report nobody reads is, in that section's own words, a failure
    # that "surfaces at the rig, hours away from the pipeline that caused
    # it." Named unconditionally, the same reason `Ingested`/`Quarantined`
    # above print "- none" rather than omit the heading when empty: a
    # missing section and an empty one must never render identically.
    lines += [
        "",
        "## Sessions whose rig may clear its copy"
        + ("" if verified_archives is None else f" — {len(verified_archives)}"),
        "",
    ]
    if verified_archives is None:
        # `nas_root` was not given, so `_verified_archives` could not confirm
        # the completion sentinel on the NAS for anything and failed closed
        # (its own docstring). Named explicitly rather than rendered as "0":
        # "not checked" and "checked, zero sessions verified" must never
        # read identically, the same principle this module's own docstring
        # states one level up for the unreclaimed-sessions section.
        lines += [
            "- not checked: no `--nas-root` given to `wlxpp report`, so the "
            "completion sentinel could not be confirmed on the NAS for any "
            "session -- nothing is reported safe to clear until it can be."
        ]
    else:
        lines += [
            f"- `{row['subject']}` @ {row['session_datetime']:%Y-%m-%d %H:%M} — "
            f"verified at `{row['archive_host']}:{row['archive_share']}/{row['archive_path']}`"
            for row in verified_archives
        ] or ["- none"]

    lines += ["", "## Deferred (transient contention)", ""]
    lines += [_DEFERRED_NOTE]

    lines += ["", "## Stuck jobs", ""]
    lines += [
        "- not checked (no schema activated in this process)"
        if readings.stale_jobs is None
        else f"- {readings.stale_jobs} stale reservation(s)"
    ]

    lines += ["", "## Disk", ""]
    lines += [disk]
    from wl_xpreproc.contracts.sidecar import yaml_loader_line

    lines += [yaml_loader_line()]
    if orphaned_archiving:
        # Named, not silently absent -- the same "a missing section and an
        # empty one must never render identically" principle this module's
        # own docstring states, applied to a single line rather than a
        # whole section: a report that says nothing here when one of these
        # is sitting on scratch is indistinguishable from a report that
        # checked and found none (Task 10 whole-branch review).
        noun = "directory" if len(orphaned_archiving) == 1 else "directories"
        lines += [
            f"- {len(orphaned_archiving)} orphaned `.archiving` scratch {noun} "
            "(a failed archive attempt's compressed copy, reclaimed only by "
            "a future successful archive of the same session): "
            + ", ".join(f"`{path}`" for path in orphaned_archiving)
        ]
    if interrupted_staging:
        noun = "directory" if len(interrupted_staging) == 1 else "directories"
        lines += [
            f"- {len(interrupted_staging)} interrupted reclaim/rehydrate staging {noun} "
            "(may hold a whole session; `wlxpp reclaim` and `wlxpp rehydrate` refuse "
            "for that session until it is checked and removed by hand): "
            + ", ".join(f"`{path}`" for path in interrupted_staging)
        ]

    # Design spec section 8: per session and per eye, tracking-loss
    # percentage, blink rate, `validation_error_deg` and a fitted map's own
    # residual, the `calibration_source` breakdown, and every session with
    # no canonical gaze -- each with its own specific reason, never
    # collapsed into one count (task-11 brief, Controller rulings B and C).
    # `### ` subheadings, a first for this file: three genuinely different
    # questions (per-session numbers, an aggregate breakdown, and the
    # sessions with no canonical gaze at all) do not read as one flat list,
    # and nothing about `_section`'s own `## `-only boundary (every other
    # report test's own helper) is disturbed by a heading level it never
    # looks for.
    lines += ["", "## Eye", ""]

    quality_by_key = {
        (row["subject"], row["session_datetime"], row["eye"]): row for row in eye_quality_rows
    }
    calibration_by_key = {
        (row["subject"], row["session_datetime"], row["eye"]): row
        for row in eye_calibration_rows
    }
    # UNION, not intersection -- see `_eye_row_line`'s own docstring: the two
    # tables' `key_source`s differ, so a session can clear one gate well
    # before, or entirely without, the other.
    eye_keys_all = set(quality_by_key) | set(calibration_by_key)

    # Task-11 fix round (Controller review): this list used to print one
    # line per session per eye for EVERY session ever calibrated. Neither
    # `EyeCalibration` nor `EyeQuality` carries a "when was this row
    # computed" column to window on directly (`_eye_rows`' own docstring),
    # but `readings.ingested` is already exactly "the same 24 hours
    # `Ingested` uses" -- the identical row set that section itself renders,
    # fetched once by `gather_readings` and reused here rather than run a
    # second, independently-windowed query that could silently disagree
    # with it. `Ingested`'s own reasoning applies unchanged: the question
    # this list answers is "what did the pipeline calibrate overnight, and
    # what went wrong" -- not "what has this pipeline ever calibrated".
    ingested_keys = {(row["subject"], row["session_datetime"]) for row in readings.ingested}
    eye_keys = sorted(key for key in eye_keys_all if (key[0], key[1]) in ingested_keys)

    lines += [f"### Calibration and quality, per session per eye (24 h) — {len(eye_keys)}", ""]
    lines += [
        _eye_row_line(
            subject, session_datetime, eye_value,
            quality_by_key.get((subject, session_datetime, eye_value)),
            calibration_by_key.get((subject, session_datetime, eye_value)),
        )
        for subject, session_datetime, eye_value in eye_keys
    ] or ["- none"]

    # `calibration_source` is a MySQL enum restricted to exactly these four
    # values (`tests/schema/test_eye_schema.py::
    # test_calibration_source_names_all_four_chain_steps` pins it), so
    # pre-seeding every key at 0 rather than building the dict from whatever
    # sources happen to appear is what keeps a source with ZERO rows so far
    # (every session refused today, say) from silently vanishing from the
    # breakdown instead of reading "0".
    #
    # Deliberately UNWINDOWED, unlike the list above (task-11 fix round):
    # it is four numbers, it cannot grow without bound the way a per-session
    # listing does, and Controller ruling D's persistent-skip detection --
    # "if MonkeyLogic's calibration is never usable, something is
    # systematically wrong" -- shows up as a ratio across ALL history, not
    # in one night's rows. Windowing this to 24 h would hide the exact
    # signal it exists to surface.
    source_counts = {source: 0 for source in ("fitted", "online", "carried_forward", "refused")}
    for row in eye_calibration_rows:
        source_counts[row["calibration_source"]] += 1

    lines += ["", "### Calibration source (running total)", ""]
    lines += [
        f"- {source}: {source_counts[source]}"
        for source in ("fitted", "online", "carried_forward", "refused")
    ]
    lines += [f"- _{_EYE_ONLINE_GAP_NOTE}._"]

    # **The model breakdown, beside the source breakdown and not replacing
    # it.** They answer two independent questions -- whose map this is, and
    # what shape it is -- and the second-order design spec's section 1 turns
    # on their staying separable.
    #
    # What this line is FOR: twelve parameters is a harder bar than six, so
    # more sessions land on the affine rung than currently fit at all, and
    # this ratio is the only thing that tells an operator whether the task
    # geometry supplies enough spread to reach second-order. A run of
    # `affine` is not a fault -- it is the ladder working -- but a run of
    # nothing BUT `affine` means the rig's targets never spread far enough,
    # and that is a task-design decision nobody can make without seeing this.
    #
    # Unwindowed for the same reason the source breakdown is: it is three
    # numbers, it cannot grow, and the signal is a ratio across all history
    # rather than one night's rows.
    #
    # `none` counts rows with a NULL model -- exactly the refused ones, since
    # every accepted map has a shape. Counted from the column rather than
    # cross-checked against `calibration_source`, so the two breakdowns stay
    # independent readings of independent columns and a disagreement between
    # them would be visible here rather than hidden by one deriving the other.
    model_counts = {model: 0 for model in ("second_order", "affine", "none")}
    for row in eye_calibration_rows:
        model_counts[row["calibration_model"] or "none"] += 1

    lines += ["", "### Calibration model (running total)", ""]
    lines += [
        f"- {model}: {model_counts[model]}"
        for model in ("second_order", "affine", "none")
    ]

    # Controller ruling B: distinct causes, distinct lines -- never a single
    # "no gaze: N" count. Each row prints its OWN stored `reason` verbatim,
    # so two sessions refused for unrelated causes render as two different
    # lines by construction, not by any special-casing here.
    #
    # Windowed to 7 days (task-11 fix round, second Controller review) --
    # `_QUARANTINE_WINDOW_DAYS`, not a new constant, because this really is
    # the same list `Quarantine` already is, not merely a similarly-sized
    # one: a refused `EyeCalibration` row is PERMANENT once written
    # (`EyeCalibration.key_source`'s own docstring; `_eye_rows`' own
    # docstring above quotes it in full), unlike `_unreclaimed_sessions`'
    # "Archived sessions blocked from reclamation" list, whose predicate is
    # re-evaluated fresh on every report. `_QUARANTINE_WINDOW_DAYS`'s own
    # comment already gives the reason 7 days beats 24 h for exactly this
    # shape of list: a session that fails (here: is refused) late on a
    # Friday must not drop off Monday's report before a human sees it.
    #
    # A SEPARATE `ingest.Ingestion` query, not `readings.ingested` or
    # `ingested_keys` above -- those are windowed to 24 h, the per-session
    # listing's own width, and reusing them here would silently give this
    # list the WRONG window rather than its own.
    no_gaze_since = landing.to_naive_utc(at - datetime.timedelta(days=_QUARANTINE_WINDOW_DAYS))
    no_gaze_ingested_keys = {
        (row["subject"], row["session_datetime"])
        for row in (
            ingest.Ingestion & f"ingested_at > '{no_gaze_since:%Y-%m-%d %H:%M:%S}'"
        ).to_dicts()
    }
    # UNFILTERED -- this is the identical predicate `source_counts["refused"]`
    # above already counts, over the same `eye_calibration_rows`, so
    # `len(no_gaze_all) == source_counts["refused"]` always holds. Nothing
    # is lost by windowing the LIST below: the all-time total is the
    # breakdown, not a second copy kept here.
    no_gaze_all = sorted(
        (row for row in eye_calibration_rows if row["calibration_source"] == "refused"),
        key=lambda row: (row["subject"], row["session_datetime"], row["eye"]),
    )
    no_gaze = [
        row for row in no_gaze_all
        if (row["subject"], row["session_datetime"]) in no_gaze_ingested_keys
    ]
    older_no_gaze = len(no_gaze_all) - len(no_gaze)

    lines += ["", f"### No canonical gaze ({_QUARANTINE_WINDOW_DAYS} d) — {len(no_gaze)}", ""]
    lines += [
        f"- `{row['subject']}` @ {row['session_datetime']:%Y-%m-%d %H:%M} — "
        f"{row['eye']}: {row['reason']}"
        for row in no_gaze
    ] or ["- none"]
    if older_no_gaze:
        # Same shape as `older_quarantines` above: rows outside the window
        # are counted, not silently dropped -- the all-time figure is the
        # `refused` line in the breakdown, pointed at rather than repeated.
        lines += [
            f"- _{older_no_gaze} older row(s) not shown — a refused calibration "
            f"is a permanent row (see the `refused` count in the breakdown "
            f"above for the all-time total), so this section shows the last "
            f"{_QUARANTINE_WINDOW_DAYS} days only._"
        ]

    # Detection. Computed HERE and not in `gather_readings` -- see
    # `_detection_rows`'s own docstring for why, the identical reasoning
    # `_eye_rows` above already gives for the Eye section.
    detection_rows, validity_label_totals = _detection_rows(prefix=prefix)

    lines += ["", "## Detection", ""]

    # Windowed to the same 24 h `ingested_keys` the Eye section's own
    # per-session-per-eye list uses (computed above): the question is "what
    # did last night's sessions detect", not "everything this pipeline has
    # ever detected" -- an `EyeDetection` row is PERMANENT once written
    # (inherited `dj.Computed` contract; see `EyeCalibration.key_source`'s
    # own docstring, quoted in full by `_eye_rows` above, for the identical
    # reasoning applied to a sibling table), so an unwindowed list here
    # would only ever grow.
    events = sorted(
        (
            row for row in detection_rows
            if row["status"] == "computed"
            and (row["subject"], row["session_datetime"]) in ingested_keys
        ),
        key=lambda row: (row["subject"], row["session_datetime"], row["trace"]),
    )
    lines += [f"### Events per session per trace (24 h) — {len(events)}", ""]
    lines += [
        f"- `{row['subject']}` @ {row['session_datetime']:%Y-%m-%d %H:%M} — "
        f"{row['trace']}: {row['n_saccades']} saccades, "
        f"{row['n_microsaccades']} microsaccades"
        for row in events
    ] or ["- none"]

    # Design spec section 9, verbatim: "the fraction of EACH SESSION's
    # samples labelled `invalid` or `blink`". What shipped was one lifetime
    # running total across every eye of every session ever masked (finding
    # M7) -- a 90%-blink session is invisible inside a year of that, and a
    # session that bad is the one thing this number exists to surface.
    #
    # Per session per eye, following the shape of "Events per session per
    # trace" directly above, and windowed to the same 24 h `ingested_keys`
    # that subsection uses for the same reason: an `EyeValidity` row is
    # PERMANENT once written (inherited `dj.Computed` contract), so an
    # unwindowed per-session list only ever grows.
    per_eye = [
        entry for entry in _unusable_per_eye(validity_label_totals)
        if (entry["subject"], entry["session_datetime"]) in ingested_keys
    ]
    lines += [
        "", f"### Unusable samples per session per eye (lower bound, 24 h) — {len(per_eye)}", "",
    ]
    lines += [
        f"- `{entry['subject']}` @ {entry['session_datetime']:%Y-%m-%d %H:%M} — "
        f"{entry['eye']} (validity paramset {entry['validity_paramset_idx']}): "
        f"blink {entry['blink']:.1%}, invalid {entry['invalid']:.1%}, lost {entry['lost']:.1%} "
        f"of {entry['n_samples']} samples"
        # Under the sync box there are none, and the line is as it was.
        + (f", and {entry['n_outside']} samples outside the sync box's covered span, not counted"
           if entry["n_outside"] else "")
        for entry in per_eye
    ] or ["- none"]

    # The running total is KEPT, beside the per-session lines and never
    # instead of them. It answers the one question a 24 h slice cannot --
    # is this rig's tracking degrading over months -- and it is unwindowed
    # for the same reason the Eye section's own "Calibration source"/
    # "Calibration model" breakdowns are: two numbers that cannot grow
    # without bound. Both headings state their own scope, so neither can be
    # read as the other.
    placeholder = _placeholder_region_lines(ingested_keys, prefix=prefix)
    if placeholder is None:
        from wl_xpreproc.schema import detect as detect_schema

        lines += ["", "### Eyes masked at the placeholder screen region (24 h) — not read", "",
                  "- **The validity mask's table was declared before it recorded its screen region, so which eyes "
                  "were masked at the placeholder cannot be read, and no mask is computed until it is altered and "
                  f"the daemon restarted:** `{'; '.join(detect_schema._region_statements())}`"]
    else:
        lines += ["", f"### Eyes masked at the placeholder screen region (24 h) — {len(placeholder)}", ""]
        lines += placeholder or ["- none"]

    unusable = _unusable_fractions(validity_label_totals)
    lines += ["", "### Unusable samples, running total across every session (lower bound)", ""]
    lines += [f"- {label}: {unusable[label]:.1%}" for label in ("blink", "invalid", "lost")]
    outside = sum(row.get("outside", 0) for row in validity_label_totals)
    if outside:
        lines += [f"- {outside} samples outside a sync box's covered span, not counted"]
    # One note for the pair, placed after both: it opens on "these", and
    # both headings above it already carry the "lower bound" qualifier it
    # explains.
    lines += [f"- _{_DETECTION_LOWER_BOUND_NOTE}._"]

    # Distinct causes, distinct lines -- never a collapsed "refused: N"
    # (Controller ruling B's own shape, carried over unchanged from the Eye
    # section's "No canonical gaze" a few lines above -- see its own
    # comment). Windowed to the identical 7 days `no_gaze_ingested_keys`
    # already computed above, for the identical reason: an `EyeDetection`
    # refusal is a PERMANENT row, `Quarantine`-shaped rather than
    # re-evaluated-live-shaped.
    refused_all = sorted(
        (row for row in detection_rows if row["status"] == "refused"),
        key=lambda row: (row["subject"], row["session_datetime"], row["trace"]),
    )
    refused = [
        row for row in refused_all
        if (row["subject"], row["session_datetime"]) in no_gaze_ingested_keys
    ]
    older_refused = len(refused_all) - len(refused)

    lines += ["", f"### Detection refused ({_QUARANTINE_WINDOW_DAYS} d) — {len(refused)}", ""]
    lines += [
        f"- `{row['subject']}` @ {row['session_datetime']:%Y-%m-%d %H:%M} — "
        f"{row['trace']}: {row['reason']}"
        for row in refused
    ] or ["- none"]
    if older_refused:
        lines += [
            f"- _{older_refused} older row(s) not shown — a refused detection "
            f"is a permanent row, so this section shows the last "
            f"{_QUARANTINE_WINDOW_DAYS} days only._"
        ]

    # Design spec section 9's own first clause: "showing the PAIRWISE
    # agreement rows per detector pair".
    #
    # There was no such subsection through stage 1, deliberately: Engbert-
    # Kliegl was the only registered detector, one detector cannot disagree
    # with anything, and a line that always read `1.00` would have looked
    # like a measurement. Stage 2A registers Otero-Millan, so the pair is
    # real and the line measures something. `n_samples_compared` is on it
    # because section 6.1 asks for it by name -- "a pair computed over a
    # heavily-invalid session is not read as though it were computed over a
    # whole one" -- and the vocabulary is on it because section 6.1 requires
    # any aggregation across pairs to group by it, which this one does.
    #
    # Unwindowed, unlike the three subsections above and like the running
    # total between them: `_agreement_rows`' grouping key is bounded by the
    # detector and metric registries rather than by session count, so this
    # list cannot grow without bound and there is nothing for a window to
    # protect against. Its heading says so, since the pair of subsections
    # above it are windowed and a reader must not have to infer which is
    # which.
    agreement, detector_names = _agreement_rows(prefix=prefix)
    lines += [
        "",
        "### Detector agreement per detector pair, across every session"
        f" — {len(agreement)}",
        "",
    ]
    lines += [
        _agreement_line(row, detector_names) for row in agreement
    ] or [
        # `- none` rather than an absent subsection, the reason
        # `_NOT_YET_REPORTED` exists: a database with one registered detector,
        # or one whose second detector has not reached a session yet, must not
        # render identically to a report that stopped computing agreement.
        "- none"
    ]

    # Seven-way agreement design spec section 5: each eye's score against the
    # same animal's earlier sessions, both glissade conventions on one line,
    # beside the pairwise rows above and never instead of them. Windowed to
    # the 24 h `ingested_keys` the per-session lists above use.
    quality_lines = _quality_lines(ingested_keys, prefix=prefix)
    lines += ["", f"### Agreement across the detectors that ran, per session per eye (24 h) — {len(quality_lines)}", ""]
    lines += quality_lines or ["- none"]

    # Main-sequence design spec section 5: each eye's vigor against the same
    # animal's earlier sessions, every detector on one line. Windowed to the
    # 24 h `ingested_keys` the per-session lists above use.
    vigor_lines = _vigor_lines(ingested_keys, prefix=prefix)
    lines += ["", f"### Saccade vigor per session per eye (24 h) — {len(vigor_lines)}", ""]
    lines += vigor_lines or ["- none"]

    lines += ["", "## Not yet reported", ""]
    lines += [f"- **{name}** — {why}" for name, why in _NOT_YET_REPORTED]

    return "\n".join(lines) + "\n"


def write_report(
    out_dir: Path,
    root: Path,
    prefix: str = DEFAULT_PREFIX,
    now: datetime.datetime | None = None,
    nas_root: Path | None = None,
) -> Path:
    """Write `out_dir/YYYY-MM-DD.md` and return its path."""
    at = now or datetime.datetime.now(datetime.UTC)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{at:%Y-%m-%d}.md"
    path.write_text(build_report(root, prefix=prefix, now=at, nas_root=nas_root), encoding="utf-8")
    return path
