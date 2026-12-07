"""Engbert & Kliegl's velocity-threshold detector -- the always-on baseline.

Reimplemented from the published algorithm rather than vendored (design spec
section 3.2): it is small, fully specified, and reimplementing means it shares
this subsystem's one velocity estimator instead of bringing a private one.

The threshold is a MEDIAN-based estimate of the velocity distribution's scale,
not a standard deviation: a real standard deviation is inflated by the very
saccades the threshold is meant to find, so the detector would grow less
sensitive exactly as a session contained more of what it looks for.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from wl_xpreproc.eye.detect.labels import Label, Run, true_runs
from wl_xpreproc.eye.detect.geometry import TRUE_ANGLE, UNSTATED_GEOMETRY
from wl_xpreproc.eye.detect.measure import MICROSACCADE_MAX_DEG, amplitude, classify

# lambda = 6 and a 6-sample minimum (12 ms at 500 Hz) are the paper's own
# conventional values, and what nearly every reimplementation uses.
DEFAULT_LAMBDA = 6.0
DEFAULT_MIN_DURATION_SAMPLES = 6


@dataclass(frozen=True, slots=True)
class EngbertKlieglParams:
    lambda_: float
    min_duration_samples: int
    # **Declared here, but not this detector's own parameter.** It lives in
    # the SHARED `eye_detection` paramset (`schema/detect.py::register_
    # default_paramsets`, which registers it beside `detector` rather than
    # inside any one detector's defaults), because every detector whose
    # vocabulary splits by amplitude must split at the SAME place -- design
    # spec section 3's whole argument for measuring centrally applies to the
    # threshold that measurement is compared against.
    #
    # Declaring the field is how this detector STATES that it consumes that
    # shared key: `schema/detect.py::_params_for` hands over exactly the
    # paramset keys a detector's own dataclass names, so a detector with no
    # amplitude-derived labels (U'n'Eye emits `saccade` alone, design spec
    # section 3.1) simply does not declare it and never receives it -- rather
    # than being handed a threshold it has no use for.
    #
    # Otero-Millan was this example until 2026-09-01, on the strength of a
    # `microsaccade`-only vocabulary that reading its reference disproved. It
    # declares this field, for exactly the reason given above.
    #
    # The default is `measure.MICROSACCADE_MAX_DEG` itself, by reference and
    # never a copied literal, so this is not a second place the conventional
    # cut could drift to.
    microsaccade_max_deg: float = MICROSACCADE_MAX_DEG
    #: The SHARED `geometry` key (true-angle spec section 3), declared, as
    #: `microsaccade_max_deg` is, because this detector reads sizes: the
    #: registered default paramset writes it last. Absent, a paramset means
    #: per-axis, which every paramset written before the key existed was.
    geometry: str = UNSTATED_GEOMETRY


DEFAULT_EK_PARAMS = EngbertKlieglParams(
    lambda_=DEFAULT_LAMBDA, min_duration_samples=DEFAULT_MIN_DURATION_SAMPLES
)


def _median_scale(component: np.ndarray) -> float:
    """`sqrt(median(v^2) - median(v)^2)`, the paper's own scale estimate.

    **The `variance > 0` guard is not theoretical caution.** The quantity is
    mathematically bounded below by zero (an order-statistics argument: at
    most half of any sample can have smaller magnitude than its own median,
    so `median(v^2)` can never fall below `median(v)^2`) -- but that bound is
    about exact arithmetic. In float64, two near-tied values landing as the
    two middle order statistics can make the subtraction round to a genuine,
    reproducible small NEGATIVE number (task-5-report.md measures
    -1.7763568394002505e-15 on a literal four-sample array), and `sqrt` of
    that is `nan`, not a domain error -- silent, not loud. The guard turns
    that `nan` back into the zero it should have been.
    """
    if component.size == 0:
        return 0.0
    variance = float(np.median(component**2) - np.median(component) ** 2)
    return float(np.sqrt(variance)) if variance > 0 else 0.0


def complete_windows(usable: np.ndarray) -> np.ndarray:
    """Where a sample's five-sample velocity window is complete: it and the
    two samples on each side all usable, which also leaves out the two
    zero-filled samples at each edge (`velocity.py`)."""
    complete = np.zeros(usable.size, dtype=bool)
    if usable.size >= 5:
        complete[2:-2] = usable[:-4] & usable[1:-3] & usable[2:-2] & usable[3:-1] & usable[4:]
    return complete


def thresholds(velocity_deg_s: np.ndarray, usable: np.ndarray, params: EngbertKlieglParams) -> tuple[float, float]:
    """`(eta_x, eta_y)`: lambda times each axis's median scale.

    **Per-axis, as v1:** over the velocity at every sample the mask leaves
    usable -- the two zero-filled samples at each edge (`velocity.py`) and any
    whose window touches a masked sample included. **Under true angle, over
    complete windows only** (`complete_windows`; true-angle spec section 6.1,
    wl-xcon's proposal, which its online detector follows): those samples'
    velocities are not the eye's, and on a short trace they move the scale by
    a few percent. Published per trace in the detector's contract fixtures
    (`contract_fixtures.py`), so wl-xcon's online copy is held to them."""
    if params.geometry == TRUE_ANGLE:
        usable = complete_windows(usable)
    return (params.lambda_ * _median_scale(velocity_deg_s[usable, 0]),
            params.lambda_ * _median_scale(velocity_deg_s[usable, 1]))


def detect_engbert_kliegl(
    gaze_deg: np.ndarray,
    velocity_deg_s: np.ndarray,
    available: np.ndarray,
    fs_hz: float,  # Accepted and unused: this detector's minimum duration is in SAMPLES.
    params: EngbertKlieglParams,
) -> list[Run]:
    """Labelled half-open `[start, stop)` intervals, in sample indices.

    `available` is the validity mask: `None` where a detector may label, a
    `Label` where the mask has already claimed the sample. **Unavailable
    samples are excluded from the threshold estimate as well as from the
    output** -- a blink's velocity spike would otherwise inflate the scale and
    desensitise the detector for the whole recording.

    **The saccade/microsaccade split is THIS detector's own work, not shared
    post-processing.** Design spec section 3.1 gives Engbert-Kliegl the
    vocabulary "saccade / microsaccade", and four of the seven planned
    detectors declare vocabularies including `pso`, `pursuit` or `fixation`
    that no amplitude threshold could ever produce -- so a shared step that
    labelled every detector's spans by amplitude would silently overwrite
    what those four detected. Labelling belongs to each detector;
    MEASUREMENT stays shared, which is why the split below goes through
    `measure.py`'s own `amplitude` and `classify` rather than a private copy
    of either.

    `gaze_deg` is what that split reads -- velocity alone finds the events
    (the elliptic test below), and position is what says how far the eye
    actually went.

    **A lost sample's velocity is unknown** (`Label.LOST`; design spec
    `2026-11-06-eye-lost-data-and-region-design.md` section 4, wl-xcon's
    online copy's rule): it continues an open run and never opens one, and
    only measured velocities count toward `min_duration_samples`. A run that
    reaches a carried loss goes on through it, and where the first measured
    velocity after it is not over the threshold the run ends there, that
    sample its last: the eye landed in the loss, and the run's size reaches
    the landing (the correction both sessions agreed on 2026-11-06, wl-xcon's
    version 8). A run's ends are measured samples. A run opening on the sample
    right after such a landing is joined to the run that landed, and
    `min_duration_samples` is applied to the joined run, after every join
    (2026-11-19; contract fixtures v4).
    """
    usable = np.array([entry is None for entry in available], dtype=bool)
    lost = np.array([entry is Label.LOST for entry in available], dtype=bool)
    if not usable.any():
        return []

    eta_x, eta_y = thresholds(velocity_deg_s, usable, params)
    if eta_x <= 0 or eta_y <= 0:
        return []

    # The paper's elliptic test: a sample is in an event when the velocity
    # vector lies outside the ellipse whose semi-axes are the two thresholds.
    outside = (velocity_deg_s[:, 0] / eta_x) ** 2 + (
        velocity_deg_s[:, 1] / eta_y
    ) ** 2 > 1.0
    outside &= usable

    spans = []
    for start, stop in true_runs(outside | lost):
        events = start + np.flatnonzero(outside[start:stop])
        if events.size == 0:
            continue
        first, last = int(events[0]), int(events[-1]) + 1
        if last < stop < usable.size and usable[stop]:
            last = stop + 1
        # A run opening on the sample right after the landing a carried loss
        # gave the run before it (that run's last sample) continues that
        # movement: consecutive samples over the threshold are one event, and
        # the landing is the earlier run's own. Joined, so no two runs touch
        # (the two-eye label fix's final review, I1), and a joined run may be
        # continued again the same way.
        if spans and spans[-1][1] == first:
            spans[-1][1] = last
            spans[-1][2] += events.size
        else:
            spans.append([first, last, events.size])
    runs = []
    for first, last, n_events in spans:
        # The minimum duration is the joined movement's, after every join: a
        # part too short on its own is neither dropped nor left to stand as
        # its own size (v4's review, the requester's choice of 2026-11-19).
        if n_events < params.min_duration_samples:
            continue
        # Its size, which labels it, is from the last measured sample before a
        # carried loss that hides its take-off, as `measure.measure_event_run`
        # measures it (the final review of 2026-11-07).
        take_off = first
        while take_off > 0 and lost[take_off - 1]:
            take_off -= 1
        if take_off < first:
            take_off = max(take_off - 1, 0)
        runs.append(Run(
            start=first,
            stop=last,
            label=classify(amplitude(gaze_deg, take_off, last, geometry=params.geometry), params.microsaccade_max_deg),
        ))
    return runs
