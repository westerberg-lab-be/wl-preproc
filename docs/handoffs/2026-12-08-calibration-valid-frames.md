# Calibration points from measured frames only, and the online map by its name

On 2026-12-08 wl-xcon's session found that each fixation hold's calibration point averaged every eye-tracker row
in the hold, blinks and lost frames included. wl-xcon was then building the fixation codes that let real sessions
calibrate for the first time. The requester chose to fix it next, with a hold kept when at least half its rows are
measured. In the same exchange wl-xcon fixed the name of its online map file, and this branch pins it.

- **Spec:** `docs/superpowers/specs/2026-12-08-calibration-valid-frames-design.md`, approved 2026-12-08.
- **Plan:** `docs/superpowers/plans/2026-12-08-calibration-valid-frames.md`, three tasks, native.
- **Branch:** `fix/calibration-valid-frames`, from main at `f2cec1a`.

## What changed

| Task | What | Commit |
|---|---|---|
| 1 | `eye/gaze.py`: `measured_rows` (the loss rule plus blink pads over the whole file) and `hold_point` (the mean over measured rows, or None under half). | `ad63fea` |
| 2 | `EyeCalibration.make()` uses them per eye. Holds dropped for loss are named in `reason`, and an eye that loses every hold is refused saying so. Each kept point carries its block for the per-block residuals. | `6415868` |
| 3 | `contracts.paths.XCON_MAP_FILENAME = "gaze_calibration.yaml"`. `_find_xcon_log` reads only that `.yaml`, which wins over a `.bhv2`. | `c10f308` |

## Rulings a reader of the code needs

- **Pads are the validity mask's default blink pads** (50 ms before, 80 ms after), in rows at the segment's rate.
  The validity mask's other tests need calibrated gaze, which doesn't exist yet at this stage.
- **The per-block residual** used to index the windows one-to-one with the points; a dropped hold broke that.
  Each kept point now carries its own block.
- **No stored calibration needs recomputing.** No real session has fitted one yet.

## Open

- **The gaze-calibration task code.** wl-xtasks has yet to allocate it. Once it does, `GAZE_CALIBRATION_TASK_CODE`
  in `contracts/events.py` goes from None to that number. wl-xcon's PI chose a calibration block at the start of
  every session, so this is the next change here.
