# tests/schema/test_detect_populate.py
"""`EyeValidity`/`EyeDetection` actually populate: the mask, the per-trace
detection, and the binocular conjunction, run for real over a landed
synthetic session through `daemon.run_once()` -- never `make()` called by
hand (the same discipline `test_eye_populate.py`'s own module docstring
states, for the identical reason: an empty `key_source` would pass every
test that calls `make()` directly while never proving these tables compute
anything in production).

Reuses `tests/schema/test_eye_populate.py`'s own plain helper functions
(`_land`, `_recipe`, `_inject_fixations`, `_rows_for_times`,
`_expected_raw_points`, `_write_fixations`), following the precedent
`tests/schema/test_ephys.py` already sets for importing another test
module's helpers directly (`pyproject.toml`'s own `pythonpath = ["."]`
comment: "The test suite imports shared helpers across test files"). Fixtures
themselves are NOT imported -- `degenerate_session`/`fitted_session` etc. are
`@pytest.fixture`-decorated, and pytest fixture objects refuse direct
invocation outside pytest's own resolution machinery (see
`tests/conftest.py::table_snapshot`'s own docstring) -- so this file defines
its own, mirroring the shape rather than the object.

**The planted-step fixture does not reuse `_held_gaze_recipe`'s own hold
shape.** That helper isolates one held target inside a 3 s trial with ~2.3 s
of ordinary two-frequency drift on either side of it -- exactly right for
calibration (design spec's own reasoning: a held window's mean must be a
held value, not a blend of hold and drift), and exactly wrong for a
ground-truth SACCADE ONSET: the drift's own value at the instant a hold
begins is uncontrolled, so the transition into and out of the hold would be
an uncontrolled-amplitude, single-frame jump. Measured directly (this
docstring's numbers come from `_ramp_fixations`'s own construction, verified
against the real `wl_xpreproc.eye.detect.velocity`/`engbert_kliegl` code
against a real generated file before this file was written): a single-frame
position jump elevates the five-point estimator's velocity over exactly 4
consecutive samples, one short of Engbert-Kliegl's own default 6-sample
floor -- so an instantaneous step is invisible to the detector at defaults,
regardless of amplitude. `stepped_session`'s own detection region is
therefore built from CONTIGUOUS, back-to-back `EyeFixationSpec` entries: a
hold, a short multi-sample RAMP to a new position, another hold, a ramp to a
third position, another hold, and a ramp back to the start -- real, if
brief, transitions, exactly as `_held_gaze_recipe`'s own docstring says a
calibration hold is "the eye stopping", never "jumping".
Calibration itself is `round_trip_session`'s own approach: an affine fit
against the natural, UNTOUCHED two-frequency drift in the earlier part of
the same recording, so the detection region's own held positions never have
to double as calibration targets.
"""

from __future__ import annotations

import dataclasses
import datetime
import os
import time

import numpy as np
import pytest

# Module-level, like `_always`'s import far below (`from wl_xpreproc.schema.
# detect import _always`, ahead of `test_the_conjunction_inherits_the_
# detectors_own_minimum_duration`) -- though for an unrelated reason, not
# "unlike every other import in this file": most test functions here do
# still import what they need locally. This one cannot, because of this
# file's own `from __future__ import annotations` (above), which makes every
# annotation a STRING (PEP 563). `typing.get_type_hints` -- which
# `schema/detect.py::_params_for` calls on a detector's `run` to find its
# params dataclass -- resolves such a string against the function's OWN
# `__globals__`, which for any function defined in this file is THIS
# module's globals, regardless of how deeply the function is nested inside
# a test body. A fixture detector's `run` needs a `params: EngbertKlieglParams`
# annotation for `_params_for` to build one (test_a_multi_kind_detector_
# populates_and_keeps_its_vocabulary/test_a_multi_kind_detector_writes_all_
# three_traces, below) -- confirmed directly: a local import of the same
# name, inside the test function that defines the annotated callable, left
# it unresolvable (`NameError: name 'EngbertKlieglParams' is not defined`,
# raised from inside `_params_for` and caught as a per-key `EyeDetection`
# error rather than failing the import itself) because a NESTED function's
# `__globals__` is still the ENCLOSING MODULE's namespace, never the
# enclosing function's own locals.
from wl_xpreproc.eye.detect.engbert_kliegl import EngbertKlieglParams
from wl_xpreproc.eye.detect.geometry import (
    DEFAULT_GEOMETRY, PER_AXIS, TRUE_ANGLE, directions, local_coordinates_deg, true_angle_deg, wrap_360_deg,
)
from wl_xpreproc.eye.detect.labels import Label, Run
from wl_xpreproc.eye.detect.measure import amplitude, classify

TRIAL_DURATION_S = 3.0

# The affine's own slope, `degrees = CAL_SCALE * raw_px` (no cross terms, no
# offset) applied uniformly to the whole recording once fitted -- chosen, not
# measured, so the detection region's own degree-space numbers below are
# exact multiples of it rather than something to re-derive per run.
#
# Small enough that the MIDDLE planted transition (below) lands under
# `measure.MICROSACCADE_MAX_DEG`: a genuine microsaccade needs low velocity
# relative to this fixture's own noise floor, but `min_duration_samples`
# forces every detectable event to last at least 12 ms -- so a small enough
# CAL_SCALE is what lets a real, reliably-detected raw displacement still
# translate to a sub-1-degree amplitude, rather than amplitude and
# detectability trading off against each other at any one scale.
CAL_SCALE = 0.005

# Three planted transitions in a row -- big, small, big -- not two: nothing
# in this file's own tests otherwise distinguishes a `saccade` from a
# `microsaccade` specifically, so the brief's own mutation check ("drop the
# `classify` call so every event is a saccade") would be invisible without a
# genuinely sub-threshold event to reclassify. `_STEPS_PX`/`_DURATIONS_S`/
# `_N_SUBSTEPS` are paired by position: step 0 is A->B, step 1 is B->C, step
# 2 is C->A (back to the start).
#
# Measured directly (this file's own dispatch investigation, five different
# seeds, against real generated recordings, before committing to these
# numbers -- see task-7-report.md): amplitudes land at ~2.4, ~0.7 and ~3.2
# degrees respectively (comfortably either side of the 1.0 deg threshold),
# every transition clears Engbert-Kliegl's own default lambda*median-scale
# threshold by 2-5x, and every peak velocity (45-115 deg/s) stays far under
# `ValidityParams.max_speed_deg_s`'s default 1000 deg/s cap.
_STEPS_PX = (500.0, 150.0, 650.0)
_DURATIONS_S = (0.032, 0.016, 0.032)
_N_SUBSTEPS = (16, 8, 16)

# Onset times, relative to trial 4's own start, chosen so every ramp
# (`_DURATIONS_S` above) finishes with room to spare before the trial ends at
# `+3.0 s`: the last ramp starts at `+2.9 s` and ends at `+2.932 s`, leaving a
# short trailing hold rather than running past the trial boundary.
_ONSET_OFFSETS_S = (1.0, 1.9, 2.9)

# Detectors not used below 1 deg (design spec `2026-09-27-nslr-design.md`
# section 4's "Not used below 1 deg" bullet). NSLR's published, human-fitted
# classifier calls `stepped_session`'s own 0.75 deg step `fixation`,
# identically in the authors' own code -- the requester's decision on
# 2026-09-27, after seeing that finding.
_NOT_USED_BELOW_1_DEG = frozenset({"nslr"})

# Detectors held to the planted steps on a DRIFTING eye instead of this
# module's still one (`drifting_stepped_session`,
# `test_bmd_finds_every_planted_step_on_a_drifting_eye`). BMD's model assumes
# the eye drifts between movements, as every real eye does, and on a
# perfectly still one it splits a movement into several; with the reference
# recording's drift it finds each planted step at its time. The requester
# chose on 2026-09-27 to give BMD its own drifting check and leave the five
# other detectors on the still sessions, unchanged (design spec
# `2026-09-27-bmd-design.md` section 5.1). Its correctness against its
# authors' code is proven exactly, elsewhere.
_HELD_ON_A_DRIFTING_EYE = frozenset({"bmd"})

# Detectors that also report the fixational wobble this module's synthetic
# noise makes during a hold. U'n'Eye's default network was trained at 500 Hz
# on very small microsaccades, and calls a 0.1 deg wobble one (design spec
# `2026-10-06-uneye-design.md` amendment 4; the requester chose that network
# on 2026-10-06). Measured on `stepped_session`: one, at sample 6962, 0.10 deg
# over 16 ms, with every planted step found within 1 sample. Each is held to
# every planted step at its time, and each extra event must stay under
# `_FIXATIONAL_WOBBLE_MAX_DEG`, so a missed or misplaced step still fails.
_ALSO_FINDS_FIXATIONAL_WOBBLE = frozenset({"uneye"})
_FIXATIONAL_WOBBLE_MAX_DEG = 0.2

# A step in the RIGHT eye's own raw trace ALONE, edited directly into the
# generated file after the fact (`test_eye_populate.py::lossy_quality_
# session`'s own technique -- split each affected line by column, replace
# one field, rewrite). Nothing built from `recipe.eye_fixations` can produce
# this: `write_ohdpi` derives the right eye's rotation term from the left's,
# offset by a constant (`RIGHT_EYE_ROTATION_OFFSET_PX`), so a held or ramped
# position in `EyeFixationSpec` always moves BOTH eyes together. Placed in
# trial 3, at `+2.0 s` (session time 11.0 s) -- clear of that trial's own
# calibration window (`[10.2, 10.8)`) and well before trial 4's own planted
# sequence starts at 12.0 s -- so it perturbs neither. Same magnitude and
# duration as the first planted transition (`_STEPS_PX[0]`, verified
# detectable), so a genuine, clean event, not a marginal one: the point is
# to prove the CONJUNCTION excludes it, not to also litigate detectability.
_PHANTOM_ONSET_S = 3 * TRIAL_DURATION_S + 2.0
_PHANTOM_STEP_PX = 500.0
_PHANTOM_N_SUBSTEPS = 16

# A LEFT-eye ramp and a RIGHT-eye ramp, each in that eye's raw trace ALONE
# (the same editing technique as the phantom above, applied twice) and
# planted `_NEAR_MISS_SHIFT_SAMPLES` frames apart. Both eyes therefore detect
# a real event here, and their two detected spans OVERLAP BY FEWER SAMPLES
# THAN EITHER EYE'S OWN DETECTOR WOULD HAVE ACCEPTED -- the one geometry that
# tells `EyeDetection.make()`'s own conjunction duration floor apart from no
# floor at all. Nothing else in this file has it: every planted transition is
# synchronised in both eyes by construction, so every other intersection is
# nearly a whole span, and the phantom above has no left-eye counterpart at
# all, so its intersection is empty at any floor.
#
# Same magnitude, duration and placement rules as the phantom -- trial 3, at
# `+2.0 s`, clear of that trial's calibration window (`[10.2, 10.8)`) and of
# trial 4's planted sequence from 12.0 s.
_NEAR_MISS_ONSET_S = 3 * TRIAL_DURATION_S + 2.0
_NEAR_MISS_STEP_PX = 500.0
_NEAR_MISS_N_SUBSTEPS = 16
# 14, measured on the stored rows rather than chosen: at these ramp
# parameters the detector returns a span of about 17 samples in each eye, so
# a shift of `k` frames leaves an overlap of about `17 - k`. 14 puts the
# measured overlap at 3 -- the middle of the sub-floor range
# `[1, min_duration_samples)`, so a two-sample drift in either direction
# still leaves the fixture saying what it claims.
# `test_a_sub_floor_binocular_overlap_is_no_conjunction_event` ASSERTS that
# range on the stored rows rather than trusting this number, and fails
# naming it if a detector change ever moves the overlap out of it.
_NEAR_MISS_SHIFT_SAMPLES = 14

# A saccade immediately followed by a genuine post-saccadic wobble -- the one
# shape `stepped_session`'s own hard-stop ramps cannot produce. Design spec
# `2026-09-05-nystrom-holmqvist-design.md` section 9 item 1 records that
# `stepped_session`'s own conjunction carries no `pso` at all BY
# CONSTRUCTION (its planted transitions are constant-velocity ramps with a
# hard stop and no post-saccadic excursion), so nothing built from that
# fixture can ever exercise the real detector's own glissade path.
# `_GLISSADE_SACCADE_*` reuse `_STEPS_PX[0]`/`_DURATIONS_S[0]`/`_N_SUBSTEPS[0]`
# exactly -- the same magnitude and timing `stepped_session` itself already
# proves detectable on this synthetic pipeline.
_GLISSADE_SACCADE_STEP_PX = _STEPS_PX[0]
_GLISSADE_SACCADE_DURATION_S = _DURATIONS_S[0]
_GLISSADE_SACCADE_N_SUBSTEPS = _N_SUBSTEPS[0]
_GLISSADE_ONSET_OFFSET_S = _ONSET_OFFSETS_S[0]

# The quiet gap between the saccade's own ramp and the wobble that follows
# it. 10 samples (20 ms) -- long enough that the shared five-point velocity
# estimator's own +-2-sample window has genuine quiet samples on both sides
# at the gap's centre, the same reasoning `nystrom_holmqvist.py`'s own
# `test_the_detector_emits_saccade_pso_and_fixation` uses a 5-sample gap for,
# widened here because this fixture goes through the real estimator and a
# real, per-eye-jittered recording rather than a hand-built velocity array.
_GLISSADE_GAP_SAMPLES = 10

# The wobble itself: `_WOBBLE_STEP_PX` out from the saccade's own landing
# point and back, `_WOBBLE_N_SUBSTEPS` samples each way. A round trip, so its
# net endpoint-to-endpoint amplitude is ~0 -- comfortably under the saccade's
# own ~2.4 deg, satisfying `_glissade_bounds`' "no larger than its saccade"
# omission rule by construction rather than by choosing a value and hoping.
#
# Verified directly against the real `wl_xpreproc.eye.detect.velocity.
# velocity` and `detect_nystrom_holmqvist` functions, not estimated: fed a
# raw trace shaped exactly like this (the same 500 px / 0.032 s / 16-substep
# saccade `stepped_session` already uses, this gap, this wobble), with
# INDEPENDENT per-eye noise at `synth/ohdpi.py::P1_JITTER_STD_PX`'s own 6.0
# px standard deviation, both simulated eyes produce exactly one `pso` run
# and the two eyes' spans overlap by at least 12 samples, across seeds
# 601-620 with zero failures.
_WOBBLE_STEP_PX = 250.0
_WOBBLE_N_SUBSTEPS = 8

# The pursuit: a slow ramp both eyes follow. `_PURSUIT_STEP_PX` over
# `_PURSUIT_DURATION_S` is 420 px/s -- 2.1 deg/s at `CAL_SCALE`, just above
# REMoDNaV's 2 deg/s pursuit threshold. One `EyeFixationSpec` per frame
# (`_PURSUIT_N_SUBSTEPS` = 2.9 s x 500 Hz), so the ramp is as smooth as the
# file's frame rate allows. It fills the detection trial but for 25 frames of
# hold at each end.
#
# **Slow and long, because a faster ramp is saccades to REMoDNaV here.** The
# major saccades are found against one recording-wide threshold on the
# candidate speed (REMoDNaV spec 3 item 2), and the holds set it: on a hold
# the 50 ms median filter suppresses the 0.03 deg per-eye jitter
# (`P1_JITTER_STD_PX` x `CAL_SCALE`). A ramp is monotone, so the filter
# passes that jitter through, and each crossing becomes a 5-12-sample
# saccade -- REMoDNaV has no maximum saccade duration. The plan's first
# choice, 5 deg/s over 1.5 s, measured on seeds 621-640: thresholds of
# 6.2-6.8 deg/s against ramp candidate peaks of 11-16, 10-18 saccades inside
# the ramp in all 40 eyes, pursuit on 0-38% of it, and no binocular pursuit
# at all on 17 of the 20 seeds. The `remodnav` 1.1.2 oracle, on its own
# preprocessing, chopped those ramps the same way. A slower ramp passes less
# jitter; a longer one is more of the recording, and lifts the threshold.
#
# Verified directly against `velocity` and `detect_remodnav` before this
# fixture was built (plan Task 5 Step 5), on the real generated session --
# `generate_session` with this recipe, both eyes' Purkinje vectors x
# `CAL_SCALE`, the real validity mask, all 7800 samples. Seeds 621-640: the
# ramp's candidate speed reaches at most 1.13x its eye's threshold, for at
# most 2 samples, and never becomes a saccade; every eye's pursuit covers
# 96-98% of the ramp, and the two eyes' pursuit overlaps on 94-98% of it.
# **The margin is narrow.** Over seeds 621-720, 7 of 200 eyes carry one or
# two 5-7-sample saccades inside the ramp (pursuit still 90-99%, and never
# both eyes of one seed, so every seed keeps binocular pursuit). At 2.2
# deg/s seed 639's left eye does so within 621-640, and a 2.5 s ramp loses
# at least one eye there at every speed tried (2.05-2.4 deg/s).
_PURSUIT_ONSET_OFFSET_S = 0.05
_PURSUIT_DURATION_S = 2.9
_PURSUIT_STEP_PX = 1218.0
_PURSUIT_N_SUBSTEPS = 1450
# The detection trial follows four calibration trials, and the ramp starts
# `_PURSUIT_ONSET_OFFSET_S` into it. Module constants, so the builder and
# the test that looks for the ramp read one value.
_PURSUIT_N_CAL_TRIALS = 4
_PURSUIT_ONSET_S = _PURSUIT_N_CAL_TRIALS * TRIAL_DURATION_S + _PURSUIT_ONSET_OFFSET_S


def _land_calibrated_session(tmp_path_factory, *, dirname, session_id, subject,
                             session_datetime, seed, n_cal_trials, detect_fixations):
    """The part of every detection fixture after its detection trial is
    drawn: the recipe (`n_cal_trials` calibration trials plus one detection
    trial), generation, landing, the timebase and segment, and the
    calibration fixations `_expected_raw_points` fits. Moved out of
    `_build_glissade_session` unchanged when `_build_pursuit_session` became
    its second user. Returns `session_key`."""
    from wl_xpreproc.synth.recipe import SyntheticTask
    from wl_xpreproc.schema import core, timebase
    from wl_xpreproc.synth.recipe import BlockSpec, MontageSpec, SessionRecipe
    from wl_xpreproc.synth.session import generate_session

    from tests.schema.test_eye_populate import _expected_raw_points, _land, _write_fixations

    n_trials = n_cal_trials + 1
    recipe = SessionRecipe(
        session_id=session_id,
        subject=subject,
        rig="rig-a",
        systems=("syncbox", "ohdpi"),
        blocks=(
            BlockSpec(task_type=SyntheticTask.RF_MAP, n_trials=n_trials, trial_duration_s=TRIAL_DURATION_S),
        ),
        montages=(MontageSpec(start_s=0.0, end_s=n_trials * TRIAL_DURATION_S),),
        n_ap_channels=4,
        ap_sample_rate_hz=30_000.0,
        seed=seed,
        eye_fixations=tuple(detect_fixations),
    )

    root = tmp_path_factory.mktemp(dirname)
    truth = generate_session(root, recipe)
    session_dir = root / recipe.session_id
    session_key = _land(
        root, recipe, session_datetime,
        acquisition_systems=("syncbox", "ohdpi"),
    )

    timebase.SystemTimebase.populate()
    core.Segment.populate()
    segment = (core.Segment & {**session_key, "system": "ohdpi"}).fetch1()

    window_starts = [index * TRIAL_DURATION_S + 1.0 for index in range(n_cal_trials)]
    fixation_windows = [(start + 0.2, start + 0.8) for start in window_starts]
    raw_points = _expected_raw_points(session_dir, segment, "Left", fixation_windows)
    targets = [(CAL_SCALE * raw[0], CAL_SCALE * raw[1]) for raw in raw_points]
    _write_fixations(session_dir, recipe, truth, list(zip(window_starts, targets, strict=True)))

    return session_key


def _build_glissade_session(
    tmp_path_factory, *, dirname, session_id, subject, session_datetime, seed,
):
    """A single saccade followed by a genuine, genuinely binocular
    post-saccadic wobble -- the one shape `stepped_session`'s own hard-stop
    ramps cannot produce (see `_WOBBLE_STEP_PX`'s own comment).

    Calibration is `_build_stepped_session`'s own approach, unchanged: four
    trials of natural, untouched two-frequency drift, fitted afterward. Only
    the detection trial differs: one ramp, one quiet gap, one wobble out and
    back, one trailing hold -- built from `EyeFixationSpec`s exactly like
    `_build_stepped_session`'s own three-transition trial, so both eyes move
    together by the same mechanism (`write_ohdpi`'s own derivation of the
    right eye from the left -- a constant offset on top of the same
    `rot_x_left` signal every `EyeFixationSpec` writes into).

    A separate session rather than a fourth event appended to
    `stepped_session`, for the same reason `near_miss_session`'s own
    docstring gives: several of that fixture's tests assert its planted-event
    COUNT by name, and this fixture's whole subject -- whether the real
    detector's conjunction ever carries a real `pso` -- is a different
    table's behaviour entirely.

    Returns `session_key`.
    """
    from wl_xpreproc.synth.ohdpi import OHDPI_FPS
    from wl_xpreproc.synth.recipe import EyeFixationSpec

    n_cal_trials = 4
    n_trials = n_cal_trials + 1
    detect_trial_start = n_cal_trials * TRIAL_DURATION_S

    onset_s = detect_trial_start + _GLISSADE_ONSET_OFFSET_S
    settled = (_GLISSADE_SACCADE_STEP_PX, 0.0)
    wobbled = (_GLISSADE_SACCADE_STEP_PX + _WOBBLE_STEP_PX, 0.0)

    ramp_end_s = onset_s + _GLISSADE_SACCADE_DURATION_S
    gap_end_s = ramp_end_s + _GLISSADE_GAP_SAMPLES / OHDPI_FPS
    wobble_half_dur_s = _WOBBLE_N_SUBSTEPS / OHDPI_FPS
    rise_end_s = gap_end_s + wobble_half_dur_s
    fall_end_s = rise_end_s + wobble_half_dur_s

    # Hold, ramp (the saccade), hold (the gap), ramp out and ramp back (the
    # wobble/glissade), hold -- CONTIGUOUS throughout, exactly
    # `_build_stepped_session`'s own reasoning for why a detection region is
    # built from back-to-back `EyeFixationSpec` entries rather than isolated
    # ones (this module's own docstring).
    detect_fixations = [
        EyeFixationSpec(start_s=detect_trial_start, end_s=onset_s, x_px=0.0, y_px=0.0),
        *_ramp_fixations(onset_s, (0.0, 0.0), settled, _GLISSADE_SACCADE_DURATION_S,
                          _GLISSADE_SACCADE_N_SUBSTEPS),
        EyeFixationSpec(start_s=ramp_end_s, end_s=gap_end_s, x_px=settled[0], y_px=0.0),
        *_ramp_fixations(gap_end_s, settled, wobbled, wobble_half_dur_s, _WOBBLE_N_SUBSTEPS),
        *_ramp_fixations(rise_end_s, wobbled, settled, wobble_half_dur_s, _WOBBLE_N_SUBSTEPS),
        EyeFixationSpec(start_s=fall_end_s, end_s=n_trials * TRIAL_DURATION_S,
                         x_px=settled[0], y_px=0.0),
    ]

    return _land_calibrated_session(
        tmp_path_factory, dirname=dirname, session_id=session_id, subject=subject,
        session_datetime=session_datetime, seed=seed, n_cal_trials=n_cal_trials,
        detect_fixations=detect_fixations,
    )


def _build_pursuit_session(tmp_path_factory, *, dirname, session_id, subject, session_datetime, seed):
    """A hold, a slow ramp both eyes follow, a hold -- the one shape no other
    fixture here has, and the one REMoDNaV's `pursuit` needs. Built exactly
    like `_build_glissade_session`: four calibration trials of natural drift,
    then the detection trial from back-to-back `EyeFixationSpec`s, so both
    eyes move by the same mechanism."""
    from wl_xpreproc.synth.recipe import EyeFixationSpec

    n_cal_trials = _PURSUIT_N_CAL_TRIALS
    n_trials = n_cal_trials + 1
    detect_trial_start = n_cal_trials * TRIAL_DURATION_S
    onset_s = _PURSUIT_ONSET_S
    end_s = onset_s + _PURSUIT_DURATION_S
    arrived = (_PURSUIT_STEP_PX, 0.0)
    detect_fixations = [
        EyeFixationSpec(start_s=detect_trial_start, end_s=onset_s, x_px=0.0, y_px=0.0),
        *_ramp_fixations(onset_s, (0.0, 0.0), arrived, _PURSUIT_DURATION_S, _PURSUIT_N_SUBSTEPS),
        EyeFixationSpec(start_s=end_s, end_s=n_trials * TRIAL_DURATION_S, x_px=arrived[0], y_px=0.0),
    ]
    return _land_calibrated_session(
        tmp_path_factory, dirname=dirname, session_id=session_id, subject=subject,
        session_datetime=session_datetime, seed=seed, n_cal_trials=n_cal_trials,
        detect_fixations=detect_fixations,
    )


def _first_row_at(onset_s: float) -> int:
    """The file row an injection at session time `onset_s` starts on.

    `OHDPI_PRE_ROLL_S`/`OHDPI_FPS` read off `wl_xpreproc.synth.ohdpi` rather
    than written out as 0.6 and 500.0, so the row an injector writes and the
    row a test looks for it at cannot drift apart from the writer that
    produced the file.
    """
    from wl_xpreproc.synth.ohdpi import OHDPI_FPS, OHDPI_PRE_ROLL_S

    return round((onset_s + OHDPI_PRE_ROLL_S) * OHDPI_FPS)


def _inject_single_eye_ramps(session_dir, ramps) -> None:
    """Overwrite one Purkinje column per `(column, row_start, step_px,
    n_substeps)` entry of `ramps`, directly in the generated ohDPI `.txt`.

    `test_eye_populate.py::lossy_quality_session`'s own technique -- split
    each affected line by column, replace one field, rewrite. Nothing built
    from `recipe.eye_fixations` can produce a SINGLE-eye event: `write_ohdpi`
    derives the right eye's rotation term from the left's, offset by a
    constant (`RIGHT_EYE_ROTATION_OFFSET_PX`), so a held or ramped position
    in `EyeFixationSpec` always moves both eyes together.

    Every ramp is applied in ONE pass over the file, rather than one pass
    each: `_inject_near_miss_pair` below plants two, and re-reading and
    re-writing a whole recording per ramp would double a fixture's own cost
    for nothing.
    """
    from wl_xpreproc.synth.ohdpi import HEADER

    (ohdpi_txt,) = (session_dir / "ohdpi").glob("*.txt")
    lines = ohdpi_txt.read_text(encoding="utf-8").splitlines()
    header_line, data_lines = lines[0], lines[1:]

    for column_name, row_start, step_px, n_substeps in ramps:
        column = HEADER.index(column_name)
        for offset in range(n_substeps):
            frac = (offset + 0.5) / n_substeps
            fields = data_lines[row_start + offset].split(" ")
            fields[column] = f"{step_px * frac:.4f}"
            data_lines[row_start + offset] = " ".join(fields)

    ohdpi_txt.write_text("\n".join([header_line, *data_lines]) + "\n", encoding="utf-8")


def _inject_right_eye_only_step(session_dir) -> None:
    """See `_PHANTOM_ONSET_S`'s own comment: a step in `RightCR4X` alone,
    leaving every `Left*` column untouched, so the resulting event exists in
    the right eye's own detected spans and nowhere in the left's. Engbert &
    Kliegl's own binocular criterion -- the intersection, never the union --
    must exclude it from the conjunction; `test_the_conjunction_requires_
    temporal_overlap_in_both_eyes` is the one test in this file a UNION
    mutation cannot pass with this phantom event present, since every OTHER
    planted transition is synchronised in both eyes by construction and
    cannot, on its own, tell a union from an intersection."""
    _inject_single_eye_ramps(
        session_dir,
        [("RightCR4X", _first_row_at(_PHANTOM_ONSET_S), _PHANTOM_STEP_PX,
          _PHANTOM_N_SUBSTEPS)],
    )


def _inject_near_miss_pair(session_dir) -> None:
    """See `_NEAR_MISS_ONSET_S`'s own comment: one ramp in `LeftCR4X` and one
    in `RightCR4X`, the second starting `_NEAR_MISS_SHIFT_SAMPLES` frames
    later, so each eye detects a real event and the two overlap by only a
    few samples.

    Two SEPARATE single-eye injections rather than one shifted pair of held
    positions, for the reason `_inject_single_eye_ramps` states: anything
    built from `recipe.eye_fixations` moves both eyes together, so a
    recipe cannot express two eyes doing different things at the same
    instant at all."""
    left_row = _first_row_at(_NEAR_MISS_ONSET_S)
    _inject_single_eye_ramps(session_dir, [
        ("LeftCR4X", left_row, _NEAR_MISS_STEP_PX, _NEAR_MISS_N_SUBSTEPS),
        ("RightCR4X", left_row + _NEAR_MISS_SHIFT_SAMPLES, _NEAR_MISS_STEP_PX,
         _NEAR_MISS_N_SUBSTEPS),
    ])


def _ramp_fixations(start_s, from_xy, to_xy, dur_s, n_substeps):
    """`n_substeps` consecutive, back-to-back one-frame holds approximating a
    linear ramp from `from_xy` to `to_xy` -- see this module's own docstring
    for why a single instantaneous jump will not do."""
    from wl_xpreproc.synth.recipe import EyeFixationSpec

    step_dur = dur_s / n_substeps
    fixations = []
    for index in range(n_substeps):
        frac = (index + 0.5) / n_substeps
        x_px = from_xy[0] + (to_xy[0] - from_xy[0]) * frac
        y_px = from_xy[1] + (to_xy[1] - from_xy[1]) * frac
        fixations.append(
            EyeFixationSpec(
                start_s=start_s + index * step_dur,
                end_s=start_s + (index + 1) * step_dur,
                x_px=x_px,
                y_px=y_px,
            )
        )
    return fixations


@pytest.fixture(scope="module")
def daemon_module(dj_conn, prefix):
    """Mirrors `test_eye_populate.py`'s own fixture of the same name (module
    fixtures resolve per REQUESTING file, not per definition site -- each
    test file that wants one defines its own, the same way `test_eye_
    populate.py` is this project's only other definition today).

    Also registers this task's own default paramsets, exactly once: `Eye
    Validity`/`EyeDetection`'s `key_source`s (below) both join against
    registered `paramset.ParamSet` rows, so with nothing registered neither
    key_source ever names a candidate session at all -- a silent, empty
    no-op rather than an error, and the trap `test_eye_populate.py`'s own
    module docstring names for an empty `key_source`.

    **Still needed even though `daemon.run_once()` now registers these
    itself** (whole-branch review, finding H1 -- production had no such call
    at all, and this fixture is why nothing here noticed). Do not delete it:
    `out_of_order_session` below reaches `EyeValidity.populate()` WITHOUT a
    preceding `run_once()`, deliberately, and would silently find no
    candidate at all if this were the only place registration happened.
    `daemon.register_default_paramsets` is where production's own claim is
    tested, by a subprocess that registers nothing itself.
    """
    from wl_xpreproc import daemon
    from wl_xpreproc.schema import detect

    daemon.activate_all(prefix=prefix)
    detect.register_default_paramsets()
    return daemon


def _build_stepped_session(
    tmp_path_factory, *, dirname, session_id, subject, session_datetime, seed,
    after_generate=None, fixational_drift_px_per_sqrt_frame=0.0, recipe_update=None,
):
    """The construction behind `stepped_session`, and -- without
    `after_generate` -- behind the mixed-eye fixtures below (`left_refused_
    session`/`right_refused_session`): a hold, a ramp, a hold, a ramp, a
    hold, a ramp, a hold -- three planted, known-onset transitions in an
    otherwise still trace, following a calibration region built exactly
    like `test_eye_populate.py::round_trip_session` (a fitted affine
    against the ordinary, untouched two-frequency drift).

    Five trials of `TRIAL_DURATION_S` each. Trials 0-3 supply calibration
    windows (natural drift, no `eye_fixations` override, matching `round_trip
    _session`'s own construction so calibration success is proven behaviour
    rather than a fresh guess). Trial 4 is reserved entirely for detection:
    held at A, ramped to B (big), held at B, ramped to C (small -- a genuine
    microsaccade), held at C, ramped back to A (big) -- three transitions,
    this fixture's three planted onsets.

    **Stops SHORT of running the daemon.** `stepped_session` runs it
    immediately below, having nothing to intervene on; `left_refused_
    session`/`right_refused_session` need `EyeCalibration` to compute for
    BOTH eyes first, then one eye's row replaced with a refused one, before
    `EyeValidity`/`EyeDetection` ever see this session -- see those
    fixtures' own docstrings for why a single `daemon.run_once()` call
    cannot do both (`_computed_tables()`'s own list runs every stage
    back-to-back in one call, with no pause in between to intervene).

    `after_generate`, if given, runs on the fresh `session_dir` right after
    `generate_session` and before landing -- `stepped_session`'s own
    `_inject_right_eye_only_step` hook. Kept OUT of this shared function by
    default: the phantom event it plants is specific to that one fixture's
    own conjunction test and would otherwise surface as an unplanned fourth
    event in whichever eye survives a mixed-eye fixture built from here.

    Returns `(session_key, segment, onset_times)`.
    """
    from wl_xpreproc.synth.recipe import SyntheticTask
    from wl_xpreproc.schema import core, timebase
    from wl_xpreproc.synth.recipe import BlockSpec, EyeFixationSpec, MontageSpec, SessionRecipe
    from wl_xpreproc.synth.session import generate_session

    from tests.schema.test_eye_populate import _expected_raw_points, _land, _write_fixations

    n_cal_trials = 4
    n_trials = n_cal_trials + 1
    detect_trial_start = n_cal_trials * TRIAL_DURATION_S

    # A -> B -> C -> A, all on the X axis alone (Y stays 0 throughout).
    positions = [(0.0, 0.0)]
    for step in _STEPS_PX:
        positions.append((positions[-1][0] + step, positions[-1][1]))
    positions[-1] = positions[0]  # closes the loop: C -> A returns exactly to A

    onset_times = [detect_trial_start + offset for offset in _ONSET_OFFSETS_S]

    detect_fixations: list = []
    cursor_s = detect_trial_start
    for index, (start_s, duration_s, n_substeps) in enumerate(
        zip(onset_times, _DURATIONS_S, _N_SUBSTEPS, strict=True)
    ):
        from_xy, to_xy = positions[index], positions[index + 1]
        # Hold at `from_xy` until this transition's own onset, then ramp --
        # CONTIGUOUS throughout: each entry's `end_s` equals the next one's
        # `start_s`, so there is no gap for the ordinary drift to reappear in
        # (this module's own docstring on why `_held_gaze_recipe`'s own
        # trial-isolated shape will not do).
        detect_fixations.append(
            EyeFixationSpec(start_s=cursor_s, end_s=start_s, x_px=from_xy[0], y_px=from_xy[1])
        )
        detect_fixations.extend(_ramp_fixations(start_s, from_xy, to_xy, duration_s, n_substeps))
        cursor_s = start_s + duration_s
    detect_fixations.append(
        EyeFixationSpec(
            start_s=cursor_s, end_s=n_trials * TRIAL_DURATION_S,
            x_px=positions[-1][0], y_px=positions[-1][1],
        )
    )

    recipe = SessionRecipe(
        session_id=session_id,
        subject=subject,
        rig="rig-a",
        systems=("syncbox", "ohdpi"),
        blocks=(
            BlockSpec(task_type=SyntheticTask.RF_MAP, n_trials=n_trials, trial_duration_s=TRIAL_DURATION_S),
        ),
        montages=(MontageSpec(start_s=0.0, end_s=n_trials * TRIAL_DURATION_S),),
        n_ap_channels=4,
        ap_sample_rate_hz=30_000.0,
        seed=seed,
        eye_fixations=tuple(detect_fixations),
        fixational_drift_px_per_sqrt_frame=fixational_drift_px_per_sqrt_frame,
    )
    if recipe_update:
        # The NWB builder's tests wrap these trials in runs (design spec
        # `2026-10-01-session-listing-and-run-requests-design.md` section 4).
        recipe = SessionRecipe.model_validate({**recipe.model_dump(), **recipe_update})

    root = tmp_path_factory.mktemp(dirname)
    truth = generate_session(root, recipe)
    session_dir = root / recipe.session_id
    if after_generate is not None:
        after_generate(session_dir)
    session_key = _land(
        root, recipe, session_datetime,
        acquisition_systems=("syncbox", "ohdpi"),
    )

    # Align FIRST -- exactly `round_trip_session`'s own ordering -- so
    # calibration targets and the planted onsets' expected rows are both
    # resolved through the segment's OWN real fit rather than assumed.
    timebase.SystemTimebase.populate()
    core.Segment.populate()
    segment = (core.Segment & {**session_key, "system": "ohdpi"}).fetch1()

    window_starts = [index * TRIAL_DURATION_S + 1.0 for index in range(n_cal_trials)]
    fixation_windows = [(start + 0.2, start + 0.8) for start in window_starts]
    raw_points = _expected_raw_points(session_dir, segment, "Left", fixation_windows)
    targets = [(CAL_SCALE * raw[0], CAL_SCALE * raw[1]) for raw in raw_points]
    _write_fixations(session_dir, recipe, truth, list(zip(window_starts, targets, strict=True)))

    return session_key, segment, onset_times


@pytest.fixture(scope="module")
def stepped_session(daemon_module, prefix, tmp_path_factory):
    """`_build_stepped_session`'s own construction, with the phantom
    right-eye-only step planted before landing (`_inject_right_eye_only_
    step`, needed only by this fixture's own `test_the_conjunction_requires_
    temporal_overlap_in_both_eyes`) and the daemon run immediately after --
    this fixture has nothing to intervene on between `EyeCalibration` and
    `EyeValidity`/`EyeDetection`, unlike `left_refused_session`/`right_
    refused_session` below.
    """
    from tests.schema.test_eye_populate import _rows_for_times

    session_key, segment, onset_times = _build_stepped_session(
        tmp_path_factory,
        dirname="detectstep", session_id="2027-06-01_01", subject="detstep1",
        session_datetime=datetime.datetime(2027, 6, 1, 9, 0), seed=601,
        after_generate=_inject_right_eye_only_step,
    )

    report = daemon_module.run_once(prefix=prefix)

    planted_onsets = _rows_for_times(session_key, segment, onset_times)
    return session_key, report, planted_onsets


#: Where `missing_gaze_session` plants its one missing value: half a second
#: into the detection trial's first hold, clear of every calibration window
#: (trials 0-3) and of every planted step (+1.0 s onward).
_MISSING_GAZE_ONSET_S = 4 * TRIAL_DURATION_S + 0.5


def _inject_missing_left_gaze(session_dir) -> None:
    """One `NaN` in `LeftCR4X`, one row, leaving every `Right*` column
    untouched -- so the right eye is this fixture's own control.
    `test_eye_populate.py::lossy_quality_session`'s technique again: split the
    affected line by column, replace one field, rewrite. `read_columns` parses
    `NaN` as a missing value, so the left eye's gaze is NaN on exactly that
    row and its velocity is NaN two rows either side."""
    from wl_xpreproc.synth.ohdpi import HEADER

    (ohdpi_txt,) = (session_dir / "ohdpi").glob("*.txt")
    lines = ohdpi_txt.read_text(encoding="utf-8").splitlines()
    header_line, data_lines = lines[0], lines[1:]
    row = _first_row_at(_MISSING_GAZE_ONSET_S)
    fields = data_lines[row].split(" ")
    fields[HEADER.index("LeftCR4X")] = "NaN"
    data_lines[row] = " ".join(fields)
    ohdpi_txt.write_text("\n".join([header_line, *data_lines]) + "\n", encoding="utf-8")


def _drop_a_frame_inside_the_first_step(session_dir) -> None:
    """One frame of the eye camera dropped half-way through the first planted
    ramp, A to B, 2.4 degrees: its row removed from the file, so its frame
    number is missing for both eyes, as the camera drops one."""
    (ohdpi_txt,) = (session_dir / "ohdpi").glob("*.txt")
    lines = ohdpi_txt.read_text(encoding="utf-8").splitlines()
    del lines[1 + _DROPPED_FRAME_ROW]
    ohdpi_txt.write_text("\n".join(lines) + "\n", encoding="utf-8")


#: The file row `dropped_frame_session` removes: eight frames into the first
#: ramp, which lasts sixteen (`_DURATIONS_S[0]`).
_DROPPED_FRAME_ROW = _first_row_at(4 * TRIAL_DURATION_S + _ONSET_OFFSETS_S[0]) + 8


@pytest.fixture(scope="module")
def dropped_frame_session(daemon_module, prefix, tmp_path_factory):
    """`_build_stepped_session`'s own construction with one frame dropped
    inside its first planted saccade (`_drop_a_frame_inside_the_first_step`),
    and the daemon run immediately after (design spec
    `2026-11-06-eye-lost-data-and-region-design.md` section 11). Date,
    subject and seed checked unclaimed across `tests/` on 2026-11-06.
    Returns the session's key."""
    session_key, _segment, _onset_times = _build_stepped_session(
        tmp_path_factory,
        dirname="detectdrop", session_id="2027-06-24_01", subject="detdrop1",
        session_datetime=datetime.datetime(2027, 6, 24, 9, 0), seed=624,
        after_generate=_drop_a_frame_inside_the_first_step,
    )
    daemon_module.run_once(prefix=prefix)
    return session_key


def test_a_saccade_across_a_dropped_frame_is_one_saccade_flagged_with_its_lost_samples(dropped_frame_session):
    """The requester's question of 2026-11-06 began here: one frame dropped
    inside a saccade split it in two, or erased it. The four rows whose
    velocity spans the gap are lost, and each trace's saccade is carried
    across them: one saccade, its four lost samples counted, flagged."""
    from wl_xpreproc.schema import detect, paramset

    key = dropped_frame_session
    gap = _DROPPED_FRAME_ROW - 1
    ek = [row["paramset_idx"] for row in (paramset.ParamSet & {"paramset_type": "eye_detection"}).to_dicts()
          if row["params"]["detector"] == "engbert_kliegl"]
    for trace in ("left", "right", "conjunction"):
        runs = (detect.EyeDetection.Run & key & {"paramset_idx": ek[0], "trace": trace}
                & f"run_start <= {gap + 2} AND run_stop > {gap - 1}").to_dicts()
        assert [(row["label"], row["n_lost"], row["flagged"]) for row in runs] == [("saccade", 4, 1)], (trace, runs)
    lost = (detect.EyeValidity.Run & key & {"eye": "left", "label": "lost"}).to_dicts()
    assert [(row["run_start"], row["run_stop"]) for row in lost] == [(gap - 1, gap + 3)]


@pytest.fixture(scope="module")
def missing_gaze_session(daemon_module, prefix, tmp_path_factory):
    """`_build_stepped_session`'s own construction with one missing left-eye
    gaze value planted (`_inject_missing_left_gaze`), and the daemon run
    immediately after. A separate session, for `near_miss_session`'s reason:
    `stepped_session`'s tests count exactly what it plants.

    Date, subject and seed checked unclaimed across `tests/` on 2026-09-27.
    Returns `(session_key, report, missing_row)`, where `missing_row` is the
    stored-trace row the missing value lands on."""
    from tests.schema.test_eye_populate import _rows_for_times

    session_key, segment, _onset_times = _build_stepped_session(
        tmp_path_factory,
        # `subject` is `varchar(8)` -- exactly 8.
        dirname="detectnan", session_id="2027-06-22_01", subject="detnanl1",
        session_datetime=datetime.datetime(2027, 6, 22, 9, 0), seed=622,
        after_generate=_inject_missing_left_gaze,
    )
    report = daemon_module.run_once(prefix=prefix)
    (missing_row,) = _rows_for_times(session_key, segment, [_MISSING_GAZE_ONSET_S])
    return session_key, report, missing_row


@pytest.fixture(scope="module")
def drifting_stepped_session(daemon_module, prefix, tmp_path_factory):
    """`stepped_session`'s construction, with the reference recording's
    fixational drift over the whole session
    (`synth/ohdpi.py::FIXATIONAL_DRIFT_PX_PER_SQRT_FRAME`) and no phantom.
    Where the detectors in `_HELD_ON_A_DRIFTING_EYE` are held to the planted
    steps. Date, subject and seed checked unclaimed across `tests/` on
    2026-09-27. Returns `(session_key, report, planted_onsets)`."""
    from tests.schema.test_eye_populate import _rows_for_times
    from wl_xpreproc.synth.ohdpi import FIXATIONAL_DRIFT_PX_PER_SQRT_FRAME

    session_key, segment, onset_times = _build_stepped_session(
        tmp_path_factory,
        # `subject` is `varchar(8)` -- exactly 8.
        dirname="detectdrift", session_id="2027-06-23_01", subject="detdrft1",
        session_datetime=datetime.datetime(2027, 6, 23, 9, 0), seed=623,
        fixational_drift_px_per_sqrt_frame=FIXATIONAL_DRIFT_PX_PER_SQRT_FRAME,
    )
    report = daemon_module.run_once(prefix=prefix)
    planted_onsets = _rows_for_times(session_key, segment, onset_times)
    return session_key, report, planted_onsets


@pytest.fixture(scope="module")
def near_miss_session(daemon_module, prefix, tmp_path_factory):
    """`_build_stepped_session`'s own construction with the near-miss pair
    planted instead of the phantom (`_inject_near_miss_pair`), and the daemon
    run immediately after -- the same shape as `stepped_session`, differing
    only in what is injected.

    **A separate session rather than a fourth injection into
    `stepped_session`.** The left-eye half of the pair is a FOURTH event in
    that session's left trace, and two of its tests assert exactly three by
    count (`test_a_planted_step_is_detected_at_its_planted_time`,
    `test_the_middle_planted_step_is_classified_as_a_microsaccade`) --
    deliberately, since a count is what pins the planted onsets to the
    detected ones. Weakening those to accommodate a fixture whose whole
    subject is a different table's floor would trade a strong assertion for
    a weaker one; a second session costs one more `run_once()` and keeps
    both.
    """
    session_key, _segment, _onset_times = _build_stepped_session(
        tmp_path_factory,
        # `subject` is `varchar(8)` (element-animal's own limit, restated at
        # `wl_xpreproc/schema/ingest.py`) -- "detnear1" is exactly 8.
        dirname="detectnear", session_id="2027-06-06_01", subject="detnear1",
        session_datetime=datetime.datetime(2027, 6, 6, 9, 0), seed=606,
        after_generate=_inject_near_miss_pair,
    )

    report = daemon_module.run_once(prefix=prefix)
    return session_key, report


@pytest.fixture(scope="module")
def glissade_session(daemon_module, prefix, tmp_path_factory):
    """`_build_glissade_session`'s own construction, with the daemon run
    immediately after -- nothing to intervene on between `EyeCalibration`
    and `EyeValidity`/`EyeDetection`, the same as `stepped_session`.
    """
    session_key = _build_glissade_session(
        tmp_path_factory,
        # `subject` is `varchar(8)` (element-animal's own limit) -- exactly 8.
        dirname="detectglissade", session_id="2027-06-07_01", subject="detglis1",
        session_datetime=datetime.datetime(2027, 6, 7, 9, 0), seed=607,
    )

    report = daemon_module.run_once(prefix=prefix)
    return session_key, report


@pytest.fixture(scope="module")
def pursuit_session(daemon_module, prefix, tmp_path_factory):
    """`_build_pursuit_session`, with the daemon run immediately after. The
    date, subject and seed were checked unclaimed (the suite has no session
    date allocator -- gap-aware handoff, item 4)."""
    session_key = _build_pursuit_session(
        tmp_path_factory,
        # `subject` is `varchar(8)` -- exactly 8.
        dirname="detectpursuit", session_id="2027-06-21_01", subject="detpurs1",
        session_datetime=datetime.datetime(2027, 6, 21, 9, 0), seed=621,
    )
    report = daemon_module.run_once(prefix=prefix)
    return session_key, report


def _build_mixed_eye_session(
    daemon_module, prefix, tmp_path_factory, *,
    dirname, session_id, subject, session_datetime, seed, refused_eye,
):
    """Finding 1's own required construction: "land the session, let both
    eyes calibrate, then replace one eye's `EyeCalibration` row with a
    refused one before `EyeDetection` populates" -- built on top of
    `_build_stepped_session` (no phantom step: irrelevant here, and it
    would otherwise read as an unplanned fourth event in whichever eye
    survives).

    **Why two `run_once()` calls, with a delete in between, rather than
    populating `EyeCalibration` alone first.** `EyeCalibration.key_source`
    requires `pipeline.event.BehaviorRecording` -- assembled only by
    `daemon._populate_event_stage()`, which `run_once()` runs internally
    before its own `_computed_tables()` loop even starts. Calling
    `eye_schema.EyeCalibration.populate()` directly, the way `stepped_
    session` calls `core.Segment.populate()` directly, would therefore find
    no candidate at all before that stage has run. So this calls
    `run_once()` ONCE, letting the WHOLE pipeline compute normally from a
    genuinely, symmetrically fully-calibrated session (`EyeValidity`/
    `EyeDetection` included); patches `refused_eye`'s `EyeCalibration` row
    in place (`update1`, mirroring exactly the shape `EyeCalibration.
    make()`'s own refused-row branches write, via that module's own
    `_coefficient_columns(None)`); deletes the now-stale `EyeValidity`/
    `EyeDetection` rows for this session so their keys read as pending
    again (no prompt: safemode is off for this whole suite, per
    `tests/schema/test_eye_populate.py`'s own `no_ohdpi_acquisition_system_
    session` fixture; `part_integrity="cascade"`, since the seven-way scores
    blended from these detections hang from them through
    `DetectionQuality.Detection` and go with them, as the pairwise and
    main-sequence rows do); and calls `run_once()` a SECOND time.
    `EyeCalibration`/`EyeQuality`'s keys are already populated by then and
    stay untouched -- ordinary DataJoint `.populate()` behaviour, not
    special-cased here -- while `EyeValidity`/`EyeDetection` recompute
    fresh, this time reading the genuinely refused calibration.

    `EyeCalibration.BlockResidual` rows from the eye's original real fit
    are deliberately left in place rather than also deleted: nothing this
    fixture or `EyeDetection.make()` reads touches that part table, and
    scrubbing it would only be cosmetic.

    Returns `(session_key, report, onset_times)` -- `report` from the
    SECOND `run_once()` call, the one whose errors this fixture's own
    callers actually care about.
    """
    from tests.schema.test_eye_populate import _rows_for_times
    from wl_xpreproc.schema import detect, eye as eye_schema
    from wl_xpreproc.schema.eye import _coefficient_columns

    session_key, segment, onset_times = _build_stepped_session(
        tmp_path_factory,
        dirname=dirname, session_id=session_id, subject=subject,
        session_datetime=session_datetime, seed=seed,
    )
    daemon_module.run_once(prefix=prefix)

    eye_schema.EyeCalibration.update1({
        **session_key, "eye": refused_eye,
        "calibration_source": "refused",
        "calibration_model": None,
        **_coefficient_columns(None),
        "validation_error_deg": None,
        "conditioning": None,
        "conditioning_second_order": None,
        "residual_deg_rms": None,
        "residual_deg_max": None,
        "carried_from_session_datetime": None,
        "reason": (
            f"test fixture: {refused_eye} eye's real fitted calibration "
            "replaced with a refused row"
        ),
    })
    (detect.EyeValidity & session_key).delete(part_integrity="cascade")
    (detect.EyeDetection & session_key).delete(part_integrity="cascade")

    report = daemon_module.run_once(prefix=prefix)
    onsets = _rows_for_times(session_key, segment, onset_times)
    return session_key, report, onsets


@pytest.fixture(scope="module")
def left_refused_session(daemon_module, prefix, tmp_path_factory):
    """`_build_mixed_eye_session`'s own construction, LEFT refused: Finding
    1's own table, row 2 (`refused | computed`)."""
    return _build_mixed_eye_session(
        daemon_module, prefix, tmp_path_factory,
        # `subject` is `varchar(8)` (element-animal's own limit, restated at
        # `wl_xpreproc/schema/ingest.py`'s own comment) -- "detmixl1" is
        # exactly 8 characters; "detrightleft1"-style spelled-out names are
        # not an option here.
        dirname="detectleft", session_id="2027-06-03_01", subject="detmixl1",
        session_datetime=datetime.datetime(2027, 6, 3, 9, 0), seed=603,
        refused_eye="left",
    )


@pytest.fixture(scope="module")
def right_refused_session(daemon_module, prefix, tmp_path_factory):
    """`_build_mixed_eye_session`'s own construction, RIGHT refused: Finding
    1's own table, row 3 (`computed | refused`) -- the mirror direction of
    `left_refused_session`, because a fix that hardcodes an eye passes one
    direction and fails the other."""
    return _build_mixed_eye_session(
        daemon_module, prefix, tmp_path_factory,
        dirname="detectright", session_id="2027-06-04_01", subject="detmixr1",
        session_datetime=datetime.datetime(2027, 6, 4, 9, 0), seed=604,
        refused_eye="right",
    )


@pytest.fixture(scope="module")
def out_of_order_session(daemon_module, prefix, tmp_path_factory):
    """Finding M5's own reproduction: `EyeValidity` reached BEFORE the event
    stage has run, which is the state of any session whose event decode
    failed while its barcode alignment succeeded.

    `_build_stepped_session` stops exactly there -- it populates
    `SystemTimebase` and `core.Segment` and nothing else -- so the broken
    order needs only one extra `EyeValidity.populate()` call, with no
    `daemon.run_once()` in between to assemble events. `EyeCalibration.
    key_source` requires `pipeline.event.BehaviorRecording`, so at this
    point that table cannot name this session at all while `EyeValidity`'s
    own `pipeline.Session & Ingestion & Segment(ohdpi)` restriction is
    already satisfied.

    Returns `(session_key, rows written out of order, report from the full
    pass that follows, planted onsets)`.
    """
    from tests.schema.test_eye_populate import _rows_for_times
    from wl_xpreproc.schema import detect

    session_key, segment, onset_times = _build_stepped_session(
        tmp_path_factory,
        # `subject` is `varchar(8)` -- "detordr1" is exactly 8 characters.
        dirname="detectorder", session_id="2027-06-05_01", subject="detordr1",
        session_datetime=datetime.datetime(2027, 6, 5, 9, 0), seed=605,
    )

    detect.EyeValidity.populate()
    out_of_order_rows = (detect.EyeValidity & session_key).to_dicts()

    report = daemon_module.run_once(prefix=prefix)
    onsets = _rows_for_times(session_key, segment, onset_times)
    return session_key, out_of_order_rows, report, onsets


def test_populating_out_of_order_writes_nothing_rather_than_a_false_refusal(
    out_of_order_session,
):
    """Finding M5. Before the fix, `EyeValidity.key_source` was satisfied by
    `Session & Ingestion & Segment(ohdpi)` alone, so reaching it before the
    event stage found no `EyeCalibration` row, took `make()`'s
    `_map_from_row(...) is None` branch, and wrote BOTH eyes refused with
    "no usable calibration, so gaze is undefined". That row is permanent --
    DataJoint never recomputes a populated key -- so on the next pass both
    eyes calibrated successfully and three `EyeDetection` traces stayed
    refused forever with a reason that had become false, while `run_once`
    reported no error at all.

    Requiring `eye.EyeCalibration` to have RUN (not to have succeeded) makes
    that state unreachable: the session simply stays outstanding until the
    stage it depends on has produced its rows.
    """
    _session_key, out_of_order_rows, _report, _onsets = out_of_order_session

    assert out_of_order_rows == [], (
        "EyeValidity populated before EyeCalibration could run, and wrote a "
        "PERMANENT refusal that the very next pass makes false: "
        f"{[(row['eye'], row['status'], row['reason']) for row in out_of_order_rows]}"
    )


# The smallest planted step is 0.75 deg; anything detected at or above this
# is of planted size.
_PLANTED_SIZE_DEG = 0.5


def test_the_next_full_pass_then_computes_both_eyes(out_of_order_session):
    """The other half of M5: staying outstanding must not mean staying
    outstanding forever. One ordinary `run_once()` -- which assembles
    events, calibrates, and only then reaches this table -- computes both
    eyes and all three traces, with the planted onsets intact.
    """
    from wl_xpreproc.schema import detect

    session_key, _out_of_order_rows, report, onsets = out_of_order_session
    assert not any(
        "EyeValidity" in message or "EyeDetection" in message for message in report["errors"]
    )

    for eye_value in ("left", "right"):
        assert (detect.EyeValidity & {**session_key, "eye": eye_value}).fetch1(
            "status"
        ) == "computed"
    for name in _detector_names():
        for trace in ("left", "right", "conjunction"):
            assert (
                detect.EyeDetection & {**session_key, "trace": trace, **_detector(name)}
            ).fetch1("status") == "computed", (name, trace)

    # Not merely "a row exists": the same planted-onset round trip
    # `stepped_session` asserts, so a session that recovered from the
    # out-of-order state is proven to have detected the real events rather
    # than to have written an empty success. A detector held on a drifting
    # eye instead (`_HELD_ON_A_DRIFTING_EYE`) is not held to this still one.
    for name in _detector_names():
        if name in _HELD_ON_A_DRIFTING_EYE:
            continue
        runs = (
            detect.EyeDetection.Run & {**session_key, "trace": "left", **_detector(name)}
        ).to_dicts(order_by="run_index")
        # Planted size only: every planted step is at least 0.75 deg. A
        # detector's own noise floor is its detector tests' business, not
        # this recovery claim's.
        #
        # *Since 2026-09-28: correcting `eye._session_time_to_row` by one
        # sample moved this session's calibration gain by about 0.1%, and
        # REMoDNaV then also stored a 0.11 deg, 10 ms noise event on the left
        # eye; every planted step was still found. Until then this counted
        # every saccadic run, noise floor included (design spec
        # `2026-09-28-nwb-builder-design.md` section 4.3); true when written.*
        detected = [r["run_start"] for r in runs if r["label"] in ("saccade", "microsaccade")
                    and r["amplitude_deg"] is not None and r["amplitude_deg"] >= _PLANTED_SIZE_DEG]
        assert len(detected) == len(onsets) == 3, name
        for got, want in zip(detected, onsets, strict=True):
            assert abs(got - want) <= 5, name


@pytest.fixture(scope="module")
def uncalibrated_session(daemon_module, prefix, tmp_path_factory):
    """Both eyes' calibration REFUSED -- `degenerate_session`'s own shape
    (four coincident targets, conditioning exactly 0.0, no `.bhv2` and no
    earlier same-day session to fall back to), reproduced here rather than
    imported: `degenerate_session` is a fixture, not a plain function, and
    pytest fixtures cannot be called directly (see this module's own
    docstring)."""
    from tests.schema.test_eye_populate import N_TRIALS, _inject_fixations, _land, _recipe
    from wl_xpreproc.synth.session import generate_session

    root = tmp_path_factory.mktemp("detectuncal")
    recipe = _recipe("2027-06-02_01", "detuncl1", seed=602, include_ohdpi=True)
    truth = generate_session(root, recipe)
    targets = [(0.0, 0.0)] * N_TRIALS
    _inject_fixations(root / recipe.session_id, recipe, truth, targets)
    session_key = _land(
        root, recipe, datetime.datetime(2027, 6, 2, 9, 0),
        acquisition_systems=("syncbox", "ohdpi"),
    )
    report = daemon_module.run_once(prefix=prefix)
    return session_key, report


def _detector(name):
    """The restriction that selects ONE detector's rows.

    **Every query below needed this the moment a second detector was
    registered** (Otero-Millan, 2026-09-02). `EyeDetection`'s `key_source`
    crosses each validity row with every `eye_detection` paramset, so one
    session now populates three traces per DETECTOR: `fetch1()` on a
    `{session, trace}` restriction stopped finding exactly one row, and a
    count of detected events over such a restriction doubled. Neither is a
    defect -- it is the completeness claim working -- but a test that means
    "what Engbert-Kliegl found here" has to say so.

    Reached through `register_default_paramsets`, which is idempotent by
    content hash, rather than by assuming an index: the paramset a detector
    owns is whatever that function registered for it, and hardcoding 0 or 1
    would make these tests depend on `DETECTORS`' insertion order.
    """
    from wl_xpreproc.schema import detect

    return {"paramset_idx": detect.register_default_paramsets()[name]}


def _detector_names():
    """Every registered detector, for the invariants that hold across all of
    them. Reading `DETECTORS` rather than naming two keeps these tests
    covering detector seven on the day it lands."""
    from wl_xpreproc.eye.detect.registry import DETECTORS

    return sorted(DETECTORS)


def test_a_planted_step_is_detected_at_its_planted_time(stepped_session):
    """The round-trip that matters. `SessionRecipe.eye_fixations` holds gaze
    at stated raw positions, so a hold-step-hold session has ground-truth
    onsets, and a detector that found events at the wrong times passes every
    count-based test and fails this one.

    **Asserted for EVERY registered detector, not just the baseline.** The
    fixture's ground truth is a property of the session, not of a method, so
    every detector is held to the planted steps it is used for; a detector
    declared not used below 1 deg is held to the larger steps, and its miss of
    the smaller one is asserted, so a change either way fails -- and this is
    the cheapest place a new detector's reimplementation defect surfaces as a
    defect rather than as design spec section 3.2's "genuine detector
    disagreement". A detector whose model assumes a drifting eye is held to
    the same steps on one instead (`_HELD_ON_A_DRIFTING_EYE`).
    """
    from wl_xpreproc.schema import detect

    session_key, _report, planted_onsets = stepped_session
    amplitudes_deg = [abs(step) * CAL_SCALE for step in _STEPS_PX]
    assert any(amplitude_deg < 1.0 for amplitude_deg in amplitudes_deg), (
        "the fixture must still plant at least one sub-degree step, or the "
        "below-1-deg miss this test asserts for excluded detectors is vacuous"
    )

    assert (_HELD_ON_A_DRIFTING_EYE | _ALSO_FINDS_FIXATIONAL_WOBBLE) <= set(_detector_names())
    for name in _detector_names():
        if name in _HELD_ON_A_DRIFTING_EYE:
            continue  # held on a drifting eye instead, below
        runs = (
            detect.EyeDetection.Run & {**session_key, "trace": "left", **_detector(name)}
        ).to_dicts(order_by="run_index")
        events = [r for r in runs if r["label"] in ("saccade", "microsaccade")]
        onsets = [r["run_start"] for r in events]

        if name in _ALSO_FINDS_FIXATIONAL_WOBBLE:
            for want in planted_onsets:
                assert sum(abs(got - want) <= 5 for got in onsets) == 1, name
            extras = [r for r in events if not any(abs(r["run_start"] - want) <= 5 for want in planted_onsets)]
            assert all(r["amplitude_deg"] < _FIXATIONAL_WOBBLE_MAX_DEG for r in extras), (name, extras)
            continue

        if name in _NOT_USED_BELOW_1_DEG:
            held_onsets = [
                onset for onset, amplitude_deg in zip(planted_onsets, amplitudes_deg, strict=True)
                if amplitude_deg >= 1.0
            ]
            missed_onsets = [
                onset for onset, amplitude_deg in zip(planted_onsets, amplitudes_deg, strict=True)
                if amplitude_deg < 1.0
            ]

            assert len(onsets) == len(held_onsets), name
            for got, want in zip(onsets, held_onsets, strict=True):
                assert abs(got - want) <= 5, name
            for missed in missed_onsets:
                assert not any(abs(got - missed) <= 5 for got in onsets), name
        else:
            assert len(onsets) == len(planted_onsets), name
            for got, want in zip(onsets, planted_onsets, strict=True):
                assert abs(got - want) <= 5, name


def test_bmd_finds_every_planted_step_on_a_drifting_eye(drifting_stepped_session, capsys):
    """`test_a_planted_step_is_detected_at_its_planted_time` for the
    detectors in `_HELD_ON_A_DRIFTING_EYE`, on a drifting eye. Every planted
    step has a detected onset within 5 samples. Detections at no planted step
    are counted and printed, not failed: the requester's decision of
    2026-09-27. On realistic drift BMD's false alarms were measured at about
    one a minute at most (design spec `2026-09-27-bmd-design.md` section
    5.1)."""
    from wl_xpreproc.schema import detect
    from wl_xpreproc.synth.ohdpi import FIXATIONAL_DRIFT_PX_PER_SQRT_FRAME

    assert FIXATIONAL_DRIFT_PX_PER_SQRT_FRAME > 0.0, "the drifting session must drift"
    session_key, _report, planted_onsets = drifting_stepped_session
    for name in sorted(_HELD_ON_A_DRIFTING_EYE):
        runs = (
            detect.EyeDetection.Run & {**session_key, "trace": "left", **_detector(name)}
        ).to_dicts(order_by="run_index")
        onsets = [r["run_start"] for r in runs if r["label"] in ("saccade", "microsaccade")]
        for want in planted_onsets:
            assert any(abs(got - want) <= 5 for got in onsets), (name, want, onsets)
        extra = [got for got in onsets if not any(abs(got - want) <= 5 for want in planted_onsets)]
        with capsys.disabled():
            print(f"\n  {name}: {len(extra)} detection(s) at no planted step, "
                  f"over {len(runs) and runs[-1]['run_stop']} samples: {extra}")


def test_bmd_microsaccades_are_measured_from_take_off(stepped_session):
    """The requester's decision of 2026-09-27 (design spec
    `2026-09-27-bmd-design.md` section 3.5): BMD's own event `[start,
    stop)` on an eye's own trace is measured over `[start - 1, stop)` -- its
    take-off sample -- when that sample exists, was offered and is finite.
    Its own events carry their mean P as reliability, whether stored as
    `microsaccade` or, at the cut or above, as `saccade` (final review I1).
    The saccades it copies from Engbert-Kliegl carry none and are measured
    as `measure` measures them."""
    from wl_xpreproc.eye.detect.measure import measure
    from wl_xpreproc.schema import detect

    session_key, _report, _ = stepped_session
    checked = 0
    for trace in ("left", "right"):
        gaze, v, offered, fs_hz = _stored_inputs(session_key, trace)
        where = {**session_key, "trace": trace, **_detector("bmd")}
        for run in (detect.EyeDetection.Run & where).to_dicts():
            start, stop = run["run_start"], run["run_stop"]
            if run["label"] not in ("saccade", "microsaccade"):
                continue
            if run["reliability"] is None:  # a saccade copied from Engbert-Kliegl
                assert run["label"] == "saccade", (trace, start, stop)
                expected = measure(gaze, v, start, stop, fs_hz, geometry=TRUE_ANGLE)
            else:  # BMD's own event, either side of the cut (final review I1)
                takeoff = start >= 1 and offered[start - 1] is None and bool(np.isfinite(gaze[start - 1]).all())
                expected = measure(gaze, v, start - 1 if takeoff else start, stop, fs_hz, geometry=TRUE_ANGLE)
                checked += 1
            assert run["amplitude_deg"] == expected.amplitude_deg, (trace, start, stop)
            assert run["peak_velocity_deg_s"] == expected.peak_velocity_deg_s, (trace, start, stop)
    assert checked, "the fixture must give BMD at least one microsaccade to measure"


def test_the_baseline_detector_finds_the_planted_steps(stepped_session):
    """`test_a_planted_step_is_detected_at_its_planted_time`, pinned to the
    one detector whose numbers design spec section 5 actually measured. Kept
    separate so a failure names which claim broke: the shared ground truth, or
    Engbert-Kliegl specifically."""
    from wl_xpreproc.schema import detect

    session_key, _report, planted_onsets = stepped_session
    runs = (
        detect.EyeDetection.Run
        & {**session_key, "trace": "left", **_detector("engbert_kliegl")}
    ).to_dicts(order_by="run_index")
    onsets = [r["run_start"] for r in runs if r["label"] in ("saccade", "microsaccade")]

    assert len(onsets) == len(planted_onsets)
    for got, want in zip(onsets, planted_onsets, strict=True):
        assert abs(got - want) <= 5


def test_the_runs_tile_the_whole_trace(stepped_session):
    """The structural invariant, asserted on real populated rows and not
    only in the encoder's unit tests -- on every trace of every fixture
    (spec section 10), not `left` alone (fix round, reviewer finding 2).
    `conjunction` is the trace that most needs this checked: its run
    boundaries come from `_overlapping`'s intersection of the two eyes'
    spans, not straight from a detector, so it is the one trace where
    `runs_from_labels` re-tiling the result correctly is least obvious.

    **Every trace of every DETECTOR.** The tiling invariant is a property of
    the storage encoding, not of any one method, so a second detector whose
    intervals overlapped -- which `runs_from_labels` cannot express and
    `_insert_trace` would silently resolve by last-write-wins -- has to break
    this here rather than three tables downstream."""
    from wl_xpreproc.schema import detect

    session_key, _report, _ = stepped_session
    for name in _detector_names():
        for trace in ("left", "right", "conjunction"):
            where = {**session_key, "trace": trace, **_detector(name)}
            row = (detect.EyeDetection & where).fetch1()
            runs = (detect.EyeDetection.Run & where).to_dicts(order_by="run_index")

            assert runs[0]["run_start"] == 0, (name, trace)
            assert runs[-1]["run_stop"] == row["n_samples"], (name, trace)
            for earlier, later in zip(runs, runs[1:], strict=False):
                assert earlier["run_stop"] == later["run_start"], (name, trace)
                assert earlier["label"] != later["label"], (name, trace)


_VALIDITY_FRACTION_COLUMNS = (
    "frac_blink", "frac_feature_lost", "frac_out_of_region", "frac_too_fast",
    "frac_frame_gap", "frac_short_epoch", "frac_non_finite",
)


def test_every_per_criterion_fraction_reaches_the_master_row(stepped_session):
    """Finding M6. Design spec section 7 asks `EyeValidity` for
    "per-criterion rejected fractions", plural; four of the five shipped as
    hardcoded `None` under a comment calling them "not separately
    recoverable", though `validity_labels` computed all five as named locals
    and simply did not return them.

    `tests/eye/detect/test_validity.py` is where each fraction is pinned to
    its own criterion, one planted criterion at a time. What this test adds
    is the half that runs through a real database: five populated columns on
    a really-populated row, for both eyes, with `frac_blink` checked against
    the stored RUNS rather than against itself. That cross-check is exact
    and not approximate-by-luck: `Label.BLINK` is assigned last
    (`MASK_PRECEDENCE`), so the stored `blink` runs cover exactly the raw
    blink criterion's samples and nothing else.
    """
    from wl_xpreproc.schema import detect

    session_key, _report, _ = stepped_session
    for eye_value in ("left", "right"):
        row = (detect.EyeValidity & {**session_key, "eye": eye_value}).fetch1()
        assert row["status"] == "computed"

        for column in _VALIDITY_FRACTION_COLUMNS:
            assert row[column] is not None, f"{eye_value}: {column} still NULL"
            assert 0.0 <= row[column] <= 1.0, f"{eye_value}: {column} = {row[column]}"

        blink_samples = sum(
            run["run_stop"] - run["run_start"]
            for run in (detect.EyeValidity.Run & {**session_key, "eye": eye_value}).to_dicts()
            if run["label"] == "blink"
        )
        assert row["frac_blink"] == pytest.approx(blink_samples / row["n_samples"])


def test_a_refused_mask_leaves_every_fraction_null(uncalibrated_session):
    """The other half of the column comment: `NULL` on a refused row, and
    only there. A refused row has no mask at all, so there is no criterion
    to attribute anything to -- and `0.0` would read as "this criterion
    rejected nothing", which is a measurement this row never made."""
    from wl_xpreproc.schema import detect

    session_key, _report = uncalibrated_session
    for eye_value in ("left", "right"):
        row = (detect.EyeValidity & {**session_key, "eye": eye_value}).fetch1()
        assert row["status"] == "refused"
        for column in _VALIDITY_FRACTION_COLUMNS:
            assert row[column] is None, f"{eye_value}: refused row has {column} populated"


def test_a_missing_gaze_value_is_lost_and_counted_end_to_end(missing_gaze_session):
    """The sixth validity criterion through a real database (added
    2026-09-27). One `NaN` in the left eye's recording: that sample and the
    four velocity estimates it spoils are `non_finite`, the left row's
    `frac_non_finite` counts exactly those five, the stored mask marks the
    sample `lost`, and the right eye -- untouched -- counts nothing. Before the
    criterion, `abs(NaN) > half-width` was false and the sample was offered to
    every detector as usable.

    *Until 2026-11-06 the mask withheld it as `invalid`; since then nothing
    measured is lost, carried by a run where the loss is short (design spec
    `2026-11-06-eye-lost-data-and-region-design.md` section 2); true when
    written.*"""
    from wl_xpreproc.schema import detect

    session_key, _report, missing_row = missing_gaze_session

    left = (detect.EyeValidity & {**session_key, "eye": "left"}).fetch1()
    right = (detect.EyeValidity & {**session_key, "eye": "right"}).fetch1()
    assert left["status"] == right["status"] == "computed"
    assert left["frac_non_finite"] == pytest.approx(5 / left["n_samples"])
    assert right["frac_non_finite"] == 0.0

    (covering,) = (
        detect.EyeValidity.Run & {**session_key, "eye": "left"}
        & f"run_start <= {missing_row}" & f"run_stop > {missing_row}"
    ).to_dicts()
    assert covering["label"] == "lost"


def test_no_detector_measures_a_missing_gaze_value(missing_gaze_session):
    """Lost, the sample is offered with its position filled (design spec
    `2026-11-06-eye-lost-data-and-region-design.md` section 3): every
    registered detector's stored run over it, on the left trace, is the
    mask's own `lost`, or a run of the detector's carried across it and
    flagged. The conjunction falls back to the right eye there, lost data
    being missing data: it carries the right eye's own label, and
    `EyeDetection.Source` says `right` (design spec
    `2026-09-28-both-eyes-fallback-design.md` section 1; the final review of
    2026-11-07, C1).

    *Until 2026-11-06 it was withheld, every left run over it the mask's
    `invalid`; true when written.*"""
    from wl_xpreproc.schema import detect

    def covering(table, trace, name, start, stop):
        (row,) = (table & {**session_key, "trace": trace, **_detector(name)}
                  & f"{start} <= {missing_row}" & f"{stop} > {missing_row}").to_dicts()
        return row

    session_key, _report, missing_row = missing_gaze_session
    for name in _detector_names():
        left = covering(detect.EyeDetection.Run, "left", name, "run_start", "run_stop")
        assert left["label"] == "lost" or left["flagged"] == 1, (name, left["label"], left["flagged"])
        right = covering(detect.EyeDetection.Run, "right", name, "run_start", "run_stop")
        both = covering(detect.EyeDetection.Run, "conjunction", name, "run_start", "run_stop")
        assert both["label"] == right["label"], (name, both["label"], right["label"])
        source = covering(detect.EyeDetection.Source, "conjunction", name, "source_start", "source_stop")
        assert source["source"] == "right", (name, source)


def test_saccade_runs_carry_measurements_and_others_do_not(stepped_session):
    """A saccade or microsaccade run IS an event and carries its own
    measurements; every other label leaves them NULL (design spec section 5).
    Asserted per detector so a failure names which one wrote the odd row.

    **Except a saccade run its detector's params declare too brief to
    measure**, which carries neither: NSLR's `min_measured_saccade_ms`, on
    its per-eye traces and its conjunction alike (the requester's decisions
    of 2026-09-27, design spec `2026-09-27-nslr-design.md` section 4). No
    other detector declares a floor, so for every other detector, on every
    trace, a saccade run still carries both. Every trace, not `left` alone:
    the fixture's one brief NSLR saccade is in the RIGHT eye
    (`test_nslr_saccade_rows_under_10_ms_carry_no_measurement`).

    *Until the conjunction round of 2026-09-27 the floor applied to per-eye
    traces only, and this said so; true when written.*"""
    from wl_xpreproc.eye.detect.registry import DETECTORS
    from wl_xpreproc.schema import detect
    from wl_xpreproc.schema.detect import _eye_detection_params

    session_key, _report, _ = stepped_session
    fs_hz = _stored_inputs(session_key, "left")[3]
    for name in _detector_names():
        floor_ms = _eye_detection_params(DETECTORS[name]).get("min_measured_saccade_ms")
        for trace in ("left", "right", "conjunction"):
            where = {**session_key, "trace": trace, **_detector(name)}
            for run in (detect.EyeDetection.Run & where).to_dicts():
                length_s = (run["run_stop"] - run["run_start"]) / fs_hz
                too_brief = floor_ms is not None and length_s < floor_ms / 1000.0
                if run["label"] in ("saccade", "microsaccade") and not too_brief:
                    assert run["amplitude_deg"] is not None, (name, trace)
                    assert run["peak_velocity_deg_s"] is not None, (name, trace)
                else:
                    assert run["amplitude_deg"] is None, (name, trace)
                    assert run["peak_velocity_deg_s"] is None, (name, trace)


def _stored_inputs(session_key, eye_value):
    """What `EyeDetection.make()` measured one eye's runs on, rebuilt the way
    it builds them: `(gaze, velocity, offered, fs_hz)`. The gaze goes through
    that eye's STORED calibration, so a test can recompute a stored
    measurement from the very numbers it was computed from. The velocity is
    the default paramsets' -- true angle's, the local frame's (true-angle
    spec section 5)."""
    from pathlib import Path

    from wl_xpreproc.eye.detect.labels import Label, Run, labels_from_runs
    from wl_xpreproc.eye.detect.velocity import local_velocity
    from wl_xpreproc.eye.gaze import gaze_trace
    from wl_xpreproc.eye.ohdpi import read_ohdpi
    from wl_xpreproc.schema import core, detect, ingest
    from wl_xpreproc.schema import eye as eye_schema

    session_dir = Path((ingest.Ingestion & session_key).fetch1("session_dir"))
    segment = (core.Segment & {**session_key, "system": "ohdpi"}).fetch1()
    path = session_dir / "ohdpi" / segment["segment_id"]
    fs_hz = read_ohdpi(path).fs_hz
    map_ = eye_schema._map_from_row(
        (eye_schema.EyeCalibration & {**session_key, "eye": eye_value}).fetch1()
    )
    gaze = gaze_trace(path, {"left": "Left", "right": "Right"}[eye_value], map_)
    available = labels_from_runs(
        [Run(r["run_start"], r["run_stop"], Label(r["label"]))
         for r in (detect.EyeValidity.Run & {**session_key, "eye": eye_value}).to_dicts(
             order_by="run_index")],
        len(gaze),
    )
    offered = np.where(available == Label.FIXATION, None, available)
    return gaze, local_velocity(gaze, fs_hz), offered, fs_hz


def test_no_saccade_row_is_stored_at_zero_amplitude_with_a_nonzero_peak_velocity(stepped_session):
    """The final review's check (b), for every detector and every trace. A
    0.0 deg row moving at hundreds of deg/s is not a measurement: it is the
    point `_overlapping`'s docstring calls maximally damaging to design spec
    section 6.5's main-sequence fit.

    NSLR wrote exactly such rows before the requester's decision of
    2026-09-27: `measure` stops one sample before an NSLR run's landing, so a
    one-sample run read 0.0. This fixture has one, the RIGHT eye's
    single-sample saccade at the phantom step's onset, stored at 0.0 deg and
    341 deg/s before the fix. It is now NULL (too brief to measure).

    On the conjunction trace this is a property of the fixture, not a rule:
    every intersection here is long. NSLR's floor now covers its conjunction
    too (the requester's decision of 2026-09-27), so NSLR stores no
    one-sample conjunction saccade at all. Nystrom-Holmqvist, REMoDNaV and
    Otero-Millan also have a one-sample conjunction floor and declare no
    measurement floor, so a one-sample conjunction saccade of theirs would still be
    stored at 0.0 deg (`_insert_trace`'s docstring).

    *Until the conjunction round of 2026-09-27 this named NSLR among the
    detectors that could store a one-sample conjunction saccade at 0.0 deg;
    true when written.*

    **It is a property of this fixture on the per-eye traces too, not a
    law of real data.** Measured on the full reference recording after the
    fix (the NSLR final fix wave, 2026-09-27):
    - NSLR still stores 10 measured rows at exactly 0.0 deg, 7 left and 3
      right. Each lasts 10 ms or more, and the gaze at its end is exactly
      the gaze at its start: an out-and-back on quantized data, whose
      endpoint-to-endpoint amplitude really is zero. None is a lost landing.
    - REMoDNaV stores 19 saccade rows at exactly 0.0 deg (left) and
      Nystrom-Holmqvist 5 (4 left, 1 right), under `measure` exactly as
      before.
    - NSLR's conjunction stored 219 one-sample saccade rows at 0.0 deg
      before the conjunction round. Since then it stores 2,023 of its 3,230
      conjunction saccade rows unmeasured, and none at 0.0 deg. The other
      detectors' conjunctions, unchanged, hold 36 rows at exactly 0.0 deg:
      Engbert-Kliegl 12, Otero-Millan 11, REMoDNaV 9, Nystrom-Holmqvist 4."""
    from wl_xpreproc.schema import detect

    session_key, _report, _ = stepped_session
    seen = 0
    for name in _detector_names():
        for trace in ("left", "right", "conjunction"):
            where = {**session_key, "trace": trace, **_detector(name)}
            for run in (detect.EyeDetection.Run & where).to_dicts():
                if run["label"] not in ("saccade", "microsaccade"):
                    continue
                seen += 1
                assert not (run["amplitude_deg"] == 0.0 and run["peak_velocity_deg_s"]), (
                    name, trace, run["run_start"], run["run_stop"], run["peak_velocity_deg_s"]
                )
    assert seen


#: The requester's decision of 2026-09-27 (NSLR design spec section 4): an
#: NSLR saccade run under 10 ms is stored unmeasured. Stated here rather than
#: read back from the paramset, so a paramset that drifted from the decision
#: fails the assertions below rather than moving them.
_NSLR_MIN_MEASURED_SACCADE_MS = 10.0


def test_nslr_saccade_rows_under_10_ms_carry_no_measurement(stepped_session):
    """Every NSLR saccade row shorter than 10 ms, on either eye or the
    conjunction, has both measurements NULL, and every row of 10 ms or more
    has both set.

    Not vacuous: the fixture has both kinds, asserted below. The RIGHT eye's
    phantom step (`_inject_right_eye_only_step`) overwrites the raw column
    with an absolute value, so NSLR sees a one-sample jump at its onset and
    calls it a saccade; the planted 2.5 and 3.25 deg steps are 16- and
    17-sample runs in both eyes.

    **The conjunction half is vacuous here, and says so.** No detection
    fixture produces an NSLR conjunction saccade under 10 ms: the phantom
    has no left-eye counterpart, and the shortest NSLR conjunction saccade
    on any of the six fixtures is 8 samples (16 ms, `glissade_session`).
    The conjunction floor is pinned without MySQL instead, through the real
    `_insert_trace`
    (`test_insert_trace_applies_nslrs_floor_but_not_its_landing_rule_to_the_conjunction`)."""
    from wl_xpreproc.schema import detect
    from wl_xpreproc.schema import paramset

    session_key, _report, _ = stepped_session
    fs_hz = _stored_inputs(session_key, "left")[3]
    brief, long_ = [], []
    for trace in ("left", "right", "conjunction"):
        where = {**session_key, "trace": trace, **_detector("nslr")}
        for run in (detect.EyeDetection.Run & where).to_dicts():
            if run["label"] != "saccade":
                continue
            length_s = (run["run_stop"] - run["run_start"]) / fs_hz
            (brief if length_s < _NSLR_MIN_MEASURED_SACCADE_MS / 1000.0 else long_).append(run)

    assert brief and long_, "the fixture must hold both brief and long NSLR saccade rows"
    for run in brief:
        assert run["amplitude_deg"] is None, run
        assert run["peak_velocity_deg_s"] is None, run
    for run in long_:
        assert run["amplitude_deg"] is not None, run
        assert run["peak_velocity_deg_s"] is not None, run

    # The floor is in the paramset the rows are addressed by.
    stored = (paramset.ParamSet & {"paramset_type": "eye_detection",
                                   **_detector("nslr")}).fetch1("params")
    assert stored["min_measured_saccade_ms"] == _NSLR_MIN_MEASURED_SACCADE_MS


def test_nslr_measures_each_planted_step_to_where_the_eye_lands(stepped_session):
    """The stored amplitude of each planted step's NSLR saccade run is
    `hypot(gaze[stop] - gaze[start])`, the landing sample included, and its
    peak velocity is over `[start, stop]` inclusive. NSLR's run `k` is
    `[J[k], J[k+1])` and the eye lands at `J[k+1]`, the next run's first
    sample, so `measure`'s `gaze[stop - 1]` missed every such run's last
    step (the requester's decision of 2026-09-27, NSLR design spec section
    4). Asserted
    against the endpoint-exclusive value too, so turning the landing rule
    off fails here."""
    from wl_xpreproc.schema import detect

    session_key, _report, planted_onsets = stepped_session
    held = [onset for onset, step in zip(planted_onsets, _STEPS_PX, strict=True)
            if abs(step) * CAL_SCALE >= 1.0]
    for trace in ("left", "right"):
        gaze, v, offered, _fs_hz = _stored_inputs(session_key, trace)
        where = {**session_key, "trace": trace, **_detector("nslr")}
        runs = [r for r in (detect.EyeDetection.Run & where).to_dicts(order_by="run_index")
                if r["label"] == "saccade"
                and any(abs(r["run_start"] - onset) <= 5 for onset in held)]
        assert len(runs) == len(held) == 2, trace

        for run in runs:
            start, stop = run["run_start"], run["run_stop"]
            assert stop < len(gaze) and offered[stop] is None, "the landing must be interior"
            speed = np.hypot(v[start:stop + 1, 0], v[start:stop + 1, 1])
            assert run["amplitude_deg"] == amplitude(gaze, start, stop + 1, geometry=TRUE_ANGLE), (trace, start)
            assert run["peak_velocity_deg_s"] == float(speed.max()), (trace, start)
            assert run["amplitude_deg"] != amplitude(gaze, start, stop, geometry=TRUE_ANGLE), (trace, start)


def test_every_other_detectors_measurements_are_unchanged(stepped_session):
    """The requester's decisions are NSLR's alone. Every other detector's
    stored saccade rows, on every trace, are still exactly `measure` over the
    run's own `[start, stop)`. So is each NSLR conjunction row of 10 ms or
    more: the conjunction takes NSLR's floor but not its landing rule
    (`_insert_trace`'s docstring). The conjunction is measured on the LEFT
    eye's gaze, as `make()` measures it."""
    from wl_xpreproc.eye.detect.measure import measure
    from wl_xpreproc.schema import detect

    session_key, _report, _ = stepped_session
    inputs = {eye: _stored_inputs(session_key, eye) for eye in ("left", "right")}
    checked = 0
    for name in _detector_names():
        for trace in ("left", "right", "conjunction"):
            if name == "nslr" and trace != "conjunction":
                continue
            gaze, v, _offered, fs_hz = inputs["left" if trace == "conjunction" else trace]
            where = {**session_key, "trace": trace, **_detector(name)}
            for run in (detect.EyeDetection.Run & where).to_dicts():
                if run["label"] not in ("saccade", "microsaccade"):
                    continue
                if name == "bmd" and trace != "conjunction" and run["reliability"] is not None:
                    continue  # BMD's own events, measured from take-off: `test_bmd_microsaccades_are_measured_from_take_off`
                if (name == "nslr" and (run["run_stop"] - run["run_start"]) / fs_hz
                        < _NSLR_MIN_MEASURED_SACCADE_MS / 1000.0):
                    assert run["amplitude_deg"] is None, (name, trace)
                    continue
                expected = measure(gaze, v, run["run_start"], run["run_stop"], fs_hz, geometry=TRUE_ANGLE)
                assert run["amplitude_deg"] == expected.amplitude_deg, (name, trace)
                assert run["peak_velocity_deg_s"] == expected.peak_velocity_deg_s, (name, trace)
                checked += 1
    assert checked


def test_reliability_survives_the_run_re_derivation(stepped_session):
    """`_insert_trace` re-derives runs with `runs_from_labels` rather than
    trusting detector spans, so a per-detection value attached upstream is easy
    to lose silently -- the stored column would simply stay null, which looks
    exactly like a detector having nothing to say.

    Otero-Millan is the one detector that has something to say here (design
    spec section 5 reserved the column for it), so this reads ITS rows. The
    companion assertion below -- that Engbert-Kliegl's stay null -- is what
    makes a non-null value evidence of the carry rather than of a default
    someone changed.
    """
    from wl_xpreproc.schema import detect

    session_key, _report, _ = stepped_session
    rows = (
        detect.EyeDetection.Run
        & {**session_key, "trace": "left", **_detector("otero_millan")}
    ).to_dicts()
    events = [r for r in rows if r["label"] in ("saccade", "microsaccade")]

    assert events
    assert any(r["reliability"] is not None for r in events)
    assert all(-1.0 <= r["reliability"] <= 1.0 for r in events if r["reliability"] is not None)


def test_uneyes_own_saccades_carry_its_mean_saccade_probability(stepped_session):
    """U'n'Eye's reliability is the network's mean saccade probability over
    the run (design spec `2026-10-06-uneye-design.md` section 3), carried
    through the run re-derivation: 0.5 to 1 on every saccade it stored
    here, none of them merged across a gap (a merged run can carry less:
    amendment 7)."""
    from wl_xpreproc.schema import detect

    session_key, _report, _ = stepped_session
    rows = (detect.EyeDetection.Run & {**session_key, "trace": "left", **_detector("uneye")}).to_dicts()
    events = [r for r in rows if r["label"] == "saccade"]
    assert events
    assert all(r["reliability"] is not None and 0.5 <= r["reliability"] <= 1.0 for r in events)


def test_a_detector_with_no_reliability_stores_none_rather_than_a_number(stepped_session):
    """The other half of the column's meaning. `reliability` is nullable
    because four of the seven detectors have no such index -- a stored
    number there for Engbert-Kliegl would be invented, and would make the
    column unreadable for the detectors that do compute one."""
    from wl_xpreproc.schema import detect

    session_key, _report, _ = stepped_session
    rows = (
        detect.EyeDetection.Run
        & {**session_key, "trace": "left", **_detector("engbert_kliegl")}
    ).to_dicts()

    assert rows
    assert all(r["reliability"] is None for r in rows)


def test_the_conjunction_trace_never_carries_a_borrowed_reliability(stepped_session):
    """No detector produced the conjunction trace -- `_overlapping` intersects
    two eyes' spans and `_conjunction_label` derives its label -- so there is
    no per-detection index for it, on any detector. Attributing either eye's
    would be a fabricated number in the one column a reader consults to decide
    what to believe."""
    from wl_xpreproc.schema import detect

    session_key, _report, _ = stepped_session
    for name in _detector_names():
        where = {**session_key, "trace": "conjunction", **_detector(name)}
        rows = (detect.EyeDetection.Run & where).to_dicts()

        assert rows, name
        assert all(r["reliability"] is None for r in rows), name


def test_the_middle_planted_step_is_classified_as_a_microsaccade(stepped_session):
    """The brief's own mutation check ("drop the `classify` call so every
    event is a `saccade`") is invisible to every OTHER test in this file --
    none of them distinguishes the two labels, only groups them together.
    `stepped_session`'s own middle transition (`_STEPS_PX[1]`, ~0.7 deg) is
    planted specifically to be classified `microsaccade`, and the two either
    side `saccade`, so this is the assertion that mutation actually breaks.

    **`conjunction` as well as `left`, and that trace is what watches the
    CALL SITE** (fix round, reviewer finding 1). `_conjunction_label` itself
    is thoroughly covered -- `test_the_conjunction_labels_each_span_from_its
    _own_amplitude` and `test_the_conjunction_label_matches_the_amplitude_
    that_gets_stored` both fail if the rule inside it changes -- but each of
    them BUILDS the callable itself and hands it to `_overlapping`, and so
    does the gated `test_the_run_count_measured_against_the_reference_
    recording`. None of them can see `EyeDetection.make()` handing
    `_overlapping` a DIFFERENT one, and replacing that argument with a
    constant `lambda _s, _e: Label.MICROSACCADE` passed the whole suite,
    reference recording included. Reading the conjunction's own stored
    labels here is what closes that: its three events are the same three
    planted transitions (synchronised in both eyes by construction, so each
    intersection is very nearly the whole of each eye's own span), measured
    on the LEFT eye's gaze as `make()` chooses, at 2.5 / 0.7 / 3.3 deg --
    so they carry the same three labels, and a constant label rule stores
    three `microsaccade`s instead.
    """
    from wl_xpreproc.schema import detect

    session_key, _report, planted_onsets = stepped_session
    for trace in ("left", "conjunction"):
        runs = (
            detect.EyeDetection.Run
            & {**session_key, "trace": trace, **_detector("engbert_kliegl")}
        ).to_dicts(order_by="run_index")
        events = [r for r in runs if r["label"] in ("saccade", "microsaccade")]

        assert len(events) == len(planted_onsets) == 3, trace
        assert [e["label"] for e in events] == ["saccade", "microsaccade", "saccade"], trace
        assert events[1]["amplitude_deg"] < 1.0, trace


def test_the_conjunction_requires_temporal_overlap_in_both_eyes(stepped_session):
    """Engbert-Kliegl's own noise suppression, applied uniformly. An event in
    one eye alone is not in the conjunction.

    The three planted transitions alone cannot tell a union from an
    intersection: `write_ohdpi` moves both eyes together for anything built
    from `recipe.eye_fixations`, so every planted event is synchronised in
    both eyes and a union of `left`/`right` would satisfy the overlap
    assertion just as well as an intersection. `_inject_right_eye_only_step`
    is what actually discriminates: RIGHT alone has a fourth event
    (`_PHANTOM_ONSET_S`) that LEFT never sees, so this test also asserts
    directly that the phantom event's OWN span is present in `right` and
    absent from both `left` and `conjunction` -- not only that every
    conjunction span happens to overlap something in `left`.
    """
    from wl_xpreproc.schema import detect

    session_key, _report, _ = stepped_session

    def saccade_spans(trace):
        return [
            (r["run_start"], r["run_stop"])
            for r in (
                detect.EyeDetection.Run
                & {**session_key, "trace": trace, **_detector("engbert_kliegl")}
            ).to_dicts()
            if r["label"] in ("saccade", "microsaccade")
        ]

    both = saccade_spans("conjunction")
    left = saccade_spans("left")
    right = saccade_spans("right")
    assert both
    for start, stop in both:
        assert any(ls < stop and start < lstop for ls, lstop in left)

    # The phantom event: present in `right` alone. `_first_row_at` rather
    # than `(onset + 0.6) * 500.0` spelled out, so this row and the row
    # `_inject_right_eye_only_step` actually wrote come from one place.
    phantom_row = _first_row_at(_PHANTOM_ONSET_S)
    assert any(rs < phantom_row + _PHANTOM_N_SUBSTEPS and phantom_row < rstop for rs, rstop in right)
    assert not any(ls < phantom_row + _PHANTOM_N_SUBSTEPS and phantom_row < lstop for ls, lstop in left)
    assert not any(
        cs < phantom_row + _PHANTOM_N_SUBSTEPS and phantom_row < cstop for cs, cstop in both
    )


def test_engbert_kliegl_conjunction_rows_are_unchanged(stepped_session):
    """Design spec section 4's bar ("Engbert-Kliegl, Otero-Millan and U'n'Eye
    produce byte-identical conjunction rows... This is a test, not an
    expectation"). Engbert-Kliegl emits ONE kind (saccadic), so
    `_conjunction_runs`' grouping partitions it into a single group and the
    loop that group runs through is `_overlapping`'s own loop -- wiring
    `make()` to the grouped entry point must not move the three events this
    fixture plants.

    **Pinned against a capture taken at the pre-wiring commit (`6bc3704`,
    the parent this task's wiring change landed on), not recomputed from the
    code under test.** A recomputation would move right along with a
    regression it exists to catch. The three tuples below were produced by
    running the identical query below, unmodified, against a `git worktree`
    checked out at `6bc3704`, and cross-checked against an identical capture
    at this task's own commit before it was ever compared to these literals
    -- both are recorded in the Task 4 fix-round report rather than trusted
    from a single run. Re-derive them the same way against any future commit
    under suspicion rather than trusting these forever.

    **Exact boundaries and labels, not only a count.** A prior version of
    this test asserted `len(events) == 3` plus a label superset that
    Engbert-Kliegl's own declared vocabulary (`{saccade, microsaccade}`)
    already guarantees on its own -- `registry.Detector.detect` refuses
    `pso`/`pursuit`/`drift` from this detector before a row is ever stored,
    so that check could barely fail. A boundary shift of a few samples, or a
    swapped saccade/microsaccade verdict, would have left the count at three
    and passed unnoticed (fix-round review finding, Task 4). This version
    pins `run_start`, `run_stop` and `label` for all three events instead.

    **Still not the fully exhaustive check.** `amplitude_deg`,
    `peak_velocity_deg_s`, `reliability`, the master row's own
    `n_saccades`/`n_microsaccades`, and every OTHER detector, are not pinned
    here -- that exhaustive byte-identical comparison is what
    `test_the_run_count_measured_against_the_reference_recording` is for,
    and it is skipped by default (it requires `WLXPP_OHDPI_REFERENCE` to
    point at a real recording -- see that test's own skip message). What
    this test proves, every default run, is exact timing and labelling for
    the one fixture in this suite built to plant known transitions."""
    from wl_xpreproc.schema import detect

    session_key, _report, _ = stepped_session

    rows = (
        detect.EyeDetection.Run
        & {**session_key, "trace": "conjunction", **_detector("engbert_kliegl")}
    ).to_dicts(order_by="run_index")
    events = [
        (r["run_start"], r["run_stop"], r["label"])
        for r in rows
        if r["label"] in ("saccade", "microsaccade")
    ]

    # Captured 2026-09-05 at 6bc3704 (immediately before `make()` was wired
    # to `_conjunction_runs`) via this identical query run against a
    # throwaway `git worktree` checkout, then confirmed identical against
    # the same query at this task's own commit -- see the Task 4 fix-round
    # report for both captures and the exact commands.
    assert events == [
        (6800, 6816, "saccade"),
        (7250, 7258, "microsaccade"),
        (7749, 7767, "saccade"),
    ]
    # No `pso`, `pursuit` or `drift` run can exist for a detector that emits
    # none of the three -- the shape rule cuts both ways. Weaker than the
    # pin above (see the docstring), kept as a cheap second signal.
    assert {r["label"] for r in rows} <= {
        "saccade", "microsaccade", "fixation", "blink", "invalid"
    }


def test_a_sub_floor_binocular_overlap_is_no_conjunction_event(near_miss_session):
    """Finding H3's floor, asserted where `EyeDetection.make()` actually
    applies it -- on a stored row, through `daemon.run_once()`.

    **The rule was covered; `make()`'s USE of it was not** (fix round,
    reviewer finding 1). `test_the_conjunction_inherits_the_detectors_own_
    minimum_duration` pins `_overlapping`'s floor and `test_a_detector_
    declaring_no_minimum_duration_gets_the_weakest_honest_floor` pins
    `_min_duration_samples`, but both HAND `_overlapping` a floor
    themselves, and so does the gated `test_the_run_count_measured_against_
    the_reference_recording`. None of them can see `make()` passing the
    wrong one: replacing `_min_duration_samples(detector_params)` with a
    literal `1` at that call site passed the entire suite, reference
    recording included.

    `near_miss_session` plants the one geometry that separates the two
    floors: a real event in each eye, overlapping by fewer samples than
    either eye's own detector would have accepted. At the detector's real
    floor that intersection is not an event; at a floor of 1 it is stored as
    one -- carrying, per `_overlapping`'s own docstring, an amplitude near
    zero beside a peak velocity of hundreds of degrees per second, which is
    the pair design spec section 6.5 fits a main sequence from.
    """
    from wl_xpreproc.eye.detect.engbert_kliegl import DEFAULT_EK_PARAMS
    from wl_xpreproc.schema import detect

    session_key, _report = near_miss_session
    floor = DEFAULT_EK_PARAMS.min_duration_samples

    def event_spans(trace):
        return [
            (r["run_start"], r["run_stop"])
            for r in (
                detect.EyeDetection.Run
                & {**session_key, "trace": trace, **_detector("engbert_kliegl")}
            ).to_dicts(order_by="run_index")
            if r["label"] in ("saccade", "microsaccade")
        ]

    def touching(spans, start, stop):
        return [(s, t) for s, t in spans if s < stop and start < t]

    left_row = _first_row_at(_NEAR_MISS_ONSET_S)
    right_row = left_row + _NEAR_MISS_SHIFT_SAMPLES
    (left_event,) = touching(event_spans("left"), left_row, left_row + _NEAR_MISS_N_SUBSTEPS)
    (right_event,) = touching(event_spans("right"), right_row, right_row + _NEAR_MISS_N_SUBSTEPS)

    # The fixture saying what it claims, and the assertion below not being
    # vacuous: both eyes really do detect an event here, and the two really
    # do overlap -- by fewer samples than the floor. A detector change that
    # moved this out of range must retune `_NEAR_MISS_SHIFT_SAMPLES` (see
    # its own comment for the arithmetic), never widen this range: an
    # overlap of 0 would make the conjunction empty here for the wrong
    # reason, and one at or above the floor for no reason at all.
    overlap = min(left_event[1], right_event[1]) - max(left_event[0], right_event[0])
    assert 1 <= overlap < floor, (
        f"the near-miss pair overlaps by {overlap} samples, outside the [1, {floor}) "
        f"range this fixture exists to plant -- left {left_event}, right {right_event}"
    )

    intruders = touching(
        event_spans("conjunction"), left_row, right_row + _NEAR_MISS_N_SUBSTEPS
    )
    assert not intruders, (
        f"a {overlap}-sample binocular overlap was stored as conjunction event(s) "
        f"{intruders}, though the detector's own floor is {floor} samples"
    )

    # And the three planted transitions are still there, so the assertion
    # above is not passing because this session's conjunction is empty.
    assert len(event_spans("conjunction")) == 3


def _assert_reason_echoes_validity(session_key, trace, eye):
    """`EyeDetection`'s refused `trace` row must carry `EyeValidity`'s OWN
    `eye` row's own reason -- fetched per eye, never picked arbitrarily from
    a query spanning both (the exact shape of the original defect, fix
    round reviewer finding 1)."""
    from wl_xpreproc.schema import detect

    validity_reason = (detect.EyeValidity & {**session_key, "eye": eye}).fetch1("reason")
    # A refusal comes from the CALIBRATION, not from any detector, so every
    # registered detector's row for this trace must carry it -- a refusal that
    # reached only one detector's rows would leave the others claiming a
    # computed result for a session that has no gaze.
    rows = []
    for name in _detector_names():
        row = (detect.EyeDetection & {**session_key, "trace": trace, **_detector(name)}).fetch1()
        assert row["status"] == "refused", name
        assert row["reason"] == validity_reason, name
        assert row["n_samples"] is None, name
        rows.append(row)
    return rows[0]


def test_a_refused_left_eye_leaves_the_right_eye_computed(left_refused_session):
    """Fix round, reviewer finding 1, row 2 of the required table: `left`
    refused (with ITS OWN `EyeValidity` reason, not `right`'s), `right`
    still the genuine computed trace with its three planted events intact,
    and `conjunction` refused too -- but never silently wearing `left`'s
    reason verbatim.

    Mutation check (required by the brief): restoring the session-wide
    `refused = EyeValidity & validity_key & 'status = "refused"'` gate
    makes this test fail, because it refuses `right` too -- confirmed by
    hand against the actual reverted code before this file was committed;
    see this task's own fix report for the pasted failure.
    """
    from wl_xpreproc.schema import detect

    session_key, report, onsets = left_refused_session
    assert not any(
        "EyeValidity" in message or "EyeDetection" in message for message in report["errors"]
    )

    left_row = _assert_reason_echoes_validity(session_key, "left", "left")

    right_status = (detect.EyeValidity & {**session_key, "eye": "right"}).fetch1("status")
    assert right_status == "computed"
    right_row = (
        detect.EyeDetection & {**session_key, "trace": "right", **_detector("engbert_kliegl")}
    ).fetch1()
    assert right_row["status"] == "computed"
    right_runs = (
        detect.EyeDetection.Run
        & {**session_key, "trace": "right", **_detector("engbert_kliegl")}
    ).to_dicts(order_by="run_index")
    right_onsets = [r["run_start"] for r in right_runs if r["label"] in ("saccade", "microsaccade")]
    assert len(right_onsets) == len(onsets) == 3
    for got, want in zip(right_onsets, onsets, strict=True):
        assert abs(got - want) <= 5

    conjunction_row = (
        detect.EyeDetection
        & {**session_key, "trace": "conjunction", **_detector("engbert_kliegl")}
    ).fetch1()
    assert conjunction_row["status"] == "refused"
    assert conjunction_row["reason"]
    assert conjunction_row["reason"] != left_row["reason"]


def test_a_refused_right_eye_leaves_the_left_eye_computed(right_refused_session):
    """The mirror of the test above -- Finding 1's own row 3 (`computed |
    refused`). Required alongside the LEFT direction because a fix that
    hardcodes an eye (e.g. always trusting `left`, the same shortcut
    `_insert_trace`'s own conjunction measurement takes deliberately and
    states in its own comment) passes one direction and fails the other."""
    from wl_xpreproc.schema import detect

    session_key, report, onsets = right_refused_session
    assert not any(
        "EyeValidity" in message or "EyeDetection" in message for message in report["errors"]
    )

    right_row = _assert_reason_echoes_validity(session_key, "right", "right")

    left_status = (detect.EyeValidity & {**session_key, "eye": "left"}).fetch1("status")
    assert left_status == "computed"
    left_row = (
        detect.EyeDetection & {**session_key, "trace": "left", **_detector("engbert_kliegl")}
    ).fetch1()
    assert left_row["status"] == "computed"
    left_runs = (
        detect.EyeDetection.Run
        & {**session_key, "trace": "left", **_detector("engbert_kliegl")}
    ).to_dicts(order_by="run_index")
    left_onsets = [r["run_start"] for r in left_runs if r["label"] in ("saccade", "microsaccade")]
    assert len(left_onsets) == len(onsets) == 3
    for got, want in zip(left_onsets, onsets, strict=True):
        assert abs(got - want) <= 5

    conjunction_row = (
        detect.EyeDetection
        & {**session_key, "trace": "conjunction", **_detector("engbert_kliegl")}
    ).fetch1()
    assert conjunction_row["status"] == "refused"
    assert conjunction_row["reason"]
    assert conjunction_row["reason"] != right_row["reason"]


def test_a_session_with_no_calibration_is_refused_with_a_reason(uncalibrated_session):
    """Detection reads gaze as a computation, so no calibration means no
    gaze. A refused row with a stated reason, never an error and never an
    empty success.

    `conjunction`'s own reason is checked only for PRESENCE here, not for
    the word "calibration": fix round (reviewer finding 1) gives it its own
    wording -- "conjunction needs both eyes' ... spans", naming that a
    conjunction needs both eyes rather than repeating either eye's
    calibration-flavoured reason verbatim (`test_both_eyes_refused_each_
    trace_carries_its_own_eyes_reason`, below, checks that wording and its
    provenance directly)."""
    from wl_xpreproc.schema import detect

    session_key, report = uncalibrated_session
    assert not any(
        "EyeValidity" in message or "EyeDetection" in message for message in report["errors"]
    )

    rows = (detect.EyeDetection & session_key).to_dicts()

    assert rows
    for row in rows:
        assert row["status"] == "refused"
        assert row["reason"]
        if row["trace"] in ("left", "right"):
            assert "calibration" in row["reason"]
        assert row["n_samples"] is None


def test_both_eyes_refused_each_trace_carries_its_own_eyes_reason(uncalibrated_session):
    """Fix round, reviewer finding 1, row 4 of the required table: both
    eyes refused, `left`'s trace carrying `left`'s own `EyeValidity` reason
    and `right`'s carrying `right`'s -- each fetched per eye via
    `_assert_reason_echoes_validity`, not read off one shared, unordered
    `EyeValidity & 'status = "refused"'` query the way the original defect
    did. `conjunction` is refused too, with its own reason stated (never
    left blank, and never simply equal to either eye's)."""
    from wl_xpreproc.schema import detect

    session_key, _report = uncalibrated_session

    _assert_reason_echoes_validity(session_key, "left", "left")
    _assert_reason_echoes_validity(session_key, "right", "right")

    conjunction_row = (
        detect.EyeDetection
        & {**session_key, "trace": "conjunction", **_detector("engbert_kliegl")}
    ).fetch1()
    assert conjunction_row["status"] == "refused"
    assert conjunction_row["reason"]


def test_the_registered_paramsets_match_the_detector_registry(daemon_module):
    """The completeness claim, in the shape `EXTRACTORS` already uses. A
    detector with no paramset never runs; a paramset with no detector fails
    on the session that reaches it.

    Takes `daemon_module` (unused directly) rather than nothing, unlike this
    task's own brief: `register_default_paramsets()` writes real
    `paramset.ParamSet` rows, which needs an activated schema, and every
    other database-touching test in this project's suite depends on its own
    activation explicitly (`tests/schema/test_paramset.py`'s own `ps`
    fixture) rather than relying on test execution order to have activated
    one first -- the brief's own bare signature would pass only because
    THIS file's own earlier tests happen to activate one first, and fail run
    in isolation.
    """
    from wl_xpreproc.eye.detect.registry import DETECTORS
    from wl_xpreproc.schema import detect

    registered = detect.register_default_paramsets()
    assert set(registered) == set(DETECTORS)


def test_the_validity_mask_never_emits_a_real_fixation_label():
    """`EyeDetection.make()` reads the stored mask back, translating
    `FIXATION` -> `None` (available). That translation is unambiguous only
    because `validity_labels` itself never emits `Label.FIXATION` as a real
    verdict -- asserted directly here (Task 7 preflight finding 2) rather
    than relied on silently."""
    from wl_xpreproc.eye.detect.labels import Label
    from wl_xpreproc.eye.detect.validity import DEFAULT_VALIDITY_PARAMS, validity_labels
    from wl_xpreproc.eye.ohdpi import TrackerLoss

    n = 50
    rng = np.random.default_rng(0)
    gaze = rng.normal(0, 1, (n, 2))
    velocity_deg_s = rng.normal(0, 1, (n, 2))
    loss = TrackerLoss(blink=np.zeros(n, dtype=bool), feature_lost=np.zeros(n, dtype=bool),
                       unreadable=np.zeros(n, dtype=bool))
    loss.blink[10:15] = True  # a blink
    gaze[30:35, 0] = 100.0  # outside the region -> invalid

    labels = validity_labels(gaze, velocity_deg_s, loss, (), DEFAULT_VALIDITY_PARAMS, fs_hz=500.0).labels

    present = {label for label in labels if label is not None}
    assert Label.FIXATION not in present
    assert present <= {Label.BLINK, Label.INVALID}
    # Not vacuous: both real verdicts this fixture plants actually appear.
    assert Label.BLINK in present
    assert Label.INVALID in present


# Moved to `wl_xpreproc.schema.detect` alongside `_conjunction_runs`, its new
# production caller -- a second definition here would be exactly the "two
# definitions of one fact" `labels.py::LabelledInterval`'s own comment warns
# against. Still used bare below: the H3 duration-floor tests (unchanged) and
# the `_conjunction_runs` tests both call it without a local import, exactly
# as they did when it was defined in this module.
from wl_xpreproc.schema.detect import _always


def test_the_conjunction_inherits_the_detectors_own_minimum_duration():
    """Finding H3: `_overlapping` intersected the two eyes' spans with no
    duration floor of any kind, so the intersection of two 6-sample
    Engbert-Kliegl events overlapping by ONE sample was stored as a 1-sample
    event. `measure`'s `gaze_deg[stop - 1] - gaze_deg[start]` is identically
    zero for such a span, so `classify` labelled it a 0.0-degree
    `microsaccade` carrying a peak velocity of up to 864 deg/s -- and design
    spec section 6.5 fits the main sequence from exactly those two columns.

    Measured on the reference recording through the real `_overlapping`
    before the fix: 4,952 conjunction spans, 402 of them (8.1%) below the
    6-sample floor, 44 exactly one sample. The boundary cases below are the
    two the ruling names -- fewer than the floor yields nothing, exactly the
    floor yields the intersection -- so the 2-to-5-sample spans a
    `stop - start == 1` special case in `measure` would have missed are
    covered too, not only the most visible ones.
    """
    from wl_xpreproc.eye.detect.engbert_kliegl import DEFAULT_EK_PARAMS
    from wl_xpreproc.eye.detect.labels import Label, Run
    from wl_xpreproc.schema.detect import _min_duration_samples, _overlapping

    floor = DEFAULT_EK_PARAMS.min_duration_samples
    # Read off the detector's own defaults, then pinned: the arithmetic below
    # is written against a floor of 6 and would be silently vacuous at 1.
    assert floor == 6
    assert _min_duration_samples(DEFAULT_EK_PARAMS, 500.0) == floor

    def sacc(start, stop):
        return Run(start, stop, Label.SACCADE)

    saccade = _always(Label.SACCADE)
    # Both eyes' own events comfortably clear the floor (10 and 21 samples);
    # only their OVERLAP is short. This is the shape that manufactured the 44.
    assert _overlapping([sacc(100, 110)], [sacc(109, 130)], floor, saccade) == []
    # One sample short of the floor: still nothing. This is the shape a
    # `stop - start == 1` guard inside `measure` would have let through.
    assert _overlapping([sacc(100, 110)], [sacc(110 - (floor - 1), 130)], floor, saccade) == []
    # Exactly the floor: a real event, and it is the intersection itself.
    assert _overlapping([sacc(100, 110)], [sacc(110 - floor, 130)], floor, saccade) == [
        sacc(110 - floor, 110)
    ]
    # Comfortably over it, unchanged by the filter.
    assert _overlapping([sacc(100, 130)], [sacc(105, 140)], floor, saccade) == [sacc(105, 130)]


def test_a_detector_declaring_no_minimum_duration_gets_two_samples():
    """Stage 2's six other detectors (design spec section 3.1) each bring
    their own params dataclass, and `min_duration_samples` is a field of
    `EngbertKlieglParams` rather than part of `registry.Detector.run`'s
    contract -- so `_min_duration_samples` must answer for a params object
    that has no such field.

    1, not 0 and not 6: such a detector would itself have accepted a
    one-sample run, so the rule the fix enforces ("never shorter than either
    eye's own detector would have accepted") admits one here too. It is also
    the weakest value that keeps `measure`'s own `stop > start` precondition
    true, which is why `_overlapping` floors at 1 rather than trusting the
    number it is handed.

    *Since the requester's decision of 2026-09-28 the answer is 2, not 1:
    no detector's two-eye event may be a single sample, whose amplitude is
    0.0 deg by construction. The paragraph above was true when written;
    `_overlapping`'s own floor of 1, below, is unchanged.*
    """
    from dataclasses import dataclass

    from wl_xpreproc.eye.detect.labels import Label, Run
    from wl_xpreproc.schema.detect import _min_duration_samples, _overlapping

    @dataclass(frozen=True, slots=True)
    class _NoFloorParams:
        threshold_deg_s: float

    assert _min_duration_samples(_NoFloorParams(threshold_deg_s=30.0), 500.0) == 2

    def sacc(start, stop):
        return Run(start, stop, Label.SACCADE)

    saccade = _always(Label.SACCADE)
    # A floor of 1 is not "no filter": it is exactly the `stop > start` test
    # this fix replaced, so abutting spans still yield nothing.
    assert _overlapping([sacc(0, 10)], [sacc(10, 20)], 1, saccade) == []
    assert _overlapping([sacc(0, 10)], [sacc(9, 20)], 1, saccade) == [sacc(9, 10)]
    # And a paramset naming 0 cannot weaken it into a span `measure` refuses.
    assert _overlapping([sacc(0, 10)], [sacc(10, 20)], 0, saccade) == []


@pytest.mark.parametrize("detector_name, floor", [
    ("engbert_kliegl", 6), ("otero_millan", 2), ("nystrom_holmqvist", 5),
    ("remodnav", 5), ("nslr", 2), ("bmd", 2), ("uneye", 3),
])
def test_each_detectors_two_eye_floor_is_its_own_minimum_and_never_one_sample(detector_name, floor):
    """The requester's decision of 2026-09-28: a two-eye event is at least
    as long as the detector's own declared minimum -- Engbert-Kliegl's 6
    samples, Nystrom-Holmqvist's and REMoDNaV's 10 ms -- and never a single
    sample, for any detector. At the rig's 498.55 Hz 10 ms is 5 samples.
    Before it, only Engbert-Kliegl's minimum was read, and the other five
    detectors' two-eye events could be one sample long, at 0.0 deg."""
    from wl_xpreproc.eye.detect.registry import get_detector
    from wl_xpreproc.schema.detect import _eye_detection_params, _min_duration_samples, _params_for

    detector = get_detector(detector_name)
    assert _min_duration_samples(_params_for(detector, _eye_detection_params(detector)), 498.55) == floor


@pytest.mark.parametrize("fs_hz", [250.0, 498.55, 1000.0, 2000.0])
def test_a_millisecond_minimum_is_counted_in_samples_as_the_detector_counts_it(fs_hz):
    """REMoDNaV turns its 10 ms minimum saccade into samples with its own
    `_Samples.at`; the two-eye floor counts it the same way, so the
    conjunction never admits an event its own eyes' detector would not.
    Still never below 2 samples (at 250 Hz, 10 ms rounds to 2)."""
    from wl_xpreproc.eye.detect.remodnav import DEFAULT_REMODNAV_PARAMS, _Samples
    from wl_xpreproc.schema.detect import _min_duration_samples

    own = _Samples.at(DEFAULT_REMODNAV_PARAMS, fs_hz).min_saccade
    assert _min_duration_samples(DEFAULT_REMODNAV_PARAMS, fs_hz) == max(own, 2)


def test_a_left_fixation_never_crosses_a_right_saccade():
    """THE defect this change exists to fix. `_overlapping` intersects on
    time alone and never reads a label -- correct only while every emitted
    label is the same kind of thing, which is true of the two registered
    detectors and false for all four blocked ones.

    Three of the four emit `fixation`, which TILES the recording, so a left
    fixation would have crossed a right saccade and been kept as a binocular
    event. No stage-1 or stage-2A test could reach this: finding it needs a
    detector that emits more than one kind, and neither stage has one."""
    from wl_xpreproc.eye.detect.labels import Label, Run
    from wl_xpreproc.schema.detect import _conjunction_runs

    left = [Run(0, 1000, Label.FIXATION)]
    right = [Run(400, 460, Label.SACCADE)]
    assert _conjunction_runs(left, right, 6, _always(Label.SACCADE)) == []


def test_a_binocular_glissade_survives_as_pso():
    """The shape rule. Both eyes called it `pso`; the conjunction says `pso`,
    not `saccade` and not nothing."""
    from wl_xpreproc.eye.detect.labels import Label, Run
    from wl_xpreproc.schema.detect import _conjunction_runs

    left = [Run(100, 130, Label.SACCADE), Run(130, 160, Label.PSO)]
    right = [Run(105, 135, Label.SACCADE), Run(135, 165, Label.PSO)]
    runs = _conjunction_runs(left, right, 6, _always(Label.SACCADE))

    assert runs == [Run(105, 130, Label.SACCADE), Run(135, 160, Label.PSO)]


def test_kinds_that_disagree_produce_no_conjunction_run_of_either():
    """Agreement on kind is what supplies the label, so disagreement supplies
    nothing. This is NOT the arbitration stage 1 removed: that rule RANKED
    the two eyes' labels through `PRECEDENCE`; this requires agreement and
    ranks nothing."""
    from wl_xpreproc.eye.detect.labels import Label, Run
    from wl_xpreproc.schema.detect import _conjunction_runs

    left = [Run(100, 160, Label.SACCADE)]
    right = [Run(100, 160, Label.PSO)]
    assert _conjunction_runs(left, right, 6, _always(Label.SACCADE)) == []


def test_the_amplitude_split_is_one_kind_not_two():
    """Design spec section 1: `saccade` and `microsaccade` are "a split, not a
    ranking". A left saccade meeting a right microsaccade is two eyes
    agreeing that an event happened and differing only about its size -- which
    the conjunction settles by measuring its OWN amplitude, exactly as stage 1
    did. Dropping this pair would be a behaviour change for the two shipped
    detectors."""
    from wl_xpreproc.eye.detect.labels import Label, Run
    from wl_xpreproc.schema.detect import _conjunction_runs

    left = [Run(100, 160, Label.SACCADE)]
    right = [Run(100, 160, Label.MICROSACCADE)]
    runs = _conjunction_runs(left, right, 6, _always(Label.MICROSACCADE))

    assert runs == [Run(100, 160, Label.MICROSACCADE)]


def test_spans_of_different_kinds_never_overlap():
    """Load-bearing for `_insert_trace`, which paints intervals onto one
    array and lets a later interval overwrite an earlier one. Two kinds'
    spans cannot overlap because each is a subset of a left run of its own
    kind, and one eye's runs are disjoint by construction -- but that is an
    argument, and the equality below is what makes it a fact.

    **The equality is what carries this test, not the loop.** Grouped, this
    fixture's three kinds intersect to exactly the three runs asserted
    below. Skip the grouping -- call `_overlapping` directly over all three
    kinds at once, the regression this test exists to catch -- and its own
    touching-span coalescing, which never reads a label, merges every
    overlap into ONE run, `Run(10, 140, ...)`. A single run makes
    `zip(runs, runs[1:])` iterate zero times, so the loop below would have
    passed on that broken result without ever executing. It stays anyway,
    now that the equality above it has already proved there are three runs
    to check."""
    from wl_xpreproc.eye.detect.labels import Label, Run
    from wl_xpreproc.schema.detect import _conjunction_runs

    left = [Run(0, 50, Label.SACCADE), Run(50, 100, Label.PSO),
            Run(100, 150, Label.PURSUIT)]
    right = [Run(10, 60, Label.SACCADE), Run(45, 110, Label.PSO),
             Run(90, 140, Label.PURSUIT)]
    runs = sorted(_conjunction_runs(left, right, 1, _always(Label.SACCADE)),
                  key=lambda run: run.start)

    assert runs == [
        Run(10, 50, Label.SACCADE),
        Run(50, 100, Label.PSO),
        Run(100, 140, Label.PURSUIT),
    ]
    for earlier, later in zip(runs, runs[1:]):
        assert earlier.stop <= later.start, f"{earlier} overlaps {later}"


def test_conjunction_runs_come_back_sorted_by_start():
    """Concatenating per-kind results would otherwise return them grouped by
    kind, which makes every assertion about them depend on dict ordering."""
    from wl_xpreproc.eye.detect.labels import Label, Run
    from wl_xpreproc.schema.detect import _conjunction_runs

    left = [Run(200, 260, Label.PSO), Run(0, 60, Label.SACCADE)]
    right = [Run(200, 260, Label.PSO), Run(0, 60, Label.SACCADE)]
    runs = _conjunction_runs(left, right, 6, _always(Label.SACCADE))

    assert [run.start for run in runs] == [0, 200]


@dataclasses.dataclass(frozen=True, slots=True)
class _AmplitudeBlindParams:
    """Stand-in for a detector with no amplitude-derived labels -- U'n'Eye
    emits `saccade` alone (design spec section 3.1), so no amplitude cut tells
    it anything and it declares no `microsaccade_max_deg` field.

    **Otero-Millan was this example until 2026-09-01.** Reading its reference
    corrected its vocabulary to the full `saccade / microsaccade` split, so it
    DOES declare that field -- see `otero_millan.OteroMillanParams`. A
    stand-in is still the right shape here even though a real example now
    exists: `NystromHolmqvistParams` is exactly this shape too (its saccadic
    slice is `{saccade}` alone, so it declares no `microsaccade_max_deg`
    field either -- `nystrom_holmqvist.py`), but a purpose-built, minimal
    dataclass keeps this test about the filtering rule itself, not about
    twelve fields of `NystromHolmqvistParams` that have nothing to do with
    it.

    Module level, not inside the test that uses it: this file starts
    `from __future__ import annotations`, so `_params_for`'s own
    `typing.get_type_hints` call resolves the stub detector's `params`
    annotation against the module's globals (a class defined inside a
    function body is not there, and the lookup raises `NameError`).
    """

    threshold_deg_s: float


def _amplitude_blind_detect(
    gaze_deg, velocity_deg_s, available, params: _AmplitudeBlindParams
) -> list:
    return []


def test_the_shared_amplitude_cut_reaches_otero_millan_through_the_paramset():
    """`_params_for` hands a detector exactly the paramset keys its own
    dataclass names. Otero-Millan declares `microsaccade_max_deg` because its
    vocabulary IS the amplitude split (design spec section 3.1 as corrected
    2026-09-01), so the shared cut must actually arrive there -- and a paramset
    that moved it must move that detector's labels with it.

    Lives here rather than in `tests/eye/detect/test_otero_millan.py` because
    `_params_for` is schema-layer code: no other test under `tests/eye/`
    imports `wl_xpreproc.schema`, and one that did would make that tier require
    DataJoint, which the 3.13 cross-check environment does not install.
    """
    from wl_xpreproc.eye.detect.otero_millan import OteroMillanParams
    from wl_xpreproc.eye.detect.registry import get_detector
    from wl_xpreproc.schema.detect import _params_for

    raw = {
        "detector": "otero_millan",
        "min_cluster_displacement_deg": 0.2,
        "max_clusters": 4,
        "min_isi_samples": 10,
        "microsaccade_max_deg": 3.0,
    }

    built = _params_for(get_detector("otero_millan"), raw)

    assert isinstance(built, OteroMillanParams)
    assert built.microsaccade_max_deg == 3.0
    assert not hasattr(built, "detector")


def test_params_for_drops_keys_the_detector_does_not_declare():
    """A real paramset is a SHARED vocabulary: a `detector` selector no
    detector's dataclass declares, each detector's own parameters, and
    subsystem-wide keys some detectors consume and others cannot. `_params_
    for` filters to exactly the dataclass's own field names rather than
    naming keys to drop, so a detector never has to know what else the
    paramset carries."""
    from dataclasses import asdict

    from wl_xpreproc.eye.detect.engbert_kliegl import DEFAULT_EK_PARAMS, EngbertKlieglParams
    from wl_xpreproc.eye.detect.registry import get_detector
    from wl_xpreproc.schema.detect import _params_for

    raw = {
        "detector": "engbert_kliegl",
        # A key no dataclass in this subsystem declares, standing in for
        # whatever the shared vocabulary grows next.
        "pso_refractory_samples": 12,
        **asdict(DEFAULT_EK_PARAMS),
    }
    built = _params_for(get_detector("engbert_kliegl"), raw)

    assert isinstance(built, EngbertKlieglParams)
    assert built == DEFAULT_EK_PARAMS


def test_a_shared_paramset_key_reaches_the_detector_that_declares_it():
    """`microsaccade_max_deg` is not any one detector's parameter -- it is
    registered once at the top of the shared `eye_detection` paramset, so
    every detector that splits by amplitude splits at the same place. It
    reaches Engbert-Kliegl because `EngbertKlieglParams` DECLARES a field of
    that name, which is the detector stating that it consumes the shared key.

    The value must come from the PARAMSET, not from the dataclass default: a
    non-default threshold below, so `_params_for` falling back to
    `MICROSACCADE_MAX_DEG` -- or dropping the key, as it did before this
    contract was finished -- fails rather than passing by coincidence.
    """
    from dataclasses import asdict

    from wl_xpreproc.eye.detect.engbert_kliegl import DEFAULT_EK_PARAMS
    from wl_xpreproc.eye.detect.measure import MICROSACCADE_MAX_DEG
    from wl_xpreproc.eye.detect.registry import get_detector
    from wl_xpreproc.schema.detect import _params_for

    revised = 0.25
    assert revised != MICROSACCADE_MAX_DEG
    raw = {"detector": "engbert_kliegl", **asdict(DEFAULT_EK_PARAMS)}
    raw["microsaccade_max_deg"] = revised

    built = _params_for(get_detector("engbert_kliegl"), raw)

    assert built.microsaccade_max_deg == revised


@dataclasses.dataclass(frozen=True, slots=True)
class _NoParams:
    """What a detector with no tunable parameters declares.
    `registry.Detector.defaults` is required rather than defaulting to `{}` --
    registry.py's own comment says why a silent empty default would be the
    same class of quiet failure one layer down -- so a stub still says it has
    none, rather than being allowed to omit the question."""


def test_a_detector_with_no_amplitude_labels_is_not_handed_the_threshold():
    """Design spec section 3.1: U'n'Eye emits `saccade` alone, so there is no
    amplitude split for a threshold to place and no field for it to arrive
    in. (Otero-Millan is not this example -- corrected 2026-09-01, it
    declares the full `saccade / microsaccade` split and DOES declare the
    field, matching `registry.DETECTORS["otero_millan"]`.) The same filter
    that DELIVERS the shared key to a detector that declares it must
    withhold it from one that does not -- otherwise every future detector is
    forced to accept a parameter it cannot use, and
    `TypeError: unexpected keyword argument` is what a real paramset would
    hand the first session that reached it."""
    from wl_xpreproc.eye.detect.labels import Label
    from wl_xpreproc.eye.detect.registry import Detector
    from wl_xpreproc.schema.detect import _params_for

    blind = Detector(
        name="amplitude_blind",
        vocabulary=frozenset({Label.MICROSACCADE}),
        run=_amplitude_blind_detect,
        defaults=_NoParams(),
    )
    raw = {
        "detector": "amplitude_blind",
        "microsaccade_max_deg": 1.0,
        "threshold_deg_s": 30.0,
    }

    built = _params_for(blind, raw)

    assert built == _AmplitudeBlindParams(threshold_deg_s=30.0)
    assert not hasattr(built, "microsaccade_max_deg")


def test_the_shared_threshold_is_registered_once_and_no_detector_shadows_it(monkeypatch):
    """`register_default_paramsets` merges each detector's own defaults and
    the shared `microsaccade_max_deg` into one dict. Because a detector that
    consumes the shared key declares a field of that name (`_params_for`
    explains why that is how a shared key reaches a detector at all), `asdict`
    of its defaults carries a value of its own -- and merged in the wrong
    order that value would win, letting each detector quietly pick the
    amplitude cut its own rows are split at.

    Run through the REAL `register_default_paramsets`, with `paramset.
    register` captured rather than reaching a database and with this
    detector's own default moved off the shared value. Rebuilding the same
    merge here and asserting on it would be a copy of the code under test:
    the merge order is the whole subject, so a test that performs it itself
    cannot fail when production's order changes -- and the two values are
    equal in reality, so the ordering is load-bearing without being visible
    in any stored row.
    """
    from dataclasses import replace

    from wl_xpreproc.eye.detect import engbert_kliegl, otero_millan
    from wl_xpreproc.eye.detect.measure import MICROSACCADE_MAX_DEG
    from wl_xpreproc.schema import detect as detect_schema, paramset

    captured: dict[str, list[dict]] = {}

    def _capture(paramset_type, params):
        captured.setdefault(paramset_type, []).append(params)
        return 0

    monkeypatch.setattr(paramset, "register", _capture)
    monkeypatch.setattr(
        engbert_kliegl,
        "DEFAULT_EK_PARAMS",
        replace(engbert_kliegl.DEFAULT_EK_PARAMS, microsaccade_max_deg=99.0),
    )
    # **Both detectors moved off the shared value, because there are now two
    # that declare it.** Moving one alone would leave the other's own default
    # equal to the shared one, and its paramset would satisfy the assertion
    # below no matter which order the merge ran in.
    monkeypatch.setattr(
        otero_millan,
        "DEFAULT_OM_PARAMS",
        replace(otero_millan.DEFAULT_OM_PARAMS, microsaccade_max_deg=98.0),
    )

    detect_schema.register_default_paramsets()

    registered = {row["detector"]: row for row in captured["eye_detection"]}
    assert set(registered) == set(_detector_names())
    for name, row in registered.items():
        assert row["microsaccade_max_deg"] == MICROSACCADE_MAX_DEG, name
    # Not vacuous: each detector's own default really is another value, so the
    # assertions above decide between live candidates rather than comparing
    # the shared value with itself.
    assert engbert_kliegl.DEFAULT_EK_PARAMS.microsaccade_max_deg == 99.0
    assert otero_millan.DEFAULT_OM_PARAMS.microsaccade_max_deg == 98.0
    # Each detector's OWN parameters still arrive -- the ordering must not
    # drop them on its way to protecting the shared key.
    assert registered["engbert_kliegl"]["lambda_"] == (
        engbert_kliegl.DEFAULT_EK_PARAMS.lambda_
    )
    assert registered["otero_millan"]["min_cluster_displacement_deg"] == (
        otero_millan.DEFAULT_OM_PARAMS.min_cluster_displacement_deg
    )


class _CapturedInserts:
    """Enough of an `EyeDetection` for `_insert_trace` to run against without
    a database: it touches `self.insert1` and `self.Run.insert` and nothing
    else. Borrowing the real unbound method (rather than reimplementing it)
    is what makes the test below a test of production code."""

    def __init__(self):
        self.master: list[dict] = []
        self.rows: list[dict] = []
        outer = self

        class _Part:
            @staticmethod
            def insert(rows, chunk_size=None):
                # `chunk_size` batches the statement (spec amendment 8); the rows are the rows.
                outer.rows.extend(rows)

        self.Run = _Part

    def insert1(self, row):
        self.master.append(row)


def _run_insert_trace(intervals, n_samples=200, fs_hz=500.0, *, detector_name="engbert_kliegl",
                      trace="left", gaze=None, v=None, offered=None, kept=None, eyes=None, geometry=PER_AXIS):
    """`EyeDetection._insert_trace` over a ramp and a fully-available mask
    unless given others, as `detector_name` at its default params, in
    `geometry`, returning `(master_row, run_rows)`."""
    from wl_xpreproc.eye.detect.registry import get_detector
    from wl_xpreproc.schema import detect as detect_schema

    if gaze is None:
        gaze = np.zeros((n_samples, 2))
        gaze[:, 0] = np.linspace(0.0, 4.0, n_samples)  # a real, measurable ramp
    if v is None:
        v = np.zeros((n_samples, 2))
        v[:, 0] = 100.0
    if offered is None:
        offered = np.full(n_samples, None, dtype=object)
    detector = get_detector(detector_name)

    sink = _CapturedInserts()
    detect_schema.EyeDetection._insert_trace(
        sink, {"subject": "s"}, trace, gaze, v, offered, intervals, fs_hz,
        detector, detector.defaults, kept=kept, eyes=eyes, geometry=geometry,
    )
    (master,) = sink.master
    return master, sink.rows


def test_insert_trace_stores_the_label_each_interval_carries():
    """The stage-2 blocker this whole contract exists to remove, asserted
    directly: `_insert_trace` used to call `classify` on every span, which can
    only answer `saccade` or `microsaccade`, so a detector declaring
    `{saccade, pso, fixation}` would have had everything it found relabelled
    by amplitude.

    A `pso` interval is what makes this test fail against the old code and
    impossible to satisfy by re-classifying: no amplitude threshold produces
    `pso`, and design spec section 3.1 gives four of the seven planned
    detectors vocabularies that include it. Without an interval carrying a
    label outside the amplitude split, reverting `_insert_trace` to
    `classify` is an EQUIVALENT mutation for the one detector shipped today,
    since `classify` over the detector's own span reproduces exactly the
    label the detector already assigned.
    """
    from wl_xpreproc.eye.detect.labels import Label, Run

    master, rows = _run_insert_trace(
        [Run(20, 40, Label.PSO), Run(60, 80, Label.MICROSACCADE), Run(100, 140, Label.SACCADE)]
    )

    stored = [row["label"] for row in rows if row["label"] != "fixation"]
    assert stored == ["pso", "microsaccade", "saccade"]
    # The counts are of the labels actually stored, not of intervals seen.
    assert master["n_saccades"] == 1
    assert master["n_microsaccades"] == 1


def test_insert_trace_measures_only_the_event_labels():
    """A `pso` run is not an event row: design spec section 5 gives
    `amplitude_deg`/`peak_velocity_deg_s` to "a run of a `saccade` or
    `microsaccade` label", and section 6.5 fits the main sequence from
    exactly those two columns. A `pso` carrying them would put lens ringing
    into that fit."""
    from wl_xpreproc.eye.detect.labels import Label, Run

    _master, rows = _run_insert_trace([Run(20, 40, Label.PSO), Run(60, 80, Label.SACCADE)])

    by_label = {row["label"]: row for row in rows}
    assert by_label["pso"]["amplitude_deg"] is None
    assert by_label["saccade"]["amplitude_deg"] is not None
    assert by_label["fixation"]["amplitude_deg"] is None


def _event_rows(rows):
    return {(row["run_start"], row["run_stop"]): row for row in rows
            if row["label"] in ("saccade", "microsaccade")}


def _hypot(displacement):
    return float(np.hypot(displacement[0], displacement[1]))


def _insert_trace_inputs(n_samples=200):
    """A trace for the `_insert_trace` rule tests: gaze moving differently on
    each axis, and a rising speed, so a run's peak is always its last
    sample. One 4 ms and one 40 ms saccade interval at 500 Hz."""
    from wl_xpreproc.eye.detect.labels import Label, Run

    gaze = _ramp_gaze(n_samples, 0.1)
    gaze[:, 1] = 0.01 * np.arange(n_samples) ** 1.5
    v = np.zeros((n_samples, 2))
    v[:, 0] = np.arange(n_samples)
    brief, long_ = (20, 22), (60, 80)
    return gaze, v, brief, long_, [Run(*brief, Label.SACCADE), Run(*long_, Label.SACCADE)]


def test_insert_trace_applies_nslrs_rule_per_eye_and_measure_for_every_other_detector():
    """The requester's decision of 2026-09-27 (design spec
    `2026-09-27-nslr-design.md` section 4), through the real `_insert_trace`:
    an NSLR per-eye saccade run of 10 ms or more is measured up to where the
    eye lands, and a briefer one is stored with both measurements NULL.
    Every other detector keeps `measure`, on every trace.

    *Named `..._to_its_per_eye_traces_only` until the conjunction round of
    2026-09-27, when NSLR's conjunction still kept `measure`; its conjunction
    has its own test below.*"""
    from wl_xpreproc.eye.detect.measure import measure

    gaze, v, brief, long_, intervals = _insert_trace_inputs()
    for trace in ("left", "right"):
        _master, rows = _run_insert_trace(intervals, detector_name="nslr", trace=trace,
                                          gaze=gaze, v=v)
        stored = _event_rows(rows)
        assert stored[brief]["amplitude_deg"] is None, trace
        assert stored[brief]["peak_velocity_deg_s"] is None, trace
        assert stored[long_]["amplitude_deg"] == _hypot(gaze[80] - gaze[60]), trace
        assert stored[long_]["peak_velocity_deg_s"] == float(np.hypot(*v[80])), trace

    for detector_name, trace in (("engbert_kliegl", "left"), ("otero_millan", "conjunction"),
                                 ("remodnav", "right"), ("nystrom_holmqvist", "conjunction")):
        _master, rows = _run_insert_trace(intervals, detector_name=detector_name, trace=trace,
                                          gaze=gaze, v=v)
        for (start, stop), row in _event_rows(rows).items():
            expected = measure(gaze, v, start, stop, 500.0, geometry=PER_AXIS)
            assert row["amplitude_deg"] == expected.amplitude_deg, (detector_name, trace)
            assert row["peak_velocity_deg_s"] == expected.peak_velocity_deg_s, (detector_name, trace)


def test_insert_trace_applies_nslrs_floor_but_not_its_landing_rule_to_the_conjunction():
    """The requester's second decision of 2026-09-27: an NSLR conjunction
    saccade run under 10 ms is stored with both measurements NULL, and a
    longer one keeps the shared endpoint-exclusive `measure`. The landing
    rule stays off, because a conjunction span is an intersection and does
    not end on an NSLR knot.

    Pinned here, without MySQL, because no detection fixture produces an
    NSLR conjunction saccade under 10 ms (the shortest on any of the six is
    8 samples, 16 ms). Before the decision, the one-sample row below was
    stored at 0.0 deg, and the 2-sample row at its first step alone."""
    from wl_xpreproc.eye.detect.labels import Label, Run
    from wl_xpreproc.eye.detect.measure import measure
    from wl_xpreproc.schema.detect import _STORED_MEASUREMENTS

    gaze, v, brief, long_, intervals = _insert_trace_inputs()
    one_sample = (100, 101)
    intervals = [*intervals, Run(*one_sample, Label.SACCADE)]

    _master, rows = _run_insert_trace(intervals, detector_name="nslr", trace="conjunction",
                                      gaze=gaze, v=v)
    stored = _event_rows(rows)
    for span in (brief, one_sample):
        # Every stored measurement, the geometry too (saccade geometry spec
        # section 1.3; final review M2, 2026-09-28).
        for column in _STORED_MEASUREMENTS:
            assert stored[span][column] is None, (span, column)
    expected = measure(gaze, v, *long_, 500.0, geometry=PER_AXIS)
    assert stored[long_]["amplitude_deg"] == expected.amplitude_deg
    assert stored[long_]["peak_velocity_deg_s"] == expected.peak_velocity_deg_s
    assert stored[long_]["amplitude_deg"] != _hypot(gaze[80] - gaze[60])


def test_insert_trace_stores_a_zero_displacement_with_its_positions_and_no_direction():
    """Saccade geometry spec section 1.2, at storage (final review M2,
    2026-09-28). A one-sample event read by the shared `measure` has no
    displacement: it is stored with its amplitude 0.0, its start and end both
    at that sample's gaze, and no direction -- never 0 deg, "rightward". Real
    data reaches this: Nystrom-Holmqvist's conjunction admits one-sample
    events."""
    from wl_xpreproc.eye.detect.labels import Label, Run

    gaze, v, _brief, _long, _intervals = _insert_trace_inputs()
    _master, rows = _run_insert_trace([Run(100, 101, Label.SACCADE)], detector_name="nystrom_holmqvist",
                                      trace="conjunction", gaze=gaze, v=v)
    row = _event_rows(rows)[(100, 101)]
    assert row["amplitude_deg"] == 0.0
    assert (row["start_x_deg"], row["start_y_deg"]) == (row["end_x_deg"], row["end_y_deg"]) == tuple(gaze[100])
    assert row["direction_deg"] is None


def test_nslr_declares_its_measurement_rule_and_no_other_detector_does():
    """The landing rule is structural, so it is on the registry entry; the
    10 ms floor changes stored values, so it is in the paramset whose hash
    addresses them (the controller's ruling on the requester's decision)."""
    from wl_xpreproc.eye.detect.registry import DETECTORS
    from wl_xpreproc.schema.detect import _eye_detection_params

    for name, detector in DETECTORS.items():
        params = _eye_detection_params(detector)
        if name == "nslr":
            assert detector.runs_end_before_landing
            assert params["min_measured_saccade_ms"] == 10.0
        else:
            assert not detector.runs_end_before_landing, name
            assert "min_measured_saccade_ms" not in params, name


def _ramp_gaze(n_samples, deg_per_sample):
    """A gaze trace moving `deg_per_sample` along x each sample, so any span's
    `amplitude` is exactly `(stop - 1 - start) * deg_per_sample` -- an
    interval's amplitude is arithmetic here rather than something a test has
    to measure to know."""
    gaze = np.zeros((n_samples, 2))
    gaze[:, 0] = np.arange(n_samples) * deg_per_sample
    return gaze


def test_the_conjunction_labels_each_span_from_its_own_amplitude():
    """The rule that replaced `labels.py::PRECEDENCE`. The conjunction has no
    detector to speak for it, so its label comes from `classify` over the
    intersection's OWN amplitude -- the same `[start, stop)`, on the same
    gaze, that `_insert_trace` measures and stores.

    **The two eyes' own labels are not consulted, and this test is built so
    that a precedence rule gives a different answer.** Each case below pairs
    a left-eye `saccade` with a right-eye `microsaccade` -- the pair
    `PRECEDENCE` used to resolve to `saccade` every time -- while the
    intersection's own amplitude decides one way in the first case and the
    other in the second. A reversion to ranking the eyes' labels fails the
    second assertion; a reversion that ranked the other way fails the first.
    """
    from wl_xpreproc.eye.detect.labels import Label, Run
    from wl_xpreproc.eye.detect.registry import get_detector
    from wl_xpreproc.schema.detect import _conjunction_label, _overlapping

    detector = get_detector("engbert_kliegl")
    params = {"detector": "engbert_kliegl", "microsaccade_max_deg": 1.0}

    # 0.1 deg per sample: a 30-sample intersection spans 2.9 deg, a 6-sample
    # one spans 0.5 deg -- either side of the 1.0 deg cut, from one trace.
    gaze = _ramp_gaze(200, 0.1)
    label_for = _conjunction_label(detector, params, gaze)

    (big,) = _overlapping(
        [Run(100, 130, Label.SACCADE)], [Run(100, 130, Label.MICROSACCADE)], 6, label_for
    )
    assert big == Run(100, 130, Label.SACCADE)

    (small,) = _overlapping(
        [Run(100, 106, Label.SACCADE)], [Run(100, 106, Label.MICROSACCADE)], 6, label_for
    )
    assert small == Run(100, 106, Label.MICROSACCADE)

    # It is the INTERSECTION that is classified, not either eye's own span:
    # both eyes' events are long enough to clear the cut on their own, and
    # only their overlap is small.
    (overlap,) = _overlapping(
        [Run(100, 130, Label.SACCADE)], [Run(124, 160, Label.SACCADE)], 6, label_for
    )
    assert overlap == Run(124, 130, Label.MICROSACCADE)

    # Symmetric: which eye is named first cannot change an answer that never
    # reads either eye's label.
    (swapped,) = _overlapping(
        [Run(124, 160, Label.SACCADE)], [Run(100, 130, Label.SACCADE)], 6, label_for
    )
    assert swapped == overlap


def test_the_conjunction_label_matches_the_amplitude_that_gets_stored():
    """The defect this rule closes, asserted through the real
    `_insert_trace`: a conjunction run whose stored `label` says `saccade`
    and whose stored `amplitude_deg` is 0.8 deg is not a measurement design
    spec section 6.5 can fit a main sequence from, and 12.3% of conjunction
    event rows were exactly that.

    Label and amplitude now come from one interval on one trace, so the
    agreement is structural. Checked on the STORED row rather than on
    `_overlapping`'s output, because it is the stored pair section 6.5
    reads.
    """
    from wl_xpreproc.eye.detect.labels import Label, Run
    from wl_xpreproc.eye.detect.measure import classify
    from wl_xpreproc.eye.detect.registry import get_detector
    from wl_xpreproc.schema import detect as detect_schema
    from wl_xpreproc.schema.detect import _conjunction_label, _overlapping

    n_samples = 400
    gaze = _ramp_gaze(n_samples, 0.1)
    v = np.zeros((n_samples, 2))
    v[:, 0] = 100.0
    offered = np.full(n_samples, None, dtype=object)
    params = {"detector": "engbert_kliegl", "microsaccade_max_deg": 1.0}
    label_for = _conjunction_label(get_detector("engbert_kliegl"), params, gaze)

    spans = _overlapping(
        [Run(20, 60, Label.SACCADE), Run(100, 108, Label.MICROSACCADE),
         Run(200, 260, Label.MICROSACCADE)],
        [Run(30, 80, Label.MICROSACCADE), Run(100, 110, Label.SACCADE),
         Run(190, 240, Label.SACCADE)],
        6,
        label_for,
    )

    sink = _CapturedInserts()
    detector = get_detector("engbert_kliegl")
    detect_schema.EyeDetection._insert_trace(
        sink, {"subject": "s"}, "conjunction", gaze, v, offered, spans, 500.0,
        detector, detector.defaults, geometry=PER_AXIS,
    )
    events = [row for row in sink.rows if row["label"] in ("saccade", "microsaccade")]

    # Not vacuous: both labels are actually produced, so the assertion below
    # is deciding between two live answers on every row.
    assert {row["label"] for row in events} == {"saccade", "microsaccade"}
    for row in events:
        assert row["label"] == classify(row["amplitude_deg"], 1.0).value


def _two_eye_rows(detector_name, runs, gaze, offered, geometry=PER_AXIS):
    """The conjunction trace's stored `Run` rows for hand-made per-eye `runs`,
    `gaze` (degrees, x only) and `offered` masks at 500 Hz, through the
    stage's own `_conjunction_trace` and `_insert_trace` given both eyes,
    exactly as `EyeDetection.make()` stores them (design spec
    `2026-11-19-two-eye-label-design.md`)."""
    from wl_xpreproc.eye.detect.registry import get_detector
    from wl_xpreproc.eye.detect.velocity import local_velocity, velocity
    from wl_xpreproc.schema import detect as detect_schema

    fs_hz = 500.0
    detector = get_detector(detector_name)
    params = {**detect_schema._eye_detection_params(detector), "geometry": geometry}
    detector_params = detect_schema._params_for(detector, params)
    per_eye = {eye: (gaze[eye], local_velocity(gaze[eye], fs_hz) if geometry == TRUE_ANGLE
                     else velocity(gaze[eye], fs_hz), offered[eye]) for eye in ("left", "right")}
    intervals, kept, _source, fill = detect_schema._conjunction_trace(
        runs, per_eye, detector, params, detector_params, fs_hz)
    sink = _CapturedInserts()
    left_gaze, left_v, _ = per_eye["left"]
    detect_schema.EyeDetection._insert_trace(
        sink, {"subject": "s"}, "conjunction", left_gaze, left_v, fill, intervals, fs_hz, detector,
        detector_params, kept={(run.start, run.stop): (eye, *per_eye[eye]) for eye, run in kept},
        eyes=per_eye, geometry=geometry)
    events = [row for row in sink.rows if row["label"] in ("saccade", "microsaccade")]
    for row in events:
        if row["amplitude_deg"] is not None and detector.vocabulary >= {Label.SACCADE, Label.MICROSACCADE}:
            assert row["label"] == classify(row["amplitude_deg"], 1.0).value, row
    return events


def _x_gaze(n_samples, x):
    """A gaze trace in degrees moving along x alone, `x` giving each sample's
    position, so a span's per-axis amplitude is its x difference."""
    gaze = np.zeros((n_samples, 2))
    gaze[:, 0] = x
    return gaze


def _eye_choice_inputs():
    """Five of the reference recording's seven offenders, in miniature: the
    left eye lost samples 104-113 inside its own run, the right eye withheld
    107-112 after its own, so both runs clash and neither is kept whole
    (`_conjunction_fallback`); the span [100, 107) stands, and only the right
    eye measured all of it. Left x climbs 0.3 deg a sample over 100-106 (its
    lost samples filled along the climb), right 0.15."""
    n = 300
    i = np.arange(n)
    left_offered = np.full(n, None, dtype=object)
    left_offered[104:114] = Label.LOST
    right_offered = np.full(n, None, dtype=object)
    right_offered[107:113] = Label.INVALID
    return ({"left": [Run(100, 136, Label.SACCADE)], "right": [Run(100, 107, Label.MICROSACCADE)]},
            {"left": _x_gaze(n, 0.3 * np.clip(i - 100, 0, 6)), "right": _x_gaze(n, 0.15 * np.clip(i - 100, 0, 6))},
            {"left": left_offered, "right": right_offered})


def test_a_two_eye_span_is_labelled_from_its_size_on_the_eye_that_measures_it():
    """The stored row is the right eye's 0.9 deg (`_run_row` measures on the
    eye usable throughout), so its label is `microsaccade`; until 2026-11-19
    it was `saccade`, from the left eye's filled 1.8 deg."""
    (row,) = _two_eye_rows("engbert_kliegl", *_eye_choice_inputs())
    assert (row["run_start"], row["run_stop"], row["label"]) == (100, 107, "microsaccade")
    assert row["amplitude_deg"] == pytest.approx(0.9, abs=1e-9)


@pytest.mark.parametrize("geometry", [PER_AXIS, TRUE_ANGLE])
def test_a_two_eye_span_whose_take_off_a_loss_hides_is_labelled_from_its_size_widened_across_a_loss(geometry):
    """The other two offenders: the left eye lost 94-99, just before the span
    [100, 110), and measured all of the span itself, so it measures it from
    93, the last sample before the loss (the eye piece's I2). Left x is 0
    through 93, reaches 1.2 at 100 and 1.65 at 109: 0.45 deg over the bare
    span, 1.65 widened. Nothing is kept: neither eye withheld a sample of the
    other's run."""
    n = 300
    i = np.arange(n).astype(float)
    x = np.where(i <= 93, 0.0, np.where(i <= 100, 1.2 * (i - 93) / 7, 1.2 + 0.05 * (np.minimum(i, 109) - 100)))
    left_offered = np.full(n, None, dtype=object)
    left_offered[94:100] = Label.LOST
    (row,) = _two_eye_rows(
        "engbert_kliegl",
        {"left": [Run(90, 110, Label.SACCADE)], "right": [Run(100, 112, Label.SACCADE)]},
        {"left": _x_gaze(n, x), "right": _x_gaze(n, x)},
        {"left": left_offered, "right": np.full(n, None, dtype=object)},
        geometry,
    )
    assert (row["run_start"], row["run_stop"], row["label"]) == (100, 110, "saccade")
    assert row["amplitude_deg"] == pytest.approx(1.65, rel=1e-6)


def test_a_span_no_eye_measures_is_stored_unmeasured_and_labelled_as_before():
    """Each eye withheld samples inside the span, so neither measured it and
    the row is stored unmeasured; with no stored size to contradict, its
    label is still `classify` over the bare intersection on the left eye,
    1.8 deg (design spec `2026-11-19-two-eye-label-design.md`, Decided)."""
    n = 300
    x = 0.2 * np.clip(np.arange(n) - 100, 0, 9)
    left_offered = np.full(n, None, dtype=object)
    left_offered[104:106] = Label.INVALID
    right_offered = np.full(n, None, dtype=object)
    right_offered[105:107] = Label.INVALID
    (row,) = _two_eye_rows(
        "engbert_kliegl",
        {"left": [Run(100, 110, Label.SACCADE)], "right": [Run(100, 110, Label.SACCADE)]},
        {"left": _x_gaze(n, x), "right": _x_gaze(n, x)},
        {"left": left_offered, "right": right_offered},
    )
    assert (row["label"], row["amplitude_deg"]) == ("saccade", None)


def test_a_half_cut_detector_keeps_its_constant_two_eye_label():
    """U'n'Eye declares `{saccade}` alone, so its two-eye label is that,
    whatever the size, given both eyes or not."""
    runs, gaze, offered = _eye_choice_inputs()
    runs = {eye: [Run(run.start, run.stop, Label.SACCADE) for run in eye_runs] for eye, eye_runs in runs.items()}
    assert [row["label"] for row in _two_eye_rows("uneye", runs, gaze, offered)] == ["saccade"]


def test_two_touching_intersections_become_one_conjunction_event():
    """`_overlapping` coalesces touching intersections BEFORE labelling them,
    and this is why. `_insert_trace` writes each interval's label onto the
    mask and re-derives runs from it, so two touching intervals carrying the
    same label come back as ONE run -- whose amplitude is measured over the
    whole of it, not over either half.

    The gaze below is built so those are different answers: each half spans
    0.95 deg and the whole spans 1.95 deg, either side of the 1.0 deg cut.
    Without the coalescing, `_overlapping` labels each half `microsaccade`
    from its own 0.95 deg, `runs_from_labels` merges them, and one row is
    stored saying `microsaccade` beside an `amplitude_deg` of 1.95 -- the
    exact label/amplitude contradiction this round exists to make
    impossible, reachable through a detector that returns abutting
    intervals. `registry.py::DetectFn` permits one; today's does not, which
    is why this is asserted rather than left to the reference recording.
    """
    from wl_xpreproc.eye.detect.labels import Label, Run
    from wl_xpreproc.eye.detect.registry import get_detector
    from wl_xpreproc.schema import detect as detect_schema
    from wl_xpreproc.schema.detect import _conjunction_label, _overlapping

    n_samples = 200
    gaze = _ramp_gaze(n_samples, 0.05)
    v = np.zeros((n_samples, 2))
    v[:, 0] = 100.0
    offered = np.full(n_samples, None, dtype=object)
    label_for = _conjunction_label(
        get_detector("engbert_kliegl"), {"microsaccade_max_deg": 1.0}, gaze
    )

    # One left-eye event meeting two abutting right-eye events, so the two
    # intersections touch at sample 120.
    spans = _overlapping(
        [Run(100, 140, Label.SACCADE)],
        [Run(100, 120, Label.SACCADE), Run(120, 140, Label.SACCADE)],
        6,
        label_for,
    )
    assert spans == [Run(100, 140, Label.SACCADE)]

    sink = _CapturedInserts()
    detector = get_detector("engbert_kliegl")
    detect_schema.EyeDetection._insert_trace(
        sink, {"subject": "s"}, "conjunction", gaze, v, offered, spans, 500.0,
        detector, detector.defaults, geometry=PER_AXIS,
    )
    (event,) = [row for row in sink.rows if row["label"] != "fixation"]
    assert (event["run_start"], event["run_stop"]) == (100, 140)
    assert event["label"] == "saccade"
    assert event["amplitude_deg"] == pytest.approx(1.95)


def test_a_pso_capable_detector_no_longer_raises():
    """The raise that blocked four detectors. It fired on any vocabulary that
    was not a subset of the amplitude split -- because ONE label had to cover
    a mixed vocabulary. Under per-kind intersection each kind labels itself,
    so the mixed case does not arise."""
    import numpy as np
    from dataclasses import replace
    from wl_xpreproc.eye.detect.labels import Label
    from wl_xpreproc.eye.detect.registry import DETECTORS
    from wl_xpreproc.schema.detect import _conjunction_label

    nystrom = replace(
        DETECTORS["engbert_kliegl"],
        name="nystrom_holmqvist",
        vocabulary=frozenset({Label.SACCADE, Label.PSO, Label.FIXATION}),
    )
    # 1-D, deliberately: `measure.amplitude` reads `gaze_deg[stop - 1] -
    # gaze_deg[start]` as an (x, y) pair (`test_the_full_split_still_
    # classifies_by_amplitude` documents this) and raises `IndexError` on a
    # 1-D difference before `classify` ever runs. So a degenerate branch that
    # mistakenly asked `classify` anyway would crash here rather than
    # quietly answer -- this shape is a poison pill, not an oversight.
    gaze = np.zeros(1000)
    label_for = _conjunction_label(nystrom, {"microsaccade_max_deg": 1.0}, gaze)

    # `{saccade, pso, fixation}` has a saccadic slice of `{saccade}` alone --
    # a DEGENERATE split, so the constant, never a call to `classify` at all.
    assert label_for(0, 10) is Label.SACCADE


def test_the_saccadic_slice_decides_degeneracy_not_the_whole_vocabulary():
    """Five of the seven detectors take the degenerate branch, and only
    Engbert-Kliegl and Otero-Millan declare BOTH sides of the amplitude cut.
    Testing `len(vocabulary) == 1` -- what stage 1 did -- would send
    Nystrom-Holmqvist's three-label vocabulary to `classify`, which would put
    `microsaccade` in the mouth of a detector that cannot emit it."""
    import numpy as np
    from dataclasses import replace
    from wl_xpreproc.eye.detect.labels import Label
    from wl_xpreproc.eye.detect.registry import DETECTORS
    from wl_xpreproc.schema.detect import _conjunction_label

    # 1-D, like the sibling test above -- deliberately, not an oversight.
    # `measure.amplitude` reads `gaze_deg[stop - 1] - gaze_deg[start]` as an
    # (x, y) pair (`test_the_full_split_still_classifies_by_amplitude`
    # documents this exact hazard) and raises `IndexError` on a 1-D
    # difference before `classify` ever runs. So this is not "the degenerate
    # branch overrides an answer `classify` would otherwise have given" --
    # reaching `classify` here would crash, not answer `saccade`. The
    # degenerate branch must not ask at all.
    gaze = np.linspace(0.0, 9.0, 1000)  # a large amplitude on any interval
    bmd = replace(
        DETECTORS["engbert_kliegl"],
        name="bayesian_microsaccade",
        vocabulary=frozenset({Label.MICROSACCADE, Label.DRIFT}),
    )
    label_for = _conjunction_label(bmd, {"microsaccade_max_deg": 1.0}, gaze)

    assert label_for(0, 999) is Label.MICROSACCADE


def test_the_full_split_still_classifies_by_amplitude():
    """Engbert-Kliegl and Otero-Millan are unchanged, and this is the
    assertion that says so at the unit level."""
    import numpy as np
    from wl_xpreproc.eye.detect.labels import Label
    from wl_xpreproc.eye.detect.registry import DETECTORS
    from wl_xpreproc.schema.detect import _conjunction_label

    # `amplitude(, geometry=PER_AXIS)` reads `gaze_deg[stop - 1] - gaze_deg[start]` as an (x, y)
    # pair -- `measure.py::amplitude`'s own `displacement[0], displacement[1]`
    # -- matching every real gaze array in this codebase (`eye/calibration.py
    # ::apply_map`, which is what `eye/gaze.py::gaze_trace` returns, ends in
    # `np.column_stack([x, y])`) and this file's own `_ramp_gaze` helper. A
    # bare 1-D array is not a shape `amplitude` ever receives outside a test,
    # and indexing `displacement[1]` on a 1-D difference raises `IndexError`
    # before `classify` is ever reached. The y column is all zero, so the x
    # column alone -- unchanged from a plain `linspace` -- still carries the
    # ~9 deg and ~0.08 deg amplitudes asserted below.
    gaze = np.column_stack([np.linspace(0.0, 9.0, 1000), np.zeros(1000)])
    label_for = _conjunction_label(
        DETECTORS["engbert_kliegl"], {"microsaccade_max_deg": 1.0}, gaze
    )

    assert label_for(0, 999) is Label.SACCADE       # ~9 deg
    assert label_for(0, 10) is Label.MICROSACCADE   # ~0.08 deg


def test_an_empty_vocabulary_still_raises():
    """Unchanged, and for its own reason: `frozenset() <= anything` is True,
    so a detector declaring nothing passes any subset test while
    `registry.Detector.detect` refuses every label it emits."""
    import numpy as np, pytest
    from dataclasses import replace
    from wl_xpreproc.eye.detect.registry import DETECTORS
    from wl_xpreproc.schema.detect import UndecidedConjunctionLabel, _conjunction_label

    empty = replace(DETECTORS["engbert_kliegl"], vocabulary=frozenset())
    with pytest.raises(UndecidedConjunctionLabel, match="empty vocabulary"):
        _conjunction_label(empty, {"microsaccade_max_deg": 1.0}, np.zeros(10))


def test_a_detector_declaring_no_saccadic_label_raises_only_if_invoked():
    """`_no_saccadic_label`, added alongside the SACCADIC SLICE
    generalization and, until this test, verified only by reading the code.

    Unreachable in production for both registered detectors
    (`engbert_kliegl`, `otero_millan` -- both declare the full split, so
    `saccadic` is never empty for either) and, by the argument
    `_conjunction_label`'s own comment above this branch makes, for ANY
    detector reached through `EyeDetection.make()`'s real wiring:
    `_conjunction_runs` groups runs by each run's OWN label
    (`labels.py::kind_of`), never by `detector.vocabulary`, and
    `registry.Detector.detect` refuses a run outside its detector's declared
    vocabulary -- so a detector with no saccadic label in its vocabulary can
    never produce a run for `_conjunction_runs` to route to this callable.

    None of that is enforced by a type, only by two things agreeing
    (`EyeDetection.make()` sourcing both eyes' spans from the SAME
    detector's `.detect()`, and passing that same detector here) that a
    future change could break quietly -- calling `.run()` instead of
    `.detect()`, or wiring `_conjunction_runs` to a different detector than
    the one passed to `_conjunction_label`. This test does not exercise
    that real wiring (Task 4's); it pins the one thing `_conjunction_label`
    itself is responsible for regardless: that the callable it hands back
    for an all-non-saccadic vocabulary is silent until asked, and correct
    -- `UndecidedConjunctionLabel`, naming the detector -- once it is.
    """
    from dataclasses import replace
    import numpy as np
    from wl_xpreproc.eye.detect.labels import Label
    from wl_xpreproc.eye.detect.registry import DETECTORS
    from wl_xpreproc.schema.detect import UndecidedConjunctionLabel, _conjunction_label

    pso_only = replace(
        DETECTORS["engbert_kliegl"],
        name="pso_only_hypothetical",
        vocabulary=frozenset({Label.PSO}),
    )

    # Returned, not raised: a detector's non-saccadic kinds are none of this
    # function's business (`_conjunction_label`'s own comment, above), so
    # getting the callable back must not itself fail.
    label_for = _conjunction_label(pso_only, {"microsaccade_max_deg": 1.0}, np.zeros((10, 2)))

    with pytest.raises(UndecidedConjunctionLabel, match="declares no saccadic label"):
        label_for(0, 5)


def test_a_vocabulary_beyond_the_amplitude_split_no_longer_refuses_to_label_the_conjunction():
    """Until 2026-09-05 this test asserted that `_conjunction_label` RAISED
    `UndecidedConjunctionLabel` for `{saccade, pso, fixation}` -- the guard
    fired on any vocabulary that was not a SUBSET of `{saccade, microsaccade}`,
    because ONE label had to cover a mixed vocabulary. Per-kind intersection
    (`_conjunction_runs`, Task 2) means each kind labels itself, so the mixed
    case that guard was refusing does not arise any more, and the guard is
    gone. `test_a_pso_capable_detector_no_longer_raises` and
    `test_the_saccadic_slice_decides_degeneracy_not_the_whole_vocabulary`
    assert the replacement rule directly; this test keeps its other two
    assertions below, which that change did not touch and which are not
    duplicated there.
    """
    from wl_xpreproc.eye.detect.labels import Label
    from wl_xpreproc.eye.detect.registry import Detector
    from wl_xpreproc.schema.detect import _conjunction_label

    glissade_aware = Detector(
        name="nystrom_holmqvist",
        vocabulary=frozenset({Label.SACCADE, Label.PSO, Label.FIXATION}),
        run=_amplitude_blind_detect,
        defaults=_NoParams(),
    )

    # The saccadic slice of `{saccade, pso, fixation}` is `{saccade}` alone --
    # a degenerate split -- so this no longer raises and never reaches
    # `classify`.
    label_for = _conjunction_label(
        glissade_aware, {"microsaccade_max_deg": 1.0}, _ramp_gaze(50, 0.1)
    )
    assert label_for(0, 6) is Label.SACCADE

    # A detector declaring `{microsaccade}` ALONE is a SUBSET of the
    # amplitude split, not equal to it, and must still be labelled rather
    # than refused. Named "otero_millan" here as a hypothetical rather than
    # as the real detector: design spec section 3.1, corrected 2026-09-01,
    # gives the real Otero-Millan the FULL split (`{saccade, microsaccade}`,
    # matching `registry.DETECTORS["otero_millan"]`) -- U'n'Eye (`{saccade}`)
    # is the only half-split case among the seven, on the amplitude cut's
    # other side. This name predates that correction and stands in for "some
    # detector declaring microsaccade alone", not for the real one.
    subset = Detector(
        name="otero_millan",
        vocabulary=frozenset({Label.MICROSACCADE}),
        run=_amplitude_blind_detect,
        defaults=_NoParams(),
    )
    subset_label = _conjunction_label(subset, {"microsaccade_max_deg": 1.0}, _ramp_gaze(50, 0.1))
    assert subset_label(0, 6) is Label.MICROSACCADE

    # And the threshold is never defaulted from `measure.MICROSACCADE_MAX_DEG`:
    # a paramset that names none is a paramset nothing can honestly classify
    # against, so it raises rather than picking a module constant. Asserted on
    # the detector that actually classifies -- a degenerate split reads no
    # threshold at all, which `test_a_degenerate_amplitude_split_never_labels_
    # outside_the_declared_vocabulary` pins directly.
    from wl_xpreproc.eye.detect.registry import get_detector

    with pytest.raises(KeyError, match="microsaccade_max_deg"):
        _conjunction_label(
            get_detector("engbert_kliegl"), {"detector": "engbert_kliegl"}, _ramp_gaze(50, 0.1)
        )


def test_a_degenerate_amplitude_split_never_labels_outside_the_declared_vocabulary():
    """Reviewer finding 2. `_AMPLITUDE_DERIVED_VOCABULARY` is a SUBSET test,
    so a detector declaring `{microsaccade}` alone or `{saccade}` alone both
    reach the conjunction rule -- and `classify` answers both sides of the
    cut for any detector. Before the fix a `{microsaccade}`-only detector's
    2.9 deg intersection came back `Run(100, 130, Label.SACCADE)`, a label
    `registry.Detector.detect` refuses from that same detector's own
    intervals one function earlier.

    **The loop below names its two cases "otero_millan" and "uneye"; only
    the second name matches its real detector's real vocabulary.** This test
    was added `4d66502`, 2026-09-01 13:52, when Otero-Millan was still
    believed to be the `{microsaccade}`-only case -- corrected the same day
    at 16:06 (`3e857e1`; design spec section 3.1's own correction) once
    reading the reference implementation showed it declares the FULL split
    instead, `{saccade, microsaccade}`, matching
    `registry.DETECTORS["otero_millan"]`. "otero_millan" survives here as a
    name for that now-superseded belief, not as a claim about the real
    detector; U'n'Eye (`{saccade}`) is unaffected by the correction and is
    the one real detector this test's other case models.

    Unreachable in stage 1 -- the one registered detector declares the whole
    split -- and reachable today for U'n'Eye's real `{saccade}` the moment
    it lands. The `{microsaccade}`-only case no longer matches any of
    section 3.1's seven now that Otero-Millan's vocabulary is corrected, but
    is kept as a hypothetical: the guard it tests -- a size-one vocabulary
    getting its one label degenerately, never `classify`'s other answer --
    is the same guard a real `{microsaccade}`-only detector would need. It
    matters because section 6.1's coarsening lattice reads the DECLARATION
    and coarsens the STORED labels into it, with `microsaccade -> saccade`
    its only amplitude-split rule: a stored `saccade` on a trace declared
    `{microsaccade}` has no rule to place it, and the pair gets scored in a
    vocabulary that trace does not speak.

    **Both directions, and on both sides of the cut**, because a fix that
    pinned one class rather than reading the declaration would pass half of
    this. The conjunction interval is the intersection and so systematically
    shorter than either eye's event (section 5.1), which is why the U'n'Eye
    direction -- small intersections falling below the cut on a detector
    that cannot say `microsaccade` -- is the one most likely to fire first.
    """
    from wl_xpreproc.eye.detect.labels import Label, Run
    from wl_xpreproc.eye.detect.registry import Detector
    from wl_xpreproc.schema.detect import _conjunction_label, _overlapping

    # 0.1 deg per sample, so a 30-sample span is 2.9 deg and a 6-sample span
    # 0.5 deg -- either side of the 1.0 deg cut, as in
    # `test_the_conjunction_labels_each_span_from_its_own_amplitude`.
    gaze = _ramp_gaze(200, 0.1)
    big, small = Run(100, 130, Label.SACCADE), Run(100, 106, Label.SACCADE)

    for name, declared in (
        ("otero_millan", Label.MICROSACCADE),
        ("uneye", Label.SACCADE),
    ):
        detector = Detector(
            name=name, vocabulary=frozenset({declared}),
            run=_amplitude_blind_detect, defaults=_NoParams(),
        )
        # Both paramsets, and each says something different. WITH the
        # threshold is the reviewer's own reproduction, and the case that
        # fails on the LABEL rather than on a missing key if the degenerate
        # split is ever dropped. WITHOUT it pins that a degenerate split
        # reads no threshold at all: demanding a number that cannot change
        # the answer would tell a reader the paramset governs these rows.
        for params in ({"detector": name, "microsaccade_max_deg": 1.0}, {"detector": name}):
            label_for = _conjunction_label(detector, params, gaze)

            for span in (big, small):
                (run,) = _overlapping([span], [span], 6, label_for)
                assert run.label is declared, (
                    f"{name} at {span.stop - span.start} samples, params {sorted(params)}"
                )
                assert run.label in detector.vocabulary

    # Not vacuous: over these same two spans the FULL split really does
    # answer both ways, so the loop above is overriding a live disagreement
    # rather than agreeing with `classify` by coincidence.
    from wl_xpreproc.eye.detect.registry import get_detector

    full = _conjunction_label(
        get_detector("engbert_kliegl"), {"microsaccade_max_deg": 1.0}, gaze
    )
    assert full(big.start, big.stop) is Label.SACCADE
    assert full(small.start, small.stop) is Label.MICROSACCADE


def test_a_detector_declaring_nothing_cannot_label_a_conjunction():
    """`frozenset() & _AMPLITUDE_DERIVED_VOCABULARY` is `frozenset()`, exactly
    as it would be for a detector that declares only non-saccadic labels --
    so without its own guard, a detector declaring NOTHING would fall into
    the same lazy-raising path `test_a_detector_declaring_no_saccadic_label_
    raises_only_if_invoked` exercises for a genuine `{pso}`-only detector,
    and would look fine until its callable was actually asked for a saccadic
    label.

    Raised eagerly instead, with its own reason, rather than folded into
    that lazy path: nothing is undecided here for ANY kind, saccadic or not.
    A detector that declares nothing is one `registry.Detector.detect`
    refuses every interval from, so it can have no per-eye spans for a
    conjunction of any kind to intersect -- unlike a genuine `{pso}`-only
    detector, whose non-saccadic kinds are real and simply none of this
    function's business.
    """
    from wl_xpreproc.eye.detect.registry import Detector
    from wl_xpreproc.schema.detect import UndecidedConjunctionLabel, _conjunction_label

    silent = Detector(
        name="declares_nothing", vocabulary=frozenset(),
        run=_amplitude_blind_detect, defaults=_NoParams(),
    )

    with pytest.raises(UndecidedConjunctionLabel) as excinfo:
        _conjunction_label(silent, {"microsaccade_max_deg": 1.0}, _ramp_gaze(50, 0.1))

    message = str(excinfo.value)
    assert "declares_nothing" in message and "empty vocabulary" in message


def test_the_detection_key_source_has_no_stray_eye_attribute(daemon_module):
    """The brief's own literal `key_source` (`EyeValidity * (paramset.
    ParamSet & {"paramset_type": "eye_detection"})`) is broken two ways,
    both confirmed directly against a live MySQL 8 container running this
    project's pinned DataJoint 2.3.2, before this fix was written:

    1. `EyeValidity`'s own FK to `ParamSet` renames only `paramset_idx`
       (`paramset_type` stays bare -- `EyeValidity`'s own `key_source`
       docstring already explains why that renaming is correct THERE, since
       it has only one `ParamSet` reference). Joining that bare `paramset_
       type` (always `'eye_validity'` on every real row) against `(paramset.
       ParamSet & {"paramset_type": "eye_detection"})` -- which ALSO has a
       bare `paramset_type`, always `'eye_detection'` -- makes DataJoint
       match the two same-named columns for equality. They can never agree,
       so the join is permanently empty.
    2. Worse: `EyeValidity`'s own primary key includes `eye`, which has no
       counterpart on `EyeDetection` (native `trace` instead) -- so even
       fixed for (1), `.populate()` raises outright:
       `DataJointError: The populate target lacks attribute eye from the
       primary key of key_source`.

    Fixed by collapsing `EyeValidity` down to ONE row per (session,
    validity paramset) via `dj.U(...)`, dropping `eye` entirely before the
    join, with `paramset_type` renamed on the way so the two `ParamSet`
    references never share a bare column name. Pinned here so a regression
    fails with this direct, targeted message rather than the crash three
    tables away that a bare `daemon.run_once()` call would otherwise raise.
    """
    from wl_xpreproc.schema import detect

    key_source_pk = set(detect.EyeDetection.key_source.primary_key)
    assert "eye" not in key_source_pk
    # `trace` is native to `EyeDetection` -- filled by `make()`'s own three
    # inserts, never supplied by `key_source` -- exactly the shape `eye` is
    # for `EyeCalibration`/`EyeQuality` (`wl_xpreproc/schema/eye.py`'s own
    # `key_source`s carry no `eye` either, for the identical reason). So
    # `key_source`'s own primary key is the table's own MINUS `trace`, not
    # equal to it outright.
    assert key_source_pk == set(detect.EyeDetection.primary_key) - {"trace"}


# ---------------------------------------------------------------------------
# Task 8: the run count design spec section 5 only estimated -- "roughly
# 14,000 runs per eye per detector ... extrapolated from typical saccade
# rates, not measured." Measured here, once, against the one real recording
# every "1,177,799" reference in this repository points at
# (`~/Downloads/Tutorial/OpenIris-2024Jul31-114628/OpenIris-2024Jul31-114628.txt`,
# 633 MB -- never committed, never copied into this tree).
#
# **Drives the library functions directly, not `EyeValidity`/`EyeDetection`.**
# Both tables need a landed session and a validated `EyeCalibration` row, and
# nothing validates a calibration for this recording: it has no `.bhv2` and no
# known fixation-target positions, so there is nothing for `fit_map` to fit
# against. Landing a session just to reach `make()` would be strictly more
# machinery for a LESS honest number -- the schema path would still need a
# scale from somewhere, and would hide where it came from behind a database
# round trip. Calling `validity_labels`/`velocity`/the registered detector's
# own `run`/`runs_from_labels` directly is simpler and says plainly, in one
# place, exactly what is and is not known about the scale (see the test's own
# docstring, below).
# ---------------------------------------------------------------------------


def _scaled_affine_map(scale: float):
    """`degrees = scale * raw_px` on both axes, no cross terms, no offset --
    the same shape `CAL_SCALE` uses above (module docstring), for the same
    reason: a diagonal scale is the simplest map that lets a plausible degree
    range be CHOSEN when nothing has fit a real one. `CalibrationMap` (not a
    bare tuple), so `apply_map`/`basis` are exercised exactly as every real
    caller exercises them."""
    from wl_xpreproc.eye.calibration import CalibrationMap, CalibrationModel

    return CalibrationMap(model=CalibrationModel.AFFINE, x=(0.0, scale, 0.0), y=(0.0, 0.0, scale))


def _mask_and_velocity(raw_xy, loss, fs_hz, frame_gaps, scale):
    """One eye's gaze at `scale`, its velocity, and its validity mask -- the
    three real functions `EyeValidity.make()` itself calls (`apply_map`,
    `velocity`, `validity_labels`), run here without a database.

    The MASK, meaning `ValidityMask.labels` alone: this test measures run
    counts and detected spans, and `ValidityMask`'s per-criterion fractions
    are `EyeValidity.make()`'s own bookkeeping, not an input to anything
    below. Returning the labels array keeps every helper downstream
    (`_detect`, `_encode`) taking the per-sample mask they always took."""
    from wl_xpreproc.eye.calibration import apply_map
    from wl_xpreproc.eye.detect.validity import DEFAULT_VALIDITY_PARAMS, validity_labels
    from wl_xpreproc.eye.detect.velocity import velocity

    gaze = apply_map(_scaled_affine_map(scale), raw_xy)
    v = velocity(gaze, fs_hz)
    mask = validity_labels(gaze, v, loss, frame_gaps, DEFAULT_VALIDITY_PARAMS, fs_hz=fs_hz)
    return gaze, v, mask.labels


def _bounds(intervals):
    """Just the `[start, stop)` boundaries of a list of labelled intervals.

    Detectors return labelled `Run`s, and the LABEL is not scale-invariant
    even where the boundaries are (`classify` thresholds an absolute degree
    amplitude) -- so a scale-invariance assertion has to compare boundaries
    explicitly rather than whole `Run`s, or it would claim something this
    subsystem never argued.
    """
    return [(interval.start, interval.stop) for interval in intervals]


def _detect(gaze, v, mask, fs_hz):
    """The registered Engbert-Kliegl detector (`registry.get_detector`, the
    same lookup `EyeDetection.make()` uses), through `Detector.detect` -- the
    vocabulary-checked entry point `make()` itself calls, not the raw `run` --
    at its default parameters. Returns labelled `Run`s."""
    from wl_xpreproc.eye.detect.engbert_kliegl import DEFAULT_EK_PARAMS
    from wl_xpreproc.eye.detect.registry import get_detector

    return get_detector("engbert_kliegl").detect(gaze, v, mask, fs_hz, DEFAULT_EK_PARAMS)


def _encode(mask, intervals):
    """Write each interval's own label onto the mask and encode the result to
    runs -- `EyeDetection._insert_trace`'s own label-then-encode step
    (`runs_from_labels`), minus the two inserts and the per-run measurement.
    Returns the runs and the saccade/microsaccade split.

    **No `classify` call, deliberately.** The labels come from the detector
    (or, for the conjunction, from the `label_for` `_overlapping` was handed):
    this helper mirrors `_insert_trace`, and `_insert_trace` assigns no
    labels of its own."""
    from wl_xpreproc.eye.detect.labels import Label, runs_from_labels

    labels = mask.copy()
    n_saccade = n_microsaccade = 0
    for interval in intervals:
        labels[interval.start : interval.stop] = interval.label
        if interval.label is Label.SACCADE:
            n_saccade += 1
        else:
            n_microsaccade += 1
    labels = np.where(labels == None, Label.FIXATION, labels)  # noqa: E711
    return runs_from_labels(labels), n_saccade, n_microsaccade


def _stored_rows(detector_name, raw, loss, recording, scale, geometry):
    """Each trace's `EyeDetection.Run` rows as the stage's own code stores them
    (`_CapturedInserts`, no database), and each eye's detected runs: gaze
    through `apply_map` and `repair_glitches`, the mask from
    `validity_labels` told which samples were repaired, as `EyeValidity.make()`
    builds it (`_repaired_gaze`), the lost samples filled as `make()` fills
    them (`fill_lost`), the detector at its default paramset in `geometry`,
    each eye through `_insert_trace`, and the conjunction through
    `_conjunction_trace` and `_insert_trace` given both eyes. The one input
    the stage has and this has not is a screen region (`field_deg`): a
    reference recording comes with no rig record.

    **Why the stage's code and not a re-derivation.** Until 2026-11-19 Part 3
    measured stored amplitudes with a helper of its own, and it drifted twice
    from the stage: plain `measure` where the stage has called
    `measure_event_run` since the eye piece, and gaze whose lost samples were
    never filled. It reported 22, 105 and 31 contradictions where the stage
    stored 0, 0 and 6 (design spec `2026-11-19-two-eye-label-design.md`)."""
    from wl_xpreproc.eye.calibration import apply_map
    from wl_xpreproc.eye.detect.geometry import TRUE_ANGLE
    from wl_xpreproc.eye.detect.glitch import repair_glitches
    from wl_xpreproc.eye.detect.registry import get_detector
    from wl_xpreproc.eye.detect.validity import (
        DEFAULT_VALIDITY_PARAMS, fill_lost, frame_numbers, rows_across_gaps, validity_labels,
    )
    from wl_xpreproc.eye.detect.velocity import local_velocity, velocity
    from wl_xpreproc.schema import detect as detect_schema

    detector = get_detector(detector_name)
    params = {**detect_schema._eye_detection_params(detector), "geometry": geometry}
    detector_params = detect_schema._params_for(detector, params)
    fs_hz = recording.fs_hz
    per_eye, spans = {}, {}
    for eye in ("left", "right"):
        gaze, repaired = repair_glitches(apply_map(_scaled_affine_map(scale), raw[eye]), fs_hz,
                                         DEFAULT_VALIDITY_PARAMS.max_speed_deg_s,
                                         DEFAULT_VALIDITY_PARAMS.max_glitch_ms)
        offered = validity_labels(gaze, velocity(gaze, fs_hz), loss[eye], recording.frame_gaps,
                                  DEFAULT_VALIDITY_PARAMS, fs_hz=fs_hz, repaired=repaired).labels
        gaze = fill_lost(gaze, offered, frame_numbers(len(gaze), recording.frame_gaps),
                         rows_across_gaps(len(gaze), recording.frame_gaps))
        v = velocity(gaze, fs_hz)
        measured_v = local_velocity(gaze, fs_hz) if geometry == TRUE_ANGLE else v
        spans[eye] = detector.detect(gaze, measured_v if detector.detects_in_geometry else v, offered,
                                     fs_hz, detector_params)
        per_eye[eye] = (gaze, measured_v, offered)

    rows = {}
    for eye in ("left", "right"):
        sink = _CapturedInserts()
        gaze, v, offered = per_eye[eye]
        detect_schema.EyeDetection._insert_trace(sink, {}, eye, gaze, v, offered, spans[eye], fs_hz,
                                                 detector, detector_params, geometry=geometry)
        rows[eye] = sink.rows
    intervals, kept, _source, fill = detect_schema._conjunction_trace(
        spans, per_eye, detector, params, detector_params, fs_hz)
    sink = _CapturedInserts()
    gaze, v, _offered = per_eye["left"]
    detect_schema.EyeDetection._insert_trace(
        sink, {}, "conjunction", gaze, v, fill, intervals, fs_hz, detector, detector_params,
        kept={(run.start, run.stop): (eye, *per_eye[eye]) for eye, run in kept}, eyes=per_eye,
        geometry=geometry)
    rows["conjunction"] = sink.rows
    return rows, spans


def test_the_run_count_measured_against_the_reference_recording(capsys):
    """Design spec section 5, verbatim: "That figure is extrapolated from
    typical saccade rates, not measured -- nothing has run a detector on a
    real recording yet." This runs one, following `tests/eye/test_bhv2.py::
    test_a_real_monkeylogic_file_parses_to_the_observed_values`'s own idiom:
    an env-var-gated real-file test, skipped everywhere the file is not
    present, and never committed regardless.

    **Timing, measured directly, so nobody mistakes this for a hang.** The
    file is 633 MB, 1,177,799 rows. Reading it takes five column-selective
    passes -- `read_ohdpi` once (frame numbers, seconds, the sync word),
    `purkinje_vector` once per eye, `read_tracker_loss` once per eye (its
    seven columns) -- and this test times and prints that total. Measured on
    this machine: ~8 s for the four passes it took until 2026-10-11, when
    one `DataQuality` read became two reads of the loss columns.
    Everything downstream
    (masking, detecting, encoding, at every scale this test uses) runs in
    well under a second per pass, because it is pure in-memory numpy once the
    columns are in hand -- which is also why the sweep below re-reads
    nothing: `raw["left"]`/`raw["right"]`/`loss` are read ONCE and every
    scale after that is `apply_map` on the same arrays.

    **Why a scale can be chosen at all without a validated calibration for
    this recording.** `detect_engbert_kliegl` thresholds
    `(v_x/eta_x)**2 + (v_y/eta_y)**2` against 1, where
    `eta_x = lambda_ * _median_scale(v_x)` (and likewise for y).
    `velocity()` is linear in gaze and `_median_scale` is homogeneous of
    degree 1 (`sqrt(median(v**2) - median(v)**2)` scales exactly with `|v|`),
    so scaling gaze by any positive constant scales `v` and both `eta`s by
    that same constant and the ratio -- hence the detected span set -- is
    unchanged, GIVEN A FIXED validity mask. That is verified directly below,
    not assumed. `validity_labels` is a different story: its region and
    speed criteria (`ValidityParams.region_half_width_deg`/
    `region_half_height_deg`/`max_speed_deg_s`) are ABSOLUTE degrees, so a
    different scale changes which samples the mask claims, which can change
    what the detector ever sees. Part 1 below demonstrates the invariant
    that IS true (fixed mask, two scales, byte-identical spans); Part 2
    measures the sensitivity that remains once the mask is allowed to
    respond to scale, which is the real uncertainty on the number this test
    surfaces, honestly, alongside it.

    **Part 3 checks every stored event row's label against its own stored
    amplitude**, which is the defect the conjunction's old precedence rule
    left behind: the label was the two eyes' consensus of two full-event
    amplitudes and the amplitude was the left eye's over the shorter
    intersection, so 12.3% of conjunction event rows stored a pair that
    contradicted itself while both eyes' own traces stored 0. A sample
    would have missed it -- seven rows in eight agreed -- so this asserts
    over every row of all three traces. It also prints each trace's median
    event amplitude and duration, which is where the conjunction's
    systematically SMALLER amplitudes (its interval is the intersection, and
    so shorter than either eye's own event) stop being an argument and
    become a measurement.

    **Since 2026-11-19 Part 3 counts the rows the stage's own code stores**
    (`_stored_rows`), at the default paramset, on gaze whose lost samples are
    filled as `make()` fills them. Its own measuring helper had drifted twice:
    plain `measure` where the stage calls `measure_event_run`, and unfilled
    gaze. So, from 2026-11-07, it reported 22, 105 and 31 contradictions while
    the stage stored 0, 0 and 6, and no merge ran it to see either (design
    spec `2026-11-19-two-eye-label-design.md`).

    **What is not measured here.** One detector of seven (Engbert-Kliegl,
    this subsystem's zero-dependency baseline); the other six may disagree
    substantially, in either direction, on run count as well as on
    agreement. And the saccade/microsaccade SPLIT -- unlike the run count --
    is not scale-invariant: `classify` thresholds absolute degrees, so it
    depends on exactly the calibration scale this recording does not have.
    Part 1 measures that dependence directly too.
    """
    sample = os.environ.get("WLXPP_OHDPI_REFERENCE")
    if not sample:
        pytest.skip(
            "WLXPP_OHDPI_REFERENCE is not set. Point it at a real OpenIrisDPI "
            "recording's raw .txt file to run this test -- the reference "
            "recording this repository's design spec measures against is "
            "OpenIris-2024Jul31-114628.txt (633 MB, 1,177,799 rows, ~39.3 "
            "minutes at ~500 Hz), from this lab's own "
            "~/Downloads/Tutorial/OpenIris-2024Jul31-114628/ tutorial "
            "materials -- see design spec section 5. Never commit that file."
        )

    from wl_xpreproc.eye.calibration import apply_map
    from wl_xpreproc.eye.detect.engbert_kliegl import DEFAULT_EK_PARAMS
    from wl_xpreproc.eye.detect.labels import Label
    from wl_xpreproc.eye.detect.measure import classify
    from wl_xpreproc.eye.detect.registry import get_detector
    from wl_xpreproc.eye.detect.velocity import velocity
    from wl_xpreproc.eye.gaze import purkinje_vector
    from wl_xpreproc.eye.ohdpi import read_ohdpi, read_tracker_loss
    from wl_xpreproc.schema.detect import _conjunction_label, _conjunction_runs, _overlapping

    t0 = time.monotonic()
    recording = read_ohdpi(sample)
    raw = {"left": purkinje_vector(sample, "Left"), "right": purkinje_vector(sample, "Right")}
    loss = {"left": read_tracker_loss(sample, "Left"), "right": read_tracker_loss(sample, "Right")}
    read_s = time.monotonic() - t0

    # The scale heuristic (this test's own honesty requirement: STATE it,
    # rather than just using it). Chosen, not fit: the pooled 99th percentile
    # of |raw Purkinje difference|, over both eyes, is placed at 15 degrees --
    # inside both `region_half_width_deg=20.0` and the tighter
    # `region_half_height_deg=15.0`, with margin, so "the bulk of the trace"
    # sits inside the plausible region rather than at its very edge. The
    # frames the tracker lost are counted in it: `test_otero_millan_
    # validation.py::_SCALE_P99_AT_DEG` says by how much, and why it stays.
    pooled_abs_x = np.concatenate([np.abs(raw["left"][:, 0]), np.abs(raw["right"][:, 0])])
    pooled_abs_y = np.concatenate([np.abs(raw["left"][:, 1]), np.abs(raw["right"][:, 1])])
    p99_x, p99_y = float(np.percentile(pooled_abs_x, 99)), float(np.percentile(pooled_abs_y, 99))
    scale_ref = 15.0 / max(p99_x, p99_y)

    left_gaze, left_v, left_mask = _mask_and_velocity(
        raw["left"], loss["left"], recording.fs_hz, recording.frame_gaps, scale_ref
    )
    right_gaze, right_v, right_mask = _mask_and_velocity(
        raw["right"], loss["right"], recording.fs_hz, recording.frame_gaps, scale_ref
    )
    left_spans = _detect(left_gaze, left_v, left_mask, recording.fs_hz)
    right_spans = _detect(right_gaze, right_v, right_mask, recording.fs_hz)
    # Both the filtered conjunction and the raw intersection, so the finding
    # this floor closes stays MEASURED on real data rather than remembered
    # from a fix report: `floor=1` is exactly the `stop > start` test
    # `_overlapping` applied before finding H3, so their difference IS the
    # set of spans that used to be stored as events neither eye's own
    # detector would have accepted. Printed and asserted below.
    # `unfloored_spans` stays on `_overlapping` directly, deliberately: it
    # exists to isolate the H3 floor's own effect, and Engbert-Kliegl's
    # single kind makes `_overlapping` and `_conjunction_runs` produce the
    # same spans at any floor (`_conjunction_runs`'s own docstring), so
    # nothing about the kind-grouping question below is exercised either way
    # here.
    #
    # The conjunction's LABEL rule is the real one, built the way
    # `EyeDetection.make()` builds it -- `_conjunction_label` over the LEFT
    # eye's gaze, since that is the trace the conjunction is measured from.
    # `conjunction_spans` itself now goes through `_conjunction_runs`, not
    # `_overlapping` directly (conjunction-shape fix round, finding 6): that
    # is the function `EyeDetection.make()` actually calls, so the agreement
    # asserted at the end of this test is asserted against production's own
    # path end to end, not a pre-branch stand-in that happens to agree with
    # it only because this detector emits one kind.
    conjunction_label = _conjunction_label(
        get_detector("engbert_kliegl"),
        {"microsaccade_max_deg": DEFAULT_EK_PARAMS.microsaccade_max_deg},
        left_gaze,
    )
    conjunction_spans = _conjunction_runs(
        left_spans, right_spans, DEFAULT_EK_PARAMS.min_duration_samples, conjunction_label
    )
    unfloored_spans = _overlapping(left_spans, right_spans, 1, conjunction_label)

    left_runs, left_n_sacc, left_n_micro = _encode(left_mask, left_spans)
    right_runs, right_n_sacc, right_n_micro = _encode(right_mask, right_spans)
    # Conjunction measurement borrows the LEFT eye's own gaze/velocity, exactly
    # as `EyeDetection.make()`'s own comment states: "there is no cyclopean
    # trace any calibration in this codebase ever validated."
    conj_runs, conj_n_sacc, conj_n_micro = _encode(left_mask, conjunction_spans)
    total_runs = len(left_runs) + len(right_runs) + len(conj_runs)

    # --- Part 1: fixed-mask scale invariance (left eye), and what it costs to
    # give the fixed mask up. `scale_b` is `3 * scale_ref` -- an arbitrary but
    # clearly different positive constant; the argument in this test's own
    # docstring holds for ANY positive constant, so nothing here is tuned to
    # make it come out identical.
    scale_b = 3.0 * scale_ref
    gaze_b = apply_map(_scaled_affine_map(scale_b), raw["left"])
    v_b = velocity(gaze_b, recording.fs_hz)
    # `left_mask` REUSED, not recomputed.
    spans_b_fixed_mask = _detect(gaze_b, v_b, left_mask, recording.fs_hz)

    # The saccade/microsaccade split at the two scales, over the SAME fixed
    # spans -- the concrete demonstration that the split (unlike the count)
    # depends on scale: `classify` sees 3x the amplitude at `scale_b`.
    _, n_sacc_b, n_micro_b = _encode(left_mask, spans_b_fixed_mask)

    # --- Part 3: the label/amplitude agreement this round exists to close,
    # and the amplitude shift it makes visible. Every STORED event row, from
    # the stage's own code at the default paramset (`_stored_rows`), against
    # the label stored beside it.
    threshold = DEFAULT_EK_PARAMS.microsaccade_max_deg
    stored, stored_spans = _stored_rows("engbert_kliegl", raw, loss, recording, scale_ref, DEFAULT_GEOMETRY)
    # No two of the detector's runs touch: a run opening on the landing sample
    # a carried loss gave the run before it is the same movement, and a stored
    # trace merging two touching runs labelled the whole by its parts (the
    # final review's I1, 2026-11-19: three such pairs on the left eye and two
    # on the right of this recording, with its glitches repaired as the stage
    # repairs them).
    touching = {eye: [(a.stop, b.start) for a, b in zip(runs, runs[1:]) if a.stop >= b.start]
                for eye, runs in stored_spans.items()}
    measured = {
        trace_name: [row for row in rows
                     if row["label"] in ("saccade", "microsaccade") and row["amplitude_deg"] is not None]
        for trace_name, rows in stored.items()
    }
    contradictions = {
        trace_name: [
            (row, row["amplitude_deg"])
            for row in events
            if classify(row["amplitude_deg"], threshold).value != row["label"]
        ]
        for trace_name, events in measured.items()
    }

    with capsys.disabled():
        print(f"\n  reference recording: {sample}")
        print(
            f"  {recording.n_frames} frames, {recording.fs_hz:.2f} Hz, "
            f"{recording.n_frames / recording.fs_hz / 60:.1f} min, "
            f"{len(recording.frame_gaps)} frame gap(s)"
        )
        print(f"  file read: {read_s:.1f}s over 5 column-selective passes")
        print(
            f"  scale heuristic: {scale_ref:.6g} deg/px ({1 / scale_ref:.2f} px/deg) -- "
            f"pooled p99 |raw| is ({p99_x:.1f}, {p99_y:.1f}) px, placed at 15 deg"
        )
        print(
            f"  Part 1 -- fixed mask, scale x1 vs x3: spans identical = "
            f"{_bounds(spans_b_fixed_mask) == _bounds(left_spans)} "
            f"({len(left_spans)} spans each); "
            f"saccade/microsaccade split at x1 = {left_n_sacc}/{left_n_micro}, at x3 = "
            f"{n_sacc_b}/{n_micro_b} (same events, different degrees, different split)"
        )
        floor = DEFAULT_EK_PARAMS.min_duration_samples
        print(
            f"  conjunction duration floor (finding H3): {len(unfloored_spans)} raw "
            f"intersections, {len(unfloored_spans) - len(conjunction_spans)} dropped "
            f"below the {floor}-sample floor "
            f"({sum(1 for r in unfloored_spans if r.stop - r.start == 1)} exactly one "
            f"sample, "
            f"{sum(1 for r in unfloored_spans if 1 < r.stop - r.start < floor)} of "
            f"2-{floor - 1})"
        )
        print("  runs measured at the reference scale, engbert_kliegl, default params:")
        for trace_name, runs, n_sacc, n_micro in (
            ("left", left_runs, left_n_sacc, left_n_micro),
            ("right", right_runs, right_n_sacc, right_n_micro),
            ("conjunction", conj_runs, conj_n_sacc, conj_n_micro),
        ):
            other = len(runs) - n_sacc - n_micro
            print(
                f"    {trace_name:11s} {len(runs):6d} runs "
                f"({n_sacc} saccade, {n_micro} microsaccade, {other} fixation)"
            )
        print(f"    TOTAL (1 detector x 3 traces): {total_runs}")

        print(
            "  Part 3 -- stored label vs stored amplitude, and the "
            f"conjunction's amplitude shift (cut at {threshold} deg):"
        )
        for trace_name in ("left", "right", "conjunction"):
            events = measured[trace_name]
            amplitudes = np.array([row["amplitude_deg"] for row in events])
            durations = np.array([row["run_stop"] - row["run_start"] for row in events])
            print(
                f"    {trace_name:11s} {len(contradictions[trace_name])}/{len(events)} event "
                f"rows whose label contradicts their own amplitude; "
                f"median amplitude {np.median(amplitudes):.3f} deg over "
                f"{np.median(durations):.0f} samples"
            )

        # --- Part 2: scale-sensitivity sweep, mask RECOMPUTED per scale
        # (left eye only -- right/conjunction agree with it within a few
        # percent at the reference scale printed above, and are not re-swept
        # here to keep this test's own runtime small).
        print("  Part 2 -- scale-sensitivity sweep, left eye, mask recomputed per scale:")
        for mult in (0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0):
            scale = scale_ref * mult
            gaze, v, mask = _mask_and_velocity(
                raw["left"], loss["left"], recording.fs_hz, recording.frame_gaps, scale
            )
            spans = _detect(gaze, v, mask, recording.fs_hz)
            runs, _, _ = _encode(mask, spans)
            frac_invalid = float(np.mean(mask == Label.INVALID))
            print(
                f"    x{mult:<4.2f} scale={scale:.6g}  frac_invalid={frac_invalid:.4f}  "
                f"runs={len(runs)}"
            )

    # The claim this whole test exists to check: identical spans under a
    # fixed mask, regardless of scale. If this ever fails, STOP -- per this
    # task's own brief -- and do not trust any number here until it is
    # explained; it would mean the scale-invariance argument in this test's
    # own docstring is wrong.
    # BOUNDARIES, not whole `Run`s: the detector now labels its own
    # intervals, and `classify` thresholds an ABSOLUTE degree amplitude, so
    # the same events split differently at 3x the scale -- printed above, and
    # exactly what this test's own docstring says is not scale-invariant.
    # Comparing whole `Run`s here would conflate the two claims and fail on
    # the one that was never made.
    assert _bounds(spans_b_fixed_mask) == _bounds(left_spans)

    # Finding H3, on REAL data rather than on the two synthetic boundary
    # cases `test_the_conjunction_inherits_the_detectors_own_minimum_
    # duration` covers: no stored conjunction event may be shorter than the
    # detector's own floor, and the raw intersection genuinely contains such
    # spans (402 of 4,952 when this was measured; 279 of 4,495 on the mask
    # since 2026-10-11, and 261 of 4,340 with each blink's flanks padded),
    # so this is not vacuous.
    assert all(
        stop - start >= DEFAULT_EK_PARAMS.min_duration_samples
        for start, stop in _bounds(conjunction_spans)
    )
    assert any(
        stop - start < DEFAULT_EK_PARAMS.min_duration_samples
        for start, stop in _bounds(unfloored_spans)
    ), "the raw intersection has no sub-floor span, so the floor above proves nothing here"

    # THE assertion this fix round exists for, and it is over EVERY event row
    # of every trace rather than a sample of them: the previous rule's
    # contradiction rate was 12.3% on the conjunction and 0% on both eyes, so
    # a spot check would have found agreement on 7 rows out of 8 and reported
    # the trace healthy.
    #
    # `classify` over the STORED amplitude, not over a re-derivation of it:
    # design spec section 6.5 fits the main sequence from the stored
    # `amplitude_deg`/`peak_velocity_deg_s` pair while selecting rows by the
    # stored `label`, so a row saying `saccade` and storing 0.8 deg is what
    # actually poisons the fit, whatever any intermediate value said.
    assert touching == {"left": [], "right": []}, touching
    for trace_name in ("left", "right", "conjunction"):
        offenders = contradictions[trace_name]
        assert not offenders, (
            f"{len(offenders)} of {len(measured[trace_name])} {trace_name} event rows store a "
            f"label their own amplitude contradicts, e.g. {offenders[0][0]['label']} at "
            f"{offenders[0][1]:.3f} deg against a {threshold} deg cut"
        )
    # Not vacuous: both labels really are produced on every trace, so the
    # loop above is deciding between two live answers on every row rather
    # than confirming a trace that only ever says one thing.
    for n_sacc, n_micro in (
        (left_n_sacc, left_n_micro), (right_n_sacc, right_n_micro), (conj_n_sacc, conj_n_micro)
    ):
        assert n_sacc and n_micro

    # A generous ceiling, not a pin (the measured total is printed above, and
    # is far below this): the point of this test is to SURFACE the number,
    # and asserting a tight figure nobody has measured before would invent a
    # precision this measurement does not have. 100,000 is roughly 2.7x the
    # measured total -- enough headroom for the sweep's own plausible range,
    # nowhere near the ~3.5M a truly broken encoder (one run per sample, on
    # every trace) would produce.
    assert total_runs < 100_000


def test_the_run_encoding_stays_far_below_one_run_per_sample(stepped_session):
    """A guard on the ENCODING alone, not on biological event rates: CI never
    has the real recording (`WLXPP_OHDPI_REFERENCE`, above, is unset there), so
    without this the run/sample ratio is unguarded in CI specifically. This
    says nothing about how many runs a real session should have, and nothing
    about the figure `test_the_run_count_measured_against_the_reference_
    recording` measures above -- only that `runs_from_labels`' own
    maximal-run guarantee holds on a real populated table, so a regression
    that stopped merging adjacent same-label samples (e.g. one run per
    sample) would fail here, loudly, long before anyone reached for the
    design spec's own number.
    """
    from wl_xpreproc.schema import detect

    session_key, _report, _ = stepped_session
    # Every detector: the run/sample ratio is a claim about the ENCODING, and
    # a detector that fired on nearly every sample would blow past this bound
    # whichever one it is.
    for name, trace in [(n, t) for n in _detector_names()
                        for t in ("left", "right", "conjunction")]:
        where = {**session_key, "trace": trace, **_detector(name)}
        row = (detect.EyeDetection & where).fetch1()
        runs = (detect.EyeDetection.Run & where).to_dicts()
        # "Far below" deliberately loose: `stepped_session` plants exactly 3
        # (left/conjunction) or 4 (right, via `_inject_right_eye_only_step`)
        # events in an otherwise-still trace, so a healthy encoding merges
        # long fixation stretches into single runs and lands near a dozen
        # runs total, not thousands -- only a broken encoder, or a detector
        # firing on nearly every sample, would come anywhere near this bound.
        assert len(runs) < row["n_samples"] / 10, (name, trace)


def _delete_fixture_paramset(name: str) -> None:
    """Both multi-kind tests' own cleanup, keyed by the fixture's NAME rather
    than a paramset index the caller captured earlier -- and that difference
    is the fix, not a stylistic choice (fix round 2, on top of fix round 1's
    own pin).

    **Round 1 captured `idx` by calling the patched `register_default_
    paramsets()` as the first statement inside the `with` block, BEFORE
    `try`.** That call is exactly what INSERTS this fixture's `ParamSet` row
    (`_register_default_paramsets_including`'s own dict comprehension), and
    it runs the round-1 pin assertion LAST, after the insert. So the one
    scenario the pin exists to catch -- the real `register_default_
    paramsets` diverging from this hand copy -- raised from BEFORE `try`,
    `finally` never ran, and the just-inserted row leaked. Confirmed
    directly (review's own reproduction, and re-confirmed here before this
    fix was written): mutate the copy's `engbert_kliegl` defaults, force the
    pin to fire, and the fixture's `ParamSet` row survives the test.

    **The fix moves `idx`'s own capture to the FIRST statement INSIDE
    `try`** (see both tests below), so a pin failure there -- which happens
    strictly after the insert, since the insert is what the very call
    computing `idx` performs -- now unwinds through `finally`. But `finally`
    itself must not need to already know `idx`: if the pin failed while
    computing it, the LOCAL VARIABLE `idx` in the test's own frame was never
    assigned (the assignment's right-hand side raised before binding), so a
    `finally` that referenced it would raise a SECOND, masking exception
    (`UnboundLocalError`) instead of running the delete at all -- exactly
    the "early failure must not raise a second exception out of `finally`"
    hazard this round's own instructions warn about.

    **So this cleanup does not take `idx` as an argument, and does not
    write anything before it deletes.** It reads `paramset.ParamSet`
    (`eye_detection` rows only), filters in Python for whichever one (if
    any) has THIS fixture's own name in its stored `params['detector']`, and
    deletes that row if one exists. A pure SELECT plus a conditional
    DELETE-of-what-was-found: nothing here can insert, so nothing here can
    leave a partial write for a later step to depend on (fix round 1's own
    concern, about `_detector`/`register_default_paramsets` as `finally`'s
    first statement, stays fixed rather than reappearing in a new shape) --
    and if the fixture's row was never inserted at all, the filter simply
    finds nothing and this returns having done nothing, rather than raising.
    """
    from wl_xpreproc.schema import paramset

    rows = (paramset.ParamSet & {"paramset_type": "eye_detection"}).to_dicts()
    stale = [row for row in rows if row["params"].get("detector") == name]
    for row in stale:
        (paramset.ParamSet
         & {"paramset_type": "eye_detection", "paramset_idx": row["paramset_idx"]}).delete()


def test_a_multi_kind_detector_populates_and_keeps_its_vocabulary(stepped_session, prefix):
    """The four blocked detectors, in the only form that exists today.

    Registered through `DETECTORS` and driven by `daemon.run_once()`, never
    by `make()` -- stage 1's worst defect was that nothing in production
    registered the detection paramsets, so both `key_source`s named zero
    candidates and the subsystem wrote no rows while every test that
    registered its own paramsets passed.

    The fixture's vocabulary below, `{saccade, pso, fixation}`, is not an
    arbitrary shape: it is exactly Nystrom-Holmqvist's own declared
    vocabulary (design spec `2026-09-05-conjunction-shape-design.md` section
    3, "What each detector produces") -- one of the four detectors this task
    exists to prove are unblocked.

    **`register_default_paramsets` is patched for the span of this test, and
    that means this test does NOT drive the real function's own handling of
    a newly registered name -- only Tasks 1-4's own conjunction-shape code
    does, through the real, unpatched `daemon.run_once()`.** The real
    function's `defaults` dict cannot know this fixture's name (see
    `_register_default_paramsets_including`'s own docstring for why, and for
    the `KeyError` that is out of this task's scope to fix); the patch exists
    only so a fixture detector CAN be registered at all. What is not skipped:
    the patch's own `engbert_kliegl`/`otero_millan` handling is asserted
    equal to the real function's, every time it runs, so a future change to
    the real function that this hand copy fails to follow is caught here
    rather than silently trusted.

    **`DETECTORS` and `register_default_paramsets` are both restored via
    `unittest.mock.patch` context managers, not a bare try/finally.**
    `DETECTORS` is process-wide module state shared across the whole test
    session -- `test_the_registered_paramsets_match_the_detector_registry`
    and every `_detector_names()`-driven test in this file read it live -- so
    a leaked entry here would corrupt the registry's own completeness claim
    in unrelated tests, and could make test order significant. A correctly
    written `try/finally` around the body below would restore just as
    reliably on any exception raised inside it; `patch.dict`/`patch.object`
    are used instead because they give that identical guarantee while
    matching a precedent this codebase already has for the exact same
    dict (`tests/schema/test_consensus_populate.py:466`'s
    `patch.dict(DETECTORS, {"otero_millan": narrowed})`), rather than
    hand-rolling a second mechanism, with a second chance to misname the key
    in a `del`, for the same job.

    **The fixture's OWN `EyeDetection` rows are deleted before this test
    ends, GLOBALLY rather than scoped to `stepped_session` alone, and that
    is load-bearing rather than tidiness.** `EyeDetection.key_source` crosses
    every `eye_validity` row EVER computed in this shared `t_` schema against
    every `eye_detection` paramset -- not only `stepped_session`'s own -- so
    registering `"two_kinds"` and calling `daemon.run_once()` computes it for
    every OTHER module-scoped session this file's own earlier tests already
    realized too (confirmed directly: `populated` on this call is not
    explained by `stepped_session`'s three traces alone). `DETECTORS` itself
    unwinds cleanly on its own, but the ROWS those other sessions' detections
    wrote do not, and `consensus.DetectorAgreement.key_source` crosses every
    PAIR of `EyeDetection` rows regardless of which session they came from --
    so a later test in THIS file registering a different fixture name found
    `DetectorNotRegistered` on `"two_kinds"` (this task's own investigation,
    before this cleanup existed): a stale `EyeDetection` row this fixture
    left behind was still `status='computed'`, `DetectorAgreement`'s
    key_source paired it against the newer fixture, and `get_detector
    ("two_kinds")` failed because `DETECTORS` -- correctly -- no longer had
    it. Deleting by this fixture's own registered `paramset_idx` alone, with
    no session restriction, removes every `EyeDetection` row this fixture
    ever wrote and cascades (a real DataJoint dependency, not an ad hoc
    join: `consensus.py::DetectorAgreement` declares `-> detect.EyeDetection
    .proj(paramset_a='paramset_idx')` and `-> ...proj(paramset_b=...)`
    twice) to every `DetectorAgreement` row that named it, in either
    position, for any session -- which is what makes this fixture leave no
    candidate for a later `key_source` to ever cross again.
    """
    from dataclasses import replace
    from unittest.mock import patch

    from wl_xpreproc import daemon
    from wl_xpreproc.eye.detect.labels import Label, LabelledInterval
    from wl_xpreproc.eye.detect.registry import DETECTORS
    from wl_xpreproc.schema import detect

    def detect_two_kinds(
        gaze_deg, velocity_deg_s, available, fs_hz, params: EngbertKlieglParams
    ):
        """A saccade with a glissade on its tail, in both eyes, at the same
        samples -- the lens ringing this instrument's own design spec says
        this rig records after every real saccade (`2026-08-31-saccade-
        detection-design.md` section 2.5)."""
        return [
            LabelledInterval(1000, 1060, Label.SACCADE),
            LabelledInterval(1060, 1090, Label.PSO),
        ]

    fake = replace(
        DETECTORS["engbert_kliegl"],
        name="two_kinds",
        vocabulary=frozenset({Label.SACCADE, Label.PSO, Label.FIXATION}),
        run=detect_two_kinds,
    )
    session_key, _report, _ = stepped_session

    with (
        patch.dict(DETECTORS, {"two_kinds": fake}),
    ):
        try:
            # First statement INSIDE `try`, not before it: this call is
            # what INSERTS the fixture's own `ParamSet` row, and an insert
            # that happens outside the region `finally` protects leaks the
            # row when anything after it raises.
            #
            # **This is now the REAL `register_default_paramsets`.** It was a
            # hand copy of that function, patched over it for the span of
            # these two tests, because the real one kept a hardcoded
            # `defaults` dict that raised `KeyError` for any name not in it.
            # A test driving a copy of the thing it claims to exercise is
            # stage 1's worst defect in miniature -- there, every test
            # registered its own paramsets, which is exactly why nobody
            # noticed production registered none. `registry.Detector` now
            # carries its own defaults, so the real function handles a
            # fixture detector with no special case and the copy is gone.
            idx = detect.register_default_paramsets()["two_kinds"]

            daemon.run_once(prefix=prefix)

            rows = (
                detect.EyeDetection.Run
                & {**session_key, "trace": "conjunction", "paramset_idx": idx}
            ).to_dicts(order_by="run_index")

            labels = {r["label"] for r in rows}
            # THE shape rule: the conjunction's vocabulary is the detector's.
            assert "pso" in labels, "the binocular glissade was dropped or renamed"
            assert "saccade" in labels

            pso_rows = [r for r in rows if r["label"] == "pso"]
            assert len(pso_rows) == 1
            assert (pso_rows[0]["run_start"], pso_rows[0]["run_stop"]) == (1060, 1090)

            # A `pso` run stores NULL amplitude -- `_run_row` measures only
            # `saccade`/`microsaccade` (design spec section 4) -- so the
            # 12.3% label/amplitude contradiction stage 1 found (section 1.1)
            # is unreachable for it. There is no amplitude to contradict.
            assert pso_rows[0]["amplitude_deg"] is None
            assert pso_rows[0]["peak_velocity_deg_s"] is None

            saccade_rows = [r for r in rows if r["label"] == "saccade"]
            assert saccade_rows[0]["amplitude_deg"] is not None
        finally:
            # By NAME, not by the `idx` above -- which this block must not
            # depend on, since a pin failure while computing it means `idx`
            # was never bound in this frame at all. Deleting `EyeDetection`
            # alone (this task's own first attempt, before either fix round)
            # leaves the paramset registered with no detection to show for
            # it, so `EyeDetection.key_source` reads it as PENDING again on
            # every later `daemon.run_once()` in the suite -- and forever
            # failing, since `DETECTORS["two_kinds"]` is gone by then.
            # Deleting the `ParamSet` row instead cascades (a real
            # dependency: `EyeDetection` declares a bare `-> paramset.
            # ParamSet` for its detector reference) through `EyeDetection`,
            # `EyeDetection.Run` and any `DetectorAgreement` row that named
            # it, in one call, and removes it from `key_source` entirely
            # rather than merely un-computing it.
            _delete_fixture_paramset("two_kinds")


def test_a_multi_kind_detector_writes_all_three_traces(stepped_session, prefix):
    """`EyeDetection.make()` inserts `left` and `right` BEFORE the conjunction
    branch, and DataJoint's `AutoPopulate._populate1` wraps the whole call in
    a transaction and cancels it on any exception. So the old raise did not
    yield per-eye data awaiting a conjunction -- it yielded NO rows at all,
    silently, with the failure visible only in `run_once`'s error list.

    This asserts the outcome that failure mode denied. See
    `test_a_multi_kind_detector_populates_and_keeps_its_vocabulary` above for
    why the fixture's vocabulary is shaped the way it is, why
    `register_default_paramsets` and `DETECTORS` are both patched here rather
    than mutated with a bare try/finally, and why this fixture's own
    `EyeDetection` rows are deleted globally (not scoped to `stepped_session`)
    before the test ends -- a distinct name from that test's own `"two_kinds"`
    (`"two_kinds_traces"`) so the two never collide mid-suite, but the exact
    same GLOBAL cleanup either one skipping would leave for the other to find
    as a stale, no-longer-registered `DetectorAgreement` pairing.
    """
    from dataclasses import replace
    from unittest.mock import patch

    from wl_xpreproc import daemon
    from wl_xpreproc.eye.detect.labels import Label, LabelledInterval
    from wl_xpreproc.eye.detect.registry import DETECTORS
    from wl_xpreproc.schema import detect

    def detect_two_kinds(
        gaze_deg, velocity_deg_s, available, fs_hz, params: EngbertKlieglParams
    ):
        return [
            LabelledInterval(1000, 1060, Label.SACCADE),
            LabelledInterval(1060, 1090, Label.PSO),
        ]

    fake = replace(
        DETECTORS["engbert_kliegl"],
        name="two_kinds_traces",
        vocabulary=frozenset({Label.SACCADE, Label.PSO, Label.FIXATION}),
        run=detect_two_kinds,
    )
    session_key, _report, _ = stepped_session

    # See the sibling test's own comment above its identical line for why
    # this is captured before `"two_kinds_traces"` is added to `DETECTORS`.
    real_registered = detect.register_default_paramsets()

    with (
        patch.dict(DETECTORS, {"two_kinds_traces": fake}),
    ):
        try:
            # See the sibling test's own comment above its identical line
            # (fix round 2) for why this is the first statement INSIDE
            # `try` rather than before it.
            idx = detect.register_default_paramsets()["two_kinds_traces"]

            report = daemon.run_once(prefix=prefix)
            errors = report["errors"]

            traces = set(
                (detect.EyeDetection & {**session_key, "paramset_idx": idx})
                .to_arrays("trace")
            )
            assert traces == {"left", "right", "conjunction"}
            # `daemon.py::run_once` formats each error as
            # `f"{table.__name__} {key}: {err}"` (confirmed by reading it),
            # and `key` carries `paramset_idx` (on an `EyeDetection` error) or
            # `paramset_a`/`paramset_b` (on a `DetectorAgreement` one) -- an
            # INT, never this fixture's NAME. Matching on `"two_kinds_traces"`
            # itself (this task's first draft) happens to catch the exact
            # regression this test is named for -- `DetectorNotRegistered`
            # spells out every currently-registered name, including this
            # one, in its own message -- but would silently let through any
            # OTHER error this fixture caused, `UnknownLabelKind` among them,
            # since nothing about that exception mentions this fixture by
            # name. Matching on `idx` the way the daemon actually renders it
            # is what makes this assertion mean what it appears to mean; the
            # `traces` assertion above remains the one that actually pins
            # ALL THREE traces got written, which no error-string match can
            # substitute for.
            assert not [
                e for e in errors
                if f"'paramset_idx': {idx}" in e
                or f"'paramset_a': {idx}" in e
                or f"'paramset_b': {idx}" in e
            ]
        finally:
            # See the sibling test's own `finally`, and `_delete_fixture_
            # paramset`'s own docstring, for why this is by NAME rather
            # than by the `idx` above, which this block must not depend on.
            _delete_fixture_paramset("two_kinds_traces")


def test_nystrom_holmqvist_populates_all_three_traces(stepped_session, prefix):
    """The first REAL multi-kind detector to reach the conjunction. Until
    2026-09-05 a `pso`-emitting detector could not produce a conjunction
    trace at all -- `_conjunction_label` raised, and because DataJoint wraps
    `make()` in a transaction and cancels it on any exception, it wrote no
    rows whatsoever, not even the per-eye traces inserted before the raise.

    Through `daemon.run_once()`, never `make()` by hand: stage 1's worst
    defect was that nothing in production registered the detection paramsets,
    and it stayed invisible because every test registered its own."""
    from wl_xpreproc import daemon
    from wl_xpreproc.schema import detect

    session_key, _report, _ = stepped_session

    daemon.run_once(prefix=prefix)

    traces = set(
        (detect.EyeDetection & {**session_key, **_detector("nystrom_holmqvist")})
        .to_arrays("trace")
    )
    assert traces == {"left", "right", "conjunction"}


def test_the_conjunction_of_a_pso_detector_can_carry_pso(stepped_session, prefix):
    """The shape rule, on a real detector: the conjunction's vocabulary is
    the detector's. A binocular glissade is stored as `pso`, not folded into
    a saccade and not dropped.

    **Asserted as a SUBSET rather than a presence, and that is not a choice
    -- `stepped_session` cannot produce a `pso` at all.** Design spec
    `2026-09-05-nystrom-holmqvist-design.md` section 9 item 1 records that
    this fixture's planted transitions are constant-velocity ramps with a
    hard stop and no post-saccadic excursion, so its conjunction carries no
    `pso` regardless of whether the detector's own glissade path works. What
    this test still checks, and is worth checking on its own, is that
    nothing OUTSIDE the declared vocabulary leaks in -- in particular
    `microsaccade`, which this detector's degenerate `{saccade}` saccadic
    slice must never let `classify` emit.

    **This test's own docstring used to say presence was "already pinned"
    by `test_a_multi_kind_detector_populates_and_keeps_its_vocabulary` --
    true of storage, not of this algorithm.** That test's fixture is a
    hand-written stand-in detector built to always emit `pso`; it proves
    `EyeDetection` can STORE a `pso` conjunction row, never that Nystrom-
    Holmqvist's own glissade search ever produces one.
    `test_a_real_saccade_and_glissade_produce_a_binocular_pso_conjunction_
    run`, below, is the test that closes that gap, on a fixture
    (`glissade_session`) built to contain a genuine post-saccadic wobble in
    both eyes."""
    from wl_xpreproc import daemon
    from wl_xpreproc.schema import detect

    session_key, _report, _ = stepped_session

    daemon.run_once(prefix=prefix)

    labels = set(
        (
            detect.EyeDetection.Run
            & {**session_key, "trace": "conjunction",
               **_detector("nystrom_holmqvist")}
        ).to_arrays("label")
    )
    assert labels <= {"saccade", "pso", "fixation", "blink", "invalid"}
    assert "microsaccade" not in labels, (
        "this detector's saccadic slice is `{saccade}` alone, so `classify` "
        "must never be asked and `microsaccade` must never be stored"
    )


def test_a_real_saccade_and_glissade_produce_a_binocular_pso_conjunction_run(
    glissade_session, prefix,
):
    """The presence pin the test above cannot give, and the one whole-branch
    review finding 4 asked for: on a fixture built to contain a genuine
    post-saccadic wobble in BOTH eyes (`glissade_session` /
    `_build_glissade_session`), the REAL Nystrom-Holmqvist detector's own
    conjunction actually carries `pso` -- not merely a subset check that
    would also pass on a trace containing none.

    `stepped_session` cannot stand in for this fixture (see the test above,
    and design spec section 9 item 1): its planted transitions have no
    post-saccadic excursion, so its conjunction carries no `pso` by
    construction, whether or not the real glissade search works.
    `test_a_multi_kind_detector_populates_and_keeps_its_vocabulary` pins
    presence too, but on a FIXTURE detector built to always emit `pso` --
    it proves the storage path, never that this algorithm's own glissade
    search fires on real data.

    Through `daemon.run_once()`, never `make()` by hand, matching every
    other test in this file."""
    from wl_xpreproc import daemon
    from wl_xpreproc.schema import detect

    session_key, _report = glissade_session

    daemon.run_once(prefix=prefix)

    labels = set(
        (
            detect.EyeDetection.Run
            & {**session_key, "trace": "conjunction",
               **_detector("nystrom_holmqvist")}
        ).to_arrays("label")
    )
    assert "pso" in labels, (
        "a saccade followed by a genuine binocular wobble must produce a "
        f"conjunction `pso` run; stored labels were {labels}"
    )


def test_a_binocular_slow_ramp_produces_a_pursuit_conjunction_run(pursuit_session, prefix):
    """The first `pursuit` in production (REMoDNaV spec section 4): on a
    fixture where both eyes follow a slow ramp, the real detector's own
    conjunction carries `pursuit`. Through `daemon.run_once()`, as every test
    in this file is."""
    from wl_xpreproc import daemon
    from wl_xpreproc.schema import detect

    session_key, _report = pursuit_session

    daemon.run_once(prefix=prefix)

    labels = set(
        (
            detect.EyeDetection.Run
            & {**session_key, "trace": "conjunction", **_detector("remodnav")}
        ).to_arrays("label")
    )
    assert "pursuit" in labels, (
        "a slow ramp both eyes follow must produce a conjunction `pursuit` "
        f"run; stored labels were {labels}"
    )

    # Where, not only whether. The ramp's rows come from the constants that
    # planted it; run indices are file rows, as the phantom and near-miss
    # tests read them through `_first_row_at`. More than half the ramp, not
    # merely touching it: with `pursuit` and `fixation` swapped in
    # `_fixation_or_pursuit`, the hold before the ramp became a conjunction
    # `pursuit` run reaching 25 rows into it, which an overlap check passes.
    ramp_start = _first_row_at(_PURSUIT_ONSET_S)
    ramp_stop = ramp_start + _PURSUIT_N_SUBSTEPS
    pursuit = [
        (r["run_start"], r["run_stop"])
        for r in (
            detect.EyeDetection.Run
            & {**session_key, "trace": "conjunction", "label": "pursuit", **_detector("remodnav")}
        ).to_dicts(order_by="run_index")
    ]
    on_ramp = sum(max(0, min(stop, ramp_stop) - max(start, ramp_start)) for start, stop in pursuit)
    assert on_ramp > (ramp_stop - ramp_start) / 2, (
        f"conjunction `pursuit` covers {on_ramp} of the ramp's {ramp_stop - ramp_start} "
        f"rows [{ramp_start}, {ramp_stop}); its runs were {pursuit}"
    )


def test_registering_a_third_detector_does_not_raise(daemon_module):
    """The defect this fix exists to close. `register_default_paramsets` kept
    a hardcoded `defaults` dict of the two real detector names and did
    `defaults[name]` in a comprehension over `DETECTORS`, so a third detector
    raised `KeyError` -- uncaught, from `daemon.run_once()` at
    `daemon.py`'s `register_default_paramsets()` call, which sits BEFORE
    `reap_stale_jobs` and before the try-wrapped `_computed_tables()` loop.
    The whole pass died, not one detector.

    Stage 2B registers five more (design spec section 3.1), so this fired on
    the first one. It stayed invisible because the registry's own
    completeness claim -- set equality against `DETECTORS` -- did not cover
    the defaults, which were a THIRD thing that had to agree with the other
    two and that nothing checked.

    Defaults now live on `registry.Detector` itself, so a detector that has
    none cannot be constructed at all, and the failure is a `TypeError` at
    import naming the detector rather than a `KeyError` at daemon time
    naming nothing."""
    from dataclasses import dataclass, replace

    from wl_xpreproc.eye.detect.labels import Label
    from wl_xpreproc.eye.detect.registry import DETECTORS
    from wl_xpreproc.schema import detect, paramset

    @dataclass(frozen=True, slots=True)
    class _ThirdParams:
        some_threshold: float = 0.25

    third = replace(
        DETECTORS["engbert_kliegl"],
        name="a_third_detector",
        vocabulary=frozenset({Label.SACCADE}),
        defaults=_ThirdParams(),
    )
    DETECTORS["a_third_detector"] = third
    try:
        registered = detect.register_default_paramsets()

        assert set(registered) == set(DETECTORS), (
            "the returned mapping is the subsystem's completeness claim and must "
            "cover every registered detector"
        )
        params = (paramset.ParamSet & {
            "paramset_type": "eye_detection",
            "paramset_idx": registered["a_third_detector"],
        }).fetch1("params")
        assert params["detector"] == "a_third_detector"
        assert params["some_threshold"] == 0.25
    finally:
        del DETECTORS["a_third_detector"]
        # Its paramset too: left in the database every module shares, it names
        # a detector no later process registers, and every later daemon pass
        # errs on each session's detection key for it.
        for row in (paramset.ParamSet & {"paramset_type": "eye_detection"}).to_dicts():
            if row["params"].get("detector") == "a_third_detector":
                (paramset.ParamSet & {"paramset_type": row["paramset_type"],
                                      "paramset_idx": row["paramset_idx"]}).delete(prompt=False)


def test_the_shared_threshold_still_wins_over_a_detectors_own_field():
    """`microsaccade_max_deg` is merged LAST, after the detector's own
    defaults, and that ordering is load-bearing while being invisible in any
    stored row.

    A detector that consumes the shared key declares a field of that name on
    its own params dataclass (`_params_for` explains why that is how a shared
    key reaches a detector at all), so `asdict` of its defaults carries a
    `microsaccade_max_deg` of its own. Merged in the other order THAT value
    would win, and each detector would quietly pick the amplitude cut its own
    rows are split at -- the per-detector threshold this paramset shape exists
    to prevent.

    The two values are equal today, so reversing the merge order would fail
    NO existing test. This is the test that would."""
    from dataclasses import dataclass, replace

    from wl_xpreproc.eye.detect.labels import Label
    from wl_xpreproc.eye.detect.measure import MICROSACCADE_MAX_DEG
    from wl_xpreproc.eye.detect.registry import DETECTORS
    from wl_xpreproc.schema import detect

    shadowing_value = MICROSACCADE_MAX_DEG + 4.0

    @dataclass(frozen=True, slots=True)
    class _ShadowingParams:
        microsaccade_max_deg: float = shadowing_value

    shadower = replace(
        DETECTORS["engbert_kliegl"],
        name="tries_to_shadow",
        vocabulary=frozenset({Label.SACCADE}),
        defaults=_ShadowingParams(),
    )
    DETECTORS["tries_to_shadow"] = shadower
    try:
        built = detect._eye_detection_params(shadower)

        assert built["microsaccade_max_deg"] == MICROSACCADE_MAX_DEG, (
            f"the detector's own {shadowing_value} shadowed the shared cut; the "
            "merge order is reversed"
        )
    finally:
        del DETECTORS["tries_to_shadow"]


def test_bmds_own_events_are_measured_from_take_off_and_its_copied_saccades_are_not():
    """The requester's decisions of 2026-09-27 (BMD design spec section 3.5;
    final review I1). BMD's own events carry their mean P as reliability,
    whether stored as `microsaccade` or, at the amplitude cut or above, as
    `saccade`; each is measured from its take-off sample on an eye's own
    trace. The saccades it copies from Engbert-Kliegl carry no reliability
    and are measured as `measure` measures them. No other detector, and no
    conjunction, uses the rule."""
    from wl_xpreproc.eye.detect.labels import Label
    from wl_xpreproc.eye.detect.registry import get_detector
    from wl_xpreproc.schema.detect import _measured_from_takeoff

    bmd, ek = get_detector("bmd"), get_detector("engbert_kliegl")
    assert _measured_from_takeoff(bmd, "left", Label.MICROSACCADE, 0.8)
    assert _measured_from_takeoff(bmd, "right", Label.SACCADE, 0.9)
    assert not _measured_from_takeoff(bmd, "left", Label.SACCADE, None)
    assert not _measured_from_takeoff(bmd, "conjunction", Label.MICROSACCADE, None)
    assert not _measured_from_takeoff(bmd, "conjunction", Label.SACCADE, 0.9)
    assert not _measured_from_takeoff(ek, "left", Label.MICROSACCADE, None)


# -- Saccade geometry (design spec `2026-09-28-saccade-geometry-design.md`) -----

#: How far a planted step's stored direction may sit from the planted one.
#: Measured 2026-09-28 on `stepped_session` (BMD on the drifting copy), over
#: every registered detector: at most 1.8 deg on the two steps above 1 deg,
#: and at most 10.7 deg on the 0.7 deg step, where the gaze noise is a larger
#: share of the displacement (Engbert-Kliegl's; REMoDNaV's 8.3 deg next).
_DIRECTION_TOLERANCE_DEG = {True: 3.0, False: 15.0}  # keyed on "1 deg or more"


def test_every_stored_event_row_carries_the_geometry_its_amplitude_reads(stepped_session):
    """Spec section 4. On every trace, for every registered detector:
    - a row with an amplitude has its start and end positions, the amplitude
      is exactly their true angle, and the direction is the end's in the
      eye's frame at the start (NULL only where they coincide; true-angle
      spec section 4), to 1e-12 relative: the stage takes numpy's `arctan2`
      and this test `math.atan2`, which can differ in the last bit on some
      processors (3.13 on CI, 2026-11-06, run 42223741914);
    - a fixation row measured on an eye has its positions and direction and
      no amplitude (true-angle spec decision 5);
    - any other row has none of the five."""
    import math

    from wl_xpreproc.schema import detect

    session_key, _report, _ = stepped_session
    geometry = ("start_x_deg", "start_y_deg", "end_x_deg", "end_y_deg", "direction_deg")
    measured = 0
    for name in _detector_names():
        for trace in ("left", "right", "conjunction"):
            where = {**session_key, "trace": trace, **_detector(name)}
            for row in (detect.EyeDetection.Run & where).to_dicts():
                if row["amplitude_deg"] is None and row["label"] != "fixation":
                    assert all(row[column] is None for column in geometry), (name, trace, row)
                    continue
                if row["start_x_deg"] is None:
                    continue
                start = directions(np.array([row["start_x_deg"], row["start_y_deg"]]))
                end = directions(np.array([row["end_x_deg"], row["end_y_deg"]]))
                if row["label"] == "fixation":
                    assert (row["amplitude_deg"], row["peak_velocity_deg_s"]) == (None, None), (name, trace, row)
                else:
                    assert row["amplitude_deg"] == float(true_angle_deg(start, end)), (name, trace, row)
                if (row["start_x_deg"], row["start_y_deg"]) == (row["end_x_deg"], row["end_y_deg"]):
                    assert row["direction_deg"] is None, (name, trace, row)
                else:
                    lx, ly = local_coordinates_deg(end, start)
                    assert row["direction_deg"] == pytest.approx(
                        float(wrap_360_deg(math.degrees(math.atan2(ly, lx)))), rel=1e-12), (name, trace, row)
                measured += 1
    assert measured, "the fixture must give the detectors events to measure"


def test_a_planted_steps_stored_direction_is_the_planted_direction(stepped_session, drifting_stepped_session):
    """Spec section 4, end to end. The stepped session plants A -> B -> C -> A
    on the x axis alone: rightward, rightward, then leftward back to A. Every
    event run a detector finds at a planted step points the planted way,
    within `_DIRECTION_TOLERANCE_DEG`. BMD is read on its drifting copy
    (`_HELD_ON_A_DRIFTING_EYE`), and NSLR is not held below 1 deg
    (`_NOT_USED_BELOW_1_DEG`)."""
    from wl_xpreproc.schema import detect

    positions = [0.0]
    for step in _STEPS_PX:
        positions.append(positions[-1] + step)
    positions[-1] = positions[0]
    planted = [0.0 if b > a else 180.0 for a, b in zip(positions, positions[1:])]
    amplitudes_deg = [abs(b - a) * CAL_SCALE for a, b in zip(positions, positions[1:])]
    assert planted == [0.0, 0.0, 180.0]

    checked = 0
    for name in _detector_names():
        session_key, _report, planted_onsets = (
            drifting_stepped_session if name in _HELD_ON_A_DRIFTING_EYE else stepped_session
        )
        runs = (detect.EyeDetection.Run & {**session_key, "trace": "left", **_detector(name)}).to_dicts()
        for onset, want, amplitude_deg in zip(planted_onsets, planted, amplitudes_deg, strict=True):
            if name in _NOT_USED_BELOW_1_DEG and amplitude_deg < 1.0:
                continue
            found = [r for r in runs if r["label"] in ("saccade", "microsaccade")
                     and abs(r["run_start"] - onset) <= 5]
            assert found, (name, onset)
            for run in found:
                off = (run["direction_deg"] - want + 180.0) % 360.0 - 180.0
                assert abs(off) <= _DIRECTION_TOLERANCE_DEG[amplitude_deg >= 1.0], (name, onset, run["direction_deg"])
                checked += 1
    assert checked >= 3 * len(_detector_names()) - 1


# -- The both-eyes fallback (design spec `2026-09-28-both-eyes-fallback-design.md`) --


def _offered(n, withheld=()):
    from wl_xpreproc.eye.detect.labels import Label

    offered = np.full(n, None, dtype=object)
    for index in withheld:
        offered[index] = Label.INVALID
    return offered


def test_a_one_eye_event_the_other_eye_could_not_see_is_kept_whole():
    """Spec section 2: the right eye is withheld over half of the left
    eye's saccade, so the right eye could not have confirmed it. It is kept
    whole, and marked `left` along its whole length, including where both
    eyes were usable (section 4)."""
    from wl_xpreproc.eye.detect.labels import Label, Run
    from wl_xpreproc.schema.detect import _conjunction_fallback

    saccade = Run(10, 20, Label.SACCADE)
    kept, source = _conjunction_fallback([saccade], [], _offered(40), _offered(40, range(15, 40)))
    assert kept == [("left", saccade)]
    assert list(source) == ["both"] * 10 + ["left"] * 30


def test_a_one_eye_event_the_other_eye_lost_data_during_is_kept_whole():
    """Lost data is missing data: the requester's rule of 2026-09-28 keeps a
    one-eye event whole when the other eye's data was missing at any point
    during it. A loss is carried by a run of its own eye, and never confirms
    the other eye's (the final review of 2026-11-07, C1)."""
    from wl_xpreproc.eye.detect.labels import Label, Run
    from wl_xpreproc.schema.detect import _conjunction_fallback

    saccade = Run(10, 20, Label.SACCADE)
    right = _offered(40)
    right[14:17] = Label.LOST
    kept, source = _conjunction_fallback([saccade], [], _offered(40), right)
    assert kept == [("left", saccade)]
    assert list(source[10:20]) == ["left"] * 10


def test_an_unmatched_event_the_other_eye_could_see_is_still_dropped():
    """The two-eye rule stands wherever both eyes were usable throughout."""
    from wl_xpreproc.eye.detect.labels import Label, Run
    from wl_xpreproc.schema.detect import _conjunction_fallback

    kept, source = _conjunction_fallback([Run(10, 20, Label.SACCADE)], [], _offered(40), _offered(40))
    assert kept == []
    assert set(source) == {"both"}


def test_a_label_the_conjunction_does_not_carry_is_never_kept():
    """Spec section 2's first condition: `fixation` is painted, not
    intersected (`labels.py::kind_of` is `None`), so NSLR's own fixation run
    is not kept at a mask edge, and the which-eye trace stays `both` over
    its usable samples."""
    from wl_xpreproc.eye.detect.labels import Label, Run
    from wl_xpreproc.schema.detect import _conjunction_fallback

    kept, source = _conjunction_fallback([Run(10, 20, Label.FIXATION)], [], _offered(40), _offered(40, [15]))
    assert kept == []
    assert list(source[10:20]) == ["both"] * 5 + ["left"] + ["both"] * 4


@pytest.mark.parametrize("right_label", ["microsaccade", "drift"])
def test_an_event_the_other_eye_saw_only_in_part_is_kept_whole(right_label):
    """Spec section 2, as ruled after the final review (C1, 2026-09-28):
    the right eye saw the start of the left eye's saccade -- as the same
    kind, or as something else, often its own background (BMD's `drift`,
    NSLR's and REMoDNaV's pursuit) -- and then its data was withheld. It
    could not have seen the whole event, so the left eye's run is kept
    whole. The right eye's run, over which the left eye was usable
    throughout, is not a candidate."""
    from wl_xpreproc.eye.detect.labels import Label, Run
    from wl_xpreproc.schema.detect import _conjunction_fallback

    saccade = Run(10, 20, Label.SACCADE)
    kept, _ = _conjunction_fallback([saccade], [Run(12, 18, Label(right_label))],
                                    _offered(40), _offered(40, range(18, 22)))
    assert kept == [("left", saccade)]


@pytest.mark.parametrize("right_run", ["different kind, overlapping", "one label, touching",
                                       "same kind, overlapping"])
def test_two_candidates_that_overlap_or_touch_are_both_dropped(right_run):
    """Spec section 2's ruling, as widened while building: each eye was
    withheld somewhere in the other's run, so both are candidates, and they
    overlap or touch, so both are dropped."""
    from wl_xpreproc.eye.detect.labels import Label, Run
    from wl_xpreproc.schema.detect import _conjunction_fallback

    right = {"different kind, overlapping": Run(18, 26, Label.PSO),
             "one label, touching": Run(20, 26, Label.SACCADE),
             "same kind, overlapping": Run(17, 26, Label.SACCADE)}[right_run]
    kept, _ = _conjunction_fallback([Run(10, 20, Label.SACCADE)], [right], _offered(40, [25]),
                                    _offered(40, [11]))
    assert kept == []


def test_the_which_eye_trace_names_the_usable_eyes():
    """Spec section 4, with nothing kept: `both`, `left` where only the left
    eye was usable, `right` where only the right, `neither` where no eye."""
    from wl_xpreproc.schema.detect import _conjunction_fallback, _value_runs

    _kept, source = _conjunction_fallback([], [], _offered(12, [6, 7, 8, 9]), _offered(12, [2, 3, 8, 9]))
    assert _value_runs(source) == [(0, 2, "both"), (2, 4, "left"), (4, 6, "both"), (6, 8, "right"),
                                   (8, 10, "neither"), (10, 12, "both")]


def test_where_one_eye_alone_is_usable_the_conjunction_takes_its_events_whole():
    """Spec section 1, through `_conjunction_parts`: every event of a
    carried kind the other eye was withheld during is that eye's own run,
    whole -- here the left eye's saccade and drift and the right eye's
    glissade. The two-eye intersection inside the left eye's saccade gives
    way to it. Where one eye is usable the fill is `None`, painted
    `fixation`."""
    from wl_xpreproc.eye.detect.labels import Label, Run
    from wl_xpreproc.schema.detect import _conjunction_parts

    left = [Run(10, 20, Label.SACCADE), Run(30, 40, Label.DRIFT)]
    right = [Run(10, 14, Label.SACCADE), Run(22, 28, Label.PSO)]
    left_offered = _offered(40, range(24, 26))       # left withheld at 24-25
    right_offered = _offered(40, [*range(15, 22), 35])  # right withheld at 15-21 and 35
    intervals, kept, _source, fill = _conjunction_parts([Run(10, 14, Label.SACCADE)], left, right,
                                                        left_offered, right_offered)
    assert intervals == [Run(10, 20, Label.SACCADE), Run(22, 28, Label.PSO), Run(30, 40, Label.DRIFT)]
    assert [eye for eye, _ in kept] == ["left", "right", "left"]
    assert all(label is None for label in fill)


@pytest.mark.parametrize("detector_name, rule, first, last", [
    ("nslr", {"runs_end_before_landing": True, "min_measured_ms": 10.0}, 60, 80),
    ("bmd", {"runs_end_before_landing": False, "min_measured_ms": None, "runs_start_after_takeoff": True}, 59, 79),
])
def test_a_kept_one_eye_event_is_stored_as_its_own_eyes_row(detector_name, rule, first, last):
    """Spec sections 2 and 3: a kept run is measured on its own eye's gaze,
    under that eye's rules -- NSLR's landing sample, BMD's take-off sample
    for its own events, neither of which the conjunction's two-eye runs use
    -- and carries its own reliability."""
    from wl_xpreproc.eye.detect.labels import Label, Run
    from wl_xpreproc.eye.detect.measure import measure_event_run

    gaze, v, _brief, _long, _intervals = _insert_trace_inputs()
    left_gaze = gaze * 2.0
    offered = np.full(len(gaze), None, dtype=object)
    run = Run(60, 80, Label.SACCADE, reliability=0.9)

    _master, rows = _run_insert_trace([run], detector_name=detector_name, trace="conjunction", gaze=gaze, v=v,
                                      kept={(60, 80): ("left", left_gaze, v, offered)})

    row = _event_rows(rows)[(60, 80)]
    expected = measure_event_run(left_gaze, v, offered, 60, 80, 500.0, **rule, geometry=PER_AXIS)
    assert row["amplitude_deg"] == expected.amplitude_deg
    assert (row["start_x_deg"], row["end_x_deg"]) == (float(left_gaze[first, 0]), float(left_gaze[last, 0]))
    assert row["reliability"] == 0.9


@pytest.mark.parametrize("withheld, measured_on", [("right", "left"), ("left", "right"), ("both", None)])
def test_a_conjunction_run_is_measured_on_the_eye_usable_throughout_it(withheld, measured_on):
    """Spec section 3, as ruled while building: two conjunction intervals
    of one label that touch are one stored run -- a kept run beside a
    same-label run of its own eye, which that eye's own trace merges too.
    It is measured on the eye usable throughout it, the left first, and
    unmeasured when neither was.

    *Until the final review of 2026-09-28 this named a two-eye saccade
    joined by its one-eye continuation, which no longer arises; true when
    written.*"""
    from wl_xpreproc.eye.detect.labels import Label, Run

    gaze, v, *_ = _insert_trace_inputs()
    eye_gaze = {"left": gaze * 2.0, "right": gaze * 3.0}
    offered = {eye: np.full(len(gaze), None, dtype=object) for eye in ("left", "right")}
    for eye in ("left", "right"):
        if withheld in (eye, "both"):
            offered[eye][75] = Label.INVALID
    eyes = {eye: (eye_gaze[eye], v, offered[eye]) for eye in ("left", "right")}
    two_eye, continuation = Run(60, 70, Label.SACCADE), Run(70, 80, Label.SACCADE)

    _master, rows = _run_insert_trace([two_eye, continuation], trace="conjunction", gaze=gaze, v=v, eyes=eyes)

    row = _event_rows(rows)[(60, 80)]
    if measured_on is None:
        assert row["amplitude_deg"] is None
    else:
        assert (row["start_x_deg"], row["end_x_deg"]) == (float(eye_gaze[measured_on][60, 0]),
                                                          float(eye_gaze[measured_on][79, 0]))


# Both eyes withheld over 100 ms of the detection trial's quiet opening,
# well before its first step at 1.0 s.
_BOTH_WITHHELD_S = (4 * TRIAL_DURATION_S + 0.3, 4 * TRIAL_DURATION_S + 0.4)


def _withhold_one_eye_then_both(session_dir) -> None:
    """Drive the RIGHT eye's `DataQuality` to zero from 50 ms before the
    first planted step to 150 ms after its onset, so only the left eye can
    see it, and BOTH eyes' over `_BOTH_WITHHELD_S`. `_build_stepped_session`
    puts the detection trial after four calibration trials."""
    from wl_xpreproc.synth.ohdpi import HEADER

    (ohdpi_txt,) = (session_dir / "ohdpi").glob("*.txt")
    lines = ohdpi_txt.read_text(encoding="utf-8").splitlines()
    header_line, data_lines = lines[0], lines[1:]
    onset_s = 4 * TRIAL_DURATION_S + _ONSET_OFFSETS_S[0]
    withheld = [
        ("RightDataQuality", onset_s - 0.05, onset_s + 0.15),
        ("LeftDataQuality", *_BOTH_WITHHELD_S),
        ("RightDataQuality", *_BOTH_WITHHELD_S),
    ]
    for name, start_s, stop_s in withheld:
        column = HEADER.index(name)
        for row in range(_first_row_at(start_s), _first_row_at(stop_s)):
            fields = data_lines[row].split(" ")
            fields[column] = "0.0000"
            data_lines[row] = " ".join(fields)
    ohdpi_txt.write_text("\n".join([header_line, *data_lines]) + "\n", encoding="utf-8")


@pytest.fixture(scope="module")
def one_eye_gap_session(daemon_module, prefix, tmp_path_factory):
    """`stepped_session`'s construction with the right eye withheld over the
    first planted step and both eyes over `_BOTH_WITHHELD_S`. Date, subject
    and seed checked unclaimed across `tests/` on 2026-09-28. Returns
    `(session_key, report, planted_onsets, both_withheld_row)`, the last the
    stored-trace row at the middle of `_BOTH_WITHHELD_S`."""
    from tests.schema.test_eye_populate import _rows_for_times

    session_key, segment, onset_times = _build_stepped_session(
        tmp_path_factory,
        dirname="detectgap", session_id="2027-07-11_01", subject="detgap01",
        session_datetime=datetime.datetime(2027, 7, 11, 9, 0), seed=711,
        after_generate=_withhold_one_eye_then_both,
    )
    report = daemon_module.run_once(prefix=prefix)
    *planted, both_withheld_row = _rows_for_times(session_key, segment,
                                                  [*onset_times, sum(_BOTH_WITHHELD_S) / 2])
    return session_key, report, planted, both_withheld_row


def test_the_both_eyes_trace_keeps_a_step_only_the_left_eye_could_see(one_eye_gap_session):
    """Spec section 6, stored: with the right eye withheld over the first
    planted step, every registered detector's both-eyes trace still carries
    it. It is marked `left` in `EyeDetection.Source`, which tiles the trace,
    and it is measured as the left eye's own row."""
    from wl_xpreproc.schema import detect

    session_key, _report, planted, _both_withheld_row = one_eye_gap_session
    first = planted[0]
    for name in _detector_names():
        where = {**session_key, "trace": "conjunction", **_detector(name)}
        conjunction = {(r["run_start"], r["run_stop"]): r
                       for r in (detect.EyeDetection.Run & where).to_dicts()}
        # The left eye's own event at the step, wherever this detector puts
        # its onset (Otero-Millan's is 7 samples early on this session).
        at_step = [r for r in (detect.EyeDetection.Run
                               & {**session_key, "trace": "left", **_detector(name)}).to_dicts()
                   if r["label"] in ("saccade", "microsaccade")
                   and r["run_start"] <= first + 5 and r["run_stop"] > first]
        assert at_step, name

        sources = (detect.EyeDetection.Source & where).to_dicts(order_by="source_index")
        n_samples = (detect.EyeDetection & where).fetch1("n_samples")
        assert sources[0]["source_start"] == 0 and sources[-1]["source_stop"] == n_samples, name
        assert all(a["source_stop"] == b["source_start"] for a, b in zip(sources, sources[1:])), name

        for left in at_step:
            span = (left["run_start"], left["run_stop"])
            assert span in conjunction, (name, span)
            assert conjunction[span]["label"] == left["label"], name
            assert conjunction[span]["amplitude_deg"] == left["amplitude_deg"], name
            covering = [s["source"] for s in sources if s["source_start"] <= span[0] and span[1] <= s["source_stop"]]
            assert covering == ["left"], (name, span, covering)


def test_where_neither_eye_is_usable_the_both_eyes_trace_keeps_the_left_masks_label(one_eye_gap_session):
    """Spec section 1's last row: with both eyes withheld, the both-eyes
    trace carries the left eye's own mask label, as it did before the
    fallback -- not `fixation` -- and `EyeDetection.Source` says `neither`."""
    from wl_xpreproc.schema import detect

    def covering(table, trace, name, start, stop):
        (row,) = (table & {**session_key, "trace": trace, **_detector(name)}
                  & f"{start} <= {row_index}" & f"{stop} > {row_index}").to_dicts()
        return row

    session_key, _report, _planted, row_index = one_eye_gap_session
    for name in _detector_names():
        left = covering(detect.EyeDetection.Run, "left", name, "run_start", "run_stop")
        both = covering(detect.EyeDetection.Run, "conjunction", name, "run_start", "run_stop")
        assert left["label"] in ("blink", "invalid"), (name, left["label"])
        assert both["label"] == left["label"], (name, both["label"], left["label"])
        source = covering(detect.EyeDetection.Source, "conjunction", name, "source_start", "source_stop")
        assert source["source"] == "neither", (name, source)


def test_the_which_eye_trace_is_both_throughout_when_both_eyes_are_usable(stepped_session):
    """Spec section 4: the stepped session withholds nothing, so every
    registered detector's both-eyes trace draws on both eyes throughout."""
    from wl_xpreproc.schema import detect

    session_key, _report, _ = stepped_session
    for name in _detector_names():
        where = {**session_key, "trace": "conjunction", **_detector(name)}
        n_samples = (detect.EyeDetection & where).fetch1("n_samples")
        sources = (detect.EyeDetection.Source & where).to_dicts(order_by="source_index")
        assert [(s["source_start"], s["source_stop"], s["source"]) for s in sources] == [(0, n_samples, "both")], name


def _stored_conjunction(detector_name, left, right, gaze, v, left_offered, right_offered):
    """The conjunction's stored event rows for two eyes' runs, assembled as
    `EyeDetection.make()` assembles them, at the detector's default params."""
    from wl_xpreproc.eye.detect.registry import get_detector
    from wl_xpreproc.schema.detect import (
        _conjunction_label,
        _conjunction_parts,
        _conjunction_runs,
        _eye_detection_params,
        _min_duration_samples,
        _params_for,
    )

    detector = get_detector(detector_name)
    params = _eye_detection_params(detector)
    floor = _min_duration_samples(_params_for(detector, params), 500.0)
    two_eye = _conjunction_runs(left, right, floor, _conjunction_label(detector, params, gaze))
    intervals, kept, _source, fill = _conjunction_parts(two_eye, left, right, left_offered, right_offered)
    eyes = {"left": (gaze, v, left_offered), "right": (gaze, v, right_offered)}
    _master, rows = _run_insert_trace(intervals, detector_name=detector_name, trace="conjunction", gaze=gaze, v=v,
                                      offered=fill, kept={(r.start, r.stop): (e, *eyes[e]) for e, r in kept},
                                      eyes=eyes)
    return [r for r in rows if r["label"] in ("saccade", "microsaccade")]


def _a_saccade(start, stop, step_deg, n=200):
    gaze = np.zeros((n, 2))
    gaze[start:stop, 0] = np.arange(stop - start) * step_deg
    gaze[stop:, 0] = gaze[stop - 1, 0]
    v = np.zeros((n, 2))
    v[:, 0] = 50.0
    return gaze, v


@pytest.mark.parametrize("detector_name", ["engbert_kliegl", "otero_millan", "bmd"])
def test_a_two_eye_saccade_whose_other_eye_drops_out_mid_flight_is_one_event(detector_name):
    """The final review's C1 (2026-09-28). Both eyes see the saccade until
    the right eye's mask withholds it from sample 66, where the usable-data
    guard ends the right eye's run. The intersection alone is 0.375 deg, a
    microsaccade; the left eye's whole run is 1.425 deg. The both-eyes trace
    stores ONE event: the left eye's run whole, as the left eye's own row
    stores it -- never the intersection plus a one-eye fragment whose label
    contradicts its amplitude."""
    from wl_xpreproc.eye.detect.labels import Label, Run

    gaze, v = _a_saccade(60, 80, 0.075)
    left_offered = np.full(200, None, dtype=object)
    right_offered = np.full(200, None, dtype=object)
    right_offered[66:120] = Label.BLINK
    left = [Run(60, 80, Label.SACCADE)]

    rows = _stored_conjunction(detector_name, left, [Run(60, 66, Label.MICROSACCADE)], gaze, v,
                               left_offered, right_offered)

    (own,) = [r for r in _run_insert_trace(left, detector_name=detector_name, trace="left", gaze=gaze, v=v,
                                           offered=left_offered)[1] if r["label"] == "saccade"]
    assert [(r["run_start"], r["run_stop"], r["label"]) for r in rows] == [(60, 80, "saccade")]
    assert rows[0]["amplitude_deg"] == own["amplitude_deg"]


def test_a_two_eye_saccade_is_one_event_when_the_other_eye_stops_short_of_its_blink():
    """The final review's C1, second shape: the right eye's run ends two
    samples before its mask withholds, so the intersection and the left
    eye's one-eye stretch are separated by `fixation`. Still one event."""
    from wl_xpreproc.eye.detect.labels import Label, Run

    gaze, v = _a_saccade(55, 80, 0.2)
    left_offered = np.full(200, None, dtype=object)
    right_offered = np.full(200, None, dtype=object)
    right_offered[66:75] = Label.BLINK

    rows = _stored_conjunction("nystrom_holmqvist", [Run(60, 80, Label.SACCADE)], [Run(55, 64, Label.SACCADE)],
                               gaze, v, left_offered, right_offered)

    assert [(r["run_start"], r["run_stop"], r["label"]) for r in rows] == [(60, 80, "saccade")]


def test_a_two_eye_saccade_whose_eyes_drop_out_at_opposite_ends_keeps_its_intersection():
    """Each eye's run has the other eye withheld at one end, so both are
    candidates, and they overlap: spec section 2's clash rule keeps neither.
    What stands is the two-eye intersection, labelled from its own
    amplitude as before this branch; nothing of either run is stored as a
    one-eye fragment."""
    from wl_xpreproc.eye.detect.labels import Label, Run
    from wl_xpreproc.schema.detect import _eye_detection_params
    from wl_xpreproc.eye.detect.registry import get_detector

    gaze, v = _a_saccade(58, 80, 0.075)
    left_offered = np.full(200, None, dtype=object)
    right_offered = np.full(200, None, dtype=object)
    left_offered[50:60] = Label.BLINK
    right_offered[78:90] = Label.BLINK

    rows = _stored_conjunction("engbert_kliegl", [Run(60, 80, Label.SACCADE)], [Run(58, 78, Label.SACCADE)],
                               gaze, v, left_offered, right_offered)

    cut = _eye_detection_params(get_detector("engbert_kliegl"))["microsaccade_max_deg"]
    (row,) = rows
    assert (row["run_start"], row["run_stop"]) == (60, 78)
    assert row["label"] == ("saccade" if row["amplitude_deg"] >= cut else "microsaccade")


def test_a_two_eye_span_gives_way_only_where_a_kept_run_covers_it():
    """`_conjunction_runs` coalesces touching intersections, so one two-eye
    span can cross from one run of an eye into the next. Here the left eye
    has two touching saccades; only the second is kept (the right eye's
    data is withheld during it). The span gives way over the kept run and
    stands over the first, so the binocular part is not lost; the two touch,
    share a label, and are stored as one run, as the left eye's own trace
    stores its two runs. Six such spans on the reference recording, all
    Nystrom-Holmqvist's (2026-09-28)."""
    from wl_xpreproc.eye.detect.labels import Label, Run

    gaze, v = _a_saccade(40, 80, 0.1)
    left_offered = np.full(200, None, dtype=object)
    right_offered = np.full(200, None, dtype=object)
    right_offered[70:90] = Label.BLINK

    rows = _stored_conjunction("nystrom_holmqvist", [Run(40, 60, Label.SACCADE), Run(60, 80, Label.SACCADE)],
                               [Run(45, 62, Label.SACCADE)], gaze, v, left_offered, right_offered)

    assert [(r["run_start"], r["run_stop"], r["label"]) for r in rows] == [(45, 80, "saccade")]


# -- Tracker glitches (handoff `docs/handoffs/2026-09-28-gaze-glitches.md`) --

# One-, two- and four-sample left-eye glitches in the detection trial's
# quiet opening, well before its first step at 1.0 s: `LeftCR4X` shifted by
# 1,000 px (about 5 deg) for that many samples, then back.
_GLITCHES = ((4 * TRIAL_DURATION_S + 0.20, 1), (4 * TRIAL_DURATION_S + 0.40, 2),
             (4 * TRIAL_DURATION_S + 0.60, 4))
_GLITCH_PX = 1000.0


def _inject_left_eye_glitches(session_dir) -> None:
    from wl_xpreproc.synth.ohdpi import HEADER

    (ohdpi_txt,) = (session_dir / "ohdpi").glob("*.txt")
    lines = ohdpi_txt.read_text(encoding="utf-8").splitlines()
    header_line, data_lines = lines[0], lines[1:]
    column = HEADER.index("LeftCR4X")
    for onset_s, width in _GLITCHES:
        first = _first_row_at(onset_s)
        for row in range(first, first + width):
            fields = data_lines[row].split(" ")
            fields[column] = f"{float(fields[column]) + _GLITCH_PX:.4f}"
            data_lines[row] = " ".join(fields)
    ohdpi_txt.write_text("\n".join([header_line, *data_lines]) + "\n", encoding="utf-8")


@pytest.fixture(scope="module")
def glitch_session(daemon_module, prefix, tmp_path_factory):
    """`stepped_session`'s construction with `_GLITCHES` planted in the left
    eye. Date, subject and seed checked unclaimed across `tests/` on
    2026-09-28. Returns `(session_key, report, glitch_rows)`, the stored-trace
    rows each glitch starts on."""
    from tests.schema.test_eye_populate import _rows_for_times

    session_key, segment, _onsets = _build_stepped_session(
        tmp_path_factory,
        # `subject` is `varchar(8)` -- exactly 8.
        dirname="detectglitch", session_id="2027-07-12_01", subject="detglt01",
        session_datetime=datetime.datetime(2027, 7, 12, 9, 0), seed=712,
        after_generate=_inject_left_eye_glitches,
    )
    report = daemon_module.run_once(prefix=prefix)
    return session_key, report, _rows_for_times(session_key, segment, [t for t, _ in _GLITCHES])


def test_no_detector_stores_a_tracker_glitch_as_a_saccade(glitch_session):
    """The requester's decision of 2026-09-28: gaze that leaves and returns
    faster than an eye can move is repaired before the mask or any detector
    reads it. Each planted glitch is a 5 deg jump and back, which the shared
    five-point velocity reads as about 830 deg/s, under the mask's 1000 deg/s
    limit -- so before the repair it was usable, and detected."""
    from wl_xpreproc.schema import detect

    session_key, _report, glitch_rows = glitch_session
    for name in _detector_names():
        runs = (detect.EyeDetection.Run & {**session_key, "trace": "left", **_detector(name)}).to_dicts()
        for row, (_onset, width) in zip(glitch_rows, _GLITCHES):
            over = [(r["run_start"], r["run_stop"], r["label"]) for r in runs
                    if r["label"] in ("saccade", "microsaccade")
                    and r["run_start"] < row + width and r["run_stop"] > row]
            assert over == [], (name, row, width, over)


def test_the_share_of_gaze_repaired_is_stored_per_eye(glitch_session):
    """`EyeValidity.frac_glitch_repaired`: the seven planted samples in the
    left eye, none in the right."""
    from wl_xpreproc.schema import detect

    session_key, _report, _rows = glitch_session
    rows = {r["eye"]: r for r in (detect.EyeValidity & session_key).to_dicts()}
    left = rows["left"]
    assert left["frac_glitch_repaired"] == pytest.approx(sum(w for _, w in _GLITCHES) / left["n_samples"])
    assert rows["right"]["frac_glitch_repaired"] == 0.0


# -- True visual angle (design spec `2026-10-30-true-angle-saccades-design.md`) --


def _across_the_cut(n_samples=30):
    """1.12 degrees up from (30, 0) at sample 10: a saccade per axis, 0.970
    degrees of true angle."""
    gaze = np.tile([30.0, 0.0], (n_samples, 1))
    gaze[10:] = [30.0, 1.12]
    return gaze


def test_the_conjunction_label_reads_the_paramsets_geometry():
    """As it reads the cut, from the paramset dict; a paramset without the key
    means per-axis (amendment 3)."""
    from wl_xpreproc.eye.detect.labels import Label
    from wl_xpreproc.eye.detect.registry import get_detector
    from wl_xpreproc.schema.detect import _conjunction_label

    detector, gaze = get_detector("engbert_kliegl"), _across_the_cut()
    true = _conjunction_label(detector, {"microsaccade_max_deg": 1.0, "geometry": "true-angle"}, gaze)
    unstated = _conjunction_label(detector, {"microsaccade_max_deg": 1.0}, gaze)
    assert (true(5, 15), unstated(5, 15)) == (Label.MICROSACCADE, Label.SACCADE)


def test_insert_trace_measures_in_the_geometry_it_is_given():
    from wl_xpreproc.eye.detect.labels import Label, Run
    from wl_xpreproc.eye.detect.measure import amplitude

    gaze = _across_the_cut()
    sizes = {}
    for setting in ("true-angle", "per-axis"):
        _master, rows = _run_insert_trace([Run(5, 15, Label.SACCADE)], n_samples=30, gaze=gaze, geometry=setting)
        (event,) = [row for row in rows if row["label"] == "saccade"]
        sizes[setting] = event["amplitude_deg"]
        assert event["amplitude_deg"] == amplitude(gaze, 5, 15, geometry=setting)
    assert sizes["per-axis"] == pytest.approx(1.12) and sizes["true-angle"] < 1.0


def test_a_paramsets_geometry_is_read_once_and_an_unknown_one_refused():
    """True-angle spec section 3, amendment 3: absent, per-axis; a value that
    is neither setting is refused where the stage reads it, rather than
    detecting per axis and failing later in measurement."""
    from wl_xpreproc.schema.detect import _geometry_of

    assert _geometry_of({}) == "per-axis"
    assert _geometry_of({"geometry": "true-angle"}) == "true-angle"
    with pytest.raises(ValueError, match="geometry"):
        _geometry_of({"geometry": "cyclopean"})


def test_a_two_eye_saccade_across_a_dropped_frame_is_measured_on_its_eyes_measured_samples(dropped_frame_session):
    """A two-eye run is measured on one eye's own mask, so its peak speed is
    that eye's measured samples', never the speed of the rows whose velocity
    spans the gap, which the even spacing inflates (the final review of
    2026-11-07, I1)."""
    from wl_xpreproc.schema import detect, paramset

    key = dropped_frame_session
    gap = _DROPPED_FRAME_ROW - 1
    (ek,) = [row["paramset_idx"] for row in (paramset.ParamSet & {"paramset_type": "eye_detection"}).to_dicts()
             if row["params"]["detector"] == "engbert_kliegl"]

    def run(trace):
        (row,) = (detect.EyeDetection.Run & key & {"paramset_idx": ek, "trace": trace}
                  & f"run_start <= {gap + 2} AND run_stop > {gap - 1}").to_dicts()
        return row

    assert run("conjunction")["peak_velocity_deg_s"] <= max(run("left")["peak_velocity_deg_s"],
                                                            run("right")["peak_velocity_deg_s"])


def test_a_session_that_recorded_no_field_is_masked_at_the_placeholder(dropped_frame_session):
    """No `config.json`, so no setup: the region is the paramset's own, and
    the mask says so (design spec `2026-11-06-eye-lost-data-and-region-design.md`
    section 7)."""
    from wl_xpreproc.schema import detect

    rows = (detect.EyeValidity & dropped_frame_session & {"status": "computed"}).to_dicts()
    assert rows and {(row["region_half_width_deg"], row["region_half_height_deg"], row["region_from_setup"])
                     for row in rows} == {(20.0, 15.0, 0)}


def test_a_flagged_saccade_is_left_out_of_each_fit_and_the_report_says_so(dropped_frame_session, prefix):
    """The requester's decision of 2026-11-06 (design spec
    `2026-11-06-eye-lost-data-and-region-design.md` sections 6 and 10): the
    main sequence and vigor fit only saccades measured throughout, and the
    daily report counts what each fit left out, and names each eye masked at
    the placeholder region."""
    from wl_xpreproc.cli.report import _placeholder_region_lines, _vigor_lines
    from wl_xpreproc.eye.detect.main_sequence import DEFAULT_MAIN_SEQUENCE_PARAMS
    from wl_xpreproc.schema import detect, main_sequence, paramset

    key = dropped_frame_session
    (ek,) = [row["paramset_idx"] for row in (paramset.ParamSet & {"paramset_type": "eye_detection"}).to_dicts()
             if row["params"]["detector"] == "engbert_kliegl"]
    runs = (detect.EyeDetection.Run & key & {"paramset_idx": ek, "trace": "left"}
            & 'label in ("saccade", "microsaccade")').to_dicts(order_by="run_index")

    taken = main_sequence.selected_runs(runs, 500.0, DEFAULT_MAIN_SEQUENCE_PARAMS)
    assert taken and not any(run["flagged"] for run in taken)
    assert main_sequence.flagged_left_out(runs, 500.0, DEFAULT_MAIN_SEQUENCE_PARAMS) == 1
    session = {(key["subject"], key["session_datetime"])}
    (line,) = [line for line in _vigor_lines(session, prefix=prefix) if "— left (" in line]
    assert "`engbert_kliegl` (true angle)" in line and "1 flagged saccade left out" in line
    assert [line.split(" — ")[1].split(" (")[0]
            for line in _placeholder_region_lines(session, prefix=prefix)] == ["left", "right"]


def test_the_report_on_a_mask_table_read_without_its_region_names_the_statements(dropped_frame_session, prefix,
                                                                                 monkeypatch, tmp_path):
    """A database declared before 2026-11-06, its `EyeValidity` read without
    the region columns, as DataJoint reads a table's columns once per
    process: the report still builds, and in place of the eyes it cannot
    read it names the statements (the final review of 2026-11-07)."""
    import datetime

    from wl_xpreproc.cli.report import build_report
    from wl_xpreproc.schema import detect

    key = dropped_frame_session
    heading = detect.EyeValidity.heading
    monkeypatch.setattr(detect.EyeValidity, "_heading", heading.select(
        [name for name in heading.names if name not in detect._REGION_COLUMNS]))
    report = build_report(tmp_path, prefix=prefix,
                          now=(key["session_datetime"] + datetime.timedelta(hours=2)).replace(tzinfo=datetime.UTC))

    assert "### Eyes masked at the placeholder screen region (24 h) — not read" in report
    assert all(statement in report for statement in detect._region_statements())
