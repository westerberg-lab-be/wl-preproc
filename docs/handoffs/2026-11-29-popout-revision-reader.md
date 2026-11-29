# The pop-out revision reader: special trials, the rig's own outcome, and how each array is found

wl-xcon's pop-out revision (XC-543, accepted 2026-11-19) is now read and published.
- **Each trial:** its kind and whether it stepped on its staircase.
- **Each run:** the special trials its task declares.
- **Each array:** how its target is found and the place an odd one would hold.
- **Each object:** whether it was drawn.
- **The rig's own outcome** is a trials column beside the coded one.
- **The synthetic rig** writes the new shapes, and a built file shows each of them.

- **Spec:** `docs/superpowers/specs/2026-11-29-popout-revision-reader-design.md` (`142f43c`).
- **Plan:** `docs/superpowers/plans/2026-11-29-popout-revision-reader.md` (`713df7d`, `b3d0ed8`), four tasks.
- **Branch:** `feat/popout-revision-reader`, from main at `f54685c`.
- **The ledger:** `.superpowers/sdd/2026-11-29-popout-revision-reader/progress.md`.

## What was built

By task, each with its commits.
- **Task 1, the trial line** (`a41d5eb`).
  - `trial_kind` and `stepped` are read where a line carries them.
  - The trial columns `trial_kind`, `stepped` and `rig_outcome`. The last is written wherever any trial has a line.
- **Task 2, the stimulus tables** (`79ef856`).
  - `found_by` and `odd_place` in `stimuli`, and an object's `drawn` in `stimulus_objects`, each only where some entry
    carries it. The entry's own `drawn` stays the entry's.
  - The console columns are now gated on the console keys alone.
- **Task 3, the start row** (`d55e0a6`). `specials`, read as a mapping, becomes the runs table's `specials` (JSON text).
- **Task 4, the synthetic rig and the records** (`60232a0`, and this commit).
  - With the console fields, the synthetic rig writes the revision as wl-xcon wrote both in one build. That is one
    target-absent special held to a correct reject: run 0's third trial, the session's one array, found by none.
  - The reopen schemas' `reason` wording is corrected (descriptions only).
  - `docs/pending-wl-works-amendments.md` gains one block, `HANDOVER-wl-expcontroller.md` one section, and this
    handoff is written.

## Rulings and choices

In the order made, each with what it costs if wrong. Copied from the ledger.

RULINGS

### The requester's choices

- **2026-11-29, the rig's outcome:** published as `rig_outcome`, beside the coded `outcome`, on every session with
  rig trial lines.
- **2026-11-29, the design:** approved as written.
- **2026-11-29, execution:** native.

## The whole-branch review

FINAL_REVIEW

## Deferred minors

MINORS

## The suite

SUITE_RESULTS

## Deploy

- **No table or column of the database changes.** Only the NWB file's columns and two schema descriptions do.
- **A file built before this merge** lacks every new column. Rebuilding it gains `rig_outcome`, and the revision's
  columns only where its recording carries them. No lab host has run the pipeline, so no real file is known today.
- **`wl.yaml`:** no dependency changed.

## Told to

Nobody yet. At the merge:
- **wl-xcon:** the section of `HANDOVER-wl-expcontroller.md`, XC-543's reader built.
- **wl.works:** the block "Added by the pop-out revision reader (2026-11-29)": the new NWB columns and the reason's
  wording. No pinned shape changed.
