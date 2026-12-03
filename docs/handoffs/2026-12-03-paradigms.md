# Paradigms: task codes retired, each run's paradigm and config read, listed and published

The PI is putting a paradigm layer above tasks. A **paradigm** groups the tasks that ask one question. A **task**
has a permanent code from wl-xtasks, 100-255. A **config** is a named set of a task's starting values.

wl-xcon's run record now names each run's paradigm, its config, and the settings that differed from the config at
its start and at its end. The requester accepted wl-xcon's four asks on 2026-12-03, and chose that the fields go in
the NWB file as well as the listing.

- **Spec:** `docs/superpowers/specs/2026-12-03-paradigms-design.md`. Its §2a holds the edge cases.
- **Plan:** `docs/superpowers/plans/2026-12-03-paradigms.md`, six tasks, native.
- **Branch:** `feat/paradigms`, from main at `b0d0c40`.
- **Sources:**
  - wl-xcon's paradigm design at `ec4315fc` (§5.9, §5.10 and §5.13.1);
  - wl.works' two asks, relayed 2026-12-03.

## What changed

| Task | What | Commit |
|---|---|---|
| 1 | `TaskTypeCode` 1-7 retired. `GAZE_CALIBRATION_TASK_CODE` (None) and `is_calibration_block` added. A run is named by the rig or by its code. The synthetic rig's tasks are `SyntheticTask` (200-202). | `51936b7` |
| 2 | The run reader reads each new start-row and end-row field, as §2a settles. | `da21679` |
| 3 | `core.RunConfig` added. `ListedRun` gains ten fields, and `task_code_notes` cross-checks the recorded code. `session_listing.json` re-exported. | `fc530bc` |
| 4 | The NWB runs table gains ten columns, written only where carried. | `ddc2540` |
| 5 | The synthetic rig writes the new form, and an end-to-end listing and build test covers it. | `bbbcad8` |
| 6 | These records. | — |

## Rulings and choices

Copied from the ledger, in order, each with what it costs if wrong.

- Task 1: Ruling: "a block carrying 7 is not a calibration block" is pinned by a unit test of a new helper, schema/eye.py::is_calibration_block, not by a third populated session; the two populated calibration sessions run with SyntheticTask.GAZE_CALIBRATION (202) set as the code for their pass — cost: none, the populate path calls the helper.
- Task 1: Ruling: SyntheticTask gains GAZE_CALIBRATION = 202 beside RF_MAP 200 and RESTING_DARK 201 (the plan named two) — the calibration fixtures need a stand-in code — cost: none.
- Task 1: Ruling: the pinned .nidq.bin digests in tests/synth/test_eye_copy.py are recomputed; with SyntheticTask set back to 2 and 1 the old digests pass (3 passed), so the codes are the only change — cost: none.
- Task 1: Ruling: Task 1's database tests run in a scratch worktree at 51936b7 while Task 2 is built here, so no commit happens on a checkout under test — cost: a failure there is a follow-up commit.
- Final: Ruling: the spec's premise (section 2a item 5) that run-record problems reach the NWB notes was false; the file now carries the cross-check through run_record's own notes, and no other reading problem is added to the file — cost if wrong: the file's notes still omit the reader's other problems, which only the listing's flags carry, as before this branch.
- Final: Ruling: the reviewer's set-asides stand: NaN inside config_settings passes as written, as plan_form and draws already do; duplicate RUN_START numbers are assembly's; lone surrogates affect every rig text column; ListedRun's new fields default to None as task_hash does; the comparison with a real runs.jsonl waits for wl-xcon's build (spec 2a.9) — cost if wrong: each is a later minor.
- Task 1: Ruling: the worktree database run was stopped part-way (3.11, no failure printed to then) and Task 1's database tests are taken by the full suite at the fix pass's head, which covers all of tests/schema on both interpreters — cost: none, the same tests run on later code.
- Task 1: Ruling: the worktree run's one 'F' (unnamed, tests/schema, stopped part-way while Tasks 3 and 5 ran database tests alongside) did not recur in the full suite's tests/schema on either interpreter — cost if wrong: an intermittent schema test, which CI would show.

### The requester's choices

- **2026-12-03:** accepted wl-xcon's four asks; build right after the older minors.
- **2026-12-03:** the fields go in the NWB file as well as the listing.
- **2026-12-03:** the design approved; built natively; the plan approved.

## The whole-branch review

An Opus whole-branch review over `b0d0c40..a2409ec`: **with fixes**. No Critical finding, two Important, and ten
Minor.
- **I1, fixed (`e94e2c3`):** a malformed `paradigm_also_in` was read as `[]`, which claims the task declares no
  other paradigm. It is now none, and reported.
- **I2, fixed (`e94e2c3`):** the task-code cross-check never reached the NWB file. The design assumed that
  run-record problems reach the file's notes, and they do not. `run_record` now makes the check itself. A database
  test proves the listing's wiring: it fails with the strobed codes cut out.
- **Texts corrected in the same pass:** M1, M2, M7 and M8, each published or sent to wl.works.

## Deferred minors

- M3 new problems name wl-xcon's 0-based run, the cross-check names the run number, in one flags list
- M4 a versions that is not an object is reported four times
- M5 an end row whose start row was lost reads 'its run no task_file'
- M6 core.RunConfig clips silently (task_file 1024, names 255); the file reads the raw record
- M9 versions.paradigms / versions.parts inner values are not type-checked
- M10 a function-local json import in listing/entry.py; blank lines in synth/recipe.py

## The suite

At `e94e2c3`, with every reference set:
- **3.11:** 3957 passed, 1 failed.
- **3.13:** 3955 passed, 3 failed.

**The one real failure,** on both interpreters, was the protocol document's check that every listed field is named.
The ten `ListedRun` fields are now named (`ce9cef9`). That test, the rest of `test_protocol_document` and the
guardrails then gave 20 passed on each.

**3.13's other two failures** are `test_land_without`'s known `LATER` flake. Its `LATER` is the import time plus 3 h,
and this run took 3 h 33 m. The flake predates this branch.

## Deploy

- **One new table, `core.RunConfig`,** created when the schema is activated. No existing table is altered.
- **`docs/schemas/session_listing.json` changed;** no other schema file did.
- **No dependency changed.**

## Still open

- **The gaze-calibration task's code:** wl-xcon sends it when wl-xtasks allocates it. One constant then changes.
- **A real `runs.jsonl` from wl-xcon's paradigm build** is to be compared against our fixtures when that build lands.

## Told to

Nobody yet. At the merge:
- **wl-xcon:** its four asks are built, and the calibration code is awaited.
- **wl.works:** the amendments block "the paradigms piece", with the commit.
