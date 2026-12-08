"""A frozen file's expectation (design spec `2026-12-08-nwb-reader-design.md`
section 7): its identity, each covered table's row count and a digest of
what the reader returns."""

from __future__ import annotations

import dataclasses
import datetime

import numpy as np

_UTC = datetime.timezone.utc


def _session(**tables):
    from wl_xpreproc.nwb.read import FileIdentity, NwbSession, SeriesInfo

    identity = FileIdentity(
        layout=1, identifier="a.2025-01-01_01.montage-1.activation-0", subject="a", session_id="2025-01-01_01",
        session_datetime=datetime.datetime(2025, 1, 1, 9, tzinfo=_UTC), rig=None, montage_id="1", role="canonical",
        activation_id=0, supersedes_activation_id=None, demo=None,
        session_start_time=datetime.datetime(2025, 1, 1, 9, tzinfo=_UTC), subject_details={"subject_id": "a"})
    base = dict(layout=1, identity=identity,
                runs={"run_number": np.array([1]), "start_time": np.array([0.5])},
                trials={"trial_id": np.array([1, 2]), "outcome": np.array(["correct", "abort"])},
                task_events={"code": np.array([32])}, blocks=None, conditions=None, controls=None,
                parameter_changes=None, stimuli=None, stimulus_objects=None,
                detections={("nslr", "left"): {"label": np.array(["saccade"]), "n_lost": np.array([np.nan])}},
                sources={}, agreement=None, validity={},
                series={"pupil_left": SeriesInfo("pupil_left", ("PupilX",), ("pixels",), 10)})
    base.update(tables)
    return NwbSession(**base)


def test_a_summary_names_each_table_present():
    from wl_xpreproc.nwb.read_layouts.expected import summary

    out = summary(_session())

    assert out["layout"] == 1
    assert out["rows"] == {"runs": 1, "trials": 2, "task_events": 1, "detections/nslr/left": 1}
    assert set(out["digests"]) == set(out["rows"])
    assert out["identity"]["session_datetime"] == "2025-01-01T09:00:00+00:00"
    assert out["series"] == {"pupil_left": 10}


def test_a_digest_holds_to_nine_significant_digits():
    from wl_xpreproc.nwb.read_layouts.expected import summary

    a = summary(_session(runs={"run_number": np.array([1]), "start_time": np.array([0.1234567891])}))
    b = summary(_session(runs={"run_number": np.array([1]), "start_time": np.array([0.1234567894])}))
    c = summary(_session(runs={"run_number": np.array([1]), "start_time": np.array([0.1234568])}))

    assert a["digests"]["runs"] == b["digests"]["runs"] != c["digests"]["runs"]


def test_a_digest_changes_with_a_value_a_name_or_the_order():
    from wl_xpreproc.nwb.read_layouts.expected import summary

    base = summary(_session())["digests"]["trials"]
    for trials in ({"trial_id": np.array([1, 2]), "outcome": np.array(["CORRECT", "abort"])},
                   {"trial_id": np.array([1, 2]), "result": np.array(["correct", "abort"])},
                   {"outcome": np.array(["correct", "abort"]), "trial_id": np.array([1, 2])}):
        assert summary(_session(trials=trials))["digests"]["trials"] != base


def test_compare_names_each_table_that_differs():
    from wl_xpreproc.nwb.read_layouts.expected import compare, summary

    a = summary(_session())
    b = summary(_session(trials={"trial_id": np.array([1, 2]), "outcome": np.array(["correct", "error"])},
                         detections={}))

    assert compare(a, a, {"runs", "trials", "detections"}) == []
    assert compare(a, b, {"runs", "trials"}) == ["trials: digest differs"]
    assert compare(a, b, {"detections"}) == ["detections/nslr/left: 1 rows, now absent"]


def test_compare_holds_the_identity_when_asked():
    from wl_xpreproc.nwb.read_layouts.expected import compare, summary

    a = summary(_session())
    other = dataclasses.replace(_session().identity, activation_id=3)
    b = summary(_session(identity=other))

    assert compare(a, b, {"runs"}) == []
    assert compare(a, b, {"identity"}) == ["identity: activation_id was 0, now 3"]


def _session_with(**tables):
    import types

    empty = {name: None for name in ("runs", "blocks", "trials", "task_events", "conditions", "controls",
                                     "parameter_changes", "stimuli", "stimulus_objects", "agreement")}
    return types.SimpleNamespace(**{**empty, **tables}, detections={}, sources={}, validity={})


def test_differences_hold_floats_to_a_microsecond_and_the_rest_exactly():
    """Guard 4 compares a rebuilt file with its frozen one: a rig-clock time
    moved 0.2 us by another BLAS is the same time; anything else is not
    (the 3.13 suite, 2026-12-08)."""
    import numpy as np

    from wl_xpreproc.nwb.read_layouts.expected import differences

    base = {"session_time": np.array([8.402541937156991, 12.5]), "kind": np.array(["training", "box"]),
            "trial_index": np.array([4, 5])}
    frozen = _session_with(controls=base)

    def changed(**columns):
        return _session_with(controls={**base, **columns})

    assert differences(frozen, changed(session_time=np.array([8.402542175575803, 12.5])), {"controls"}) == []
    assert differences(frozen, changed(session_time=np.array([8.402, 12.5])), {"controls"}) == [
        "controls: session_time differs beyond 1e-06 at row 0 (8.402541937156991, now 8.402)"]
    assert differences(frozen, changed(kind=np.array(["TRAINING", "box"])), {"controls"}) == [
        "controls: kind differs at row 0 ('training', now 'TRAINING')"]
    assert differences(frozen, changed(trial_index=np.array([4, 6])), {"controls"}) == [
        "controls: trial_index differs at row 1 (5, now 6)"]
    reordered = _session_with(controls={name: base[name] for name in ("kind", "session_time", "trial_index")})
    assert differences(frozen, reordered, {"controls"}) == [
        "controls: columns were session_time, kind, trial_index, now kind, session_time, trial_index"]
    assert differences(frozen, _session_with(controls={k: v[:1] for k, v in base.items()}), {"controls"}) == [
        "controls: 2 rows, now 1"]
    assert differences(frozen, _session_with(), {"controls"}) == ["controls: 2 rows, now absent"]
    assert differences(frozen, changed(session_time=np.array([np.nan, 12.5])), {"controls"}) != []
    assert differences(_session_with(controls={**base, "session_time": np.array([np.nan, 12.5])}),
                       changed(session_time=np.array([np.nan, 12.5])), {"controls"}) == []
    assert differences(frozen, changed(kind=np.array(["x", "y"])), {"trials"}) == []
