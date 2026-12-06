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
| 3 | The protocol document and this handoff. | `603f900` |
| Fix pass | The final review's C1, I1-I4, M1, M3, M5, M6; the daemon report test's new key. | `df87f9c`, this commit |

## Rulings

- **The report's sections follow the blocked list and its never-archived note** (Task 2), which an existing report
  test requires.
- **A rehydrated session waits a full grace from its rehydration** (the review's I2) rather than never being freed
  automatically again. Scratch stays bounded and a restored session stays a week. If that is wrong, a person holds it
  with a `hold` verdict.

## The whole-branch review

Opus, whole branch: **with fixes**. Nothing could free a session wrongly (every defect failed closed), but:
- **C1:** the daemon passed `nas_root/<subject>` to `free_session`, whose artifact path already starts with the
  subject, so **every session was refused and nothing was ever freed**. The mocked test hid it. It now passes the share
  root, as `wlpp reclaim` does, and `test_the_daemon_frees_an_eligible_session_end_to_end` frees through the real
  `free_session`.
- **I1:** a session refused on every pass held the head of the queue and re-ran the NAS proof each time. A refusal is
  now recorded (`archive.AutoReclaimRefusal`) and skipped for a grace, and a pass walks on until five are freed.
- **I2:** a session a person rehydrated was freed again on the next pass (see the ruling).
- **I3:** the guard test and two texts still said the daemon never frees. They are revised, and the guard asserts it
  frees only through `archive.auto_reclaim`, only when enabled with a NAS root.
- **I4:** the daemon's stage and the report's sections were untested in place. Both are tested now, and the report
  adds "Due for automatic freeing, not freed" with each refusal.
- **Minors fixed:** M1 (a force alone, every condition passing), M3 (a failing stage is an error line), M5 (an
  unreachable share frees nothing) and M6 (fixture cleanup).

## Deferred minors

- **M2:** eligibility is read once at a pass's start, so a force or a re-publication recorded mid-pass is not seen
  until the next pass.
- **M4 (part):** "free from <date>" is printed even when the daemon runs without `--auto-reclaim`.

## The suite

With every reference set and `TC_MAX_TRIES=600`, at `df87f9c`: 4001 passed on each interpreter, 1 failed on each
(`tests/schema/test_daemon.py::test_run_once_reports_what_it_did`, which pins the pass report's keys and lacked
`auto_reclaimed`). Fixed in this commit; that file and the guardrails pass, 30 on each interpreter.

## Deploy

- **The daemon needs `--auto-reclaim` to free anything.** Without it, nothing changes.
- **`archive.ScratchReclamation` gains `freed_by`.** The database is rebuilt, never migrated.

## Told to

Nobody needs telling: freeing is this host's alone, and `GET /sessions` is unchanged.
