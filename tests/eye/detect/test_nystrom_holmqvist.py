def test_the_threshold_converges_to_the_papers_own_arithmetic():
    """Spec §1.1, from the paper p. 193 and Figure 4. Iterate
    `PTn = mu(n-1) + 6*sigma(n-1)` over samples BELOW the previous threshold,
    stopping when `|PTn - PT(n-1)| < 1 deg/s`.

    On a normal noise floor with a few large peaks, the sub-threshold
    population IS the noise, so the converged value must land at
    `mu + 6*sigma` of that noise -- which is a number this test computes
    independently rather than reading back from the implementation."""
    import numpy as np

    from wl_xpreproc.eye.detect.nystrom_holmqvist import (
        DEFAULT_NH_PARAMS, _peak_threshold,
    )

    rng = np.random.default_rng(0)
    noise = np.abs(rng.normal(5.0, 2.0, 5000))
    speed = noise.copy()
    speed[1000:1010] = 400.0          # a saccade, far above any noise level
    usable = np.ones(speed.size, dtype=bool)

    result = _peak_threshold(speed, usable, DEFAULT_NH_PARAMS)

    expected = noise.mean() + 6.0 * noise.std()
    assert abs(result.peak_deg_s - expected) < 2.0, (result.peak_deg_s, expected)
    assert result.converged
    assert result.onset_deg_s < result.peak_deg_s


def test_the_starting_value_does_not_matter():
    """The paper, p. 193: the initial threshold "could be in the range
    100-300 deg/sec, but the choice is not critical as long as there are
    saccades with peak velocities reaching this threshold." A converged
    result that moved with the start would mean the iteration is not
    converging at all."""
    import dataclasses

    import numpy as np

    from wl_xpreproc.eye.detect.nystrom_holmqvist import (
        DEFAULT_NH_PARAMS, _peak_threshold,
    )

    rng = np.random.default_rng(1)
    speed = np.abs(rng.normal(5.0, 2.0, 5000))
    speed[2000:2012] = 500.0
    usable = np.ones(speed.size, dtype=bool)

    results = [
        _peak_threshold(
            speed, usable,
            dataclasses.replace(DEFAULT_NH_PARAMS, initial_peak_threshold_deg_s=start),
        ).peak_deg_s
        for start in (100.0, 200.0, 300.0)
    ]

    assert max(results) - min(results) < 1.0, results


def test_a_constant_speed_terminates_by_emptying_not_by_converging():
    """Renamed at review from `test_an_oscillating_distribution_terminates`:
    the fixture below does not oscillate. Traced directly, it terminates
    after 2 iterations via the `below.size == 0` branch (`nystrom_holmqvist.
    py`'s early return when nothing remains below the current threshold) --
    a genuinely different branch from `max_iterations` exhaustion, which
    `test_a_monotone_crawl_exhausts_max_iterations` covers separately.

    An initial round of review asked whether any distribution exhausts
    `max_iterations` at all; an adversarial search (tens of thousands of
    random multi-cluster and heavy-tailed constructions, plus an exhaustive
    sweep of the most direct family for engineering a two-value oscillation)
    found none, and that search is real and stands on its own -- but it was
    a search for OSCILLATION, and the cap turned out to be reachable by a
    different mechanism the search never constructed: a monotone crawl
    through many tiers, no cycling required. See
    `test_a_monotone_crawl_exhausts_max_iterations` and `_peak_threshold`'s
    own docstring. Recorded here so a reader of this test's history does not
    re-derive the same too-narrow conclusion the search first did.

    What this test still checks, and it is worth checking on its own:
    spec §9 item 2's point that the paper states no iteration cap, so
    `converged=False` on a degenerate input must be an honest report
    (uniform speed collapses the threshold onto the data, so no sample is
    ever below it) rather than a crash or a false `converged=True`."""
    import numpy as np

    from wl_xpreproc.eye.detect.nystrom_holmqvist import (
        DEFAULT_NH_PARAMS, _peak_threshold,
    )

    # Uniform speed: every sample equals the mean, sigma is 0, so the update
    # collapses the threshold onto the data and no sample ever falls below it.
    speed = np.full(1000, 50.0)
    usable = np.ones(1000, dtype=bool)

    result = _peak_threshold(speed, usable, DEFAULT_NH_PARAMS)

    assert result.iterations <= DEFAULT_NH_PARAMS.max_iterations
    assert not result.converged


def test_a_monotone_crawl_exhausts_max_iterations():
    """Round-2 review finding: `max_iterations` IS reachable, using the
    unmodified `DEFAULT_NH_PARAMS` -- the "unreachable in practice" framing
    this test's docstring (and `_peak_threshold`'s) previously carried was
    wrong, and this replaces it with a construction rather than a search.

    The construction: seed `[1.0, 3.0]`, then repeatedly append
    `nextafter(g, -inf)` where `g` is `mean + 6*sigma` of the array built so
    far. Each new element is placed just BELOW where the next iteration's
    own threshold update will land, so feeding the finished array back
    through `_peak_threshold` from `initial_peak_threshold_deg_s=200.0`
    retraces the exact sequence of thresholds used to build it -- pulling in
    one new element per iteration, a monotone crawl through many tiers
    rather than a cycle. The closed-form result that no 2-value OSCILLATION
    can occur, for the natural family engineered to try building one
    (`_peak_threshold`'s own docstring states the full argument: a "small"
    regime plus added mass at the boundary needs `sqrt(r) > 6.08` for some
    population fraction `r`, which `r <= 1` makes impossible by a factor of
    roughly 6) -- an earlier version of this sentence attributed that
    argument to `test_a_constant_speed_terminates_by_emptying_not_by_
    converging`'s own docstring, which states only that a search was run,
    never the derivation itself -- is unaffected regardless: this is not an
    oscillation, and does not need to be one.

    Verified directly before writing this assertion, not assumed: with 142
    elements, `below.size` runs 6, 7, 8, ..., 105 across all 100 iterations
    (never empty, never converging), every value is non-negative, and the
    run ends at `peak_deg_s` == 2279318364842877.0 deg/sec -- reproduced
    exactly against the shipped code. That magnitude is the practical
    point: it is far past `max_velocity_deg_s` (1000 deg/sec, Table 2), so a
    later task's rejection step removes input like this before it ever
    reaches this function. The guard is real; it is not expected to fire on
    a real recording."""
    import numpy as np

    from wl_xpreproc.eye.detect.nystrom_holmqvist import (
        DEFAULT_NH_PARAMS, _peak_threshold,
    )

    values = [1.0, 3.0]
    for _ in range(140):
        arr = np.array(values)
        g = arr.mean() + DEFAULT_NH_PARAMS.peak_threshold_sigma * arr.std()
        values.append(float(np.nextafter(g, -np.inf)))
    speed = np.array(values)
    usable = np.ones(speed.size, dtype=bool)

    assert speed.size == 142
    assert np.all(speed >= 0)

    result = _peak_threshold(speed, usable, DEFAULT_NH_PARAMS)

    assert result.iterations == DEFAULT_NH_PARAMS.max_iterations
    assert result.converged is False


def test_no_usable_samples_returns_the_stated_zero_default():
    """`nystrom_holmqvist.py`'s `sub.size == 0` early return: every sample
    already excluded by the mask leaves nothing to compute `mu, sigma` from.
    Untested until now -- coverage gap noted at review of this task."""
    import numpy as np

    from wl_xpreproc.eye.detect.nystrom_holmqvist import (
        DEFAULT_NH_PARAMS, PeakThreshold, _peak_threshold,
    )

    speed = np.abs(np.random.default_rng(3).normal(5.0, 2.0, 500))
    usable = np.zeros(500, dtype=bool)

    assert _peak_threshold(speed, usable, DEFAULT_NH_PARAMS) == PeakThreshold(0.0, 0.0, 0, False)


def test_unusable_samples_are_excluded_from_the_estimate():
    """The same reasoning `detect_engbert_kliegl`'s own docstring gives: a
    contaminating segment's velocity would inflate the noise scale and
    desensitise the detector for the whole recording -- if it survived into
    the estimate at all.

    **This fixture is not the task brief's original one, and the reason is
    load-bearing.** The brief's first draft set a 900 deg/s, 100-sample
    "blink" at `usable=False` and a 400 deg/s "real saccade" at `usable=True`,
    then compared masked against unmasked. Run against the implementation
    below, that fixture gives `masked == unmasked` bit-for-bit (verified
    directly), so the test as first drafted would fail -- not because the
    exclusion is broken, but because the fixture never exercises it.

    The reason: `DEFAULT_NH_PARAMS.initial_peak_threshold_deg_s` is 200.0
    (spec §7), and the iteration's threshold only ever falls from there
    toward the noise floor (`test_the_threshold_converges_to_the_papers_own_
    arithmetic` lands it near `mu + 6*sigma` of noise like this test's own,
    far below 200). A sample at 400 or 900 deg/s is therefore excluded by
    `sub[sub < threshold]` on the very first iteration regardless of
    `usable` -- the iteration is already robust to huge excursions on its
    own, masked or not, which is a genuine strength of the method and not a
    bug. What the mask actually has to rescue the estimate from is
    contamination that would otherwise survive INTO the converged
    threshold's own defining population: something elevated but not extreme,
    sitting below where the noise floor would settle. That is what this
    fixture contains instead. The 400 deg/s saccade is kept below as a
    control: usable, and excluded by the iteration itself either way, which
    is what shows the mask is doing real work only on the moderate
    contamination, not doing the whole job by itself."""
    import numpy as np

    from wl_xpreproc.eye.detect.nystrom_holmqvist import (
        DEFAULT_NH_PARAMS, _peak_threshold,
    )

    rng = np.random.default_rng(2)
    speed = np.abs(rng.normal(5.0, 2.0, 3000))
    speed[500:800] = 20.0                      # moderate, sustained contamination
    usable = np.ones(3000, dtype=bool)
    usable[500:800] = False                    # ... masked here
    speed[1500:1512] = 400.0                   # a real saccade, kept usable: excluded
                                                # by the iteration itself either way

    masked = _peak_threshold(speed, usable, DEFAULT_NH_PARAMS).peak_deg_s
    unmasked = _peak_threshold(
        speed, np.ones(3000, dtype=bool), DEFAULT_NH_PARAMS
    ).peak_deg_s

    assert masked < unmasked, (masked, unmasked)


def test_the_local_noise_window_precedes_the_saccade():
    """Spec §1.2, from the paper p. 194: the local noise factor is computed
    "over the velocity samples within a window with size tau_min msec ... and
    PRECEDING the saccade currently being processed. To avoid contamination
    from glissadic movements."

    **This fixture is not the task brief's original one, and the reason is
    load-bearing.** The brief's first draft had the saccade's velocity jump
    directly from its plateau (300 deg/s) to the glissade's plateau (40
    deg/s) with no decay between them -- a pure step function. Run against
    the brief's own reference implementation (verified directly), that
    fixture gives `offset == 340` -- the far side of the glissade -- for
    BOTH a correctly-preceding window and a deliberately-inverted
    following one, because neither window's threshold (14.6 or 26.0) ever
    exceeds the glissade's flat 40 deg/s, so the forward search skips
    through the whole glissade regardless of which window computed the
    threshold. A test that reaches the same wrong answer both ways is not
    testing the direction it names, and 340 also falls outside that draft's
    own asserted range (318-325).

    The fixture below gives the saccade an actual decay: a shoulder at 25
    deg/s, then a true low point at 8 deg/s, and only then the glissade at
    40 deg/s. A window taken from BEFORE the saccade measures the quiet
    baseline (mean 2, std 0), giving a low offset threshold (14.6) that is
    below the shoulder and skips past it, stopping at the true low point
    (325) right where the glissade begins. A window taken from AFTER the
    saccade instead measures the shoulder and part of the glissade
    (mean ~34.6, std ~8.9), inflating the threshold to ~32.4 -- high enough
    to accept the shoulder itself (320) as the offset, cutting the saccade's
    own decay short. Both outcomes were verified directly against this
    task's implementation before this assertion was written."""
    import numpy as np

    from wl_xpreproc.eye.detect.nystrom_holmqvist import (
        DEFAULT_NH_PARAMS, PeakThreshold, _saccade_bounds,
    )

    fs = 500.0
    speed = np.full(600, 2.0)               # quiet baseline
    speed[300:320] = 300.0                  # the saccade
    speed[320:325] = 25.0                   # a shoulder in its decay
    speed[325] = 8.0                        # the true low point, right after
    speed[326:346] = 40.0                   # a glissade right after that
    thresholds = PeakThreshold(
        peak_deg_s=100.0, onset_deg_s=20.0, iterations=2, converged=True
    )

    bounds = _saccade_bounds(speed, 300, 320, thresholds, fs, DEFAULT_NH_PARAMS)

    assert bounds is not None
    onset, offset, offset_threshold = bounds
    assert offset_threshold > 0.0
    assert offset_threshold < 25.0, offset_threshold  # low enough to skip the shoulder
    # The offset lands at the saccade's own true low point, NOT at the
    # shoulder a contaminated (post-saccade) window would have stopped at
    # (320), and not extended through the glissade.
    assert 295 <= onset <= 300, onset
    assert 323 <= offset <= 327, offset


def test_the_offset_threshold_actually_blends_the_local_estimate():
    """Whole-branch review, finding 3: the fixture above
    (`test_the_local_noise_window_precedes_the_saccade`) uses a FLAT (sigma=0)
    pre-onset window, so `params.local_noise_sigma * window.std()` is always
    0 regardless of `local_noise_sigma`'s own value, and `offset_alpha`/
    `offset_beta` mutated to `1.0`/`0.0` (dropping the local term entirely)
    still lands the offset at the same sample -- both the alpha/beta swap
    AND `local_noise_sigma` being ignored survive that fixture's own
    `323 <= offset <= 327` band. Verified directly: mutating either one and
    re-running that test leaves it green.

    This fixture gives the pre-onset window real variance -- alternating
    10/14 deg/s, mean 12, population std 2 -- so the local term actually
    moves `theta_ST^offset` by a checkable amount, and pins the returned
    `offset_threshold` (the third element `_saccade_bounds` returns) to the
    exact value the paper's own formula produces, computed independently
    here rather than read back from the implementation:

        theta_t          = 12.0 + 3.0*2.0 = 18.0
        theta_ST^offset  = 0.7*20.0 + 0.3*18.0 = 19.4

    Mutating `offset_alpha`/`offset_beta` to `1.0`/`0.0` gives `20.0`
    instead (the local term dropped entirely); mutating `local_noise_sigma`
    to `0` gives `17.6` instead (`theta_t` collapses to the bare mean). Both
    differ from `19.4` by far more than floating-point noise, so this single
    pinned value catches either mutation independently. Verified directly
    against the shipped code, and against both mutations, before trusting
    this assertion."""
    import numpy as np

    from wl_xpreproc.eye.detect.nystrom_holmqvist import (
        DEFAULT_NH_PARAMS, PeakThreshold, _saccade_bounds,
    )

    fs = 500.0
    speed = np.full(400, 2.0)
    # tau_min = round(40 * 500 / 1000) = 20 samples: the pre-onset window
    # `_saccade_bounds` reads is exactly `speed[278:298]` once onset lands at
    # 298 (below), filled with a repeating 10/14 pair -- mean 12.0,
    # population std 2.0, both exact.
    speed[278:298] = np.tile([10.0, 14.0], 10)
    speed[298:300] = 2.0                    # two flat samples: onset lands at 298
    speed[300:320] = 300.0                  # the saccade
    thresholds = PeakThreshold(
        peak_deg_s=200.0, onset_deg_s=20.0, iterations=2, converged=True
    )

    bounds = _saccade_bounds(speed, 300, 320, thresholds, fs, DEFAULT_NH_PARAMS)

    assert bounds is not None
    onset, offset, offset_threshold = bounds
    assert onset == 298, onset
    assert abs(offset_threshold - 19.4) < 1e-6, offset_threshold


def test_the_local_window_is_sized_by_tau_min_not_the_saccade_floor():
    """Whole-branch review, finding 3: `tau = round(min_fixation_duration_ms
    * fs_hz / 1000)` (line 322) is `min_fixation_duration_ms`'s own tau_min
    -- 20 samples at 500 Hz with the paper's defaults -- not `min_saccade_
    duration_ms`'s 10 msec (5 samples). Mutating line 322 to read the wrong
    field shrinks the pre-onset window from 20 samples to 5, and no existing
    fixture's pre-onset window has different CONTENT at samples [-20,-5)
    versus [-5,0) that a shrunk window would actually miss.

    This fixture does: a 15-sample contaminated stretch (speed 50) fills
    samples [-20,-5) of the pre-onset window, and the final 5 samples [-5,0)
    are quiet (speed 2) -- so the CORRECT 20-sample window sees both and the
    WRONG 5-sample window sees only the quiet tail. The two windows' own
    `theta_t` therefore differ enormously (by construction, not by luck),
    and the returned `offset_threshold` is asserted against the 20-sample
    computation, independently reconstructed here from the same array
    slicing rather than read back from the implementation: mean 38.0,
    population std `sqrt(432)` ~= 20.785, `theta_t` ~= 100.35,
    `theta_ST^offset` ~= 44.11 -- versus 14.6 the 5-sample window would give.
    Verified directly against the shipped code, and against the
    `min_saccade_duration_ms`-instead-of-`min_fixation_duration_ms`
    mutation, before trusting this assertion."""
    import numpy as np

    from wl_xpreproc.eye.detect.nystrom_holmqvist import (
        DEFAULT_NH_PARAMS, PeakThreshold, _saccade_bounds,
    )

    fs = 500.0
    speed = np.full(400, 2.0)
    speed[278:293] = 50.0                   # contamination: inside the correct
                                             # 20-sample window, outside a 5-sample one
    speed[293:298] = 2.0                    # quiet immediately before onset
    speed[298:300] = 2.0                    # onset lands at 298 (flat pair)
    speed[300:320] = 300.0                  # the saccade
    thresholds = PeakThreshold(
        peak_deg_s=200.0, onset_deg_s=20.0, iterations=2, converged=True
    )

    bounds = _saccade_bounds(speed, 300, 320, thresholds, fs, DEFAULT_NH_PARAMS)

    assert bounds is not None
    onset, offset, offset_threshold = bounds
    assert onset == 298, onset
    tau_min_window = speed[298 - 20 : 298]
    expected_local = (
        float(tau_min_window.mean())
        + DEFAULT_NH_PARAMS.local_noise_sigma * float(tau_min_window.std())
    )
    expected_offset_threshold = (
        DEFAULT_NH_PARAMS.offset_alpha * 20.0
        + DEFAULT_NH_PARAMS.offset_beta * expected_local
    )
    assert abs(offset_threshold - expected_offset_threshold) < 1e-6, (
        offset_threshold, expected_offset_threshold
    )
    # The 5-sample window `min_saccade_duration_ms` would give is quiet
    # throughout (14.6, see `test_the_local_noise_window_precedes_the_
    # saccade`'s own fixture) -- a coarse floor that also discriminates the
    # mutation without depending on floating-point precision at all.
    assert offset_threshold > 30.0, (
        f"offset_threshold this low means the window was NOT the correct "
        f"20 samples (a 5-sample, quiet-only window would give 14.6): "
        f"{offset_threshold}"
    )


def test_a_saccade_shorter_than_the_minimum_is_rejected():
    """Table 2: minimum saccade duration 10 msec -- "large enough to avoid
    noise being falsely categorized as saccades but small enough to include
    short saccades (~1 deg)". At 500 Hz that is 5 samples."""
    import numpy as np

    from wl_xpreproc.eye.detect.nystrom_holmqvist import (
        DEFAULT_NH_PARAMS, PeakThreshold, _saccade_bounds,
    )

    fs = 500.0
    speed = np.full(400, 2.0)
    speed[200:202] = 300.0                  # 2 samples = 4 ms, below 10 ms
    thresholds = PeakThreshold(100.0, 20.0, 2, True)

    assert _saccade_bounds(speed, 200, 202, thresholds, fs, DEFAULT_NH_PARAMS) is None


def test_a_saccade_not_preceded_by_stillness_is_rejected():
    """The paper, p. 195: "we exclude saccades that are preceded by a period
    where mu_t > theta_PT, since this indicates that there was no period of
    stillness prior to the saccade onset (most often, indicating recording
    imperfections)".

    **This fixture is not the task brief's original one, and the reason is
    load-bearing.** The brief's first draft set the elevated ("no
    stillness") stretch flush against the saccade's own rise, with no gap
    at all. Run against the brief's own reference implementation (verified
    directly), that fixture returns `(258, 320, 14.6)` -- a valid result,
    not the `None` the test asserts. The reason: the onset search walks
    backward through anything above the onset threshold regardless of how
    long the stretch is, so it walks straight through the whole elevated
    stretch and lands on the genuine baseline before it (258); the tau_min
    window immediately preceding THAT point then looks even further back,
    past the elevated stretch entirely, and measures only quiet baseline --
    the contamination is never seen by the check meant to catch it.

    The fixture below leaves a two-sample gap of genuine quiet between the
    elevated stretch and the saccade's rise -- just enough for the onset
    search to find its local minimum inside that gap (298) rather than
    behind the whole elevated stretch, so the tau_min window immediately
    preceding onset lands on the elevated stretch itself (mean 250, far
    above `theta_PT` = 100) rather than skipping past it."""
    import numpy as np

    from wl_xpreproc.eye.detect.nystrom_holmqvist import (
        DEFAULT_NH_PARAMS, PeakThreshold, _saccade_bounds,
    )

    fs = 500.0
    speed = np.full(600, 2.0)
    speed[260:298] = 250.0                  # no stillness before the saccade
    speed[298:300] = 2.0                    # too brief a gap to count as rest
    speed[300:320] = 300.0
    thresholds = PeakThreshold(100.0, 20.0, 2, True)

    assert _saccade_bounds(speed, 300, 320, thresholds, fs, DEFAULT_NH_PARAMS) is None


def test_a_saccade_in_progress_at_recording_start_is_rejected():
    """`_saccade_bounds`' own docstring documents "Two rejections"; there are
    three `return None` paths (minor finding 8). The third -- `window.size
    == 0` -- fires when the backward onset search never finds a qualifying
    local minimum before reaching index 0: a saccade already in flight when
    the recording starts. `window = speed_deg_s[max(onset - tau, 0):onset]`
    then collapses to `speed_deg_s[0:0]`, empty, and this is what stops that
    empty window from reaching `.mean()`/`.std()` (silently poisoning every
    threshold downstream with `nan` rather than raising).

    Elevated for its entire length -- never a sample at or below the onset
    threshold, so the backward search never breaks and walks all the way to
    index 0. Verified directly against the shipped code, and against this
    check removed, before trusting this assertion: without it, `_saccade_
    bounds` returns a `(0, 399, nan)`-shaped tuple instead of `None`
    (`nan <= anything` is always `False`, so the forward offset search never
    finds a stopping point either and runs to the array's own end)."""
    import numpy as np

    from wl_xpreproc.eye.detect.nystrom_holmqvist import (
        DEFAULT_NH_PARAMS, PeakThreshold, _saccade_bounds,
    )

    fs = 500.0
    speed = np.full(400, 300.0)
    thresholds = PeakThreshold(100.0, 20.0, 2, True)

    assert _saccade_bounds(speed, 50, 70, thresholds, fs, DEFAULT_NH_PARAMS) is None


def test_a_high_velocity_glissade_is_found():
    """Paper p. 195: the high-velocity criterion "requires that the velocity
    curve within a tau_min (40) msec window after the saccadic offset raises
    above the peak saccade threshold, theta_PT, and down below it, at least
    once. In other words, a high-velocity glissade has a velocity peak that
    would qualify it for saccadic status".

    **`assert stop > start` was this test's original, and only, check on
    `stop` -- too loose to discriminate the direction of the exceeds-
    threshold comparison.** Verified directly: mutating `_glissade_bounds`
    to compare `window < qualifying_threshold` instead of `>` and re-running
    left this test passing, because the inverted comparison still returns a
    `stop` past `start` for this fixture -- it picks up the quiet baseline
    beyond the excursion (index 339) rather than the excursion's own decay,
    landing at `stop == 340` instead of the correct 331. `331` is computed
    independently of the implementation: the last sample above 25 deg/s is
    index 329 (`speed[320:330]`'s final 150), the forward walk immediately
    finds `speed[330] - speed[331] == 0` (the baseline past the excursion is
    already flat), stopping at 330, and `stop` is one past that to stay
    exclusive like `Run`."""
    import numpy as np

    from wl_xpreproc.eye.detect.nystrom_holmqvist import (
        DEFAULT_NH_PARAMS, PeakThreshold, _glissade_bounds,
    )

    fs = 500.0
    speed = np.full(600, 2.0)
    speed[300:320] = 300.0                       # saccade
    speed[320:330] = 150.0                       # above peak threshold (100)
    gaze = np.zeros((600, 2))
    gaze[320:, 0] = 0.4                          # small, smaller than the saccade
    gaze[300:320, 0] = np.linspace(0.0, 0.4, 20)
    gaze[:300, 0] = 0.0
    thresholds = PeakThreshold(100.0, 20.0, 2, True)

    bounds = _glissade_bounds(
        speed, gaze, 300, 320, 25.0, thresholds, fs, DEFAULT_NH_PARAMS
    )

    assert bounds is not None
    start, stop = bounds
    assert start == 320, "the glissade's onset IS the saccade's offset"
    assert stop == 331, stop


def test_a_low_velocity_glissade_is_found():
    """Same criterion, except the curve need only rise above the saccade
    OFFSET threshold rather than the peak threshold (paper p. 195, Figure
    5B). This is the one that catches the small post-saccadic wobbles that
    §2.5 argues a dual-Purkinje tracker shows after every saccade.

    **This test originally checked only `bounds[0]`, leaving `stop`
    unchecked at all** -- the same comparison-direction gap as the
    high-velocity test above, and verified the same way: mutating
    `_glissade_bounds` to compare `<` instead of `>` still returned a
    non-`None` result starting at 320, so an assertion that stopped at
    `bounds[0]` would not have caught it. `329` is computed independently:
    the last sample above 25 deg/s is index 327 (`speed[320:328]`'s final
    40), the forward walk immediately finds `speed[328] - speed[329] == 0`,
    and `stop` is one past that to stay exclusive."""
    import numpy as np

    from wl_xpreproc.eye.detect.nystrom_holmqvist import (
        DEFAULT_NH_PARAMS, PeakThreshold, _glissade_bounds,
    )

    fs = 500.0
    speed = np.full(600, 2.0)
    speed[300:320] = 300.0
    speed[320:328] = 40.0                        # above offset (25), below peak (100)
    gaze = np.zeros((600, 2))
    gaze[300:320, 0] = np.linspace(0.0, 0.4, 20)
    gaze[320:, 0] = 0.45
    thresholds = PeakThreshold(100.0, 20.0, 2, True)

    bounds = _glissade_bounds(
        speed, gaze, 300, 320, 25.0, thresholds, fs, DEFAULT_NH_PARAMS
    )

    assert bounds is not None
    start, stop = bounds
    assert start == 320
    assert stop == 329, stop


def test_no_glissade_when_the_window_stays_quiet():
    """Below the offset threshold is not a glissade -- it is the fixation
    that follows the saccade."""
    import numpy as np

    from wl_xpreproc.eye.detect.nystrom_holmqvist import (
        DEFAULT_NH_PARAMS, PeakThreshold, _glissade_bounds,
    )

    fs = 500.0
    speed = np.full(600, 2.0)
    speed[300:320] = 300.0
    gaze = np.zeros((600, 2))
    gaze[300:320, 0] = np.linspace(0.0, 0.4, 20)
    gaze[320:, 0] = 0.4
    thresholds = PeakThreshold(100.0, 20.0, 2, True)

    assert _glissade_bounds(
        speed, gaze, 300, 320, 25.0, thresholds, fs, DEFAULT_NH_PARAMS
    ) is None


def test_one_saccade_yields_at_most_one_glissade():
    """Spec §8 item 4 asks that the two criteria be "mutually exclusive."
    Under §3's resolution that is not a test of two code paths: both criteria
    emit `pso`, and their UNION is what Table 3's 47.8% measures. What
    remains checkable, and what matters to storage, is that one saccade never
    yields two overlapping glissade runs -- `_insert_trace` paints intervals
    onto one array, so a duplicate would silently overwrite itself.

    A window holding both a high-velocity excursion and a later low-velocity
    one must still produce a single run.

    **`stop >= 330` was this test's original check -- a floor, not a pin,
    and too loose to discriminate the comparison-direction bug the two
    tests above were fixed for.** Verified directly: a `<`-for-`>` mutation
    also lands past 330 for this fixture (index 339, the trailing baseline,
    rather than either excursion), so the floor was satisfied anyway. 331 is
    the same excursion-decay endpoint as `test_a_high_velocity_glissade_
    is_found`: the low-velocity plateau's last sample above 25 deg/s is
    index 329, and `stop` is one past that."""
    import numpy as np

    from wl_xpreproc.eye.detect.nystrom_holmqvist import (
        DEFAULT_NH_PARAMS, PeakThreshold, _glissade_bounds,
    )

    fs = 500.0
    speed = np.full(600, 2.0)
    speed[300:320] = 300.0
    speed[320:324] = 150.0                       # above peak (100)
    speed[324:330] = 40.0                        # above offset (25), below peak
    gaze = np.zeros((600, 2))
    gaze[300:320, 0] = np.linspace(0.0, 0.4, 20)
    gaze[320:, 0] = 0.45
    thresholds = PeakThreshold(100.0, 20.0, 2, True)

    bounds = _glissade_bounds(
        speed, gaze, 300, 320, 25.0, thresholds, fs, DEFAULT_NH_PARAMS
    )

    assert bounds is not None
    start, stop = bounds
    assert start == 320
    assert stop == 331, "one run must span both excursions, not two"


def test_a_glissade_larger_than_its_saccade_is_omitted():
    """Paper p. 196: "Glissades with an amplitude larger than their
    preceeding saccades were omitted." A post-saccadic movement bigger than
    the saccade it follows is not lens wobble."""
    import numpy as np

    from wl_xpreproc.eye.detect.nystrom_holmqvist import (
        DEFAULT_NH_PARAMS, PeakThreshold, _glissade_bounds,
    )

    fs = 500.0
    speed = np.full(600, 2.0)
    speed[300:320] = 300.0
    speed[320:330] = 150.0
    gaze = np.zeros((600, 2))
    gaze[300:320, 0] = np.linspace(0.0, 0.2, 20)   # a 0.2 deg saccade
    gaze[320:330, 0] = np.linspace(0.2, 3.0, 10)   # a 2.8 deg "glissade"
    gaze[330:, 0] = 3.0
    thresholds = PeakThreshold(100.0, 20.0, 2, True)

    assert _glissade_bounds(
        speed, gaze, 300, 320, 25.0, thresholds, fs, DEFAULT_NH_PARAMS
    ) is None


def test_the_high_velocity_criterion_survives_an_inflated_low_velocity_threshold():
    """The two criteria are genuinely independent, not merely nested by
    coincidence of typical magnitudes. `_saccade_bounds` blends a LOCAL
    noise estimate into `theta_ST^offset` (`alpha*theta_ST^onset +
    beta*theta_t`), and that local estimate's variance term is unbounded even
    though its MEAN is checked against `theta_PT` (the "no stillness" reject
    in `_saccade_bounds`) -- a pre-saccade baseline that is noisy but not
    elevated can push `theta_ST^offset` above `theta_PT` itself. When that
    happens, the paper's HIGH-velocity criterion is still a peak "that would
    qualify it for saccadic status" against the untouched, global `theta_PT`
    (p. 195) -- it does not inherit the inflated local number. Implementing
    the union as "above `offset_threshold_deg_s`" alone, rather than above
    WHICHEVER of the two thresholds is smaller, would silently lose every
    high-velocity glissade whenever this happens -- which spec §3's own
    inference (both criteria genuinely implemented, not one standing in for
    both by coincidence) requires not to happen.

    `offset_threshold_deg_s=500.0` here stands in for that inflated-local-
    noise case, deliberately far above `thresholds.peak_deg_s=100.0`; the
    post-saccadic excursion (150 deg/s) clears the peak threshold but not
    this inflated one."""
    import numpy as np

    from wl_xpreproc.eye.detect.nystrom_holmqvist import (
        DEFAULT_NH_PARAMS, PeakThreshold, _glissade_bounds,
    )

    fs = 500.0
    speed = np.full(600, 2.0)
    speed[300:320] = 300.0
    speed[320:330] = 150.0                       # clears peak (100), not offset (500)
    gaze = np.zeros((600, 2))
    gaze[300:320, 0] = np.linspace(0.0, 0.4, 20)
    gaze[320:, 0] = 0.45
    thresholds = PeakThreshold(100.0, 20.0, 2, True)

    bounds = _glissade_bounds(
        speed, gaze, 300, 320, 500.0, thresholds, fs, DEFAULT_NH_PARAMS
    )

    assert bounds is not None, (
        "a genuine high-velocity excursion must not be hidden behind an "
        "inflated low-velocity threshold"
    )
    start, stop = bounds
    assert start == 320
    # Same excursion-decay endpoint as `test_a_high_velocity_glissade_is_
    # found` (the effective threshold here is also 100, since `min(500,
    # 100) == 100`): last sample above it is index 329, one past which is
    # 331. Pinned, rather than left as a bare not-None check, so this test
    # also discriminates a comparison-direction inversion in `_glissade_
    # bounds`, not only the union-drops-the-peak-threshold bug it was
    # written for.
    assert stop == 331, stop


def test_a_glissade_search_window_is_bounded_by_tau_min():
    """Whole-branch review, finding 3: `end = min(saccade_offset + tau,
    speed_deg_s.size)` (line 416) bounds the glissade search to `tau_min`
    (40 msec, 20 samples at 500 Hz) after the saccade's own offset. Doubling
    `tau` there would let a LATER, unrelated excursion -- one the paper's own
    window would never reach -- count as this saccade's glissade.

    Nothing exceeds `qualifying_threshold` within the correct 20-sample
    window `[320, 340)` here; a real excursion sits at `[345, 350)`, inside
    a DOUBLED window `[320, 360)` but outside the correct one. The correct
    code must find nothing and return `None`; the doubled-window mutation
    would instead walk out to the excursion and return a real span. Verified
    directly against the shipped code, and against the window-doubled
    mutation, before trusting this assertion."""
    import numpy as np

    from wl_xpreproc.eye.detect.nystrom_holmqvist import (
        DEFAULT_NH_PARAMS, PeakThreshold, _glissade_bounds,
    )

    fs = 500.0
    speed = np.full(600, 2.0)
    speed[300:320] = 300.0                  # saccade, offset at 320
    speed[345:350] = 150.0                  # a real excursion, but 25-29 samples
                                             # past the offset -- outside tau_min
                                             # (20), inside a doubled 2*tau_min (40)
    gaze = np.zeros((600, 2))
    gaze[300:320, 0] = np.linspace(0.0, 0.4, 20)
    gaze[320:, 0] = 0.4
    thresholds = PeakThreshold(100.0, 20.0, 2, True)

    assert _glissade_bounds(
        speed, gaze, 300, 320, 25.0, thresholds, fs, DEFAULT_NH_PARAMS
    ) is None


def test_the_detector_emits_saccade_pso_and_fixation():
    """The first registered detector to emit anything beyond the amplitude
    split. Its declared vocabulary is parent design spec §3.1's own:
    `{saccade, pso, fixation}`.

    **This fixture is not the task brief's original one, and the reason is
    load-bearing.** The brief's first draft started the "glissade" bump
    (`onset + 12`) immediately where the saccade's own ramp ends, with no gap
    at all. Run against the shipped implementation (verified directly), that
    fixture detects `saccade` and `fixation` but never `pso` -- not because
    glissade detection is broken, but because the fixture never gives it
    anything separate to find. `_peak_threshold` converges to ~3.6 deg/s on
    this trace's own quiet Brownian background, and `np.gradient`'s CENTRAL
    difference at the ramp-to-bump boundary averages the ramp's last sample
    with the bump's first rise, landing that one boundary sample at ~15
    deg/s -- above the 3.6 deg/s peak threshold, so `true_runs` never sees a
    dip and treats the whole ramp-plus-bump stretch as ONE peak-run. Given
    that single peak-run, `_saccade_bounds`' own forward offset search starts
    searching from the far side of the bump and walks past its actual decay,
    so the returned saccade already spans the bump and there is nothing left
    for `_glissade_bounds` to find afterward.

    The fixture below leaves a 5-sample flat gap between the ramp's end
    (`onset + 12`) and the bump's start (`onset + 17`) -- long enough that
    `np.gradient`'s central difference has interior samples on both sides
    with nothing but quiet background to average, landing genuinely near
    baseline (verified directly: under 2 deg/s, comfortably below the
    ~3.6 deg/s adaptive threshold this trace produces) rather than blended
    into the bump's rise. That gap is what lets `true_runs` split the ramp
    and the bump into two peak-runs, so the saccade's own offset search stops
    at the ramp's true end and `_glissade_bounds` gets a genuine excursion
    to find afterward. Confirmed directly against the shipped implementation
    before this assertion was written: all three onsets now produce a
    `saccade` immediately followed by a `pso`."""
    import numpy as np

    from wl_xpreproc.eye.detect.labels import Label
    from wl_xpreproc.eye.detect.nystrom_holmqvist import (
        DEFAULT_NH_PARAMS, detect_nystrom_holmqvist,
    )

    fs, n = 500.0, 3000
    rng = np.random.default_rng(3)
    gaze = np.cumsum(rng.normal(0.0, 0.002, (n, 2)), axis=0)
    for onset in (600, 1400, 2200):
        gaze[onset:onset + 12, 0] += np.linspace(0.0, 3.0, 12)
        gaze[onset + 12:, 0] += 3.0
        bump_start = onset + 17          # a genuine 5-sample quiet gap first
        gaze[bump_start:bump_start + 10, 0] += np.concatenate(
            [np.linspace(0.0, 0.25, 5), np.linspace(0.25, 0.0, 5)]
        )
    velocity = np.gradient(gaze, axis=0) * fs
    available = np.array([None] * n, dtype=object)

    runs = detect_nystrom_holmqvist(gaze, velocity, available, fs, DEFAULT_NH_PARAMS)

    labels = {run.label for run in runs}
    assert Label.SACCADE in labels
    assert Label.PSO in labels, "no glissade found on a trace built to contain three"
    # Review finding: this test's name is its headline claim, and until now
    # nothing checked the third of the three. Removing `fixation` from the
    # emitted set (verified directly, mutating the assembly to skip the
    # trailing fixation loop) still passed the two assertions above and the
    # subset check below, since a SUBSET of `{SACCADE, PSO}` is also a
    # subset of `{SACCADE, PSO, FIXATION}`.
    assert Label.FIXATION in labels, "no fixation found on a trace with quiet stretches"
    assert labels <= {Label.SACCADE, Label.PSO, Label.FIXATION}


def test_a_zero_converged_peak_threshold_returns_no_runs():
    """`if thresholds.peak_deg_s <= 0: return []` (line 480) -- `<=`, not
    `<`. A perfectly still recording (zero velocity throughout) converges
    `_peak_threshold` to EXACTLY 0.0 (verified directly: `below.mean()` and
    `.std()` are both 0.0 on an all-zero array, and the very next
    iteration's `below = sub[sub < 0.0]` is empty, returning `PeakThreshold
    (0.0, ..., converged=False)`) -- a genuine value Table 2 does not
    forbid. `< 0` would let this exact case through: `speed > 0.0` is
    `False` everywhere on a zero-velocity trace, so no peak-run is ever
    seeded and the saccade loop still contributes nothing -- but the
    trailing fixation loop then claims the WHOLE recording as one giant
    `fixation`, where the correct code returns nothing at all. Verified
    directly against the shipped code, and against `<=` mutated to `<`,
    before trusting this assertion."""
    import numpy as np

    from wl_xpreproc.eye.detect.nystrom_holmqvist import (
        DEFAULT_NH_PARAMS, detect_nystrom_holmqvist,
    )

    fs, n = 500.0, 200
    gaze = np.zeros((n, 2))
    velocity = np.zeros((n, 2))
    available = np.array([None] * n, dtype=object)

    assert detect_nystrom_holmqvist(gaze, velocity, available, fs, DEFAULT_NH_PARAMS) == []


def test_the_returned_runs_are_sorted_by_start():
    """`return sorted(runs, key=lambda run: run.start)` (line 599) -- without
    it, the returned list is in ASSEMBLY order, not chronological order.
    `runs` collects every `saccade`/`pso` in the order `true_runs` finds
    their peaks (left to right), then every `fixation` in a SEPARATE,
    subsequent loop -- so a LEADING fixation (covering the quiet stretch
    before the first saccade, starting at or near sample 0) is appended
    LAST, after a saccade whose own `start` is far larger. No other test in
    this file reads `detect_nystrom_holmqvist`'s return value without first
    re-sorting it itself (`test_no_run_overlaps_another` and others build
    their own `sorted(...)` before checking adjacency), so none of them
    would notice this line's removal.

    This fixture has exactly that shape: one saccade well after a long
    leading quiet stretch, and nothing else. Checked on the RAW return
    value, with no sorting of this test's own. Verified directly against
    the shipped code, and against `sorted(...)` replaced with a bare
    `runs`, before trusting this assertion: without it, the leading
    fixation's `start` (0) appears AFTER the saccade's `start` (~988) in the
    returned list."""
    import numpy as np

    from wl_xpreproc.eye.detect.labels import Label
    from wl_xpreproc.eye.detect.nystrom_holmqvist import (
        DEFAULT_NH_PARAMS, detect_nystrom_holmqvist,
    )

    fs, n = 500.0, 2000
    rng = np.random.default_rng(42)
    gaze = np.cumsum(rng.normal(0.0, 0.002, (n, 2)), axis=0)
    onset = 1000
    gaze[onset:onset + 12, 0] += np.linspace(0.0, 3.0, 12)
    gaze[onset + 12:, 0] += 3.0
    velocity = np.gradient(gaze, axis=0) * fs
    available = np.array([None] * n, dtype=object)

    runs = detect_nystrom_holmqvist(gaze, velocity, available, fs, DEFAULT_NH_PARAMS)

    assert any(run.label == Label.SACCADE for run in runs), "fixture produced no saccade at all"
    starts = [run.start for run in runs]
    assert starts == sorted(starts), (
        f"the leading fixation must sort before the later saccade, not be "
        f"appended after it unsorted: {runs}"
    )


def test_no_run_overlaps_another():
    """`_insert_trace` paints intervals onto one array and lets a later
    interval overwrite an earlier one, so overlapping runs would silently
    lose whichever was painted first.

    **This fixture is not the task brief's original one, and the reason is
    load-bearing.** The brief's first draft planted three saccades far apart
    (600, 1400, 2200) and nothing else. Run with the `claimed` mask removed
    entirely (verified directly, both the per-saccade and per-glissade
    checks deleted), that fixture still produces the same four
    non-overlapping runs -- three well-separated saccades never give
    `_saccade_bounds` or `_glissade_bounds` two candidates that could
    collide in the first place, so the mask this test exists to guard was
    never exercised and the assertion passed for free.

    The fixture below adds a SECOND saccade starting only one sample after
    the first one's ramp ends (`600 + 12 + 1`). Verified directly: this
    produces two `true_runs` peak segments, and the second's own onset
    search walks backward through the one-sample gap (too brief to read as
    a local minimum below the onset threshold) all the way to the SAME true
    onset the first saccade already found -- `_saccade_bounds` returns
    `(595, 612, ...)` for the first candidate and `(595, 626, ...)` for the
    second, which overlap almost entirely. With merging in place the two
    are absorbed into one `(595, 626)` saccade run (`test_overlapping_
    saccade_candidates_merge_into_one_true_event` below pins the exact
    result and why merging, not dropping, is correct here); with the
    overlap check removed entirely (checked directly against a mutated
    copy of `detect_nystrom_holmqvist`) both are stored unmerged and the
    pair at `(595, 612)` and `(595, 626)` fails this test's own
    `earlier.stop <= later.start` assertion, confirming the fixture
    discriminates."""
    import numpy as np

    from wl_xpreproc.eye.detect.nystrom_holmqvist import (
        DEFAULT_NH_PARAMS, detect_nystrom_holmqvist,
    )

    fs, n = 500.0, 3000
    rng = np.random.default_rng(4)
    gaze = np.cumsum(rng.normal(0.0, 0.002, (n, 2)), axis=0)
    for onset in (600, 1400, 2200):
        gaze[onset:onset + 12, 0] += np.linspace(0.0, 3.0, 12)
        gaze[onset + 12:, 0] += 3.0
    close_onset = 600 + 12 + 1          # one sample after the first ends
    gaze[close_onset:close_onset + 12, 0] += np.linspace(0.0, 3.0, 12)
    gaze[close_onset + 12:, 0] += 3.0
    velocity = np.gradient(gaze, axis=0) * fs
    available = np.array([None] * n, dtype=object)

    runs = sorted(
        detect_nystrom_holmqvist(gaze, velocity, available, fs, DEFAULT_NH_PARAMS),
        key=lambda run: run.start,
    )

    for earlier, later in zip(runs, runs[1:]):
        assert earlier.stop <= later.start, (earlier, later)


def test_overlapping_saccade_candidates_merge_into_one_true_event():
    """Review finding, and the reason `_merged_bounds` exists rather than a
    bare drop-on-overlap check: dropping the later of two overlapping
    saccade candidates -- this function's first version -- is wrong in a
    way worse than undercounting.

    Same fixture as `test_no_run_overlaps_another` above, whose docstring
    derives why the two candidates overlap the way they do: `(595, 612)`
    and `(595, 626)`, the second a strict SUPERSET of the first. Dropping
    the superset (verified directly, against the commit before this fix)
    kept only `Run(595, 612, SACCADE)` and left samples 612-625 unclaimed;
    `_insert_trace` (schema/detect.py) then fills every unclaimed sample
    with `fixation`, so the stored trace read `Run(595, 612, SACCADE)`
    followed by `Run(612, 1397, FIXATION)` -- and 613-624 is a REAL second
    3-degree saccade, not a fixation. Per the paper (p. 196), fixations are
    "everything that is not noise, saccades, or glissades", so that stored
    trace asserts something the algorithm's own definition contradicts: a
    FALSE event, not a missing one, and precisely the kind of
    reimplementation artifact parent design spec section 3.2 warns "does
    not look like a defect, it looks like a finding."

    Merging produces one wider saccade instead, and this test pins both
    halves of the fix: the merged span's exact bounds, and -- the sharper
    check -- that no `fixation` run touches any sample the second real
    saccade actually occupies.
    """
    import numpy as np

    from wl_xpreproc.eye.detect.labels import Label, Run
    from wl_xpreproc.eye.detect.nystrom_holmqvist import (
        DEFAULT_NH_PARAMS, detect_nystrom_holmqvist,
    )

    fs, n = 500.0, 3000
    rng = np.random.default_rng(4)
    gaze = np.cumsum(rng.normal(0.0, 0.002, (n, 2)), axis=0)
    for onset in (600, 1400, 2200):
        gaze[onset:onset + 12, 0] += np.linspace(0.0, 3.0, 12)
        gaze[onset + 12:, 0] += 3.0
    close_onset = 600 + 12 + 1          # one sample after the first ends
    gaze[close_onset:close_onset + 12, 0] += np.linspace(0.0, 3.0, 12)
    gaze[close_onset + 12:, 0] += 3.0
    velocity = np.gradient(gaze, axis=0) * fs
    available = np.array([None] * n, dtype=object)

    runs = detect_nystrom_holmqvist(gaze, velocity, available, fs, DEFAULT_NH_PARAMS)

    # Runs actually overlapping the collision span `[595, 626)` -- not a
    # bare `start < 630`, which would also catch the leading and trailing
    # fixation runs that merely happen to START near it.
    overlapping = [run for run in runs if run.start < 626 and run.stop > 595]
    assert overlapping == [Run(595, 626, Label.SACCADE)], overlapping
    # The second saccade's own peak sample (613, well inside its 613-624
    # span) must never fall inside a `fixation` run.
    assert not any(
        run.label == Label.FIXATION and run.start <= 613 < run.stop for run in runs
    ), runs


def test_merged_bounds_is_a_no_op_when_nothing_overlaps():
    """The ordinary case, and the only one on a trace of well-separated
    saccades: nothing in `runs` overlaps the new candidate, so it is
    returned unchanged and `runs` is untouched."""
    from wl_xpreproc.eye.detect.labels import Label, Run
    from wl_xpreproc.eye.detect.nystrom_holmqvist import _merged_bounds

    runs = [Run(0, 10, Label.SACCADE), Run(50, 60, Label.PSO)]

    onset, offset = _merged_bounds(runs, 20, 30)

    assert (onset, offset) == (20, 30)
    assert runs == [Run(0, 10, Label.SACCADE), Run(50, 60, Label.PSO)]


def test_merged_bounds_absorbs_one_overlapping_run():
    """The direct case `detect_nystrom_holmqvist` hits on `test_overlapping_
    saccade_candidates_merge_into_one_true_event`'s own fixture: one
    existing run overlaps the candidate, so the two widen into their union
    and the existing run is removed rather than left to also be returned."""
    from wl_xpreproc.eye.detect.labels import Label, Run
    from wl_xpreproc.eye.detect.nystrom_holmqvist import _merged_bounds

    runs = [Run(10, 20, Label.SACCADE)]

    onset, offset = _merged_bounds(runs, 15, 30)

    assert (onset, offset) == (10, 30)
    assert runs == []


def test_merged_bounds_absorbs_every_run_it_overlaps_at_once():
    """Two EXISTING runs, both already within the new candidate's own
    original reach (no cascade required -- `_merged_bounds`' own docstring
    proves a cascade beyond one sweep can never be needed, since `runs` is
    pairwise non-overlapping throughout, so this is the multi-absorption
    case that IS reachable: a wide candidate straddling two smaller,
    already-separate runs). Both must be absorbed and removed, not just
    the first one found."""
    from wl_xpreproc.eye.detect.labels import Label, Run
    from wl_xpreproc.eye.detect.nystrom_holmqvist import _merged_bounds

    runs = [Run(10, 20, Label.SACCADE), Run(30, 40, Label.PSO)]

    onset, offset = _merged_bounds(runs, 15, 35)

    assert (onset, offset) == (10, 40)
    assert runs == []


def test_a_velocity_spike_above_the_physiological_limit_is_excluded():
    """Table 2, p. 194: velocity above 1,000 deg/sec is "not physiologically
    possible" and is dropped before detection. Review finding: this
    rejection had no test anywhere in the suite -- mutating either
    `usable &=` line in `detect_nystrom_holmqvist` to `pass` left `tests/eye`
    fully green.

    **A sustained plateau, not a one-sample spike, and the reason is
    load-bearing.** A single-sample jump to 1,250 deg/sec was this test's
    first draft, and it does not discriminate: verified directly, that
    fixture passes identically whether the velocity rejection line is
    present or mutated to `pass`. The reason is the SAME mechanism
    `test_an_acceleration_spike_above_the_physiological_limit_is_excluded`
    below documents for its own single-sample draft -- a lone spike's own
    acceleration is small (both neighbours are back at baseline), but its
    two IMMEDIATE NEIGHBOURS see the whole jump in one step and are excluded
    by the (unmutated) acceleration rejection regardless, isolating the
    single spike sample into a 1-sample gap too short to survive
    `min_fixation`'s floor either way -- so the spike vanishes from the
    returned runs whether the velocity line does its job or not, and the
    assertion below passed for the wrong reason. A `speed`-only PLATEAU
    long enough to have an interior -- samples surrounded by other plateau
    samples rather than by baseline -- fixes this: the interior's own
    central-difference acceleration is small (verified directly: under
    1 deg/sec^2, nowhere near the 100,000 limit) precisely because its
    neighbours are more of the SAME plateau, so only the velocity rejection
    stands between it and being usable.

    Checked as a genuine EXCLUSION, not merely a value that happens not to
    change the result: the plateau's interior is covered by NO returned run
    at all -- neither claimed as part of a saccade nor filled as a
    fixation, exactly like an `available`-masked sample (`engbert_kliegl.py`
    's own convention this detector also follows). A real saccade is
    planted elsewhere in the same trace so the fixture is non-vacuous in
    the other direction too.
    """
    import numpy as np

    from wl_xpreproc.eye.detect.labels import Label
    from wl_xpreproc.eye.detect.nystrom_holmqvist import (
        DEFAULT_NH_PARAMS, detect_nystrom_holmqvist,
    )

    fs, n = 500.0, 2000
    rng = np.random.default_rng(10)
    gaze = np.cumsum(rng.normal(0.0, 0.002, (n, 2)), axis=0)
    onset = 500
    gaze[onset:onset + 12, 0] += np.linspace(0.0, 3.0, 12)
    gaze[onset + 12:, 0] += 3.0
    velocity = np.gradient(gaze, axis=0) * fs
    # A sustained "not physiologically possible" plateau, imposed directly
    # on the velocity trace this detector actually receives -- production
    # never re-derives velocity from gaze internally, it is handed the
    # shared estimator's own output (design spec section 2).
    plateau_start, plateau_len = 1200, 8
    velocity[plateau_start:plateau_start + plateau_len, 0] = 1200.0
    speed = np.hypot(velocity[:, 0], velocity[:, 1])
    acceleration = np.abs(np.gradient(speed)) * fs
    # The two samples at each edge see the jump; the interior does not.
    interior = range(plateau_start + 2, plateau_start + plateau_len - 2)
    assert all(speed[i] > DEFAULT_NH_PARAMS.max_velocity_deg_s for i in interior)
    assert all(acceleration[i] <= DEFAULT_NH_PARAMS.max_acceleration_deg_s2 for i in interior), (
        "the plateau's interior must stay under the acceleration limit, or "
        "this test would no longer isolate the velocity rejection"
    )
    available = np.array([None] * n, dtype=object)

    runs = detect_nystrom_holmqvist(gaze, velocity, available, fs, DEFAULT_NH_PARAMS)

    assert any(run.label == Label.SACCADE for run in runs), "fixture produced no saccade at all"
    covering = [run for run in runs if any(run.start <= i < run.stop for i in interior)]
    assert covering == [], (
        f"the physiologically-impossible velocity plateau's interior "
        f"{list(interior)} was covered by a run: {covering}"
    )


def test_an_acceleration_spike_above_the_physiological_limit_is_excluded():
    """Table 2, p. 194: acceleration above 100,000 deg/sec^2 is "not
    physiologically possible" and is dropped before detection -- checked
    independently of the velocity rejection above.

    **A two-sample plateau, not a one-sample spike, and the reason is
    load-bearing.** A single-sample jump to a speed high enough to clear
    100,000 deg/sec^2 (`np.gradient`'s central difference needs roughly
    `V * fs_hz / 2 > max_acceleration_deg_s2`, so `V` past ~400 deg/sec at
    500 Hz) leaves the SPIKE SAMPLE ITSELF with both neighbours back at
    baseline -- its own acceleration is therefore small (verified directly:
    22 deg/sec^2, nowhere near the limit) even though its speed alone would
    exceed the adaptive peak threshold and seed its own `true_runs`
    peak-run, and `_saccade_bounds`' onset/offset search reads raw
    `speed_deg_s` directly (`detect_nystrom_holmqvist`'s own docstring: the
    rejection narrows `usable`, which Task 2-4's pure search functions do
    not themselves see) -- so that search sweeps straight through the
    excluded flanking samples and reports one ordinary-looking saccade,
    exercising nothing. A two-sample plateau at the same speed makes BOTH
    plateau samples' own central difference span the edge (each one's
    neighbours are baseline on one side and the plateau on the other),
    so both -- and the two just outside the plateau -- exceed the
    acceleration limit while the plateau's raw speed (500 deg/sec) stays
    comfortably under the 1,000 deg/sec velocity limit, isolating this
    rejection from that one. Verified directly before writing this
    assertion: `usable` is `False` for exactly the four samples spanning
    the plateau and its two immediate neighbours, and nothing seeds a peak
    -run there -- the returned trace has a genuine gap, not a swept-through
    saccade.
    """
    import numpy as np

    from wl_xpreproc.eye.detect.labels import Label
    from wl_xpreproc.eye.detect.nystrom_holmqvist import (
        DEFAULT_NH_PARAMS, detect_nystrom_holmqvist,
    )

    fs, n = 500.0, 2000
    rng = np.random.default_rng(11)
    gaze = np.cumsum(rng.normal(0.0, 0.002, (n, 2)), axis=0)
    onset = 500
    gaze[onset:onset + 12, 0] += np.linspace(0.0, 3.0, 12)
    gaze[onset + 12:, 0] += 3.0
    velocity = np.gradient(gaze, axis=0) * fs

    plateau_start = 1200
    velocity[plateau_start, 0] = 500.0
    velocity[plateau_start + 1, 0] = 500.0

    speed = np.hypot(velocity[:, 0], velocity[:, 1])
    acceleration = np.abs(np.gradient(speed)) * fs
    plateau = range(plateau_start, plateau_start + 2)
    assert all(speed[i] <= DEFAULT_NH_PARAMS.max_velocity_deg_s for i in plateau), (
        "the plateau's own speed must stay under the velocity limit, or this "
        "test would no longer isolate the acceleration rejection"
    )
    assert all(
        acceleration[i] > DEFAULT_NH_PARAMS.max_acceleration_deg_s2 for i in plateau
    ), "the fixture does not actually clear the acceleration limit at the plateau"

    available = np.array([None] * n, dtype=object)

    runs = detect_nystrom_holmqvist(gaze, velocity, available, fs, DEFAULT_NH_PARAMS)

    assert any(run.label == Label.SACCADE for run in runs), "fixture produced no saccade at all"
    covering = [
        run for run in runs
        if run.start <= plateau_start < run.stop or run.start <= plateau_start + 1 < run.stop
    ]
    assert covering == [], (
        f"the physiologically-impossible acceleration plateau at "
        f"{plateau_start}-{plateau_start + 1} was covered by a run: {covering}"
    )


def test_min_fixation_excludes_a_too_short_usable_island():
    """Whole-branch review, finding 3: `if stop - start >= min_fixation:`
    (line 596) is the floor that keeps a too-short leftover stretch from
    being stored as its own `fixation` run. Two genuinely separate saccades
    close enough together to leave a short gap do not isolate this floor --
    verified directly, a candidate gap of 15 samples between two real 3-deg
    saccades falls inside `tau_min` (20 samples) of the first saccade's own
    offset, so `_glissade_bounds` claims it as a glissade before the
    fixation loop ever sees it, leaving nothing between them to test the
    floor with.

    This fixture decouples the floor from that dynamic entirely: a 15-sample
    USABLE island (`available[400:415] = None`), surrounded on both sides by
    an unrelated unavailable stretch (`available[200:600] = Label.BLINK`),
    far from the one real saccade planted elsewhere in the trace. Nothing
    claims this island and nothing masks it, so it is exactly the kind of
    leftover stretch the fixation loop considers -- 15 samples (30 msec) is
    shorter than `min_fixation` (40 msec, 20 samples), so the correct code
    must leave it uncovered by any run at all. Verified directly against the
    shipped code, and against the floor check removed (which stores it as a
    `fixation` run instead), before trusting this assertion."""
    import numpy as np

    from wl_xpreproc.eye.detect.labels import Label
    from wl_xpreproc.eye.detect.nystrom_holmqvist import (
        DEFAULT_NH_PARAMS, detect_nystrom_holmqvist,
    )

    fs, n = 500.0, 2000
    rng = np.random.default_rng(77)
    gaze = np.cumsum(rng.normal(0.0, 0.002, (n, 2)), axis=0)
    onset = 1000
    gaze[onset:onset + 12, 0] += np.linspace(0.0, 3.0, 12)
    gaze[onset + 12:, 0] += 3.0
    velocity = np.gradient(gaze, axis=0) * fs
    available = np.array([None] * n, dtype=object)
    available[200:600] = Label.BLINK
    island_start, island_len = 400, 15      # 30 ms, shorter than min_fixation's 40 ms
    available[island_start:island_start + island_len] = None

    runs = detect_nystrom_holmqvist(gaze, velocity, available, fs, DEFAULT_NH_PARAMS)

    assert any(run.label == Label.SACCADE for run in runs), "fixture produced no saccade at all"
    covering = [
        run for run in runs
        if run.start <= island_start < run.stop
        or run.start < island_start + island_len <= run.stop
    ]
    assert covering == [], (
        f"the {island_len}-sample usable island is shorter than min_fixation "
        f"and must remain uncovered by any run: {covering}"
    )


def test_a_recomputed_glissade_does_not_duplicate_an_already_claimed_one():
    """Review claimed the glissade-side half of the `claimed` guard --
    `if glissade is not None and not claimed[glissade[0]:glissade[1]].any()`
    -- is unreachable, proven by an argument that a glissade's own span
    starts at its saccade's `offset` and only extends forward, so nothing
    claimed earlier can reach it. **That argument is incomplete, and this
    fixture is the counterexample, found by an independent randomized
    search (200 trials, a different construction from review's own 400) and
    confirmed by tracing this module's real functions line for line, not by
    a second reimplementation of the loop.**

    The gap: the argument only rules out a DIFFERENT, earlier-positioned
    event reaching forward into a glissade. It does not rule out the SAME
    conceptual event being processed twice. A saccade's triangular
    velocity profile occasionally has its own apex replaced by a shallow
    dip -- sensor noise, or (as here) constructed directly -- low enough to
    fall below the adaptive peak threshold and split one `true_runs`
    peak-run into two, but neither shallow enough nor shaped as a genuine
    local minimum for either half's own `_saccade_bounds` search to stop
    there: both searches walk through the dip and land on the SAME true
    `(onset, offset)`. The first occurrence's saccade claims that span and
    its glissade search (deterministic, a pure function of `(onset, offset,
    offset_threshold)`) finds and claims a real following excursion. The
    SECOND occurrence resolves to the identical `(onset, offset,
    offset_threshold)` -- `_merged_bounds` correctly merges it into a no-op
    (the saccade side is not duplicated) -- and then recomputes the
    IDENTICAL glissade candidate a second time. Without this guard, that
    second, identical candidate would be appended again: not a wider or
    narrower span, THE SAME ONE, so `runs` would hold it twice and
    `test_no_run_overlaps_another`'s own `earlier.stop <= later.start`
    check would fail comparing a run against its own duplicate.

    This is not a defect the merge introduced -- `claimed[onset:offset]`
    for the saccade side has exactly the analogous protection, and this is
    its glissade-side counterpart, doing the same dedup job for the same
    underlying "same event detected twice" cause. The guard is real,
    reachable, and load-bearing; it is not free insurance against an
    impossible case.
    """
    import numpy as np

    from wl_xpreproc.eye.detect.labels import Label
    from wl_xpreproc.eye.detect.nystrom_holmqvist import (
        DEFAULT_NH_PARAMS, detect_nystrom_holmqvist,
    )

    fs, n = 500.0, 3000
    rng = np.random.default_rng(1026)
    speed = np.abs(rng.normal(3.0, 2.0, n))

    # One triangular velocity profile, apex replaced by a shallow dip.
    onset, length, peak, dip_value = 2132, 17, 346.06731596779116, 11.83035982059965
    ramp = np.concatenate(
        [np.linspace(0, peak, length // 2), np.linspace(peak, 0, length - length // 2)]
    )
    speed[onset:onset + len(ramp)] = np.maximum(speed[onset:onset + len(ramp)], ramp)
    speed[onset + length // 2] = dip_value   # the shallow dip, replacing the true apex

    velocity = np.zeros((n, 2))
    velocity[:, 0] = speed             # constructed directly, matching _saccade_bounds'
                                        # and _glissade_bounds' own unit tests above
    gaze = np.zeros((n, 2))
    gaze[:, 0] = np.cumsum(speed) / fs  # a monotone proxy; only its endpoint differences
                                        # (amplitude) matter to _glissade_bounds' own check
    available = np.array([None] * n, dtype=object)

    runs = detect_nystrom_holmqvist(gaze, velocity, available, fs, DEFAULT_NH_PARAMS)

    pso_runs = [run for run in runs if run.label == Label.PSO]
    assert len(pso_runs) == 1, (
        "expected exactly one glissade for one underlying event, got "
        f"{len(pso_runs)}: {pso_runs}"
    )
    sorted_runs = sorted(runs, key=lambda run: run.start)
    for earlier, later in zip(sorted_runs, sorted_runs[1:]):
        assert earlier.stop <= later.start, (earlier, later)


def test_a_glissade_is_compared_with_its_saccade_in_the_settings_geometry():
    """True-angle spec decision 3: a 2-degree saccade straight up at
    (40, 0) is about 1.53 degrees of true angle, so the 1.8-degree
    horizontal movement after it is smaller per axis and kept, larger in
    true angle and omitted."""
    import dataclasses

    import numpy as np

    from wl_xpreproc.eye.detect.geometry import TRUE_ANGLE
    from wl_xpreproc.eye.detect.nystrom_holmqvist import (
        DEFAULT_NH_PARAMS, PeakThreshold, _glissade_bounds,
    )

    fs = 500.0
    speed = np.full(600, 2.0)
    speed[300:320] = 300.0
    speed[320:330] = 150.0
    gaze = np.tile([40.0, 0.0], (600, 1))
    gaze[300:320, 1] = np.linspace(0.0, 2.0, 20)
    gaze[320:, 1] = 2.0
    gaze[320:330, 0] = np.linspace(40.0, 41.8, 10)
    gaze[330:, 0] = 41.8
    thresholds = PeakThreshold(100.0, 20.0, 2, True)

    assert _glissade_bounds(speed, gaze, 300, 320, 25.0, thresholds, fs, DEFAULT_NH_PARAMS) is not None
    assert _glissade_bounds(speed, gaze, 300, 320, 25.0, thresholds, fs,
                            dataclasses.replace(DEFAULT_NH_PARAMS, geometry=TRUE_ANGLE)) is None
