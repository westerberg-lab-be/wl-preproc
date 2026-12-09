# The NWB reader and its frozen files: wl-xeval's asks P1 and P2

wl-xeval reads our canonical NWB files to run its behavioural analyses (our behaviour job runs it; until now every
real job exited 3, "no reader yet"). P1 asks for a reader it can call; P2 for frozen files to test against. On
2026-12-08 the requester chose:
- the reader reads every layout ever written, one frozen branch per layout;
- only files stamped with a layout (layout 1 onward) are read;
- P2 is built with P1;
- h5py, not pynwb;
- P2's files are both grafted wl-xcon sessions and synthetic ones;
- `--auto-analyse` stays separate, turned on after a check.

- **Spec:** `docs/superpowers/specs/2026-12-08-nwb-reader-design.md`, approved 2026-12-08, with amendment 1.
- **Plan:** `docs/superpowers/plans/2026-12-08-nwb-reader.md`, eight tasks, native.
- **Branch:** `feat/nwb-reader`, from main at `2040c0a`.

## What changed

| Task | What | Commit |
|---|---|---|
| 1 | The builder stamps each file with its layout number and identity (`/processing/wl_xpreproc/file_identity`), leaving out what differs on every build. | `d6ddf4c`, `60d0d2a` |
| 2 | Task events come from the decoded stream, each with its code, trial, `in_trial` and `stream_index`. | `de253a7` |
| 3 | `docs/fixtures/nwb/layout-1.json` declares everything layout 1 writes; guard 1 holds every built file to it. | `7b98b8c` |
| 4 | `wl_xpreproc/nwb/read.py` and `read_layouts/v1.py`: `layout_of`, `read_identity`, `read_session`, `read_series`. | `337e162`, `ab51cc9` |
| 5 | `wl_xpreproc/synth/graft.py` and `tools/graft_xcon_session.py`: a wl-xcon session folder onto a synthetic sync-box recording; four wl-xcon folders under `tests/fixtures/xcon/`. | `36096cb` |
| 6 | `tests/schema/frozen_cases.py`, `tools/freeze_nwb_fixtures.py`, `read_layouts/expected.py`; guards 2 and 4; `docs/fixtures/nwb/v1/`. | `737fa68`, `a0b3a7d` |
| 7 | The behaviour job records wlxe's exit 5 (wl-xeval's XE-018) in the reader's own words. | `aea2563` |
| 8 | `wl.yaml` publishes `nwb-reader`, `nwb-session` and `nwb-test-files`; three lessons in `docs/learnings.md`. | `6c7ed04`, `3548bf1` |
| Fix pass | The final review's C1, I2, I3; v1 frozen again; guard 4 to a tolerance after the 3.13 suite. | `b1eaf53`, `a0b3a7d`, `39d4fcf` |

## Rulings a reader of the code needs

- **v1's cases are not the plan's table.**
  - `popout-standard` was dropped. Its animal `REFERENCE` doesn't fit element-animal's `varchar(8)`.
  - `reference` is wl-xcon's `testmonk` session in its place.
  - `eye` (synthetic) was added: grafted sessions carry no detections.
  - `demo` is synthetic, since wl-xcon's demo can't land until their fix.
  - These are permanent in v1; a later real demo goes in v2.
- **A graft lands under the record's own subject, on a past day of ours.** The clock reads `config.json`'s subject,
  and nwbinspector refuses a session that starts in the future.
- **Grafted files carry pupils, not gaze.** No wl-xcon stream names a fixation target yet, so calibration refuses
  them (open item 1 below).
- **The reader dispatches by a plain lazy import.** The outbound-connection guardrail flags `importlib`.

## The final review (Opus, fresh context)

- **C1, fixed:** task events were compared with run bounds rounded to element-event's 0.1 ms. A real session's run
  that rounded up lost its own RUN_START. v1 had frozen the loss, so it was frozen again before publication.
- **I2, fixed:** `read_series` read a series' whole timestamps for any window; it now bisects on the dataset.
- **I3, fixed:** guard 4 now compares the file's identity too.
- **From the suite, fixed:** on 3.13 a rig-clock time came out 0.2 us from 3.11's under another BLAS, and guard 4's
  exact digests failed on two grafts. Guard 4 now compares the rebuild with the frozen file: floats to 1e-6, the rest
  exactly. The cause is older than this branch: `timebase/labtime.py:160` fits host time against uncentred epoch
  seconds, so the fit is ill-conditioned. It is harmless at 0.2 us.
- **Deferred minors:**
  - A few malformed files escape `ReadRefused`.
  - Guard 1 doesn't run on every build test.
  - `inputs.json` names a branch commit (merge with a merge commit).

## Open, for the requester

1. **No real wl-xcon session gets a calibrated eye here.** wl-xcon emits no `FIXATION_ACQUIRED`/`FIXATION_END` or
   `TARGET_POSITION`. Either wl-xcon emits them, or we read targets from `trials.jsonl` (host clock). wl-xcon has
   raised it with the PI. *Answered 2026-12-08:* wl-xcon emits the codes (on its main from 57c99ec9).
2. **`config.json`'s subject is a folder name; the animal id is its lowercase form.** Our exact compare would refuse
   `Ziggy` against `ziggy`. wl-xcon suggests lowercasing until its XC-356 puts the id in the manifest.
   *Built 2026-12-09:* `contracts/animals.py::same_animal`, used by the run, session and trial readers, the lab-time
   clock's rig-record check (its `CHOICE_RULES` bumped) and the graft.

## The suite

With every reference set and `TC_MAX_TRIES=600`, the two interpreters side by side, at `3548bf1`:
- **3.11:** 4227 passed, 2 failed.
- **3.13:** 4225 passed, 4 failed.

Two failures on each were `tests/ingest/test_land_without.py`'s known timing flake, which then passed 13 of 13 alone
on each. The other two on 3.13 were guard 4, fixed in `39d4fcf`. After the fix, guard 4 with `tests/nwb` passed
244 of 244 on each interpreter, and the guardrails 85 of 85 on each.
