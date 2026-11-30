# The light reader: each look's light as drawn, in cd/m²

wl-xcon's `light_xyz_cd_m2` (XC-562, accepted 2026-11-28, written since its main `d05b736e`) is read and published.
- **Where:** beside each look's `light_xy`, in the `stimuli` and `stimulus_objects` tables, only where the record
  carries it.
- **The colour texts** name it as the light as drawn at any saturation.
- **The synthetic rig** writes it.
- **The protocol's two `PUT /positions` slips,** found by wl.works, are corrected.

- **Spec:** `docs/superpowers/specs/2026-11-30-light-xyz-reader-design.md` (`e169c5e`).
- **Plan:** `docs/superpowers/plans/2026-11-30-light-xyz-reader.md` (`e169c5e`), three tasks.
- **Branch:** `feat/light-xyz`, from main at `c957b28`.

## What was built

- **Task 1, the reader and the tables** (`603f280`).
  - The `XYZ` kind. `AsDrawn.light_xyz_cd_m2` is read on entries and objects, a per-eye array's included.
  - A `light_xyz_cd_m2` column in both stimulus tables, gated on its own.
  - The `light_xy` texts name wl-xcon's null cases.
- **Task 2, the texts and the synthetic rig** (`34412cb`, `78dc5e0`).
  - `color_sets` and `color_realized` name the light as drawn.
  - The synthetic rig writes `[5, 10, 5/3]` cd/m² at `light_xy` `[0.3, 0.6]`, and the end-to-end build reads it.
- **Task 3, the protocol, two deferred minors, the records** (this commit).
  - `PUT /positions`' schema `422` (`detail[].msg`) and its place before the `404`.
  - The stimuli module docstring, and `PositionReopen`'s comment on the reason.
  - One block in `docs/pending-wl-works-amendments.md` and one section in `HANDOVER-wl-expcontroller.md`.

## Rulings and choices

RULINGS

### The requester's choices

- **2026-11-28, the shape:** `light_xyz_cd_m2`, as wl-xcon proposed it.
- **2026-11-30, the design and execution:** approved; native.

## The whole-branch review

FINAL_REVIEW

## Deferred minors

MINORS

## The suite

SUITE_RESULTS

## Deploy

- **No table or column of the database changes.** No schema file changes.
- **A file built before this merge** lacks the column. Rebuilding it adds the column only where its recording
  carries the key.
- **`wl.yaml`:** no dependency changed.

## Told to

Nobody yet. At the merge:
- **wl-xcon:** the 2026-11-30 section of `HANDOVER-wl-expcontroller.md`.
- **wl.works:** the block "Added by the light reader (2026-11-30)".
