# Automatic reclamation: the daemon frees a session's scratch copy once it is safe

Scratch fills as sessions land, and a session's copy was freed only by a person running `wlpp reclaim`. The requester
ruled on 2026-11-21 that freeing becomes automatic when it is safe: every safety check passes and the canonical is
published, while a held, tier-D or forced session stays manual. On 2026-12-06 they chose the first version's
caution: opt-in, a 7-day grace after publication, and at most 5 a pass.

- **Spec:** `docs/superpowers/specs/2026-12-06-auto-reclaim-design.md`, approved 2026-12-06.
- **Plan:** `docs/superpowers/plans/2026-12-06-auto-reclaim.md`, three tasks, native.
- **Branch:** `feat/auto-reclaim`, from main at `f1c1cf8`.

## What changed

| Task | What | Commit |
|---|---|---|
| 1 | `archive/auto_reclaim.py`: `eligible` (every condition passing unforced, 7 days since the canonicals' latest publication, 5 a pass, the longest-published first) and `auto_reclaim`, which frees through `free_session`. `ScratchReclamation.freed_by` records `person` or `daemon`. | `02c7084` |
| 2 | `wlpp daemon --auto-reclaim`, which needs `--nas-root`; `run_once`'s `auto_reclaimed`; the daily report's "Freed automatically" and "Waiting on the grace" sections. | `b86f15f`, `6f2e681` |
| 3 | The protocol document and this handoff. | — |

## Rulings

RULINGS

## The whole-branch review

FINAL_REVIEW

## Deferred minors

MINORS

## The suite

SUITE_RESULTS

## Deploy

- **The daemon needs `--auto-reclaim` to free anything.** Without it, nothing changes.
- **`archive.ScratchReclamation` gains `freed_by`.** The database is rebuilt, never migrated.

## Told to

Nobody needs telling: freeing is this host's alone, and `GET /sessions` is unchanged.
