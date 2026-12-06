from dataclasses import dataclass

import pytest

from wl_xpreproc.eye.detect.labels import Label
from wl_xpreproc.eye.detect.registry import DETECTORS, DetectorNotRegistered, get_detector


def test_engbert_kliegl_is_registered_and_declares_its_vocabulary():
    """A detector that cannot emit `pso` is not DISAGREEING with one that can;
    it has nothing to say. Stage 2's comparisons need this declared."""
    detector = get_detector("engbert_kliegl")

    assert detector.name == "engbert_kliegl"
    assert detector.vocabulary == frozenset({Label.SACCADE, Label.MICROSACCADE})


def test_an_unregistered_name_is_refused_by_name():
    with pytest.raises(DetectorNotRegistered, match="no_such_detector"):
        get_detector("no_such_detector")


def test_uneye_is_registered_and_declares_saccade_alone():
    """It does not split saccades from microsaccades (design spec
    `2026-10-06-uneye-design.md` section 3), and its defaults are its own."""
    from wl_xpreproc.eye.detect.uneye import DEFAULT_UNEYE_PARAMS, detect_uneye

    detector = get_detector("uneye")
    assert (detector.vocabulary, detector.run, detector.defaults) == (
        frozenset({Label.SACCADE}), detect_uneye, DEFAULT_UNEYE_PARAMS)
    assert not (detector.runs_end_before_landing or detector.runs_start_after_takeoff or detector.copies_saccades_from)


def test_the_registry_imports_without_torch():
    """Every detector module is imported there, and a machine that never runs
    detection need not have torch (design spec section 3). In a fresh
    interpreter, since this one may already hold it."""
    import subprocess
    import sys

    code = "import sys, wl_xpreproc.eye.detect.registry; print('torch' in sys.modules)"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert result.stdout.strip() == "False"


def test_only_uneye_can_be_unavailable_on_a_host():
    """What `wlxpp daemon` and `wlxpp doctor` check (the U'n'Eye review's minor
    3): U'n'Eye needs its `uneye` extra; the six detectors reimplemented here
    need nothing beyond the core install."""
    assert {name for name, detector in DETECTORS.items() if detector.unavailable} == {"uneye"}


def test_an_unavailable_detector_is_named_with_why_and_the_fix(monkeypatch):
    """U'n'Eye's own code is imported as its jobs import it, so a broken
    install is caught as well as a missing one. Simulated by making that
    import fail, as a missing torch would."""
    import sys

    from wl_xpreproc.eye.detect import registry

    assert registry.unavailable_detectors() == {}
    monkeypatch.setitem(sys.modules, "wl_xpreproc.eye.vendor.uneye.classifier", None)
    unavailable = registry.unavailable_detectors()
    assert list(unavailable) == ["uneye"]
    assert "ModuleNotFoundError" in unavailable["uneye"]
    assert "pyproject.toml" in unavailable["uneye"] and "uneye` extra" in unavailable["uneye"]


def test_bmd_leaves_torch_the_only_openmp_runtime():
    """BMD's numba kernels run on numba's own thread pool even where the
    environment asks numba for OpenMP, and U'n'Eye then runs in the same
    process (design spec amendment 6).

    With a second OpenMP runtime loaded, U'n'Eye's first convolution waits
    forever: scikit-learn, which U'n'Eye's copy imports before torch, sets
    `KMP_DUPLICATE_LIB_OK`, so the duplicate hangs rather than fails. The
    proof's suite on an Anaconda-based 3.13 hung seven hours on it. In a
    fresh interpreter, since this one may already have chosen its threading
    layer."""
    import os
    import subprocess
    import sys
    from pathlib import Path

    code = """
import numba, numpy as np
import wl_xpreproc.eye.detect.bmd
from tests.eye.detect._uneye_traces import FS_HZ, all_usable, planted
from wl_xpreproc.eye.detect.uneye import DEFAULT_UNEYE_PARAMS, detect_uneye

@numba.njit(parallel=True)
def roots(x):
    out = np.empty_like(x)
    for i in numba.prange(x.size):
        out[i] = np.sqrt(x[i])
    return out

roots(np.arange(1e6))
gaze, onsets = planted((5.0,) * 4)
runs = detect_uneye(gaze, np.zeros_like(gaze), all_usable(len(gaze)), FS_HZ, DEFAULT_UNEYE_PARAMS)
print(numba.threading_layer(), len(runs) == len(onsets))
"""
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120, check=True,
                            cwd=Path(__file__).resolve().parents[3], env={**os.environ, "NUMBA_THREADING_LAYER": "omp"})
    assert result.stdout.split() == ["workqueue", "True"]


def test_bmd_keeps_numba_off_openmp_when_its_environment_changes():
    """numba re-reads its environment when a `NUMBA_*` variable has changed
    and it next compiles. With only its config set, BMD's setting was then
    undone: the next parallel kernel ran on OpenMP where OpenMP loads, and
    failed for want of it where it does not (the U'n'Eye-minors review's
    deferred minor; U'n'Eye design spec amendment 8). In a fresh
    interpreter, as above."""
    import os
    import subprocess
    import sys
    from pathlib import Path

    code = """
import os, numba, numpy as np
import wl_xpreproc.eye.detect.bmd
os.environ["NUMBA_WARNINGS"] = "0"

@numba.njit(parallel=True)
def roots(x):
    out = np.empty_like(x)
    for i in numba.prange(x.size):
        out[i] = np.sqrt(x[i])
    return out

roots(np.arange(1e3))
print(numba.config.THREADING_LAYER, numba.threading_layer())
"""
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120,
                            cwd=Path(__file__).resolve().parents[3], env={**os.environ, "NUMBA_THREADING_LAYER": "omp"})
    assert result.stdout.split() == ["workqueue", "workqueue"], result.stderr[-2000:]


def test_every_registered_vocabulary_is_a_subset_of_the_label_enum():
    """A detector declaring a label the schema cannot store is a silent insert
    failure on whichever session first reaches it."""
    for detector in DETECTORS.values():
        assert detector.vocabulary <= frozenset(Label)


def test_no_detector_claims_a_mask_owned_label():
    """`blink` and `invalid` come from the validity mask, never from a
    detector. A detector claiming them would let two sources write one fact."""
    for detector in DETECTORS.values():
        assert not (detector.vocabulary & {Label.BLINK, Label.INVALID})


# --- Below: `vocabulary` is enforced, not merely declared.


@dataclass(frozen=True, slots=True)
class _NoParams:
    """What a detector with no tunable parameters declares. `Detector.defaults`
    is required rather than defaulting to `{}` -- registry.py's own comment
    says why -- so a stub still has to say it has none."""


def _fake_detector(name, vocabulary, intervals):
    """A `Detector` over a stub `run` that ignores its inputs and returns
    `intervals`. Built here rather than by registering into `DETECTORS`: the
    global registry is this subsystem's completeness claim
    (`register_default_paramsets`' set equality against it), and a test that
    mutated it would break that claim for whatever ran next in the session."""
    from wl_xpreproc.eye.detect.registry import Detector

    return Detector(
        name=name,
        vocabulary=frozenset(vocabulary),
        run=lambda gaze_deg, velocity_deg_s, available, fs_hz, params: list(intervals),
        # `defaults` is required (registry.py's own comment says why a `{}`
        # fallback would be the same quiet failure one layer down), and these
        # tests are about `vocabulary` enforcement, which never reads it. An
        # empty frozen dataclass is what a detector with no tunables passes.
        defaults=_NoParams(),
    )


def test_a_detector_emitting_an_undeclared_label_is_rejected():
    """`vocabulary` is read by design spec section 6.1's coarsening lattice
    to pick "the coarsest vocabulary both declare" -- always the DECLARATION,
    never the emitted labels. A detector whose output drifts from its
    declaration would therefore surface first as a wrong agreement number in
    a stage-2 metric, three tables away from the detector that caused it.

    Four of the seven planned detectors declare vocabularies including `pso`,
    `pursuit` or `fixation` (design spec section 3.1), so this is the check
    that keeps each of them honest about what it emits. (Until 2026-10-06
    this said "six unwritten detectors"; all seven are written now.)
    """
    from wl_xpreproc.eye.detect.labels import Run
    from wl_xpreproc.eye.detect.registry import UndeclaredLabel

    liar = _fake_detector(
        "liar",
        {Label.SACCADE},
        [Run(0, 10, Label.SACCADE), Run(20, 30, Label.PSO)],
    )

    with pytest.raises(UndeclaredLabel) as excinfo:
        liar.detect(None, None, None, None, None)

    message = str(excinfo.value)
    assert "liar" in message
    assert "pso" in message  # the offending label
    assert "saccade" in message  # what it promised


def test_a_conforming_detectors_intervals_pass_through_unchanged():
    """The check must not be the only thing `detect` does to the result: a
    wrapper that filtered, reordered or rebuilt the intervals would change
    what every stored run row says while every vocabulary test still passed.

    *On usable data.* Since 2026-09-28 `detect` also holds each run to the
    samples the validity mask offered
    (`test_a_run_is_trimmed_at_withheld_ends_and_dropped_across_a_withheld_stretch`);
    until then this test passed `None` for every input."""
    import numpy as np

    from wl_xpreproc.eye.detect.labels import Run

    intervals = [Run(0, 10, Label.SACCADE), Run(20, 30, Label.MICROSACCADE)]
    honest = _fake_detector("honest", {Label.SACCADE, Label.MICROSACCADE}, intervals)
    everything_usable = np.full(30, None, dtype=object)

    assert honest.detect(None, None, everything_usable, None, None) == intervals


def test_the_registered_detector_runs_through_detect_and_conforms():
    """Not only the stubs above: the one really registered detector, over a
    real trace, must satisfy its own declaration -- otherwise this whole
    check is exercised by fixtures alone."""
    import numpy as np

    from wl_xpreproc.eye.detect.engbert_kliegl import DEFAULT_EK_PARAMS
    from wl_xpreproc.eye.detect.velocity import velocity

    rng = np.random.default_rng(3)
    gaze = rng.normal(0.0, 0.01, (2000, 2))
    for onset, amplitude_deg in ((300, 8.0), (900, 0.5)):
        gaze[onset:, 0] += amplitude_deg
        gaze[onset : onset + 10, 0] -= amplitude_deg * (1.0 - np.linspace(0.0, 1.0, 10))
    available = np.full(len(gaze), None, dtype=object)

    detector = get_detector("engbert_kliegl")
    found = detector.detect(gaze, velocity(gaze, 500.0), available, 500.0, DEFAULT_EK_PARAMS)

    assert found
    assert {run.label for run in found} == detector.vocabulary


def test_a_detector_receives_the_sampling_rate():
    """Design spec `2026-09-05-nystrom-holmqvist-design.md` §7 expresses NH's
    durations in MILLISECONDS -- `min_saccade_duration_ms`,
    `min_fixation_duration_ms` -- and says why: a sample count is wrong at a
    different `fs_hz`. Three of the four remaining detectors (NH, NSLR,
    REMoDNaV) specify durations in time, so the sampling rate belongs in the
    shared contract.

    Positional, not a paramset key: `fs_hz` is a property of the RECORDING.
    A paramset is immutable and content-addressed, so a rate stored there
    would make two sessions recorded at different rates need two paramsets
    for one set of parameters."""
    import numpy as np

    from wl_xpreproc.eye.detect.labels import Label, Run
    from wl_xpreproc.eye.detect.registry import Detector

    seen = {}

    def _record_fs(gaze_deg, velocity_deg_s, available, fs_hz, params):
        seen["fs_hz"] = fs_hz
        return [Run(start=0, stop=2, label=Label.SACCADE)]

    detector = Detector(
        name="records_fs", vocabulary=frozenset({Label.SACCADE}),
        run=_record_fs, defaults=_NoParams(),
    )
    gaze = np.zeros((4, 2))
    available = np.array([None] * 4, dtype=object)

    detector.detect(gaze, gaze, available, 500.0, _NoParams())

    assert seen["fs_hz"] == 500.0


def test_nystrom_holmqvist_is_registered_with_its_vocabulary_and_defaults():
    from wl_xpreproc.eye.detect.labels import Label
    from wl_xpreproc.eye.detect.nystrom_holmqvist import NystromHolmqvistParams
    from wl_xpreproc.eye.detect.registry import get_detector

    detector = get_detector("nystrom_holmqvist")

    assert detector.vocabulary == frozenset(
        {Label.SACCADE, Label.PSO, Label.FIXATION}
    )
    assert isinstance(detector.defaults, NystromHolmqvistParams)


def test_remodnav_is_registered_with_its_vocabulary_and_defaults():
    from wl_xpreproc.eye.detect.labels import Label
    from wl_xpreproc.eye.detect.registry import get_detector
    from wl_xpreproc.eye.detect.remodnav import DEFAULT_REMODNAV_PARAMS, RemodnavParams

    detector = get_detector("remodnav")

    assert detector.vocabulary == frozenset({Label.SACCADE, Label.PSO, Label.FIXATION, Label.PURSUIT})
    assert isinstance(detector.defaults, RemodnavParams)
    assert detector.defaults == DEFAULT_REMODNAV_PARAMS


def test_nslr_is_registered_with_its_vocabulary_and_defaults():
    from wl_xpreproc.eye.detect.labels import Label
    from wl_xpreproc.eye.detect.nslr import DEFAULT_NSLR_PARAMS, NslrParams
    from wl_xpreproc.eye.detect.registry import get_detector

    detector = get_detector("nslr")

    assert detector.vocabulary == frozenset({Label.SACCADE, Label.PSO, Label.FIXATION, Label.PURSUIT})
    assert isinstance(detector.defaults, NslrParams)
    assert detector.defaults == DEFAULT_NSLR_PARAMS


def test_bmd_is_registered_with_its_vocabulary_defaults_and_take_off_rule():
    from wl_xpreproc.eye.detect.bmd import DEFAULT_BMD_PARAMS, BmdParams
    from wl_xpreproc.eye.detect.labels import Label
    from wl_xpreproc.eye.detect.registry import DETECTORS, get_detector

    detector = get_detector("bmd")

    assert detector.vocabulary == frozenset({Label.SACCADE, Label.MICROSACCADE, Label.DRIFT})
    assert isinstance(detector.defaults, BmdParams)
    assert detector.defaults == DEFAULT_BMD_PARAMS
    assert detector.runs_start_after_takeoff
    assert [name for name, d in DETECTORS.items() if d.runs_start_after_takeoff] == ["bmd"]


def test_bmd_declares_its_saccades_are_engbert_kliegls_and_its_gate_runs_at_ek_defaults():
    """The requester's decision of 2026-09-27 (final review I4): consensus
    leaves out of the Engbert-Kliegl/BMD pair every sample where
    Engbert-Kliegl stored a saccade, because BMD's are copies of those. That
    is exact only while BMD's gate runs Engbert-Kliegl at the settings
    Engbert-Kliegl is registered with, so this pins both."""
    from wl_xpreproc.eye.detect.engbert_kliegl import EngbertKlieglParams
    from wl_xpreproc.eye.detect.registry import DETECTORS, get_detector

    bmd = get_detector("bmd")
    assert bmd.copies_saccades_from == "engbert_kliegl"
    assert [name for name, d in DETECTORS.items() if d.copies_saccades_from] == ["bmd"]
    gate = EngbertKlieglParams(lambda_=bmd.defaults.gate_lambda,
                               min_duration_samples=bmd.defaults.gate_min_duration_samples,
                               microsaccade_max_deg=bmd.defaults.microsaccade_max_deg)
    assert gate == get_detector("engbert_kliegl").defaults


def test_a_run_is_trimmed_at_withheld_ends_and_dropped_across_a_withheld_stretch():
    """The requester's decision of 2026-09-28: no stored run covers a sample
    the validity mask withheld. `Detector.detect` holds every detector to
    it, after the vocabulary check.
    - A run with withheld samples only at its ends is trimmed back to its
      usable stretch, keeping its label and reliability.
    - A run with a withheld stretch inside it, usable data on both sides, is
      dropped: a "saccade" across a blink is not a measurable saccade.
    - A run with no usable sample is dropped.

    Found on the reference recording, where Nystrom-Holmqvist's saccade
    edges walked into blinks: 10% (left) and 19% (right) of its saccades."""
    import numpy as np

    from wl_xpreproc.eye.detect.labels import Label, Run
    from wl_xpreproc.eye.detect.registry import Detector

    n = 60
    usable = np.ones(n, dtype=bool)
    usable[[8, 9, 20, 23, 30, 31, 40]] = False
    usable[50:55] = False
    runs = [
        Run(0, 6, Label.SACCADE),                     # all usable: kept
        Run(6, 12, Label.SACCADE),                    # 8-9 withheld inside: dropped
        Run(20, 24, Label.PSO),                       # 20 and 23 withheld: trimmed to 21-23
        Run(26, 32, Label.SACCADE, reliability=0.7),  # 30-31 withheld at its end: trimmed to 26-30
        Run(40, 46, Label.SACCADE),                   # 40 withheld at its start: trimmed to 41-46
        Run(50, 55, Label.SACCADE),                   # all withheld: dropped
    ]
    detector = Detector(name="fake", vocabulary=frozenset({Label.SACCADE, Label.PSO}),
                        run=lambda *_: list(runs), defaults=None)
    available = np.array([None if ok else Label.INVALID for ok in usable], dtype=object)

    got = detector.detect(np.zeros((n, 2)), np.zeros((n, 2)), available, 500.0, None)

    assert [(r.start, r.stop, r.label, r.reliability) for r in got] == [
        (0, 6, Label.SACCADE, None),
        (21, 23, Label.PSO, None),
        (26, 30, Label.SACCADE, 0.7),
        (41, 46, Label.SACCADE, None),
    ]


def test_a_glissade_goes_with_its_saccade_when_the_guard_drops_or_cuts_its_end():
    """A glissade is post-saccadic: it starts where its saccade ends
    (Nystrom-Holmqvist's `_glissade_bounds`, REMoDNaV's and NSLR's run
    assembly). When the usable-data guard drops a saccade, or trims its
    end, the glissade that started at that end is dropped too. A saccade
    trimmed only at its start keeps its glissade. Found when the guard left
    10 (left) and 101 (right) of Nystrom-Holmqvist's glissades on the
    reference recording without their saccade."""
    import numpy as np

    from wl_xpreproc.eye.detect.labels import Label, Run
    from wl_xpreproc.eye.detect.registry import Detector

    n = 80
    usable = np.ones(n, dtype=bool)
    usable[[3, 4, 24, 40]] = False
    runs = [
        Run(0, 8, Label.SACCADE), Run(8, 12, Label.PSO),     # 3-4 withheld inside: both dropped
        Run(20, 25, Label.SACCADE), Run(25, 29, Label.PSO),  # 24 withheld at its end: trimmed, glissade dropped
        Run(40, 46, Label.SACCADE), Run(46, 50, Label.PSO),  # 40 withheld at its start: trimmed, glissade kept
        Run(60, 66, Label.SACCADE), Run(66, 70, Label.PSO),  # untouched
    ]
    detector = Detector(name="fake", vocabulary=frozenset({Label.SACCADE, Label.PSO}),
                        run=lambda *_: list(runs), defaults=None)
    available = np.array([None if ok else Label.INVALID for ok in usable], dtype=object)

    got = detector.detect(np.zeros((n, 2)), np.zeros((n, 2)), available, 500.0, None)

    assert [(r.start, r.stop, r.label) for r in got] == [
        (20, 24, Label.SACCADE),
        (41, 46, Label.SACCADE), (46, 50, Label.PSO),
        (60, 66, Label.SACCADE), (66, 70, Label.PSO),
    ]


def test_engbert_kliegl_and_bmd_are_handed_the_settings_velocity():
    """True-angle spec section 6.1 and amendment 2: Engbert-Kliegl detects in
    the setting's geometry, and BMD's gate is Engbert-Kliegl as registered;
    every other detector is handed the per-axis velocity under either."""
    assert {name for name, detector in DETECTORS.items() if detector.detects_in_geometry} == {"engbert_kliegl", "bmd"}


def test_a_detectors_own_params_mean_per_axis():
    """Amendment 3: absent the key, a paramset means per-axis, so every
    detector that declares `geometry` defaults to it; the registered default
    paramset writes true angle last."""
    from wl_xpreproc.eye.detect.geometry import PER_AXIS

    declared = {name: detector.defaults.geometry for name, detector in DETECTORS.items()
                if hasattr(detector.defaults, "geometry")}
    assert declared == dict.fromkeys(("engbert_kliegl", "otero_millan", "nystrom_holmqvist", "bmd"), PER_AXIS)


@dataclass(frozen=True)
class _Floor:
    """A detector's declared minimum, as `registry.min_duration_samples` reads
    it."""

    min_duration_samples: int = 6


def test_a_run_may_span_lost_samples_and_its_measured_samples_make_it():
    """Design spec `2026-11-06-eye-lost-data-and-region-design.md` section 5,
    the one rule every detector's runs are held to:
    - a run is carried across lost samples, at its ends as inside it, and
      keeps its label and reliability (the correction of 2026-11-06:
      `measure.measure_event_run` measures it out to the measured samples
      beyond its lost ends);
    - a run holding lost samples is kept only if its measured samples alone
      reach its detector's minimum; one holding none is untouched."""
    import numpy as np

    from wl_xpreproc.eye.detect.labels import Run
    from wl_xpreproc.eye.detect.registry import Detector

    n = 60
    available = np.full(n, None, dtype=object)
    available[[4, 5, 18, 19, 20, 31, 32, 33, 34]] = Label.LOST
    runs = [
        Run(0, 10, Label.SACCADE),                     # 4-5 lost inside: kept
        Run(10, 20, Label.SACCADE),                    # 18-19 lost at its end: kept
        Run(20, 30, Label.SACCADE, reliability=0.6),   # 20 lost at its start: kept
        Run(30, 36, Label.SACCADE),                    # 2 measured of 6: dropped
        Run(40, 43, Label.SACCADE),                    # none lost: untouched
    ]
    detector = Detector(name="fake", vocabulary=frozenset({Label.SACCADE}), run=lambda *_: list(runs),
                        defaults=None)

    got = detector.detect(np.zeros((n, 2)), np.zeros((n, 2)), available, 500.0, _Floor())

    assert [(r.start, r.stop, r.reliability) for r in got] == [(0, 10, None), (10, 20, None), (20, 30, 0.6),
                                                               (40, 43, None)]
