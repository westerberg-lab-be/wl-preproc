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
- **Task 3, the protocol, two deferred minors, the records** (`0cdaa98`).
  - `PUT /positions`' schema `422` (`detail[].msg`) and its place before the `404`.
  - The stimuli module docstring, and `PositionReopen`'s comment on the reason.
  - One block in `docs/pending-wl-works-amendments.md` and one section in `HANDOVER-wl-expcontroller.md`.

## Rulings and choices

- Task 2: Ruling: test_a_console_record_reads_back_whole's whole-AsDrawn comparison migrated to include the fix look's light — the fixture now writes XC-562 as wl-xcon does — cost: none.
- Task 2: Ruling: two console-reader tests that pinned the old 'times its fraction' colour wording now pin its replacement — the spec's goal 3 replaces that text — cost: none.
- Final: Ruling: re-grade by effect — Minors 1 (null cases: a light that could not be read — fraction, luminance or saturation — and a run with no calibration), 2 (light_xy's "fraction could not be read" null case holds only since XC-562), 3 (colour texts point at light_xyz_cd_m2 "where the stimuli tables carry it", keeping XYZ = u × L / (macaque_row · u) for files without it) and 4 (the gamut move) join the fix pass with the Important: each is published text in every file — cost: one text pass; the spec's goal 3 wording corrected to match.
- Final: Ruling: the reviewer's declined-to-judge items stand (light_xyz vs light_xy cross-check is a non-goal; XC-565 is wl-xcon's; a file with the light but no console keys is never written and handled anyway; non-schema 422s' text predates this branch; wl.yaml moves in the pointer commit) — cost: none new.

### The requester's choices

- **2026-11-28, the shape:** `light_xyz_cd_m2`, as wl-xcon proposed it.
- **2026-11-30, the design and execution:** approved; native.

## The whole-branch review

Opus, over `c957b28..0cdaa98`: ready with fixes, 0 Critical, 1 Important, 9 Minor.
- **What it confirmed:**
  - every place wl-xcon writes the key (at `d05b736e`) is read;
  - the gate is the light's own;
  - the strict triple is as specified;
  - the synthetic value is right;
  - both protocol corrections are true of the code's order and body shape.
- **Important:** the texts called Y "its luminance". In this file a colour set's luminance is the macaque cone
  luminance, not CIE Y, and wl-xcon's XC-562 note says the same: Y is CIE luminance, and the look's macaque luminance
  is `macaque_row` times the XYZ. The two agree only at D65's chromaticity. The slip was the spec's goal 3, now
  corrected.
- **Fixed with it**, re-graded by effect as published text in every file:
  - the null cases are wl-xcon's (an unreadable fraction, luminance or saturation, and a run with no calibration);
  - `light_xy`'s unreadable-light case holds only since XC-562;
  - the gamut move is named;
  - a file without the column keeps the rule to compute its light.

## Deferred minors

- Final: minor (deferred): comments name only the older builds (rig_record.py:58-62, rigtrials.py:169 and its module docstring); (*CONSOLE_KEYS, "light_xyz_cd_m2") written three times, wants one constant; Review Focus 1 pinned for the left eye only (no right-eye or stimulus_rows eye-row assertion); no MySQL-free test writes a 3-wide column through add_rig_tables; _DARK names a look in no color set's light; request.py:241 line width; contracts/protocol.py:532 comment "with the person's reason".

## The suite

At `0cdaa98`, with every reference set (NSLR, BMD and Boost, Andersson, the OpenIris recording), run one interpreter
after the other:
- **Python 3.11:** 3792 passed, 2 skipped, 1 deselected, 1 xfailed, in 1:12:17. The skips: U'n'Eye (numba cannot load
  OpenMP here) and the `.bhv2` sample.
- **Python 3.13:** 3792 passed, 3 skipped, 1 xfailed, in 1:13:32. The skips: two Kilosort tests and the `.bhv2` sample.

The fix pass changes texts only. `tests/nwb`, `tests/events`, `tests/synth/test_peripherals.py`,
`test_nwb_console_settings` and the guardrails gave 315 passed on each interpreter.

## Deploy

- **No table or column of the database changes.** No schema file changes.
- **A file built before this merge** lacks the column. Rebuilding it adds the column only where its recording
  carries the key.
- **`wl.yaml`:** no dependency changed.

## Told to

Nobody yet. At the merge:
- **wl-xcon:** the 2026-11-30 section of `HANDOVER-wl-expcontroller.md`.
- **wl.works:** the block "Added by the light reader (2026-11-30)".
