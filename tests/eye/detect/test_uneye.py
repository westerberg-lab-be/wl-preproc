"""U'n'Eye as a registered detector, on synthetic gaze (design spec
`2026-10-06-uneye-design.md` sections 3 and 5)."""

from __future__ import annotations

import types

import numpy as np
import pytest

from tests.eye.detect._uneye_traces import FS_HZ, all_usable, planted
from wl_xpreproc.eye.detect.labels import Label
from wl_xpreproc.eye.detect.uneye import DEFAULT_UNEYE_PARAMS, NETWORKS, UneyeParams, detect_uneye

AMPLITUDES_DEG = (0.5, 2.0, 5.0, 10.0) * 6


def _detect(gaze, available=None, params=DEFAULT_UNEYE_PARAMS):
    available = all_usable(len(gaze)) if available is None else available
    return detect_uneye(gaze, np.zeros_like(gaze), available, FS_HZ, params)


def test_planted_saccades_are_found_at_their_onsets():
    """Every planted saccade, 0.5 to 10 deg, and nothing else, each starting
    within 5 samples (10 ms) of its planted onset: the tolerance the database
    test holds every detector to. Measured over 840 planted saccades of 0.3
    to 15 deg, the default network put 838 within it, at upstream's 1 ms
    merge gap and at the default 20 ms alike."""
    gaze, onsets = planted(AMPLITUDES_DEG)
    runs = _detect(gaze)
    assert [run.label for run in runs] == [Label.SACCADE] * len(onsets)
    assert all(abs(run.start - onset) <= 5 for run, onset in zip(runs, onsets, strict=True))
    assert all(0.5 <= run.reliability <= 1.0 for run in runs)


def test_a_blink_splits_the_trace_and_no_saccade_crosses_it():
    gaze, onsets = planted(AMPLITUDES_DEG)
    blink = slice(onsets[3] - 20, onsets[3] + 40)
    available = all_usable(len(gaze))
    available[blink] = Label.BLINK
    runs = _detect(gaze, available)
    assert not [run for run in runs if run.start < blink.stop and run.stop > blink.start]
    assert len(runs) == len(onsets) - 1


class _Recording:
    """Stands in for U'n'Eye's prediction, recording the pieces it is given
    and calling every sample fixation. Since 2026-11-16 `detect_uneye` calls
    `uneye._predict_windowed(network, x, y)` rather than `network.predict`
    (scaling design spec section 4.2), so that is what `install` replaces."""

    def __init__(self):
        self.lengths = []

    def predict(self, x, y):
        self.lengths.append(len(x))
        return np.zeros(len(x)), np.zeros((2, len(x)))

    def install(self, monkeypatch):
        from wl_xpreproc.eye.detect import uneye

        monkeypatch.setattr(uneye, "_network", lambda params, fs_hz: self)
        monkeypatch.setattr(uneye, "_predict_windowed", lambda network, x, y: network.predict(x, y))
        return self


def test_a_piece_under_25_samples_is_not_run_through_the_network(monkeypatch):
    """U'n'Eye refuses shorter input: its network pools by 5, twice."""
    from wl_xpreproc.eye.detect import uneye

    network = _Recording().install(monkeypatch)
    gaze = np.zeros((400, 2))
    available = np.full(400, Label.INVALID, dtype=object)
    available[100:124] = None
    available[200:225] = None
    assert _detect(gaze, available) == []
    assert network.lengths == [25]


def test_non_finite_gaze_is_withheld_where_the_mask_offers_it(monkeypatch):
    """For NSLR's reason: the shared mask passes NaN as usable."""
    from wl_xpreproc.eye.detect import uneye

    network = _Recording().install(monkeypatch)
    gaze = np.zeros((600, 2))
    gaze[300:302, 1] = np.nan
    _detect(gaze)
    assert network.lengths == [300, 298]


def test_the_network_stays_on_the_cpu_when_a_gpu_is_reported(monkeypatch):
    """U'n'Eye moves itself to any GPU torch reports; on the preprocessing
    server that could be one it cannot run on (design spec section 3)."""
    import torch

    gaze, _onsets = planted(AMPLITUDES_DEG[:4])
    expected = _detect(gaze)

    def refused(*_args, **_kwargs):
        raise AssertionError("U'n'Eye was moved to a GPU")

    monkeypatch.setattr(torch.cuda, "is_available", lambda: True)
    monkeypatch.setattr(torch.nn.Module, "cuda", refused)
    monkeypatch.setattr(torch.Tensor, "cuda", refused)
    assert _detect(gaze) == expected


class _Numba:
    """Stands in for numba as `_network` reads it: its threading layer, or
    the ValueError numba raises before any parallel kernel has run, and the
    config its next parallel kernel will choose a layer from."""

    def __init__(self, layer):
        self.layer = layer
        self.config = types.SimpleNamespace(THREADING_LAYER="omp")

    def threading_layer(self):
        if self.layer is None:
            raise ValueError("Threading layer is not initialized.")
        return self.layer


def test_the_network_refuses_to_start_beside_numbas_openmp(monkeypatch):
    """Amendment 6's hang, turned into an error however the process got
    there (the U'n'Eye review's minor 4). With numba's kernels on an OpenMP
    runtime of their own, torch's would be a second, and U'n'Eye's first
    convolution would wait for ever."""
    import sys

    from wl_xpreproc.eye.detect.uneye import _network

    monkeypatch.setitem(sys.modules, "numba", _Numba("omp"))
    with pytest.raises(RuntimeError, match="OpenMP"):
        _network(DEFAULT_UNEYE_PARAMS, FS_HZ)


def test_the_network_refuses_to_start_beside_real_numba_on_openmp():
    """The same, with numba itself: a parallel kernel on OpenMP, run before
    U'n'Eye and without BMD's setting. Skipped where numba cannot load
    OpenMP (this machine's 3.11 venv). In a fresh interpreter, whose
    threading layer is not yet chosen."""
    import os
    import subprocess
    import sys
    from pathlib import Path

    code = """
import numba, numpy as np

@numba.njit(parallel=True)
def roots(x):
    out = np.empty_like(x)
    for i in numba.prange(x.size):
        out[i] = np.sqrt(x[i])
    return out

try:
    roots(np.arange(1e3))
except ValueError:
    print("no OpenMP")
    raise SystemExit
from wl_xpreproc.eye.detect.uneye import DEFAULT_UNEYE_PARAMS, _network
try:
    _network(DEFAULT_UNEYE_PARAMS, 498.55)
    print("started")
except RuntimeError:
    print("refused")
"""
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120, check=True,
                            cwd=Path(__file__).resolve().parents[3], env={**os.environ, "NUMBA_THREADING_LAYER": "omp"})
    if result.stdout.strip() == "no OpenMP":
        pytest.skip("numba cannot load OpenMP here")
    assert result.stdout.strip() == "refused"


@pytest.mark.parametrize("layer", ["workqueue", "tbb", None])
def test_the_network_starts_beside_any_other_threading_layer(monkeypatch, layer):
    """And it pins numba's later parallel kernels to numba's own thread pool,
    in its config and in the environment numba re-reads, before torch loads
    (amendment 8)."""
    import os
    import sys

    from wl_xpreproc.eye.detect.uneye import _network

    numba = _Numba(layer)
    monkeypatch.setitem(sys.modules, "numba", numba)
    monkeypatch.setenv("NUMBA_THREADING_LAYER", "omp")
    assert _network(DEFAULT_UNEYE_PARAMS, FS_HZ).use_gpu is False
    assert (numba.config.THREADING_LAYER, os.environ["NUMBA_THREADING_LAYER"]) == ("workqueue", "workqueue")


def test_a_numba_kernel_compiled_after_uneye_stays_off_openmp():
    """With torch loaded, a parallel kernel that chooses OpenMP crashed the
    process where OpenMP loads (the U'n'Eye-minors review measured a
    SIGSEGV), and failed for want of it where it does not. U'n'Eye now pins
    the layer before torch loads (amendment 8). In a fresh interpreter,
    whose threading layer is not yet chosen."""
    import os
    import subprocess
    import sys
    from pathlib import Path

    code = """
import numba, numpy as np
from tests.eye.detect._uneye_traces import FS_HZ, all_usable, planted
from wl_xpreproc.eye.detect.uneye import DEFAULT_UNEYE_PARAMS, detect_uneye

gaze, onsets = planted((5.0,) * 4)
runs = detect_uneye(gaze, np.zeros_like(gaze), all_usable(len(gaze)), FS_HZ, DEFAULT_UNEYE_PARAMS)

@numba.njit(parallel=True)
def roots(x):
    out = np.empty_like(x)
    for i in numba.prange(x.size):
        out[i] = np.sqrt(x[i])
    return out

roots(np.arange(1e6))
print(numba.threading_layer(), len(runs) == len(onsets))
"""
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120,
                            cwd=Path(__file__).resolve().parents[3], env={**os.environ, "NUMBA_THREADING_LAYER": "omp"})
    assert result.stdout.split() == ["workqueue", "True"], (result.returncode, result.stderr[-2000:])


def test_only_a_copied_two_class_network_can_be_chosen():
    from wl_xpreproc.eye.detect.uneye import _TRAINING

    assert set(NETWORKS) == {path.name for path in _TRAINING.glob("weights_*")}
    assert DEFAULT_UNEYE_PARAMS.weights == "weights_dataset3"
    with pytest.raises(ValueError, match="no network 'weights_Andersson'"):
        UneyeParams(weights="weights_Andersson", min_saccade_duration_ms=6, min_saccade_gap_ms=1)


def test_the_network_is_built_from_every_setting():
    from wl_xpreproc.eye.detect.uneye import _network

    network = _network(UneyeParams(weights="weights_1+2+3", min_saccade_duration_ms=30, min_saccade_gap_ms=7), FS_HZ)
    assert network.weights_name.endswith("/training/weights_1+2+3")
    assert (network.sampfreq, network.min_sacc_dur, network.min_sacc_dist, network.use_gpu) == (FS_HZ, 30, 7, False)
