# The light reader (`light_xyz_cd_m2`) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Publish wl-xcon's `light_xyz_cd_m2`, the light each look was drawn with, in the NWB stimulus tables, and
make the colour texts true.

**Architecture:** Follow the pop-out revision reader (`d7b5224`) in three steps.
- Read the key into `AsDrawn`.
- Name it in `Stimulus.carries`.
- Gate its column on its own in `nwb/stimuli.py`, listed in `OPTIONAL_COLUMNS`.

**Tech Stack:** Python 3.11/3.13, pynwb, pytest; the end-to-end build test uses DataJoint/MySQL.

**Spec:** `docs/superpowers/specs/2026-11-30-light-xyz-reader-design.md`. wl-xcon's source is `wl_xcon/record.py` at
its main `d05b736e`, at :314, :390, :491 and :520. Read it with `git -C ~/GitHub/wl-xcon show origin/main:<path>`.

## Global Constraints

- **Only when carried.** The column is written only where some entry or object of the file carries
  `light_xyz_cd_m2`. A console record from before XC-562 keeps today's columns exactly.
- **Null and wrong-typed values.** Null is `[NaN, NaN, NaN]`. A wrong-typed value is none and is reported once by its
  path (`stimuli[].light_xyz_cd_m2`, `stimuli[].objects[].light_xyz_cd_m2`, `stimuli[].left.objects[].light_xyz_cd_m2`).
- **Tests.** Every task's covering tests include `tests/schema/test_guardrails.py`. Run 3.11 then 3.13, never in
  parallel. Write test paths out literally, because zsh does not split an unquoted variable.

## Review Focus

1. **A per-eye array's objects carrying the key.** Both eyes' rows carry their own triple. Task 1 pins this.
2. **A console record from before XC-562.** No `light_xyz_cd_m2` column appears, while `light_xy` stays. Task 1 pins
   this.
3. **A triple of the wrong length, or holding a non-number.** It is none and reported. Task 1 pins this.

---

### Task 1: Read the light and publish it

**Files:**
- Modify: `wl_preproc/events/rigfields.py`. Add the `XYZ` kind beside `XY` (:100).
- Modify: `wl_preproc/events/rigtrials.py`. Add `CONSOLE_KEYS` handling, the `AsDrawn` field, `_as_drawn`,
  `_places` and `_stimuli`.
- Modify: `wl_preproc/nwb/stimuli.py`, in `stimulus_rows` and `_light`.
- Modify: `wl_preproc/nwb/rig_record.py`, in `OPTIONAL_COLUMNS` and `TABLES`.
- Test: `tests/events/test_rigtrials.py` and `tests/nwb/test_stimuli.py`.

**Interfaces:**
- `XYZ = Kind(_xyz, "three finite numbers or null")`. It is read as `tuple[float, float, float] | None`.
- `AsDrawn.light_xyz_cd_m2: tuple[float, float, float] | None = None`. It is read in `_as_drawn` for an entry and
  for an object alike.
- `"light_xyz_cd_m2"` stays out of `CONSOLE_KEYS`, so it does not join the console gate.
  - It is named in `Stimulus.carries` as `"light_xyz_cd_m2"` when the entry or any of its objects, either eye's
    included, has the key.
  - In `stimulus_rows`, `light = any("light_xyz_cd_m2" in s.carries ...)` adds `light_xyz_cd_m2` to every entry row
    and every object row.
- Descriptions:
  - **`stimuli`:** "The CIE 1931 XYZ, in cd/m², of the light it was drawn with, where a color set's light drew it, as
    the rig drew it on the run's calibration after its saturation: Y is its luminance ([NaN, NaN, NaN] wherever
    light_xy is [NaN, NaN]: for an array's own entry, a look in no color set's light, a light whose fraction could
    not be read, a ring drawn in a color set's light, which the rig does not record yet, or if none)."
  - **`stimulus_objects`:** the same text, without "an array's own entry".
  - **The two `light_xy` texts** gain "a light whose fraction could not be read, a ring drawn in a color set's light,
    which the rig does not record yet" in their null list.

- [ ] **Step 1: Write the failing tests.**
  - In `tests/events/test_rigtrials.py`:
    - `test_each_look_says_the_light_it_was_drawn_with`: an entry and its objects carry `light_xyz_cd_m2` (one a
      triple, one null). Each reads into `AsDrawn.light_xyz_cd_m2`, and `"light_xyz_cd_m2" in carries`.
    - `test_a_per_eyes_objects_say_their_light`: a left ring's object carries it, and `eye_objects_as_drawn` holds it.
    - `test_a_light_it_cannot_read_is_none_and_said_by_its_path`: `[1, 2]` and `[1, "a", 3]` are none, and each
      problem names its path.
  - In `tests/nwb/test_stimuli.py`:
    - `test_the_light_is_a_column_only_when_carried`: entry and object rows carry `[X, Y, Z]`, or NaN triples where
      null.
    - With only console keys and no light, neither table has the column.
- [ ] **Step 2: See them fail.** Run
  `.venv/bin/python -m pytest -q -p no:cacheprovider tests/events/test_rigtrials.py tests/nwb/test_stimuli.py`.
  Expected: FAIL.
- [ ] **Step 3: Implement to the interfaces.**
- [ ] **Step 4: See them pass.** Run the Step 2 command plus `tests/nwb/test_writers.py` and
  `tests/schema/test_guardrails.py`, on 3.11 then 3.13. Expected: PASS.
- [ ] **Step 5: Commit.** `feat(rig): each look's light as drawn, in cd/m2, is published where the record carries it`

### Task 2: The colour texts, the synthetic rig, the build

**Files:**
- Modify: `wl_preproc/nwb/trial_record.py` (`color_realized`, :63) and `wl_preproc/nwb/run_record.py`
  (`color_sets`, :38).
- Modify: `wl_preproc/synth/peripherals.py` (`CONSOLE_LOOKS`, `CONSOLE_OBJECT`).
- Modify: `tests/synth/test_peripherals.py` and `tests/schema/test_nwb_console_settings.py`.

**Interfaces:**
- The colour texts drop "a look's light is its color's xyz times its fraction only at saturation 1". They say instead:
  "a look's light as drawn, at any saturation, is its light_xyz_cd_m2, and its drawn chromaticity its light_xy, in
  the stimuli tables".
- The synthetic `fix` look and `CONSOLE_OBJECT` add `"light_xyz_cd_m2": LIGHT_XYZ`.
  - `LIGHT_XYZ = [5.0, 10.0, 5.0 / 3.0]`. That is Y = 10 at `light_xy` `[0.3, 0.6]`: X = x/y·Y, Z = (1−x−y)/y·Y.
  - Every look whose `light_xy` is null adds `"light_xyz_cd_m2": None`.

- [ ] **Step 1: Write the failing tests.**
  - `tests/synth/test_peripherals.py`: a console record's `fix` reads `light_xyz_cd_m2 == (5.0, 10.0, 5/3)` (within
    1e-12), and a non-console record carries no `light_xyz_cd_m2`. Add the key to the existing absent-keys list.
  - `tests/schema/test_nwb_console_settings.py`, in `test_each_look_says_its_size_window_and_light`:
    - the `fix` rows' `light_xyz_cd_m2` is close to `[5, 10, 5/3]`;
    - the target's is all NaN;
    - the objects' is close to `[5, 10, 5/3]`.
  - A text test: no description in `TABLES`, `COLUMNS` or `RUN_COLUMNS` says "only at saturation 1", and the
    `stimuli` `light_xyz_cd_m2` text names the ring.
- [ ] **Step 2: See them fail.** Run
  `.venv/bin/python -m pytest -q -p no:cacheprovider tests/synth/test_peripherals.py tests/schema/test_nwb_console_settings.py tests/nwb/test_stimuli.py`.
  Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: See them pass.** Run the Step 2 command plus `tests/nwb`, `tests/events`, `tests/cli/test_synth_cli.py`
  and `tests/schema/test_guardrails.py`, on 3.11 then 3.13. Expected: PASS.
- [ ] **Step 5: Commit.** `feat(synth): the synthetic rig writes each look's light, and the colour texts name it`

### Task 3: The protocol's two slips, two deferred minors, the records

**Files:**
- Modify: `docs/ops/lab-host-protocol.md`. The refusals paragraph is at about :859. The *Reopening* sentence is at
  about :884.
- Modify: `wl_preproc/nwb/stimuli.py` (the module docstring) and `wl_preproc/schema/request.py` (the comment at about
  :241).
- Modify: `HANDOVER-wl-expcontroller.md` and `docs/pending-wl-works-amendments.md`. Create
  `docs/handoffs/2026-11-30-light-xyz-reader.md`.
- Test: `tests/responder/test_protocol_document.py`.

**Interfaces:**
- **The refusals paragraph** says a schema `422` is `{"error": "invalid request body", "detail": [...]}`, with each
  `detail[].msg` naming the field and the position's `insertion_number`.
- **The *Reopening* sentence** reads "In order, after the body's schema check (its `422`), the `404` and the seq
  checks above:".

- [ ] **Step 1: Write the failing test.** In `tests/responder/test_protocol_document.py`, assert that the protocol
  text holds `"detail[].msg"` and `"after the body's schema check"`. See it fail.
- [ ] **Step 2: Make the edits and the records, and see the test pass.** Run
  `tests/responder/test_protocol_document.py`, `tests/nwb/test_stimuli.py` and `tests/schema/test_guardrails.py` on
  3.11 then 3.13.
  - The amendments block is "Added by the light reader (2026-11-30)". It covers the new columns, the corrected colour
    texts, the protocol's two corrections, and no schema change.
  - The handoff follows the layout of `docs/handoffs/2026-11-29-popout-revision-reader.md`, with placeholders for the
    review and the suite.
- [ ] **Step 3: Commit.** `docs: the light reader's records, and the protocol's PUT /positions refusals as the code gives them`
