# The demo marking: a demo says it is one, in everything published from it

A demo is someone testing the chain end to end, with a mouse standing in for the eye (wl-xcon's demo mode). The
requester ruled on 2026-11-14 that a demo reaching us is processed as asked and says it is a demo; this builds that
ruling (wl-xcon's XC-502, the older minors' row b8). Approved 2026-12-05.

- **Spec:** `docs/superpowers/specs/2026-12-05-demo-marking-design.md`.
- **Plan:** `docs/superpowers/plans/2026-12-05-demo-marking.md`, three tasks, native.
- **Branch:** `feat/demo-marking`, from main at `b7c0238`.

## What changed

| Task | What | Commit |
|---|---|---|
| 1 | `config.json`'s `demo` is read (its presence marks a demo), stored in `core.SessionDemo`, and listed as `SessionEntry.demo` | `cf692f3` |
| 2 | A demo's file ends its description with a sentence saying it is a demo; `GET /nwb` carries `demo`; the synthetic rig writes a demo, and an end-to-end test covers it | `f879c2e` |
| 3 | The protocol document, the amendments block and this handoff | — |

## Rulings

- Task 2: Ruling: the end-to-end run errored twice on the MySQL container's 120 s start (machine load ~327 from other sessions' suites); it was rerun once the load fell and passed — cost: none.
- Final: Ruling: M1 and M2 re-graded to fix in the pass — they put unclear text ('with noise not recorded', a sentence and listing disagreeing on an empty gaze) into a permanent published file — cost: none
- Final: Ruling: the reviewer's set-asides stand: how a real demo folder (demo-YYYYmmdd-HHMMSS) reaches ingest; an unreadable config.json is unmarked; the 20-problem cap; no backfill — no demo has landed on a deployed host (none is deployed with real sessions yet) — cost if wrong: a demo landed before this deploy reads unmarked until its event stage is re-run.

### The requester's choices

- **2026-11-14:** a demo is processed as asked and says it is a demo (the ruling this builds).
- **2026-12-05:** the design approved, built natively, with no 'demo' keyword.

## The whole-branch review

An Opus whole-branch review over `b7c0238..d37d9ff`: **with fixes**. No Critical finding, one Important, and eight
Minor.
- **I1, fixed (`7b1ffa4`):** `stand_in_housings` false read "the housings were measured ones". wl-xcon writes false
  also for every stereoscope view, whose mask hides the housings, so a stereoscope demo's file would have said
  something false. It now reads "were not stand-ins".
- **Fixed in the same pass:** M1, each part not recorded is its own clause; M2, an empty `gaze` is null and said; M4,
  a demo of `null` or `[]` is tested; M7, the protocol's notes in date order; M8, the reader's docstring.

## Deferred minors

- M3 no end-to-end non-demo session in test_nwb_demo.py (unit tests cover it)
- M5 a long gaze is clipped to 32 silently, as sibling columns are
- M6 the row-to-demo conversion is written twice (listing, gather)

## The suite

At `7b1ffa4`, with every reference set, waiting for the machine's load to fall:
- **3.11:** 3982 passed, 2 failed.
- **3.13:** 3982 passed, 2 failed.

**The four failures** are `tests/ingest/test_land_without.py`'s known `LATER` flake. Its `LATER` is the import time
plus 3 h, and each run took 3 h 21 m to 3 h 30 m under other sessions' load. That file alone then passed 13 on each
interpreter.

## Deploy

- **One new table, `core.SessionDemo`,** created on activation. No existing table is altered.
- **Re-exported:** `session_listing.json` and `nwb_description.json`.

## Told to

At the merge:
- **wl-xcon:** XC-502 is built.
- **wl.works:** the amendments block "the demo marking".
