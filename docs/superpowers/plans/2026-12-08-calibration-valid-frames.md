# Calibration points from measured frames only — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Each fixation hold's calibration point averages only rows the tracker measured. A hold with fewer than half
its rows measured is dropped and counted. The online map is read from `xcon/gaze_calibration.yaml` only.

**Architecture:** Two pure helpers in `eye/gaze.py`:
- `measured_rows` is the loss rule plus blink pads;
- `hold_point` is a mean over measured rows, or None.

`EyeCalibration.make()` (`schema/eye.py`) calls them per eye in place of `trace[lo:hi+1].mean(axis=0)`.
`_find_xcon_log` takes the pinned name from `contracts/paths.py`.

**Tech Stack:** Python 3.11/3.13, NumPy, DataJoint 2.3 on MySQL testcontainers, pytest.

**Spec:** `docs/superpowers/specs/2026-12-08-calibration-valid-frames-design.md`

## Global Constraints

- **Frames left out:**
  - every row where `ohdpi.TrackerLoss` gives `lost | unreadable`;
  - **50 ms before and 80 ms after each `blink` run.** These are `DEFAULT_VALIDITY_PARAMS.blink_pad_before_ms` and
    `blink_pad_after_ms`, read from there, not restated.
- **ms to rows:** at the segment's own rate, `n_samples / (end_s - start_s)`, rounded as `validity.py` rounds
  (`round(ms * fs_hz / 1000.0)`).
- **A hold is kept when at least half its rows are measured** (`>= 0.5`; exactly half is kept). Each eye is judged
  on its own loss.
- **`reason` stays within `varchar(255)`:** use `_combine_reason`/`_bounded_reason`, never bare concatenation.
- **The online map:** exactly `xcon/gaze_calibration.yaml`, directly in the session's `xcon/` folder. `*.bhv2`
  keeps its glob. Any other `.yaml` is ignored.
- **Running tests:** `WT=~/.cache/wl-preproc-scratch/wt-calib; cd $WT && PYTHONPATH=$WT TC_MAX_TRIES=600 <the main
  checkout>/.venv/bin/python -m pytest <files> -q -p no:cacheprovider`. Every task also runs
  `tests/schema/test_guardrails.py` and `tests/test_cli_guardrails.py`. The full suite runs once at merge, on
  both interpreters, with every reference set.

## Review Focus

1. **A blink just before `FIXATION_ACQUIRED`, whose after-pad reaches into the hold.** Those rows are left out.
   Pads are computed over the whole file, not inside the hold's slice. Pinned in Task 1:
   `test_a_blink_outside_the_hold_pads_into_it`.
2. **Unreadable (NaN) rows inside a hold.** These must never make a NaN point, which would store a NaN map. Pinned
   in Task 1: `test_a_nan_row_is_not_averaged`.
3. **A hold exactly half measured.** It is kept. Pinned in Task 1: `test_exactly_half_measured_is_kept`.
4. **One eye loses every hold while the other loses none.** Each eye gets its own verdict and reason. Pinned in
   Task 2: `test_each_eye_is_judged_on_its_own_loss`.
5. **Both a coverage drop and a loss drop in one session.** Both notes are present and the reason stays at most
   255 characters. Pinned in Task 2: `test_the_loss_note_joins_the_coverage_note_within_the_column`.

---

### Task 1: The measured-row rule and a hold's point

**Files:**
- Modify: `wl_xpreproc/eye/gaze.py`
- Test: `tests/eye/test_gaze.py`

**Interfaces:**
- Produces:
  - `MIN_MEASURED_FRACTION = 0.5`;
  - `measured_rows(loss: TrackerLoss, pad_before: int, pad_after: int) -> np.ndarray` (bool, one per row; False
    where lost, unreadable, or in a blink's pad);
  - `hold_point(trace: np.ndarray, measured: np.ndarray, lo: int, hi: int) -> np.ndarray | None` (the mean of
    `trace[lo:hi+1]` over its measured rows; None when fewer than `MIN_MEASURED_FRACTION` of those rows are
    measured).
- Reuses `eye/detect/validity.py::_blink_pads` (import it; don't copy it).

- [ ] **Step 1: Write the failing tests** in `tests/eye/test_gaze.py`, building `TrackerLoss` from bool arrays:
  - `test_measured_rows_leaves_out_loss_and_pads_blinks_only`: 20 rows, `blink` at 8-9, `feature_lost` at 15,
    `unreadable` at 18, pads 2/3. `~measured` rows == {6, 7, 8, 9, 10, 11, 12, 15, 18}. A `feature_lost` run
    gets no pad.
  - `test_a_blink_outside_the_hold_pads_into_it`: blink at rows 3-4, pad_after 3. `hold_point` over `lo=5, hi=14`
    with `trace[5:8]` set to 1000 and the rest 1.0 returns `[1.0, 1.0]`.
  - `test_a_nan_row_is_not_averaged`: `trace[7] = nan` with `unreadable[7] = True`. The point is finite and
    equals the mean of the other rows.
  - `test_exactly_half_measured_is_kept`: 10 rows, 5 measured, gives a point. With 4 measured it gives None.
  - `test_a_hold_with_no_loss_is_its_plain_mean`: equals `trace[lo:hi+1].mean(axis=0)` exactly.
- [ ] **Step 2: Run them.** Expected: FAIL, `ImportError: cannot import name 'measured_rows'`.
- [ ] **Step 3: Implement** both functions and the constant in `eye/gaze.py`.
- [ ] **Step 4: Run** `tests/eye/test_gaze.py` and both guardrail files. Expected: PASS.
- [ ] **Step 5: Commit.** `feat(eye): a hold's point from the rows the tracker measured`

### Task 2: Calibration uses them, and says what it dropped

**Files:**
- Modify: `wl_xpreproc/schema/eye.py` (`EyeCalibration.make`, the per-eye loop, about `:704-830`)
- Test: `tests/schema/test_eye_populate.py`

**Interfaces:**
- Consumes: Task 1's `measured_rows`, `hold_point`, `MIN_MEASURED_FRACTION`;
  `ohdpi.read_tracker_loss(path, file_eye)`.
- Produces:
  - the loss note `f"{n} of {m} fixation windows lost more than half their frames to tracking loss or blinks"`,
    combined with the coverage note as `"<coverage note>; <loss note>"` and passed to `_combine_reason` as its
    note;
  - when every window inside coverage is dropped for loss, `reason` is `f"{m} fixation window(s) named a target,
    but each lost more than half its frames to tracking loss or blinks"` in place of `resolve_calibration`'s
    "no fixation epoch named a target position". The source stays `refused`.
  - `n_points`, `n_from_calibration_block` and `n_from_task_fixation` count kept holds only.

- [ ] **Step 1: Write the failing tests.** Give `_held_gaze_session` an optional `edit_recording(session_dir,
  segment)`, run after the targets are written and before `run_once`. Add a module fixture `lossy_holds_session`:
  - four affine holds (as `round_trip_session`'s map, `holds_px` spread);
  - left eye: in hold 1, `LeftPupilWidth`/`LeftPupilHeight` at 0 and `LeftCR1X/Y` at 0 for 15 rows mid-window;
    in hold 2, the same for 200 of its ~300 rows;
  - right eye: every hold 80% lost the same way.

  Tests:
  - `test_a_blink_inside_a_hold_does_not_move_its_point`: left `fitted`, recovered affine within 0.01 of truth,
    `residual_deg_rms < 0.05`.
  - `test_a_hold_mostly_lost_is_dropped_and_counted`: left `n_points == 3`, and `reason` contains "1 of 4
    fixation windows lost more than half their frames".
  - `test_each_eye_is_judged_on_its_own_loss`: right is `refused`, its reason starts with "4 fixation window(s)
    named a target, but each lost more than half", and its `n_points == 0`. Left is as above.
  - `test_the_loss_note_joins_the_coverage_note_within_the_column`: a unit test of the note composition through
    `_combine_reason`, with a 248-character primary reason. Both notes are present and `len <= 255`.
- [ ] **Step 2: Run them.** Expected: FAIL. On today's code the blink and the zeroed reflection move hold 1's
  point (a residual of degrees), `n_points == 4`, and the right eye fits or refuses for another reason.
- [ ] **Step 3: Implement.**
  - Per eye, cache `read_tracker_loss` and `measured_rows` per file, beside the existing `purkinje_vector` cache.
  - Compute pads from the segment's rate.
  - Use `hold_point`, and skip a None.
  - Count the dropped holds, compose the notes, and handle the all-dropped refusal.
- [ ] **Step 4: Run** `tests/schema/test_eye_populate.py`, `tests/eye`, and both guardrail files. Expected:
  PASS, including every existing calibration test unchanged (a lossless hold's point is its plain mean).
- [ ] **Step 5: Commit.** `fix(eye): calibration points leave out the frames the tracker lost, and say how many
  holds were dropped`

### Task 3: The online map by its name

**Files:**
- Modify: `wl_xpreproc/contracts/paths.py` (beside `XCON_DIRNAME`), `wl_xpreproc/schema/eye.py`
  (`_find_xcon_log`, and its docstring)
- Test: `tests/schema/test_eye_populate.py` (the `_find_xcon_log` tests near `:1864-2000`;
  `_write_per_eye_xcon_log` near `:2038`)

**Interfaces:**
- Produces: `XCON_MAP_FILENAME = "gaze_calibration.yaml"`. `_find_xcon_log(session_dir)` returns
  `session_dir/xcon/gaze_calibration.yaml` if it exists; otherwise the first of `sorted(xcon/*.bhv2)`; otherwise
  None.

- [ ] **Step 1: Change the tests.**
  - `test_the_xcon_log_is_found_when_it_is_the_new_format` writes `gaze_calibration.yaml`.
  - Replace `test_matches_across_both_formats_are_sorted_together` with
    `test_a_stray_yaml_is_never_read_as_the_map`: `a_session.yaml` alone gives None. Beside
    `gaze_calibration.yaml`, the pinned file is returned.
  - Add `test_the_pinned_map_wins_over_a_bhv2`.
  - `_write_per_eye_xcon_log` writes `gaze_calibration.yaml`.
- [ ] **Step 2: Run them.** Expected: FAIL. The stray `.yaml` is returned, and the bhv2 sorts first.
- [ ] **Step 3: Implement**, and correct `_find_xcon_log`'s docstring to the new rule.
- [ ] **Step 4: Run** `tests/schema/test_eye_populate.py`, `tests/eye/test_xcon.py`, and both guardrail files.
  Expected: PASS.
- [ ] **Step 5: Commit.** `fix(eye): the online map is read from xcon/gaze_calibration.yaml only`
- [ ] **Step 6: The handoff and the manifest.**
  - Write `docs/handoffs/2026-12-08-calibration-valid-frames.md`.
  - Check `wl.yaml`: if a `consumes` entry names wl-xcon's online map, give it the file name. Then run `wl-check`.
  - After merge and green CI, tell Xcon the pin is on main.
