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

RULINGS

## The whole-branch review

FINAL_REVIEW

## Deferred minors

MINORS

## The suite

SUITE_RESULTS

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
