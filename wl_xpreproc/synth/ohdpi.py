"""Emit an OpenIrisDPI (`ohdpi`) recording, in OpenIris's own real format.

`ohdpi` is a dual-Purkinje eye tracker (design spec section 2.1). Until this
task the file this module wrote was a proposal: design spec section 12.1
recorded that neither the OpenIris repository nor the OpenIrisDPI wiki
documented the recorded file's columns, and no sample recording was
available, so every column name here was a guess synchronised only with this
project's own guessed reader (a private module under `wl_xpreproc/timebase/`,
since deleted) -- the two agreed with each other by construction and said
nothing about what OpenIris actually writes.

A real recording has since settled the question. `wl_xpreproc/eye/ohdpi.py` is
the format's one reader, with every column name verified against a genuine
recording, and `tests/fixtures/ohdpi/OpenIris-sample.txt` is a committed
200-row slice of it. This module now writes that same shape: the full header
in OpenIris's own column order, the `{12, 13}` `Int0` sync word, and Purkinje
geometry (P1 in `CR1X`/`CR1Y`, P4 in `CR4X`/`CR4Y`, `CR2`/`CR3`/`CR5` always
zero, matching every row of the sample). The fixture and the reader now agree
because both match OpenIris, not because they share a guess.

**Why a digital line rather than the analog eye trace.** OpenIrisDPI also
exports eye position as analog voltage, which invites aligning by
cross-correlating that against a DAQ-recorded copy. Design spec section 2.1
rejects it on the instrument's own published numbers: frame processing is
1.1 ms median but up to 50 ms, with 2% of frames over 10 ms, plus 3-4 ms of DAC
delay -- so there is no single offset to recover, and the fit would be wrong for
exactly the frames that matter. The OpenIrisDPI wiki's own recommendation is a
shared digital synchronisation line; the sync box's barcode is that line with a
better encoding.

Amendment 84 of the training-records design supersedes that rejection for one
use: under the NI's clock, with no barcodes to place the file, the copy the DAC
writes onto the NI's analog inputs places it (`SessionRecipe.eye_copy`,
written by `spikeglx.write_nidq` from `eye_traces` below). The barcode stays
this module's line; the copy is a fallback, and a lag measured where both ran.

**Why P1 and P4 move independently.** Gaze calibration (later tasks) needs a
signal to recover, not merely two columns that happen to be nonzero: P1 and P4
here share a slow common translation (the eye moving in the socket) and differ
by an added rotation term that only P4 sees, so `P1 - P4` carries the
corneal-curvature signal a dual-Purkinje calibration exists to recover.

**Why the two eyes are not byte-identical.** Design spec section 3.7 treats
binocular agreement between the two eyes' independently-calibrated gaze
estimates as a free quality signal -- which is meaningless if the two eyes'
raw Purkinje traces agree by construction rather than by measurement. An
earlier version of this generator computed one P1/P4 pair and wrote it to
both eyes (only `Seconds` differed), so `LeftCR1X == RightCR1X` and
`LeftCR4X == RightCR4X` at every frame: any downstream test or calibration
step comparing the two eyes would pass, or run, without exercising anything
-- the same defect shape as every other silently-vacuous test this project
has found (fix round, 2026-08-30). A first attempt fixed only P4's X axis,
leaving Y and P1 itself still shared -- narrowing the defect rather than
retiring it, since a metric or test isolating elevation, or reading P1 at
all, would still find the two eyes indistinguishable. Two independent fixes
now apply:

- P4's rotation term gets its own version per eye, on BOTH axes
  (`RIGHT_EYE_ROTATION_OFFSET_PX`, a small constant offset from the left
  eye's, not a physiologically-derived vergence angle -- the only
  requirement is that the two eyes' P4 be numerically distinguishable, on
  either axis alone, the way two independently-tracked eyes always are).
  The shared common/translational component stays shared: `P4_eye =
  common - rotation_eye`, so `P1 - P4` is still exactly the per-eye
  rotation term, undiluted by anything else.
- P1 itself gets independent per-eye, per-axis noise
  (`P1_JITTER_STD_PX`): measured against the reference recording,
  `LeftCR1X` never equals `RightCR1X` across its 200 rows, drifting by up
  to ~20 px frame to frame -- two cameras looking at two different eyes
  never report exactly the same absolute coordinate, and that is a
  genuinely varying difference, not a fixed camera-calibration constant
  the way P4's fix is. `P1 - P4` per eye is therefore `jitter_eye +
  rotation_eye` rather than the rotation term alone -- a small amount of
  realistic measurement noise on top of the true signal, not a
  contradiction of "P1 and P4 share the drift": the shared `common` term
  is still what both P1 and P4 are built from, on both axes, for both
  eyes.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from wl_sync.barcode import encode

from wl_xpreproc.synth.recipe import SessionRecipe
from wl_xpreproc.synth.timeline import apply_drift
from wl_xpreproc.synth.truth import GroundTruth

# 500 Hz: the rate the OpenIrisDPI paper reports, and 2.5 samples per 5 ms bit
# slot -- the thinnest decoding margin in the design (design spec section 3).
# `min_sample_rate_hz()` is the floor this must clear, and a test asserts it
# against that derivation rather than against a literal.
OHDPI_FPS = 500.0

# A fifth distinct tick origin -- see syncbox.py, and design spec section 10.
# Above `wl_sync.barcode.IDLE_MIN_US` (0.4 s), or the first barcode silently
# fails to decode for want of a preceding idle: the trap that has cost this
# project twice.
OHDPI_PRE_ROLL_S = 0.6

# OpenIris's own recorded-file name convention is `<session>.txt`, and the
# corrected glob in `wl_xpreproc/timebase/extract.py` (`_RECORDING_GLOBS`)
# matches exactly that -- NOT `ohdpi_frames.csv`, which this module wrote
# before this task and which matched nothing real.
FILENAME = "OpenIris-synthetic.txt"

# One eye's columns, in OpenIris's own order. Built once and reused for both
# `Left` and `Right` below rather than written out twice, so the two halves of
# the header cannot silently diverge from each other.
_PER_EYE = (
    "FrameNumber", "FrameNumberRaw", "Seconds",
    "PupilX", "PupilY", "PupilWidth", "PupilHeight", "PupilAngle",
    "IrisRadius", "Torsion", "UpperEyelid", "LowerEyelid", "DataQuality",
    "CR1X", "CR1Y", "CR2X", "CR2Y", "CR3X", "CR3Y",
    "CR4X", "CR4Y", "CR5X", "CR5Y",
)
_IMU = tuple(
    f"{sensor}{axis}"
    for sensor in ("Accelerometer", "Gyro", "Magnetometer")
    for axis in ("X", "Y", "Z")
)
_EXTRA = tuple(f"Int{i}" for i in range(8)) + tuple(f"Double{i}" for i in range(8))
_DEBUG = ("DebugTimeGrabbedLeft", "DebugTimeGrabbedRight", "DebugTimeProcessed")

# The full OpenIris header, in order: both eyes, then the IMU, then the eight
# generic Int/Double slots (one of which -- `Int0` -- carries the sync line),
# then the three debug timestamps. `wl_xpreproc/eye/ohdpi.py` does not import
# this tuple -- it restates the handful of column names it actually reads --
# so this is the one place the FULL header lives.
HEADER: tuple[str, ...] = (
    tuple(f"Left{name}" for name in _PER_EYE)
    + tuple(f"Right{name}" for name in _PER_EYE)
    + _IMU
    + _EXTRA
    + _DEBUG
)

# The reference recording's constant left/right timestamp offset (design spec
# section 1.3 measured 49.40-49.50 ms over 10,000 rows; this module's own
# 200-row fixture spans the same range). Reproduced here, added to the left
# eye's `Seconds`, so a consumer that wrongly treats `Seconds` as session time
# is wrong on this fixture in exactly the way it would be wrong in production,
# rather than reading a fixture where the two cameras' clocks happen to agree.
RIGHT_SECONDS_OFFSET_S = -0.04948

# A constant offset from the LEFT eye's rotation term, added only to the
# RIGHT eye's, on BOTH the X and Y axes independently (see "Why the two eyes
# are not byte-identical" above and `write_ohdpi`) -- an earlier version of
# this fix applied it to X only, leaving Y still shared, which a metric or
# test isolating elevation would not have caught. Not derived from any real
# vergence angle -- "small" is the whole requirement, so the two eyes are
# numerically distinguishable without either one's motion dominating the
# other's. Fixed rather than time-varying: a constant offset can never
# coincide with zero, so the two eyes' P4 differ at every single frame, on
# every axis, instead of merely almost always.
RIGHT_EYE_ROTATION_OFFSET_PX = 6.0

# The standard deviation of each eye's OWN, independent P1 jitter (see "Why
# the two eyes are not byte-identical" above). Unlike
# `RIGHT_EYE_ROTATION_OFFSET_PX`, this is not a fixed offset: it is drawn
# separately for each eye and each axis, so the Left/Right difference itself
# varies frame to frame rather than being one constant nudge -- matching what
# the reference recording actually shows for `CR1X`, rather than merely
# avoiding equality.
P1_JITTER_STD_PX = 6.0

# **Fixational drift for detection fixtures: 0.4 x the measurement noise per
# frame.** Measured 2026-09-27 on the reference recording
# (`OpenIris-2024Jul31-114628`), in raw P1 - P4 pixels. BMD's own noise
# estimate (design spec `2026-09-27-bmd-design.md` section 1.4) was run over
# the stretches between Engbert-Kliegl's events in three 60 s windows (0 s,
# 601 s, 1404 s) of each eye: motor noise (drift) 0.05-0.06 px per
# sqrt(frame) against measurement noise 0.12-0.13 px. That is a ratio of
# 0.38-0.46, identical across windows and eyes. A fixture whose measurement
# noise is `P1_JITTER_STD_PX` gets 0.4 of it as drift.
FIXATIONAL_DRIFT_PX_PER_SQRT_FRAME = 0.4 * P1_JITTER_STD_PX

# `Int0` = 12 with bit 0 carrying the barcode, matching the reference
# recording's {12, 13} (bits 2 and 3 constant-high, bit 1 always low). The
# constant-high bits are reproduced, not just the toggling one, because a
# reader that masks the wrong bit or fails to mask at all must fail on this
# fixture too -- exactly as it would on the real file.
_INT0_BASE = 0b1100

# Decimal places every sample column carries in the reference recording
# (`524.5200`, `100.0000`, ...). Named once and routed through `_fmt` below so
# every formatted field in `write_ohdpi` is tied to this one constant rather
# than to a `.4f` literal repeated three dozen times and free to drift from it.
SAMPLE_DTYPE_DECIMALS = 4


# **The saccadic gaze of a session with an analog copy** (`saccadic_gaze_px`).
# Fixations of 150-450 ms (uniform), each followed by a saccade: about three a
# second, a free-viewing monkey's rate. Each target is drawn about the centre
# with these spreads per axis, Y 0.75 of X as the sinusoids' 30 px against 40,
# so saccades run 2-16 deg (5th to 95th percentile), median 7. A saccade's
# duration is the main sequence's (Carpenter 1988, `Movements of the eyes`:
# 2.2 ms/deg + 21 ms); its profile a raised cosine, whose peak velocity, pi/2
# times the mean, is the main sequence's too (about 310 deg/s at 7 deg). X and Y share each saccade's
# timing and profile, as one eye's rotation does. 8 px/deg puts X's spread at
# 40 px, the sinusoid's amplitude: a raw P1 - P4 scale, not a calibrated one.
SACCADE_FIXATION_S = (0.15, 0.45)
SACCADE_TARGET_SD_DEG = (5.0, 3.75)
SACCADE_MAIN_SEQUENCE_S = (0.021, 0.0022)  # intercept s, slope s/deg
SACCADE_PX_PER_DEG = 8.0
_SACCADE_SEED_KEY = 0x5ACC


def saccadic_gaze_px(n: int, rng: np.random.Generator) -> np.ndarray:
    """`(2, n)` gaze in P1 - P4 pixels, X then Y: fixations joined by
    main-sequence saccades (`SACCADE_*`), one frame per column."""
    sd = np.array(SACCADE_TARGET_SD_DEG)
    intercept_s, slope_s = SACCADE_MAIN_SEQUENCE_S
    gaze = np.empty((2, n))
    position, i = rng.normal(0.0, sd), 0
    while i < n:
        hold = int(rng.uniform(*SACCADE_FIXATION_S) * OHDPI_FPS)
        gaze[:, i : i + hold] = position[:, None]
        i += hold
        target = rng.normal(0.0, sd)
        amplitude_deg = float(np.hypot(*(target - position)))
        frames = max(round((intercept_s + slope_s * amplitude_deg) * OHDPI_FPS), 1)
        shape = (1.0 - np.cos(np.pi * np.arange(1, frames + 1) / frames)) / 2.0
        ramp = position[:, None] + (target - position)[:, None] * shape
        gaze[:, i : i + frames] = ramp[:, : max(n - i, 0)]
        position, i = target, i + frames
    return gaze * SACCADE_PX_PER_DEG


def _fmt(value: float) -> str:
    """One sample field, at the fixture's own decimal precision."""
    return f"{value:.{SAMPLE_DTYPE_DECIMALS}f}"


def frame_count(recipe: SessionRecipe) -> int:
    """Frames captured for a recipe, pre-roll included."""
    return int((recipe.duration_s + OHDPI_PRE_ROLL_S) * OHDPI_FPS)


def _digital_line(
    recipe: SessionRecipe, truth: GroundTruth, drift_ppm: float
) -> list[int]:
    """The barcode rendered into one 0/1 sample per frame.

    The frame rate is the sampling rate for this line, so a frame index is a
    time. Rendered through `wl_sync.barcode.encode` rather than written out:
    the codec owns the frame's shape, and a second copy of it here would be
    free to drift from the one the hardware implements.
    """
    line = [0] * frame_count(recipe)
    for value, start_s in truth.barcodes:
        cursor_s = apply_drift(start_s, drift_ppm) + OHDPI_PRE_ROLL_S
        for level, duration_us in encode(value):
            start_frame = int(cursor_s * OHDPI_FPS)
            cursor_s += duration_us * 1e-6
            if level:
                stop_frame = min(int(cursor_s * OHDPI_FPS), len(line))
                for frame in range(max(start_frame, 0), stop_frame):
                    line[frame] = 1
    return line


@dataclass(frozen=True, slots=True)
class EyeTraces:
    """The synthetic eye's per-frame ground truth, before it is formatted into
    rows: the one place the traces are drawn, shared by `write_ohdpi` and by
    `spikeglx.write_nidq`, whose analog copy of the eye is made from the same
    numbers rather than from a second derivation of them."""

    t: np.ndarray  # eye-device seconds, pre-roll included
    common_x: np.ndarray
    common_y: np.ndarray
    p1x_jitter_left: np.ndarray
    p1y_jitter_left: np.ndarray
    p1x_jitter_right: np.ndarray
    p1y_jitter_right: np.ndarray
    rot_x_left: np.ndarray
    rot_y_left: np.ndarray
    rot_x_right: np.ndarray
    rot_y_right: np.ndarray

    def left_p1_minus_p4(self) -> tuple[np.ndarray, np.ndarray]:
        """The left eye's `CR1 - CR4`, X and Y, as the rows carry them."""
        p1x, p1y = self.common_x + self.p1x_jitter_left, self.common_y + self.p1y_jitter_left
        p4x, p4y = self.common_x - self.rot_x_left, self.common_y - self.rot_y_left
        return p1x - p4x, p1y - p4y


def eye_traces(recipe: SessionRecipe, drift_ppm: float = 0.0) -> EyeTraces:
    """Draw one session's eye traces. Every random draw `write_ohdpi` made
    inline is made here in the same order, so the file is byte-identical."""
    n = frame_count(recipe)
    rng = np.random.default_rng(recipe.seed)

    t = np.arange(n) / OHDPI_FPS
    # Slow common motion (translation), shared by both eyes -- feeds both P1
    # and P4 below, for both eyes, on both axes.
    common_x = 500.0 + 20.0 * np.sin(2 * np.pi * 0.05 * t)
    common_y = 220.0 + 15.0 * np.cos(2 * np.pi * 0.03 * t)

    # Each eye's own P1, layered on the shared common motion: two cameras
    # looking at two different eyes never report exactly the same absolute
    # coordinate (see `P1_JITTER_STD_PX`). Independent draws per eye AND per
    # axis, so Left and Right (and X and Y) cannot be collapsed back to
    # identical by any single shared term.
    p1x_jitter_left = rng.normal(0, P1_JITTER_STD_PX, n)
    p1y_jitter_left = rng.normal(0, P1_JITTER_STD_PX, n)
    p1x_jitter_right = rng.normal(0, P1_JITTER_STD_PX, n)
    p1y_jitter_right = rng.normal(0, P1_JITTER_STD_PX, n)

    # The rotation term only P4 sees -- one version per eye, on BOTH axes, so
    # the two eyes' P4 (and their own P1 - P4) are never equal on either axis
    # alone. Same shape per axis, offset by a constant per eye: sharing the
    # shape keeps both eyes' P4 responding to the same underlying signal, the
    # way two eyes actually would; the offset is what makes them numerically
    # distinguishable (see `RIGHT_EYE_ROTATION_OFFSET_PX`).
    rot_x_left = 40.0 * np.sin(2 * np.pi * 0.20 * t) + rng.normal(0, 0.5, n)
    rot_y_left = 30.0 * np.cos(2 * np.pi * 0.17 * t) + rng.normal(0, 0.5, n)

    # **Saccades, for a session with an analog copy** (`SessionRecipe.eye_copy`):
    # the sinusoids above are periodic, and a periodic trace matches its copy a
    # period off as well as at the right shift, so the matcher rightly refuses
    # it (`timebase/analog_copy.py`). Fixations and saccades make each window
    # distinct, as a real eye's are. Added before the holds below, so a hold
    # still holds; drawn from their own stream, so a recipe without a copy is
    # byte-identical and one with a copy keeps every other draw.
    if recipe.eye_copy is not None:
        gaze = saccadic_gaze_px(n, np.random.default_rng([recipe.seed, _SACCADE_SEED_KEY]))
        rot_x_left += gaze[0]
        rot_y_left += gaze[1]

    # Held fixations OVERWRITE the drift for their own frames, rather than
    # adding to it: a calibration hold is the eye stopping, not the eye
    # drifting around a new centre, and a fixture that added would get a
    # window mean displaced by however much drift its window happened to
    # span. Applied to the LEFT eye's term before the right eye is derived
    # from it, so both eyes hold together -- which is what two eyes fixating
    # one target do, and what keeps `RIGHT_EYE_ROTATION_OFFSET_PX` the only
    # difference between them.
    #
    # `apply_drift` and `OHDPI_PRE_ROLL_S` put a session-time hold where the
    # BARCODE for that same instant goes (`_digital_line`, above), so a
    # fixture naming a session time gets frames the pipeline's own alignment
    # will resolve back to it. Duplicating either would let a hold drift away
    # from the window that names it on any recipe with a nonzero drift.
    for fixation in recipe.eye_fixations:
        start_frame = int((apply_drift(fixation.start_s, drift_ppm) + OHDPI_PRE_ROLL_S) * OHDPI_FPS)
        stop_frame = int((apply_drift(fixation.end_s, drift_ppm) + OHDPI_PRE_ROLL_S) * OHDPI_FPS)
        start_frame, stop_frame = max(start_frame, 0), min(stop_frame, n)
        held = stop_frame - start_frame
        if held <= 0:
            continue
        # The same 0.5 px measurement noise the drift carries, so a held
        # window is not noiselessly perfect in a way no real fixation is --
        # over a 0.6 s window at 500 Hz that averages down to ~0.03 px,
        # negligible against the tens of pixels a target constellation spans.
        rot_x_left[start_frame:stop_frame] = fixation.x_px + rng.normal(0, 0.5, held)
        rot_y_left[start_frame:stop_frame] = fixation.y_px + rng.normal(0, 0.5, held)

    # **Fixational drift** (`SessionRecipe.fixational_drift_px_per_sqrt_frame`):
    # one random walk over the whole session, added after the holds are
    # written, so a hold drifts the way the free signal does and the walk is
    # continuous through every hold and ramp. Drawn from its own stream, keyed
    # on the recipe's seed, so a recipe without drift is byte-identical to
    # before this existed.
    if recipe.fixational_drift_px_per_sqrt_frame > 0.0:
        drift_rng = np.random.default_rng([recipe.seed, 0xD21F7])
        walk = np.cumsum(drift_rng.normal(0, recipe.fixational_drift_px_per_sqrt_frame, (2, n)), axis=1)
        rot_x_left += walk[0]
        rot_y_left += walk[1]

    rot_x_right = rot_x_left + RIGHT_EYE_ROTATION_OFFSET_PX
    rot_y_right = rot_y_left + RIGHT_EYE_ROTATION_OFFSET_PX
    return EyeTraces(
        t=t, common_x=common_x, common_y=common_y,
        p1x_jitter_left=p1x_jitter_left, p1y_jitter_left=p1y_jitter_left,
        p1x_jitter_right=p1x_jitter_right, p1y_jitter_right=p1y_jitter_right,
        rot_x_left=rot_x_left, rot_y_left=rot_y_left, rot_x_right=rot_x_right, rot_y_right=rot_y_right,
    )


def write_ohdpi(
    dir_path: Path, recipe: SessionRecipe, truth: GroundTruth, drift_ppm: float = 0.0
) -> Path:
    """Render one session's eye recording in OpenIris's real format.

    `Seconds` is derived from the frame index and `OHDPI_FPS` so the two
    columns cannot disagree -- an extractor is entitled to derive the rate
    from the timestamps instead of assuming `OHDPI_FPS` (design spec section
    3.1), and a fixture whose columns disagreed would make that derivation
    wrong while every value-based assertion still passed. The right eye's
    `Seconds` carries the reference recording's constant offset
    (`RIGHT_SECONDS_OFFSET_S`).

    Pupil and Purkinje positions follow a slow common drift (translation)
    shared by both eyes. P4 adds a rotation term on top of it, one version per
    eye and per axis, so `P1 - P4` carries that per-eye rotation term plus
    P1's own jitter (below) -- realistic measurement noise on top of the
    signal a calibration can recover, not a contradiction of it (see the
    module docstring). P1 adds its own independent per-eye, per-axis jitter,
    so the two eyes' raw traces are never byte-identical on either P1 or P4,
    on either axis (see "Why the two eyes are not byte-identical" in the
    module docstring).

    `recipe.eye_fixations` HOLDS the gaze at a stated raw position for a
    stated window, overriding the drift there. Empty by default, so every
    profile predating it is unchanged. It exists because free viewing cannot
    represent a calibration session at all -- see `EyeFixationSpec`, which
    carries the measurement.

    `recipe.ohdpi_dropped_frames` OMITS the rows it names while leaving
    `FrameNumber` derived from the original index, so the file carries the
    hole a real dropped frame leaves in the camera's own counter -- the one
    thing `eye/ohdpi.py::read_ohdpi` detects a gap from. Also empty by
    default. Every other column of every surviving row is untouched by it,
    including `Seconds`, which stays derived from the original index: the
    camera kept running through the frames that never reached disk, so the
    surviving rows' timestamps do NOT close up, and `extract_ohdpi`'s rate
    measurement depends on exactly that.
    """
    line = _digital_line(recipe, truth, drift_ppm)
    n = len(line)
    # Not zero: matches the reference recording's own camera counter, and
    # `wl_xpreproc/eye/ohdpi.py`'s reader depends on frame numbers being
    # CONTIGUOUS rather than starting at any particular position.
    frame0 = 308788
    traces = eye_traces(recipe, drift_ppm)
    t = traces.t
    common_x, common_y = traces.common_x, traces.common_y
    p1x_jitter_left, p1y_jitter_left = traces.p1x_jitter_left, traces.p1y_jitter_left
    p1x_jitter_right, p1y_jitter_right = traces.p1x_jitter_right, traces.p1y_jitter_right
    rot_x_left, rot_y_left = traces.rot_x_left, traces.rot_y_left
    rot_x_right, rot_y_right = traces.rot_x_right, traces.rot_y_right

    # Skip the ROW, keep the numbering: the frame counter is the camera's own
    # and a dropped frame leaves a hole in it. Renumbering contiguously would
    # produce a file with no detectable gap, which would make every gap test
    # in the suite pass against a fixture that has none.
    #
    # A set, and resolved before the row loop rather than inside it, because
    # `heavily_gapped_session` (tests/schema/conftest.py) plants one run per
    # barcode word -- a linear scan of a tuple per row would turn writing a
    # fixture into quadratic work for no reason. Empty for every recipe that
    # does not ask for gaps, so those files are byte-identical to before.
    dropped = set(recipe.ohdpi_dropped_frames)

    path = dir_path / FILENAME
    with path.open("w", encoding="utf-8") as handle:
        handle.write(" ".join(HEADER) + "\n")
        for i in range(n):
            if i in dropped:
                continue
            row: list[str] = []
            for eye_index in range(2):
                if eye_index == 0:
                    offset = 0.0
                    p1x, p1y = common_x[i] + p1x_jitter_left[i], common_y[i] + p1y_jitter_left[i]
                    p4x, p4y = common_x[i] - rot_x_left[i], common_y[i] - rot_y_left[i]
                else:
                    offset = RIGHT_SECONDS_OFFSET_S
                    p1x, p1y = common_x[i] + p1x_jitter_right[i], common_y[i] + p1y_jitter_right[i]
                    p4x, p4y = common_x[i] - rot_x_right[i], common_y[i] - rot_y_right[i]
                row += [
                    str(frame0 + i), str(frame0 + i - 1), _fmt(t[i] + offset),
                    _fmt(p1x), _fmt(p1y), _fmt(60.0), _fmt(58.0), _fmt(0.0),
                    _fmt(180.0), _fmt(0.0), _fmt(0.0), _fmt(0.0), _fmt(100.0),
                    _fmt(p1x), _fmt(p1y), _fmt(0.0), _fmt(0.0), _fmt(0.0), _fmt(0.0),
                    _fmt(p4x), _fmt(p4y), _fmt(0.0), _fmt(0.0),
                ]
            row += [_fmt(0.0)] * len(_IMU)
            row += [str(_INT0_BASE | line[i])] + ["0"] * 7
            row += [_fmt(0.0)] * 8
            row += [_fmt(t[i]), _fmt(t[i]), _fmt(t[i])]
            handle.write(" ".join(row) + "\n")
    return path
