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
- **Task 4, the synthetic rig and the records** (`60232a0`, `beef24f`).
  - With the console fields, the synthetic rig writes the revision as wl-xcon wrote both in one build. That is one
    target-absent special held to a correct reject: run 0's third trial, the session's one array, found by none.
  - The reopen schemas' `reason` wording is corrected (descriptions only).
  - `docs/pending-wl-works-amendments.md` gains one block, `HANDOVER-wl-expcontroller.md` one section, and this
    handoff is written.

## Rulings and choices

In the order made, each with what it costs if wrong. Copied from the ledger.

- Task 1: Ruling: test_a_column_is_written_only_where_some_line_carries_its_field migrated to expect rig_outcome on an older record — the spec's goal 2 (written whenever the session has rig trial lines) — cost: none.
- Task 4: Ruling: the synthetic session shows one array (run 0's third trial), so the special is that trial and no synthetic array is found by look; found_by look is pinned by the readers' unit tests — cost if wrong: the end-to-end file never shows a look array.
- Final: Ruling: re-grade by effect — the trial_kind description (lists four kinds as if closed; a task names its own), stepped (omits a frozen trial) and the object drawn/odd_place -1 wording (also a look with no value) join the fix pass with the Important: each is published text in every file, the same class as the Important — cost: three description edits.
- Final: Ruling: the reviewer's declined-to-judge items stand (value validation and codes/RT are spec non-goals; str(None) outcome is older code and wl-xcon always writes a string; the synthetic catch's target entry matches wl-xcon's shapes; per-file gating is the existing pattern) — cost: none new.

### The requester's choices

- **2026-11-29, the rig's outcome:** published as `rig_outcome`, beside the coded `outcome`, on every session with
  rig trial lines.
- **2026-11-29, the design:** approved as written.
- **2026-11-29, execution:** native.

## The whole-branch review

Opus, over `f54685c..beef24f`: ready with fixes, 0 Critical, 1 Important, 6 Minor. It found the reader, the gating and
the records correct against wl-xcon's `record.py` at `293a66e1`. No older output changes beyond `rig_outcome`, and
every Review Focus item holds; the reviewer checked the mixed session and the per-eye objects by a scratch run.
- **Important:** `found_by`'s description said `look` meant gaze reaches the target. In wl-xcon (`task.py`,
  `FOUND_BY`), `look` is the object whose look differs from its distractors', the odd one out. The wording was the
  plan's.
- **Fixed with it** (`772cfc3`, re-graded by effect as published text in every file):
  - `trial_kind` no longer reads as a closed list;
  - `stepped` names a frozen trial;
  - an object's `-1` also means a look with no value.

## Deferred minors

- Final: minor (deferred): nwb/stimuli.py module docstring names only the console columns; schema/request.py:241 comment still says "the reason a person gave"; no NWB-layer test of a per-eye array's objects carrying drawn (reader-tested; reviewer's scratch run shows the layer works).

## The suite

At `beef24f`, with every reference set (NSLR, BMD and Boost, Andersson, the OpenIris recording), run one interpreter
after the other:
- **Python 3.11:** 3784 passed, 2 skipped, 1 deselected, 1 xfailed, in 1:37:17. The skips: U'n'Eye (numba cannot load
  OpenMP here) and the `.bhv2` sample (`WLPP_BHV2_SAMPLE` unset).
- **Python 3.13:** 3784 passed, 3 skipped, 1 xfailed, in 1:16:04. The skips: two Kilosort tests (not installed in the
  3.13 venv) and the `.bhv2` sample.

`772cfc3` changes descriptions only. `tests/nwb`, `tests/events`, `test_nwb_console_settings`, `test_nwb_rig_fields`
and the guardrails gave 285 passed on each interpreter.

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
