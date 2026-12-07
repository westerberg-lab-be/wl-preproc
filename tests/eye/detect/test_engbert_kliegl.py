import dataclasses
import json
from pathlib import Path

import numpy as np
import pytest

from wl_xpreproc.eye.detect.engbert_kliegl import (
    DEFAULT_EK_PARAMS, EngbertKlieglParams, complete_windows, detect_engbert_kliegl, thresholds,
)
from wl_xpreproc.eye.detect.geometry import PER_AXIS, TRUE_ANGLE
from wl_xpreproc.eye.detect.labels import Label, Run

FS_HZ = 500.0


def _trace_with_saccades(onsets, amplitude_deg=8.0, n=2000, dur=10, seed=3):
    """A still eye with tiny noise, stepped by `amplitude_deg` over `dur`
    samples at each onset. Returns `(gaze, planted_intervals)`.

    Each step is applied to everything from its onset onward, then the ramp
    region is pulled back linearly -- so the gaze is flat, ramps once per
    onset, and stays at its new level. Written this way rather than by
    accumulating an offset because an off-by-one in the accumulation would
    plant saccades at times the test then "confirms".
    """
    rng = np.random.default_rng(seed)
    gaze = rng.normal(0.0, 0.01, (n, 2))
    planted = []
    for onset in onsets:
        gaze[onset:, 0] += amplitude_deg
        gaze[onset : onset + dur, 0] -= amplitude_deg * (1.0 - np.linspace(0.0, 1.0, dur))
        planted.append((onset, onset + dur))
    return gaze, planted


def test_it_finds_planted_saccades_at_their_planted_times():
    """NOT 'some events were found'. The eye plan shipped a suite where gutting
    the whole session-time-to-row alignment left every test green because
    nothing asserted a fitted result was numerically right; a detector suite
    that only counts events has the same hole."""
    from wl_xpreproc.eye.detect.velocity import velocity

    gaze, planted = _trace_with_saccades([300, 800, 1400])
    available = np.full(len(gaze), None, dtype=object)

    found = detect_engbert_kliegl(gaze, velocity(gaze, FS_HZ), available, FS_HZ, DEFAULT_EK_PARAMS)

    assert len(found) == len(planted)
    for got, (want_start, want_stop) in zip(found, planted, strict=True):
        assert abs(got.start - want_start) <= 3
        assert abs(got.stop - want_stop) <= 3


def test_a_still_eye_yields_nothing():
    """The false-positive floor. A detector that fires on noise makes every
    downstream agreement number meaningless."""
    from wl_xpreproc.eye.detect.velocity import velocity

    rng = np.random.default_rng(11)
    gaze = rng.normal(0.0, 0.01, (2000, 2))
    available = np.full(2000, None, dtype=object)

    assert (
        detect_engbert_kliegl(gaze, velocity(gaze, FS_HZ), available, FS_HZ, DEFAULT_EK_PARAMS)
        == []
    )


def test_events_shorter_than_the_minimum_duration_are_rejected():
    from wl_xpreproc.eye.detect.velocity import velocity

    gaze, _ = _trace_with_saccades([500], dur=2)
    available = np.full(len(gaze), None, dtype=object)
    strict = EngbertKlieglParams(lambda_=6.0, min_duration_samples=6)

    assert detect_engbert_kliegl(gaze, velocity(gaze, FS_HZ), available, FS_HZ, strict) == []


def test_a_higher_lambda_finds_fewer_events():
    """Pins that lambda is actually consulted. A hardcoded threshold passes
    every test above."""
    from wl_xpreproc.eye.detect.velocity import velocity

    gaze, _ = _trace_with_saccades([300, 800, 1400], amplitude_deg=0.4)
    available = np.full(len(gaze), None, dtype=object)
    v = velocity(gaze, FS_HZ)

    lenient = detect_engbert_kliegl(gaze, v, available, FS_HZ, EngbertKlieglParams(3.0, 6))
    strict = detect_engbert_kliegl(gaze, v, available, FS_HZ, EngbertKlieglParams(30.0, 6))

    assert len(lenient) > len(strict)


def test_unavailable_samples_are_never_part_of_an_event():
    """A detector must not label a sample the mask has already claimed --
    precedence is structural, not a convention each detector honours."""
    from wl_xpreproc.eye.detect.labels import Label
    from wl_xpreproc.eye.detect.velocity import velocity

    gaze, planted = _trace_with_saccades([300, 800])
    available = np.full(len(gaze), None, dtype=object)
    available[295:320] = Label.BLINK

    found = detect_engbert_kliegl(gaze, velocity(gaze, FS_HZ), available, FS_HZ, DEFAULT_EK_PARAMS)

    assert all(not (run.start < 320 and run.stop > 295) for run in found)


def test_the_defaults_are_the_papers_conventional_values():
    assert DEFAULT_EK_PARAMS.lambda_ == 6.0
    assert DEFAULT_EK_PARAMS.min_duration_samples == 6


# --- Below: tests for branches the brief's own listed suite does not reach.
# Named explicitly (task-5-brief.md) as places to look hard at: the
# `_median_scale` `variance > 0` guard, the `if not usable.any()` early
# return, and the `if eta_x <= 0 or eta_y <= 0` guard.


def test_a_fully_unavailable_trace_yields_nothing():
    """Every sample already claimed by the validity mask -- `usable.any()` is
    False. Exercises the early return directly, independent of the
    `eta <= 0` guard that (see task-5-report.md) would coincidentally also
    catch this same case."""
    from wl_xpreproc.eye.detect.labels import Label
    from wl_xpreproc.eye.detect.velocity import velocity

    gaze, _ = _trace_with_saccades([300, 800])
    available = np.full(len(gaze), Label.INVALID, dtype=object)

    assert (
        detect_engbert_kliegl(gaze, velocity(gaze, FS_HZ), available, FS_HZ, DEFAULT_EK_PARAMS)
        == []
    )


def test_a_degenerate_constant_velocity_axis_yields_nothing():
    """`_median_scale` is zero whenever a velocity component has zero
    dispersion -- not just when nothing is usable. `velocity_deg_s` is
    constructed directly (bypassing `velocity()`) so the x-axis is a *bit-
    identical* constant across every usable sample -- a floating-point-exact
    tie, giving `eta_x == 0.0` exactly rather than the tiny-but-positive value
    a real differentiated ramp leaves behind. `eta_y` comes from real noise
    and is a normal positive threshold. Verified by direct computation
    (task-5-report.md) that without the `eta <= 0` guard this divides
    real, nonzero x-velocity by exactly zero -- `inf`, then `inf > 1.0` --
    and 1996 of 2000 samples are wrongly flagged as one giant spurious event;
    with the guard, the detector correctly declines to threshold on a
    degenerate scale and returns nothing."""
    n = 2000
    rng = np.random.default_rng(7)
    velocity_deg_s = np.zeros((n, 2))
    velocity_deg_s[2:-2, 0] = 5.0  # exact constant -> zero dispersion
    velocity_deg_s[2:-2, 1] = rng.normal(0.0, 1.5, n - 4)  # real noise
    # `gaze_deg` is read only to amplitude-label an interval that survives
    # the threshold, and none does here -- the guard returns before any
    # interval exists, so a flat trace is still the honest input.
    gaze = np.zeros((n, 2))
    available = np.full(n, None, dtype=object)

    found = detect_engbert_kliegl(gaze, velocity_deg_s, available, FS_HZ, DEFAULT_EK_PARAMS)

    assert found == []


def test_median_scale_is_zero_not_nan_for_a_constant_component():
    """Direct unit test of `_median_scale`'s `variance > 0` guard: a constant
    array has provably zero dispersion (`median(v**2) == median(v)**2`
    exactly, since squaring is monotonic on same-signed input), landing
    exactly on the guard's boundary. Pins that the boundary itself is handled
    (returns 0.0, not nan from `sqrt` of a tiny negative float)."""
    from wl_xpreproc.eye.detect.engbert_kliegl import _median_scale

    assert _median_scale(np.full(100, 5.0)) == pytest.approx(0.0)
    assert _median_scale(np.zeros(100)) == pytest.approx(0.0)


def test_median_scale_survives_genuine_floating_point_negative_variance():
    """`median(v**2) - median(v)**2` is mathematically bounded below by zero
    for the median-based scale estimator (an order-statistics argument: at
    most half the sample can have smaller magnitude than the median, so the
    squared array's median can never fall below the median's own square) --
    but that guarantee is about EXACT arithmetic. This literal array was
    found by a targeted random search over small-n float64 arrays for one
    where two near-but-not-bit-identical values land as the two middle order
    statistics: `np.median(x**2) - np.median(x)**2` then evaluates to
    -1.7763568394002505e-15 in float64 (task-5-report.md), a real, negative,
    reproducible result of floating-point cancellation -- not a hypothetical.
    Verified directly: `np.sqrt` of that raw value is `nan`, with numpy's own
    "invalid value encountered in sqrt" warning; `_median_scale` must return
    0.0, not propagate that nan into `eta`."""
    from wl_xpreproc.eye.detect.engbert_kliegl import _median_scale

    x = np.array(
        [-2.073577100040317, -2.0735771000394543, -0.6049092429737151, -2.2681925187157725]
    )
    assert np.median(x**2) - np.median(x) ** 2 < 0.0  # the raw formula genuinely goes negative
    assert _median_scale(x) == 0.0


def test_a_heavily_contaminated_trace_still_finds_a_small_saccade():
    """The module's central claim, made to fail rather than assumed: a real
    standard deviation is inflated by the very saccades it is trying to find.
    Neither `test_it_finds_planted_saccades_at_their_planted_times` (3 events
    in 2000 samples) nor `test_a_still_eye_yields_nothing` (0 events) carries
    enough contamination to separate the two estimators -- confirmed by
    mutation (task-5-report.md): swapping `_median_scale` for `np.std` leaves
    both of those tests passing. This fixture packs 15 large (10 deg)
    saccades into 4000 samples, then plants one small (1 deg) saccade after
    them, and asserts the small one is still found.

    With the median estimator this holds (`eta_x` stays ~7, barely moved from
    a clean trace's ~7.1-7.4). Measured directly (task-5-report.md): with
    `np.std` in place of `_median_scale`, `eta_x` inflates to ~564 -- about
    78x -- and the detector finds NONE of the 16 planted events, not just the
    small one. That is the failure mode this whole module exists to avoid:
    the detector going blind in proportion to how much there is to detect.
    """
    from wl_xpreproc.eye.detect.velocity import velocity

    n = 4000
    dur = 10
    big_onsets = list(range(100, 3800, 250))  # 15 large saccades
    gaze, planted = _trace_with_saccades(big_onsets, amplitude_deg=10.0, n=n, dur=dur, seed=5)

    small_onset = 3900
    gaze[small_onset:, 0] += 1.0
    gaze[small_onset : small_onset + dur, 0] -= 1.0 * (1.0 - np.linspace(0.0, 1.0, dur))
    planted.append((small_onset, small_onset + dur))

    available = np.full(n, None, dtype=object)

    found = detect_engbert_kliegl(gaze, velocity(gaze, FS_HZ), available, FS_HZ, DEFAULT_EK_PARAMS)

    assert len(found) == len(planted)
    assert abs(found[-1].start - small_onset) <= 3
    assert abs(found[-1].stop - (small_onset + dur)) <= 3


# --- Below: the labelled-interval contract (design spec section 3). The
# detector returns `Run`s carrying its own labels; nothing downstream
# relabels them.


def _mixed_amplitude_trace(n=2000, dur=10, seed=3):
    """A still eye stepped three times -- 8 deg, 0.5 deg, 6 deg -- so one
    planted event is genuinely sub-threshold against `MICROSACCADE_MAX_DEG`
    and two are genuinely over it, at DEFAULT parameters.

    0.5 deg rather than something nearer the 1.0 deg cut: `measure.amplitude`
    is endpoint-to-endpoint over the interval the detector actually returns,
    whose boundaries move by a sample or two with the noise seed, so a
    planted amplitude sitting just under the threshold would make the label
    a property of the seed. Measured directly here: 8.0/0.5/6.0 come back as
    ~8.00/~0.54/~5.97 deg.
    """
    rng = np.random.default_rng(seed)
    gaze = rng.normal(0.0, 0.01, (n, 2))
    planted = []
    for onset, amplitude_deg in ((300, 8.0), (900, 0.5), (1500, 6.0)):
        gaze[onset:, 0] += amplitude_deg
        gaze[onset : onset + dur, 0] -= amplitude_deg * (1.0 - np.linspace(0.0, 1.0, dur))
        planted.append((onset, amplitude_deg))
    return gaze, planted


def test_a_big_step_labels_saccade_and_a_sub_threshold_step_labels_microsaccade():
    """Design spec section 3.1 gives Engbert-Kliegl the vocabulary "saccade /
    microsaccade", so the amplitude split is THIS detector's own work.
    Asserted on the detector's own return value, not on stored rows -- the
    schema-level test (`tests/schema/test_detect_populate.py::
    test_the_middle_planted_step_is_classified_as_a_microsaccade`) already
    covers the stored side, and it passed just as happily when the label was
    assigned three layers downstream by `_insert_trace`."""
    from wl_xpreproc.eye.detect.velocity import velocity

    gaze, planted = _mixed_amplitude_trace()
    available = np.full(len(gaze), None, dtype=object)

    found = detect_engbert_kliegl(gaze, velocity(gaze, FS_HZ), available, FS_HZ, DEFAULT_EK_PARAMS)

    assert len(found) == len(planted) == 3
    assert [run.label for run in found] == [Label.SACCADE, Label.MICROSACCADE, Label.SACCADE]


def test_every_returned_interval_is_a_run_from_the_declared_vocabulary():
    """The type, and the vocabulary, both checked on real output: bare
    `(start, stop)` tuples were what shipped, and `registry.py`'s declared
    `{saccade, microsaccade}` was a claim nothing compared against."""
    from wl_xpreproc.eye.detect.registry import get_detector
    from wl_xpreproc.eye.detect.velocity import velocity

    gaze, _ = _mixed_amplitude_trace()
    available = np.full(len(gaze), None, dtype=object)

    found = detect_engbert_kliegl(gaze, velocity(gaze, FS_HZ), available, FS_HZ, DEFAULT_EK_PARAMS)

    assert found
    assert all(isinstance(run, Run) for run in found)
    assert {run.label for run in found} <= get_detector("engbert_kliegl").vocabulary


def test_each_label_is_what_classify_gives_for_that_intervals_own_amplitude():
    """The split uses the SHARED `measure.py` amplitude and `classify`, not a
    private copy -- design spec section 3's "never a disagreement about
    measurement" survives moving the LABELLING into each detector only if the
    MEASUREMENT stays central. Recomputed here from `measure.py` directly, so
    a detector that started rounding, or thresholding on path length, or
    flipping the at-or-above boundary, fails."""
    from wl_xpreproc.eye.detect.measure import MICROSACCADE_MAX_DEG, amplitude, classify
    from wl_xpreproc.eye.detect.velocity import velocity

    gaze, _ = _mixed_amplitude_trace()
    available = np.full(len(gaze), None, dtype=object)

    found = detect_engbert_kliegl(gaze, velocity(gaze, FS_HZ), available, FS_HZ, DEFAULT_EK_PARAMS)

    assert found
    for run in found:
        expected = classify(amplitude(gaze, run.start, run.stop, geometry=PER_AXIS), MICROSACCADE_MAX_DEG)
        assert run.label is expected
    # Not vacuous: both sides of the split actually occur above.
    assert {run.label for run in found} == {Label.SACCADE, Label.MICROSACCADE}


def test_the_paramsets_own_threshold_moves_the_split():
    """`microsaccade_max_deg` reaches this detector through the SHARED
    `eye_detection` paramset (`schema/detect.py::_params_for`), and the
    default is `measure.MICROSACCADE_MAX_DEG` by reference -- so a hardcoded
    1.0 inside the detector passes every other test in this file. Moving the
    threshold under and over every planted amplitude is what distinguishes
    the two: the SAME three events must come back all-saccade at 0.1 deg and
    all-microsaccade at 20 deg."""
    from wl_xpreproc.eye.detect.velocity import velocity

    gaze, _ = _mixed_amplitude_trace()
    available = np.full(len(gaze), None, dtype=object)
    v = velocity(gaze, FS_HZ)

    def labels_at(threshold_deg):
        params = EngbertKlieglParams(
            lambda_=DEFAULT_EK_PARAMS.lambda_,
            min_duration_samples=DEFAULT_EK_PARAMS.min_duration_samples,
            microsaccade_max_deg=threshold_deg,
        )
        return [run.label for run in detect_engbert_kliegl(gaze, v, available, FS_HZ, params)]

    assert labels_at(0.1) == [Label.SACCADE] * 3
    assert labels_at(20.0) == [Label.MICROSACCADE] * 3


def test_the_default_threshold_is_the_shared_constant_not_a_second_copy():
    """A literal `1.0` on `EngbertKlieglParams` would be a second place the
    conventional cut could drift from `measure.MICROSACCADE_MAX_DEG`, which
    is the one `register_default_paramsets` registers. Identity of value,
    asserted against the shared constant rather than against `1.0`."""
    from wl_xpreproc.eye.detect.measure import MICROSACCADE_MAX_DEG

    assert DEFAULT_EK_PARAMS.microsaccade_max_deg == MICROSACCADE_MAX_DEG


# -- True visual angle (design spec `2026-10-30-true-angle-saccades-design.md` section 6.1) --

_TRUE = dataclasses.replace(DEFAULT_EK_PARAMS, geometry=TRUE_ANGLE)


def _v1_case(name):
    v1 = json.loads((Path(__file__).parents[3] / "docs/fixtures/saccade/v1.json").read_text())
    case = next(case for case in v1["traces"] if case["name"] == name)
    return np.array(case["gaze_deg"]), np.array(case["available"], dtype=object)


def test_a_complete_window_is_five_usable_samples_clear_of_the_edges():
    usable = np.ones(12, dtype=bool)
    usable[6] = False
    assert np.flatnonzero(complete_windows(usable)).tolist() == [2, 3, 9]


def test_under_true_angle_the_scale_leaves_out_incomplete_windows():
    """wl-xcon's proposal: the two zero-filled samples at each edge and every
    sample whose window touches a masked one are left out of the scale."""
    v = np.random.default_rng(5).normal(0.0, 3.0, (40, 2))
    v[:2] = v[-2:] = 0.0
    usable = np.ones(40, dtype=bool)
    usable[20] = False
    assert thresholds(v, usable, _TRUE) == thresholds(v, complete_windows(usable), DEFAULT_EK_PARAMS)
    assert thresholds(v, usable, _TRUE) != thresholds(v, usable, DEFAULT_EK_PARAMS)


def test_per_axis_is_v1s_scale():
    """The default params are per-axis, so v1 and its companion stand."""
    assert DEFAULT_EK_PARAMS.geometry == PER_AXIS


def test_under_true_angle_the_step_across_the_cut_is_a_microsaccade():
    """1.12 degrees up from (30, 0) is 0.970 degrees of true angle: a saccade
    per axis, a microsaccade in true angle (wl-xcon's proposals 1 and 3)."""
    from wl_xpreproc.eye.detect.velocity import local_velocity, velocity

    gaze, available = _v1_case("off-centre-30-across-the-cut")
    true = detect_engbert_kliegl(gaze, local_velocity(gaze, 500.0), available, 500.0, _TRUE)
    per_axis = detect_engbert_kliegl(gaze, velocity(gaze, 500.0), available, 500.0, DEFAULT_EK_PARAMS)
    assert [r.label for r in true] == [Label.MICROSACCADE]
    assert [r.label for r in per_axis] == [Label.SACCADE]


# Design spec `2026-11-06-eye-lost-data-and-region-design.md` section 4: a
# lost sample's velocity is unknown. It continues an open run and never opens
# one or counts toward the minimum, as wl-xcon's online copy does.


def _lost(n, *spans):
    available = np.full(n, None, dtype=object)
    for start, stop in spans:
        available[start:stop] = Label.LOST
    return available


def _detected(gaze, available, params=DEFAULT_EK_PARAMS):
    from wl_xpreproc.eye.detect.velocity import velocity

    return [(run.start, run.stop)
            for run in detect_engbert_kliegl(gaze, velocity(gaze, FS_HZ), available, FS_HZ, params)]


def test_a_lost_stretch_inside_a_run_carries_it():
    gaze, _ = _trace_with_saccades([500], n=1000)
    ((start, stop),) = _detected(gaze, _lost(1000))

    assert _detected(gaze, _lost(1000, (start + 2, start + 6))) == [(start, stop)]


def test_lost_samples_never_open_a_run():
    gaze, _ = _trace_with_saccades([500], n=1000)
    ((start, stop),) = _detected(gaze, _lost(1000))

    assert _detected(gaze, _lost(1000, (start - 3, start + 1))) == [(start + 1, stop)]


def test_a_short_loss_at_a_runs_end_is_carried_to_the_landing():
    """The eye landed in the loss: the run goes on through it and ends at the
    first measured sample after it, that sample its last (the correction both
    sessions agreed on 2026-11-06). Withheld, as a long loss is, the loss ends
    the run before it."""
    gaze, _ = _trace_with_saccades([500], n=1000)
    ((start, stop),) = _detected(gaze, _lost(1000))
    withheld = _lost(1000)
    withheld[stop - 1:stop + 3] = Label.INVALID

    assert _detected(gaze, _lost(1000, (stop - 1, stop + 3))) == [(start, stop + 4)]
    assert _detected(gaze, withheld) == [(start, stop - 1)]


def test_only_measured_velocities_count_toward_the_minimum():
    """wl-xcon's rule since its version 3: unknowns carry a run but never make
    one."""
    gaze, _ = _trace_with_saccades([500], n=1000)
    ((start, stop),) = _detected(gaze, _lost(1000))
    params = dataclasses.replace(DEFAULT_EK_PARAMS, min_duration_samples=stop - start)

    assert _detected(gaze, _lost(1000), params) == [(start, stop)]
    assert _detected(gaze, _lost(1000, (start + 3, start + 4)), params) == []


def test_lost_samples_alone_make_no_run():
    gaze, _ = _trace_with_saccades([500], n=1000)

    assert _detected(gaze, _lost(1000, (100, 120))) == _detected(gaze, _lost(1000)) != []


def test_a_saccade_whose_take_off_fell_in_a_short_loss_is_labelled_by_its_whole_size():
    """The run opens at its first measured velocity over the threshold, but
    its size is from the last measured sample before the loss: a 1.2-degree
    saccade stays a saccade (the final review of 2026-11-07, I2)."""
    gaze, _ = _trace_with_saccades([500], amplitude_deg=1.2, n=1000)
    (whole,) = detect_engbert_kliegl(*_ek_input(gaze, _lost(1000)))
    lost = _lost(1000, (whole.start - 1, whole.start + 3))

    (run,) = detect_engbert_kliegl(*_ek_input(gaze, lost))

    assert whole.label is Label.SACCADE
    assert run.start > whole.start and run.label is Label.SACCADE


def _ek_input(gaze, available):
    from wl_xpreproc.eye.detect.velocity import velocity

    return gaze, velocity(gaze, FS_HZ), available, FS_HZ, DEFAULT_EK_PARAMS


def _landing_then_moving_on():
    """Velocity over the threshold at 500-509, lost 510-513, one quiet measured
    sample at 514 (the landing), over again at 515-524: the run carried across
    the loss ends on 514, and the next opens on 515, touching it. Gaze climbs
    0.6 deg to 514 and 0.6 more over 515-524, so each piece is under the
    1-degree cut and the movement is over it."""
    n = 1000
    rng = np.random.default_rng(7)
    velocity_deg_s = rng.normal(0.0, 1.0, (n, 2))
    velocity_deg_s[500:510, 0] = 300.0
    velocity_deg_s[515:525, 0] = 300.0
    velocity_deg_s[514] = 0.0
    x = np.zeros(n)
    x[500:515] = 0.6 * np.arange(15) / 14
    x[515:525] = 0.6 + 0.6 * np.arange(1, 11) / 10
    x[525:] = 1.2
    gaze = np.column_stack([x, np.zeros(n)])
    return gaze, velocity_deg_s, _lost(n, (510, 514))


def test_a_run_that_lands_after_a_loss_and_moves_on_at_once_is_one_run_labelled_by_its_whole_size():
    """Consecutive samples over the threshold are one event, and the landing
    sample a carried loss adds is the run's own, so a run opening on it
    continues the movement rather than starting another: one run, 1.2 deg, a
    saccade. Until 2026-11-19 these were two touching microsaccades, which a
    stored trace merged into one row labelled `microsaccade` beside 1.2 deg
    (design spec `2026-11-19-two-eye-label-design.md`, the final review's I1)."""
    gaze, velocity_deg_s, available = _landing_then_moving_on()

    runs = detect_engbert_kliegl(gaze, velocity_deg_s, available, FS_HZ, DEFAULT_EK_PARAMS)

    assert [(run.start, run.stop, run.label) for run in runs] == [(500, 525, Label.SACCADE)]


def _touching(before: tuple[int, int], after: tuple[int, int]):
    """Velocity over the threshold over `before`, lost 510-513, a quiet
    measured landing at 514, over again over `after`; gaze climbs 0.6 deg to
    514 and 0.6 more over `after`."""
    n = 1000
    rng = np.random.default_rng(7)
    velocity_deg_s = rng.normal(0.0, 1.0, (n, 2))
    velocity_deg_s[slice(*before), 0] = 300.0
    velocity_deg_s[slice(*after), 0] = 300.0
    velocity_deg_s[514] = 0.0
    x = np.zeros(n)
    x[before[0]:515] = 0.6 * np.arange(515 - before[0]) / (514 - before[0])
    x[after[0]:after[1]] = 0.6 + 0.6 * np.arange(1, after[1] - after[0] + 1) / (after[1] - after[0])
    x[after[1]:] = 1.2
    gaze = np.column_stack([x, np.zeros(n)])
    return gaze, velocity_deg_s, _lost(n, (510, 514))


@pytest.mark.parametrize(("before", "after", "want"), [
    ((507, 510), (515, 525), [(507, 525, Label.SACCADE)]),
    ((500, 510), (515, 518), [(500, 518, Label.SACCADE)]),
    ((507, 510), (515, 517), []),
], ids=["short-before-the-loss", "short-after-the-landing", "both-short-together"])
def test_touching_runs_are_joined_before_the_minimum_duration_is_applied(before, after, want):
    """The minimum duration is the joined movement's: a part of it too short
    on its own is neither dropped nor left to stand as its own size, and two
    parts too short together are dropped (the requester's choice of
    2026-11-19, "join first", from v4's review: an 8-degree saccade mostly
    lost before its landing had been dropped, and the eye's 0.6-degree move
    on stored alone as a microsaccade)."""
    gaze, velocity_deg_s, available = _touching(before, after)

    runs = detect_engbert_kliegl(gaze, velocity_deg_s, available, FS_HZ, DEFAULT_EK_PARAMS)

    assert [(run.start, run.stop, run.label) for run in runs] == want
