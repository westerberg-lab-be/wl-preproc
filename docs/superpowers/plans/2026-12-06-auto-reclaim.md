# Automatic Reclamation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** With `wlpp daemon --auto-reclaim`, each pass frees up to five sessions whose every reclamation condition
passes unforced and whose canonicals have been published for seven days, through `free_session`.

**Architecture:**
- A pure eligibility selection, and a driver that calls the existing `archive/scratch.py::free_session`. Both live
  in a new `archive/auto_reclaim.py`.
- The daemon calls the driver after archiving, when asked to.
- `ScratchReclamation` records who freed.

**Tech Stack:** Python 3.11/3.13, DataJoint/MySQL, pytest. **Spec:** `docs/superpowers/specs/2026-12-06-auto-reclaim-design.md`.

## Global Constraints

- **Constants:** `AUTO_RECLAIM_GRACE_DAYS = 7` and `AUTO_RECLAIM_PER_PASS = 5`.
- **Off unless `--auto-reclaim`.** With it off, nothing new runs.
- **Eligible means all of these:**
  - `reclaim.reclaimable(predicate)` holds with `predicate.forced` False;
  - no condition has failed (none overridden);
  - every current montage's canonical has its latest `published` `NwbChange` at least 7 days old.
- **The longest-published first,** using the newest of a session's canonicals' latest publication times.
- **Every freeing goes through `free_session`.** Its `Refused` is logged and that session is left for the next pass;
  it never fails the pass.
- **Tests:** guardrails last in every covering run; 3.11, then 3.13. No person's name in any text.

## Review Focus

1. **A session forced past a judgement condition** is never freed automatically (Task 1).
2. **A session re-published inside the grace** (an older publication outside it) is not freed (Task 1).
3. **`free_session` refusing** (a file changed on scratch since archiving) leaves the session and frees the others
   (Task 2).

---

### Task 1: Who may be freed, and the record of who freed

**Files:**
- Create: `wl_preproc/archive/auto_reclaim.py`.
- Modify: `wl_preproc/schema/archive.py` (`ScratchReclamation` gains `freed_by = 'person' : enum('person','daemon')`)
  and `wl_preproc/archive/scratch.py` (`free_session(..., freed_by: str = "person")` writes it).
- Test: `tests/archive/test_auto_reclaim.py`.

**Interfaces:**
- `published_since(session_key: dict) -> datetime | None`: the newest of the current canonicals' latest
  `published` change times, None if any current montage has none.
- `eligible(now: datetime, *, prefix: str, grace_days: int = AUTO_RECLAIM_GRACE_DAYS,
  limit: int = AUTO_RECLAIM_PER_PASS) -> list[dict]`: session keys, longest-published first, at most `limit`.

- [ ] **Tests first (database):**
  - published 8 days ago and every condition passing: eligible;
  - published 6 days ago: not eligible;
  - re-published 2 days ago (first publication 10 days ago): not eligible;
  - tier D, held, or forced: not eligible;
  - seven eligible: five returned, longest-published first;
  - `free_session(..., freed_by="daemon")` writes `freed_by` `daemon`, and the default writes `person`.
- [ ] **Implement.** Run tests/archive and guardrails on both interpreters. Commit.

### Task 2: The daemon frees them, and the report says so

**Files:**
- Modify: `wl_preproc/archive/auto_reclaim.py` (`auto_reclaim(nas_root, *, prefix, now) -> tuple[list[dict],
  list[str]]`: freed rows `{key, bytes_freed}`, and errors).
- Modify: `wl_preproc/daemon.py` (`run_once(..., auto_reclaim: bool = False)`, called after the archive stage when
  `nas_root` is set; the report gains `"auto_reclaimed"`, None when off).
- Modify: `wl_preproc/cli/main.py` (`wlpp daemon --auto-reclaim`) and `wl_preproc/cli/report.py` (a "Freed
  automatically" section: the last day's daemon reclamations, and the sessions waiting on their grace with the date
  each becomes free).
- Test: `tests/archive/test_auto_reclaim.py`, `tests/cli/test_report.py` and `tests/cli/test_daemon_nwb_options.py`
  (the flag).

- [ ] **Tests first:**
  - with the flag, an eligible session is freed and its row says `daemon`;
  - without it, nothing is freed and the report's key is None;
  - a refusal from `free_session` is an error line, and the other eligible sessions are still freed;
  - the report lists both sections.
- [ ] **Implement.** Run tests/archive, tests/cli and guardrails on both interpreters. Commit.

### Task 3: The records

- [ ] The operations notes: `docs/ops/` names `--auto-reclaim`, its grace and its cap.
- [ ] The handoff: `docs/handoffs/2026-12-06-auto-reclaim.md`, with placeholders.
- [ ] Commit.
