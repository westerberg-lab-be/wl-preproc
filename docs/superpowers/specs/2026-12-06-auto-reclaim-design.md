# Automatic reclamation: a session's scratch copy freed by the daemon once it is safe

**Status:** approved by the requester 2026-12-06; built natively. A short design.

## Intent

A session's scratch copy is freed today only by a person running `wlpp reclaim --no-dry-run --confirm`, after
checking its named conditions (`archive/reclaim.py`). Scratch fills as sessions land.

The requester ruled on 2026-11-21 that freeing becomes automatic when it is safe: every safety check passes and the
canonical is published, while a held, tier-D or forced session stays manual. On 2026-12-06 they chose how cautious
the first version is:
- it is **opt-in**;
- it waits a **7-day grace** after publication;
- it frees **at most 5 sessions per pass**.

## Goals

1. **`wlpp daemon --auto-reclaim`**, off by default. When it is on, each pass, after its stages and archiving, frees
   each session that meets all of these:
   - **every condition passes on its own merits** (`reclaim_conditions`, unforced): artifact present, every file
     verified, timing resolved, not tier D, the canonical NWB present and published, and no hold;
   - **no `force` verdict:** a forced session stays manual, as ruled;
   - **every current montage's canonical has been published for 7 days:** its latest `published` `NwbChange` is at
     least `AUTO_RECLAIM_GRACE_DAYS = 7` days old. A later `moved` or `corrected` change does not restart the grace;
     a later re-publication does.
2. **At most `AUTO_RECLAIM_PER_PASS = 5` sessions a pass,** the longest-published first, so a backlog is freed
   gradually.
3. **The same path as a person:** `archive/scratch.py::free_session`, which re-checks the predicate, the artifact
   proof and the scratch copy's sizes and digests before freeing anything. Its refusals stand, and a refused session
   is logged and left for the next pass.
4. **Who freed it is recorded.** `archive.ScratchReclamation` gains `freed_by : enum('person','daemon')`, `person`
   by default. The database is rebuilt, never migrated.
5. **The daily report** lists the sessions freed automatically in the last day, and each session waiting on its
   grace with the date it becomes free, beside today's list of what blocks the others.

## Non-goals

- **Tier-D, held or forced sessions** are never freed automatically.
- **No change to any condition, or to `wlpp reclaim`.**
- **No rehydration change.** A freed session is restored from the NAS as today.

## Anti-goals

- **Freeing a session `wlpp reclaim` would refuse.** The same function decides both.
- **Freeing inside the grace,** or more than five sessions in a pass.

## Approaches

- **Chosen: the daemon calls `free_session`** after its stages, as above.
- **Rejected:** a separate scheduled `wlpp reclaim --auto` job. It would be a second process to keep running, and
  would read the same tables the daemon already reads.

## Testing

On synthetic sessions with a canonical published by hand:
- one inside the grace is not freed;
- one past it is freed and recorded `daemon`;
- a tier-D one, a held one and a forced one are not freed;
- six eligible sessions in one pass free five, the longest-published first;
- with the option off, nothing is freed.

## Records

- The protocol document, if it names reclamation.
- The operations notes for `--auto-reclaim`.
- The handoff.
