# Calibration points from measured frames only, and the online map by its name

Approved by the requester 2026-12-08 ("Approve as written").

## Why

`EyeCalibration.make()` (`schema/eye.py`) takes each hold's calibration point as the plain mean of
`gaze.purkinje_vector` over every eye-tracker row between `FIXATION_ACQUIRED` and `FIXATION_END`.
`purkinje_vector` masks nothing, so the mean includes:
- rows where the tracker lost the eye;
- blinks, whose rows hold zeros or garbage reflections.

A blink inside a hold therefore moves its point, and with it the fitted map, for every eye of every
session. wl-xcon's session (Xcon) found this on 2026-12-08, while building the fixation codes that make real
sessions calibrate for the first time. No real session has a fitted calibration stored yet: wl-xcon emitted no
fixation codes until its `eye-codes` branch, and MonkeyLogic is undeployed. So nothing stored needs recomputing.

The second change is in the same function's neighbourhood. `_find_xcon_log` reads the first of
`sorted(xcon/*.bhv2 + xcon/*.yaml)`, so a stray `.yaml` would silently be read as the online map. wl-xcon has
fixed the name its calibration block will write: `xcon/gaze_calibration.yaml`, the only `.yaml` in that
folder.

## What changes

1. **A hold's point averages only measured rows.** A row is left out when:
   - `ohdpi.TrackerLoss` says the tracker lost the eye there (`lost | unreadable`: blink, lost
     reflection, or a value that isn't a number). This is the rule `EyeQuality` and the validity mask
     already share.
   - it falls within **50 ms before or 80 ms after a blink** (`blink` runs only), the padding measured on
     the reference recording (`2026-10-11-blink-padding-design.md`; the default validity paramset's
     `blink_pad_before_ms`/`blink_pad_after_ms`). Milliseconds become rows at the segment's own rate.

   The validity mask's other tests (speed, off-screen, glitches) need calibrated gaze, which doesn't exist
   yet at this stage, so they don't apply.
2. **A hold with fewer than half its rows valid is dropped.** It contributes no point. Each eye is judged
   separately, since each eye has its own loss.
3. **The drop is reported.** When holds are dropped for loss, the calibration's `reason` carries a note
   naming how many, beside the existing note for holds outside coverage. It is bounded to the column's 255
   characters the way the existing notes are. If every hold is dropped, the refusal says so rather than
   "no fixation epoch named a target position", the same pattern as the coverage refusal.
4. **The online map is read from `xcon/gaze_calibration.yaml` only.** `*.bhv2` (MonkeyLogic) keeps its
   glob; any other `.yaml` in `xcon/` is ignored.

## Approaches considered

- **Mean over measured rows, with blink pads, half-valid threshold (chosen).** It reuses the loss rule and
  the pads already measured, and needs no new constants.
- **The full validity mask.** Turned down: it needs calibrated gaze, so using it here would be circular.
- **Median instead of mean.** Turned down: it resists a few bad rows but not a blink covering half the
  hold, and it hides the loss instead of reporting it.
- **Thresholds of "any valid row" and "80% valid".** Offered; the requester chose half.

## Left to the builder

- Where the masking helper lives (`eye/gaze.py` beside `purkinje_vector`, or `schema/eye.py`).
- The exact wording of the drop note, within the 255-character bound.

## Amendment 1 (2026-12-08, the final review)

The name is `xcon/eye_calibration.yaml`, not `gaze_calibration.yaml`. The first name came from a message, not
from wl-xcon's code. wl-xcon's writer (`wl_xcon/gaze.py:703`) and its contract test (`tests/test_gaze.py:851`)
use `eye_calibration.yaml`, and wl-xcon confirmed it. Pinning the other name would silently have stopped every
real session's online map from being read.
