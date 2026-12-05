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

RULINGS

## The whole-branch review

FINAL_REVIEW

## Deferred minors

MINORS

## The suite

SUITE_RESULTS

## Deploy

- **One new table, `core.SessionDemo`,** created on activation. No existing table is altered.
- **Re-exported:** `session_listing.json` and `nwb_description.json`.

## Told to

At the merge:
- **wl-xcon:** XC-502 is built.
- **wl.works:** the amendments block "the demo marking".
