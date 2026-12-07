# The behaviour job's minors: thirteen fixes from its final review

**Status:** for approval, 2026-12-08. **Parent:** `2026-12-07-behaviour-job-design.md`, merged `5fb6ecc`
(`docs/handoffs/2026-12-07-behaviour-job.md`, "Deferred minors").

## Why

The behaviour job's whole-branch review left fourteen minor findings. None stops a job today, and real jobs cannot run
until P1. The requester chose on 2026-12-08 to fix them before P1, so they are settled before `--auto-analyse` is
turned on. One of the fourteen (`--past-from` not pushed) is wl-xeval's, and it has been told; the other thirteen are
here.

**Goal:** each fix proved by a test that fails first. **Non-goal:** anything new for wl.works; the contracts
(`behaviour_request.json`, `behaviour_results.json`) do not change. **Anti-goal:** a fix that changes what an
existing result means.

## The fixes

| # | The finding | The fix |
|---|---|---|
| 1 | An auto job turns every manifest row into a result, including rows an earlier wlxe run left (wl-xeval keeps rows for tasks it did not run this time). | Only rows whose `run_at` equals the manifest's `created_at` are this run's; others are ignored. For a wl.works job, a requested task whose row is not this run's is the "not recorded" error. |
| 2 | The manifest that decides the outcomes is read outside wl-xeval's identifier lock. | The manifest is read and every task frozen under one hold of the lock. |
| 3 | A symlinked task folder or identifier folder is followed when frozen. | A linked identifier folder is an `error` result; a linked task folder is an `ok` result with no files and one refusal, `<task>/`, "a link". |
| 4 | A file is read whole before its bound is checked. | Its size is read first; a file over its bound is refused unread. |
| 5 | A new key can join a job whose result was just listed: the in-flight lookup does not lock. | The lookup locks the job rows it reads (`SELECT ... FOR UPDATE`), so it waits for the stage's commit and then sees the job finished. |
| 6 | One activation that raises in `queue_auto` stops queueing every later file that pass. | Each file is queued on its own; a failure is named in the pass's errors and the rest are queued. |
| 7 | A daemon killed outright leaves wlxe running, and the next pass starts a second. | Each run writes wlxe's process group to `<root>/running/<job_id>.pid`; crash recovery kills that group, checked to still be a `wlxe`, before the job runs again. |
| 8 | A re-run side job reuses `side/<job_id>/`. | The side tree is emptied before each run, as spec section 5.3 says ("a fresh, empty side tree"). |
| 9 | A fetch failure records no commits, not those already fetched. | `CodeUnavailable` carries the commits fetched before it, and the error result records them. |
| 10 | `wlxpp behaviour rerun` requires an unused `--behaviour-root`, and reads a session time with an offset as if it had none. | The option goes; a time with an offset is converted to UTC, as every stored time is. |
| 11 | The stand-in wlxe exits 0 for a task the file lacks, where wl-xeval exits 1 with "the file records no task ...". | The stand-in does as wl-xeval does. The result is then wlxe's exit-1 error, whose last stderr line is wl-xeval's own words; the test says so. |
| 12 | One pass runs every waiting job, so the first pass with `--auto-analyse` holds up archival and the next pass for hours. | The behaviour stage runs last in a pass, after archival and automatic reclamation, and starts no new job once the pass has spent one time limit (`--behaviour-timeout`, 30 minutes by default) on behaviour. The rest wait for the next pass. |
| 13 | `responder/health.py` still says no stage exists. | The comment is corrected. |

## Calls I made

- **12's budget is one time limit**, so a pass runs at most two jobs' worth past it (the one started just under the
  budget, killed at its own limit), and an ingest waits at most about an hour. *(My call; turning `--auto-analyse` on
  is when it matters, and the requester may want it longer or shorter then.)*
- **7 checks the group is still a `wlxe`** (its command line through `ps`) before killing it, so a process group number
  reused after a reboot is never killed.
- **3's linked task folder is still `ok`**, since wlxe analysed it; the refusal says why nothing was kept.

## Testing

Each fix gets one test that fails before it, in `tests/behaviour/` (1-9, 11-12), `tests/cli/test_behaviour_cli.py`
(10) or none (13). The full suite runs once at the end on both interpreters with every reference set.
