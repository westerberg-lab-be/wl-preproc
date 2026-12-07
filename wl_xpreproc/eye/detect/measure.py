"""Amplitude, peak velocity and duration -- computed once, for every detector.

**Detectors return intervals; this measures them** (design spec section 3).
All seven natively produce different things, and if each computed its own
amplitude the agreement metric would compare MEASUREMENTS as well as
detections, making a disagreement uninterpretable. Measuring here also means
the main sequence that vigor is fitted against is the same measurement
whichever detector found the saccade.
"""

from __future__ import annotations

import dataclasses
import math
from dataclasses import dataclass

import numpy as np

from wl_xpreproc.eye.detect.geometry import (
    GEOMETRIES, PER_AXIS, directions, eccentricity_polar_deg, local_coordinates_deg, true_angle_deg,
    wrap_360_deg,
)
from wl_xpreproc.eye.detect.labels import Label

# The conventional microsaccade cut. A paramset overrides it; this is the
# default and the lab will want to move it -- amplitude distributions are
# continuous and the boundary is a convention, not a fact about the eye.
MICROSACCADE_MAX_DEG = 1.0


@dataclass(frozen=True, slots=True)
class Measurement:
    """One event's measurement. The positions are the gaze at the two
    samples the amplitude is measured between, so `amplitude_deg` is exactly
    the distance from start to end and `direction_deg` its angle (design spec
    `2026-09-28-saccade-geometry-design.md` section 1), each in the geometry
    it was measured in (`2026-10-30-true-angle-saccades-design.md` section
    4). A fixation's (`measure_positions`) has no size and no peak speed.
    The eccentricities and polar angles are facts of the two positions, the
    same in either geometry; a polar angle is None at the centre."""

    amplitude_deg: float | None
    peak_velocity_deg_s: float | None
    duration_s: float
    start_x_deg: float
    start_y_deg: float
    end_x_deg: float
    end_y_deg: float
    direction_deg: float | None
    start_eccentricity_deg: float
    start_polar_deg: float | None
    end_eccentricity_deg: float
    end_polar_deg: float | None


def direction(dx_deg: float, dy_deg: float) -> float | None:
    """The angle of a per-axis displacement, in degrees counterclockwise from
    rightward in `[0, 360)`: 0 is rightward, 90 upward, 180 leftward, 270
    downward, in the calibrated frame (positive x rightward, positive y
    upward; the task code's frame for target positions). `[0, 360)` is the
    requester's "0 to 360 in both repos" (true-angle spec, amendment 1); it
    was `[-180, 180]`. `None` for a zero displacement, which has no direction
    -- `atan2(0, 0)` would say 0, "rightward" (design spec
    `2026-09-28-saccade-geometry-design.md` section 1.2)."""
    if dx_deg == 0.0 and dy_deg == 0.0:
        return None
    return float(wrap_360_deg(math.degrees(math.atan2(dy_deg, dx_deg))))


def _checked(geometry: str) -> str:
    if geometry not in GEOMETRIES:
        raise ValueError(f"unknown geometry {geometry!r}; one of {GEOMETRIES}")
    return geometry


def _size(first: np.ndarray, last: np.ndarray, geometry: str) -> float:
    """Per-axis, `hypot` of the displacement, as v1; true angle, the angle
    between the two positions' directions (true-angle spec section 4)."""
    if _checked(geometry) == PER_AXIS:
        displacement = last - first
        return float(np.hypot(displacement[0], displacement[1]))
    return float(true_angle_deg(directions(first), directions(last)))


def _direction(first: np.ndarray, last: np.ndarray, geometry: str) -> float | None:
    """Per-axis, `direction` of the displacement; true angle, the end's
    direction in the eye's frame at the start: `atan2` of its local
    coordinates about the start, in `[0, 360)`. `None` where the two
    positions are equal, tested as positions: the local frame's own arithmetic
    can leave a tangent of rounding size where they are."""
    if _checked(geometry) == PER_AXIS:
        return direction(float(last[0] - first[0]), float(last[1] - first[1]))
    if first[0] == last[0] and first[1] == last[1]:
        return None
    lx, ly = local_coordinates_deg(directions(last), directions(first))
    return float(wrap_360_deg(np.degrees(np.arctan2(ly, lx))))


def _positions(gaze_deg: np.ndarray, first: int, last: int, geometry: str) -> dict:
    """The fields every measurement shares: the two positions, the direction
    from one to the other, and each one's eccentricity and polar angle."""
    a, b = gaze_deg[first], gaze_deg[last]
    eccentricity, polar = eccentricity_polar_deg(np.stack([a, b]))
    return {
        "start_x_deg": float(a[0]), "start_y_deg": float(a[1]),
        "end_x_deg": float(b[0]), "end_y_deg": float(b[1]),
        "direction_deg": _direction(a, b, geometry),
        "start_eccentricity_deg": float(eccentricity[0]),
        "start_polar_deg": None if math.isnan(polar[0]) else float(polar[0]),
        "end_eccentricity_deg": float(eccentricity[1]),
        "end_polar_deg": None if math.isnan(polar[1]) else float(polar[1]),
    }


def amplitude(gaze_deg: np.ndarray, start: int, stop: int, *, geometry: str) -> float:
    """One interval's amplitude in degrees, in `geometry` (true-angle spec
    section 4; no default, so no caller gets one by omission). `stop` is
    exclusive, matching `Run`.

    **Split out of `measure` so a DETECTOR can call it, and there is still
    exactly one implementation.** Design spec section 3's detector signature
    now carries `fs_hz` too (`detect(gaze_deg, velocity, valid, fs_hz,
    params)`, amended in place -- `2026-08-31-saccade-detection-design.md`
    section 3), so a detector calling this directly is not fabricating a
    sampling rate it does not have; that was this function's original
    reason for existing, and it no longer holds now that every detector is
    handed one.

    The split still holds, for a narrower reason: `amplitude` needs neither
    `fs_hz` nor velocity at all, so a detector comparing amplitudes MID-
    DETECTION -- classifying saccade versus microsaccade
    (`engbert_kliegl.py::detect_engbert_kliegl`, and every other entry in
    design spec section 3.1's table that names both `saccade` and
    `microsaccade`), or comparing a glissade's amplitude against its
    preceding saccade's (`nystrom_holmqvist.py::_glissade_bounds`) -- can
    call this directly on `gaze_deg` alone, rather than building a velocity
    slice and calling the fuller `measure` merely to read one of its three
    returned fields. And a private amplitude formula inside the detector
    would still break section 3's own guarantee that a disagreement is
    "never a disagreement about measurement": this function is what both
    `measure` below and the detector call, so that guarantee holds
    literally: one formula, one caller-independent answer.

    **Precondition:** `stop > start`, enforced by `measure` and again here --
    `gaze_deg[stop - 1]` on an empty interval reads the wrong end of the
    array (`start=stop=0` accesses `gaze_deg[-1]`) rather than raising.

    **Endpoint-to-endpoint displacement, not path length.** A saccade's
    amplitude is where the eye ended up relative to where it began; path
    length would count post-saccadic wobble on the way as extra amplitude,
    which is related to the contamination design spec section 6.5.3 names as
    shifting the whole main sequence.
    """
    if stop <= start:
        raise ValueError(f"amplitude requires stop > start; got start={start}, stop={stop}")
    return _size(gaze_deg[start], gaze_deg[stop - 1], geometry)


def measure(
    gaze_deg: np.ndarray,
    velocity_deg_s: np.ndarray,
    start: int,
    stop: int,
    fs_hz: float,
    *,
    geometry: str,
) -> Measurement:
    """Measure one interval in `geometry`. `stop` is exclusive, matching `Run`.

    **Precondition:** `stop > start`. Empty intervals are invalid; they
    silently read nonsensical indices (e.g., `start=stop=0` accesses
    `gaze_deg[-1]`). Raises ValueError naming the offending values.

    **Amplitude comes from `amplitude` above**, the same function a detector
    that splits by amplitude calls to label its own intervals -- see that
    function's own docstring for why it is separable at all.

    **Peak velocity is bounded to the interval.** A faster sample just outside
    belongs to a different event. The `speed.size` guard makes this safe; it
    could be removed but is kept for symmetry.

    **Peak velocity is the largest magnitude of the velocity it is handed.**
    Under true angle the caller hands it `velocity.local_velocity`, whose
    magnitude is the true speed (true-angle spec section 4); under per-axis,
    `velocity.velocity`, as v1.
    """
    if stop <= start:
        raise ValueError(f"measure requires stop > start; got start={start}, stop={stop}")
    speed = np.hypot(velocity_deg_s[start:stop, 0], velocity_deg_s[start:stop, 1])
    return Measurement(
        amplitude_deg=amplitude(gaze_deg, start, stop, geometry=geometry),
        peak_velocity_deg_s=float(speed.max()) if speed.size else 0.0,
        duration_s=float(stop - start) / fs_hz,
        **_positions(gaze_deg, start, stop - 1, geometry),
    )


def measure_positions(gaze_deg: np.ndarray, start: int, stop: int, fs_hz: float, *, geometry: str) -> Measurement:
    """A fixation's measurement (true-angle spec decision 5): its first and
    last samples' positions, their eccentricity and polar angle, and its
    direction in `geometry`; no size and no peak speed, so the main sequence
    and vigor, which read those, never see a fixation. `stop` is exclusive."""
    if stop <= start:
        raise ValueError(f"measure_positions requires stop > start; got start={start}, stop={stop}")
    return Measurement(amplitude_deg=None, peak_velocity_deg_s=None, duration_s=float(stop - start) / fs_hz,
                       **_positions(gaze_deg, start, stop - 1, _checked(geometry)))


def measure_event_run(
    gaze_deg: np.ndarray,
    velocity_deg_s: np.ndarray,
    offered: np.ndarray,
    start: int,
    stop: int,
    fs_hz: float,
    *,
    geometry: str,
    runs_end_before_landing: bool,
    min_measured_ms: float | None,
    runs_start_after_takeoff: bool = False,
) -> Measurement | None:
    """One stored event run's measurement under its detector's declared rule,
    or `None` -- stored as NULL -- for a run too brief to measure.

    `offered` is the validity mask: `None` where a detector may label a
    sample. `stop` is exclusive, matching `Run`.

    **With neither rule declared this is exactly `measure`.** Every
    registered detector but NSLR declares neither, so their stored rows are
    unchanged.

    **`runs_end_before_landing`** is a property of how a detector's runs
    meet, declared on its `registry.Detector` entry. NSLR's segment `k` is
    `[J[k], J[k+1])`, and the eye lands at knot `J[k+1]`, the next run's
    first sample (design spec `2026-09-27-nslr-design.md` section 4). So
    `measure`'s reading of `gaze[start]` and `gaze[stop - 1]` would miss the last step: a
    fraction `1/L` of an `L`-sample run, and all of it when `L` is 1. Such a
    run is measured up to where the eye lands instead -- amplitude
    from `gaze[start]` to `gaze[stop]`, peak velocity over `[start, stop]` inclusive
    -- when `stop` is an interior knot:
    - `stop < n`;
    - the mask offered it (`offered[stop] is None`);
    - `gaze[stop]` is finite.

    Otherwise the run already ends at its piece's last sample, which is its
    own landing knot (`nslr.py::fit_pieces` places the last knot there), and
    it is measured as `measure` measures it.

    **`min_measured_ms`** is a paramset value (NSLR's
    `min_measured_saccade_ms`). A run lasting less, `(stop - start) /
    fs_hz`, is not measured: the requester's decision of 2026-09-27 (design
    spec section 4). `None` means no floor.

    **`runs_start_after_takeoff`** is BMD's, declared on its `registry.Detector`
    entry and passed for its own events only, `microsaccade` or `saccade`,
    never the saccades it copies from Engbert-Kliegl
    (`schema/detect.py::_measured_from_takeoff`). BMD's state-1 run
    `[t1, t2)` carries the eye from sample `t1 - 1` (design spec
    `2026-09-27-bmd-design.md` section 3.5), so such a run is measured from
    that take-off sample -- amplitude from `gaze[start - 1]` to `gaze[stop - 1]`, peak
    velocity over `[start - 1, stop)` -- when `start - 1` exists, the mask
    offered it, and its gaze is finite. Otherwise it is measured as `measure`
    measures it. The requester's decision of 2026-09-27.

    `duration_s` is the run's own, `(stop - start) / fs_hz`, under every
    rule. The positions and direction are the widened window's, the same two
    samples its amplitude reads (design spec
    `2026-09-28-saccade-geometry-design.md` section 1.1)."""
    if min_measured_ms is not None and (stop - start) / fs_hz < min_measured_ms / 1000.0:
        return None
    lo, hi = start, stop
    if (
        runs_end_before_landing
        and stop < gaze_deg.shape[0]
        and offered[stop] is None
        and bool(np.isfinite(gaze_deg[stop]).all())
    ):
        hi = stop + 1
    if (
        runs_start_after_takeoff
        and start >= 1
        and offered[start - 1] is None
        and bool(np.isfinite(gaze_deg[start - 1]).all())
    ):
        lo = start - 1
    # A run carried across a loss at its ends is measured out to the
    # measured samples beyond it, where the eye took off and landed (design
    # spec `2026-11-06-eye-lost-data-and-region-design.md`, the correction
    # of 2026-11-06); the mask carries only a loss with one on each side. So
    # is a run whose take-off a loss just before it hides: an unknown
    # velocity never opens a run, so it opened mid-flight (the final review
    # of 2026-11-07, I2).
    while lo > 0 and offered[lo - 1] is Label.LOST:
        lo -= 1
    while lo > 0 and offered[lo] is Label.LOST:
        lo -= 1
    while hi < gaze_deg.shape[0] and offered[hi - 1] is Label.LOST:
        hi += 1
    if (lo, hi) == (start, stop):
        measurement = measure(gaze_deg, velocity_deg_s, start, stop, fs_hz, geometry=geometry)
    else:
        widened = measure(gaze_deg, velocity_deg_s, lo, hi, fs_hz, geometry=geometry)
        measurement = dataclasses.replace(widened, duration_s=float(stop - start) / fs_hz)
    # A lost sample's speed is not a measurement, so the peak is its measured
    # samples' (design spec `2026-11-06-eye-lost-data-and-region-design.md`
    # section 6); where the loss fell on the peak, the run's flag says so.
    measured = np.array([entry is None for entry in offered[lo:hi]], dtype=bool)
    if not measured.all():
        speed = np.hypot(velocity_deg_s[lo:hi, 0], velocity_deg_s[lo:hi, 1])[measured]
        measurement = dataclasses.replace(measurement, peak_velocity_deg_s=float(speed.max()) if speed.size else 0.0)
    return measurement


def classify(amplitude_deg: float, microsaccade_max_deg: float) -> Label:
    """`saccade` at or above the threshold, `microsaccade` below it.

    At-or-above is stated rather than left to the reader: a boundary
    convention nobody writes down is one every reimplementation gets to choose
    differently, and six of this subsystem's seven detectors are
    reimplementations.
    """
    return Label.MICROSACCADE if amplitude_deg < microsaccade_max_deg else Label.SACCADE
