"""The NWB writers, on plain data (design spec
`2026-09-28-nwb-builder-design.md` sections 3, 6 and 11)."""

from __future__ import annotations

import datetime

import h5py
import numpy as np
import pytest

T0 = datetime.datetime(2026, 9, 28, 12, 0, tzinfo=datetime.timezone.utc)
SESSION = {
    "identifier": "2026-09-28_01.montage-0.activation-0",
    "session_id": "2026-09-28_01",
    "description": "canonical activation, montage 0",
    "reference_time": T0,
    "experimenter": "jw",
    "subject": {"subject_id": "monk01", "species": "Macaca mulatta", "sex": "F",
                "date_of_birth": datetime.date(2016, 3, 2)},
}
RUNS = [{"run_number": 1, "start_s": 0.0, "end_s": 30.0, "task_type": 2, "task": "rf_map", "works_run_id": "wr-1",
         "closed": True, "coverage": {"ohdpi": ("full", 30.0), "spikeglx": ("partial", 12.0)}},
        {"run_number": 2, "start_s": 30.0, "end_s": 60.0, "task_type": 0, "task": None, "works_run_id": None,
         "closed": False, "coverage": {"ohdpi": ("full", 30.0)}}]
BLOCKS = [{"block_number": 1, "run_number": 1, "block_in_run": 1, "block_type": "Bt1", "start_s": 0.5,
           "stop_s": 29.5, "closed": True, "n_trials": 1},
          {"block_number": 2, "run_number": 2, "block_in_run": 1, "block_type": None, "start_s": 30.5,
           "stop_s": 59.5, "closed": None, "n_trials": 0}]
TRIALS = [{"trial_id": 1, "start_s": 1.0, "stop_s": 3.0, "outcome": "correct", "run_number": 1, "block_id": 1,
           "coverage": {"ohdpi": ("full", 2.0)}}]
EVENTS = [{"time_s": 1.0, "event_type": "TRIAL_START", "trial_id": 1, "block_id": None, "condition": None,
           "code": 32, "in_trial": 1, "stream_index": 4},
          {"time_s": 2.5, "event_type": "CODE_256", "trial_id": None, "block_id": None, "condition": None,
           "code": 256, "in_trial": -1, "stream_index": 9}]


def _write(tmp_path, build):
    from pynwb import NWBHDF5IO

    from wl_xpreproc.nwb.session import new_file
    from wl_xpreproc.nwb.write import write_atomically

    nwb = new_file(SESSION)
    build(nwb)
    path = tmp_path / "f.nwb"
    write_atomically(nwb, path)
    io = NWBHDF5IO(str(path), "r")
    return path, io, io.read()


def test_the_file_is_one_activation_on_session_time(tmp_path):
    _path, io, nwb = _write(tmp_path, lambda nwb: None)
    with io:
        assert nwb.identifier == SESSION["identifier"]
        assert nwb.session_start_time == T0 and nwb.timestamps_reference_time == T0
        assert tuple(nwb.experimenter) == ("jw",)
        assert (nwb.subject.species, nwb.subject.sex) == ("Macaca mulatta", "F")
        assert nwb.subject.date_of_birth.date() == datetime.date(2016, 3, 2)


def test_runs_blocks_trials_and_events(tmp_path):
    from wl_xpreproc.nwb.intervals import add_blocks, add_runs, add_task_events, add_trials

    def build(nwb):
        add_runs(nwb, RUNS, ["ohdpi", "spikeglx"])
        add_blocks(nwb, BLOCKS)
        add_trials(nwb, TRIALS, ["ohdpi"])
        add_task_events(nwb, EVENTS)

    _path, io, nwb = _write(tmp_path, build)
    with io:
        runs = nwb.intervals["runs"].to_dataframe()
        assert runs["run_number"].tolist() == [1, 2]
        assert runs["works_run_id"].tolist() == ["wr-1", ""]
        assert (runs["task"].tolist(), runs["task_code"].tolist(), runs["closed"].tolist()) == (
            ["rf_map", ""], [2, 0], [True, False])
        assert runs["coverage_spikeglx"].tolist() == ["partial", ""]
        assert runs["covered_s_spikeglx"].iloc[0] == 12.0 and np.isnan(runs["covered_s_spikeglx"].iloc[1])
        blocks = nwb.intervals["blocks"].to_dataframe()
        assert blocks[["block_number", "run_number", "block_in_run", "block_type", "closed", "n_trials"]].values.tolist() == [
            [1, 1, 1, "Bt1", 1, 1], [2, 2, 1, "", -1, 0]]
        assert blocks["start_time"].tolist() == [0.5, 30.5]
        trials = nwb.trials.to_dataframe()
        assert trials[["trial_id", "outcome", "block_id", "run_number", "coverage_ohdpi"]].iloc[0].tolist() == [
            1, "correct", 1, 1, "full"]
        events = nwb.intervals["task_events"].to_dataframe()
        assert events["start_time"].tolist() == events["stop_time"].tolist() == [1.0, 2.5]
        assert events["event_type"].tolist() == ["TRIAL_START", "CODE_256"]
        assert events["trial_id"].tolist() == [1, -1]
        assert events["code"].tolist() == [32, 256]
        assert events["in_trial"].tolist() == [1, -1]
        assert events["stream_index"].tolist() == [4, 9]


def test_the_trials_carry_their_condition_and_the_settings_that_varied(tmp_path):
    """Design spec `2026-09-29-nwb-publishing-design.md` section 2.2: the
    condition's name, and one column per setting that varied."""
    from wl_xpreproc.nwb.intervals import add_trials

    trials = [{**TRIALS[0], "condition": "contrast-50", "settings": {"contrast": 0.5, "xy": "[0, 5]"}},
              {**TRIALS[0], "trial_id": 2, "start_s": 4.0, "stop_s": 5.0, "condition": "",
               "settings": {"contrast": np.nan, "xy": ""}}]
    _path, io, nwb = _write(tmp_path, lambda nwb: add_trials(nwb, trials, ["ohdpi"]))
    with io:
        frame = nwb.trials.to_dataframe()
        assert frame["condition"].tolist() == ["contrast-50", ""]
        assert frame["setting_contrast"].iloc[0] == 0.5 and np.isnan(frame["setting_contrast"].iloc[1])
        assert frame["setting_xy"].tolist() == ["[0, 5]", ""]


def test_the_trials_carry_what_the_rigs_record_says_of_each_trial(tmp_path):
    """Design spec `2026-11-07-rig-record-fields-design.md` section 3: one
    column per field some trial's line carries, described."""
    from wl_xpreproc.nwb.intervals import add_trials

    trials = [{**TRIALS[0], "record": {"counting": "owed", "repeat_of": -1, "planned_lead_in": 1}},
              {**TRIALS[0], "trial_id": 2, "start_s": 4.0, "stop_s": 5.0,
               "record": {"counting": "", "repeat_of": 1, "planned_lead_in": -1}}]
    _path, io, nwb = _write(tmp_path, lambda nwb: add_trials(nwb, trials, ["ohdpi"]))
    with io:
        frame = nwb.trials.to_dataframe()
        assert frame["counting"].tolist() == ["owed", ""]
        assert frame["repeat_of"].tolist() == [-1, 1]
        assert frame["planned_lead_in"].tolist() == [1, -1]
        assert "never its answer" in nwb.trials["counting"].description


def test_the_stimulus_tables_join_the_rig_record_module_or_make_it(tmp_path):
    """Design spec `2026-11-07-rig-record-fields-design.md` section 4: a
    table with no row is not written; the module is made when the session
    has no record of its own."""
    from wl_xpreproc.nwb.rig_record import add_rig_tables

    entry = {"trial_id": 1, "entry": 0, "stimulus": "fix", "kind": "show", "frame": 1, "off": -1, "changed": "",
             "drawn": 1, "unresolved": "", "x_deg": 0.0, "y_deg": 0.0, "eccentricity_deg": 0.0,
             "polar_deg": float("nan"), "target": -1, "n_objects": 0, "left": "", "right": ""}
    _path, io, nwb = _write(tmp_path, lambda nwb: add_rig_tables(nwb, {"stimuli": [entry], "stimulus_objects": []}))
    with io:
        module = nwb.processing["rig_record"]
        assert set(module.data_interfaces) == {"stimuli"}
        frame = module["stimuli"].to_dataframe()
        assert (frame["stimulus"].tolist(), frame["frame"].tolist(), frame["off"].tolist()) == (["fix"], [1], [-1])
        assert "Frames, not times" in module["stimuli"].description
        # Made for these tables alone, it claims no kind or calibration (the
        # rig record fields' final review, M3).
        assert "where each trial's stimuli were" in module.description and "calibration" not in module.description
    (tmp_path / "none").mkdir()
    _path, io, nwb = _write(tmp_path / "none", lambda nwb: add_rig_tables(nwb, {}))
    with io:
        assert "rig_record" not in nwb.processing


def test_runs_and_blocks_carry_what_the_rigs_record_says_of_them(tmp_path):
    """Design spec `2026-11-07-rig-record-fields-design.md` section 5."""
    from wl_xpreproc.nwb.intervals import add_blocks, add_runs

    runs = [{**RUNS[0], "record": {"plan": "training", "end_reason": "plan_done", "seed": "7", "rig_trials": 4}},
            {**RUNS[1], "record": {"plan": "", "end_reason": "", "seed": "", "rig_trials": -1}}]
    blocks = [{**BLOCKS[0], "record": {"ended": "rule", "after_trial": 1}},
              {**BLOCKS[1], "record": {"ended": "", "after_trial": -1}}]

    def build(nwb):
        add_runs(nwb, runs, ["ohdpi"])
        add_blocks(nwb, blocks)

    _path, io, nwb = _write(tmp_path, build)
    with io:
        frame = nwb.intervals["runs"].to_dataframe()
        assert (frame["plan"].tolist(), frame["seed"].tolist(), frame["rig_trials"].tolist()) == (
            ["training", ""], ["7", ""], [4, -1])
        blocks_frame = nwb.intervals["blocks"].to_dataframe()
        assert (blocks_frame["ended"].tolist(), blocks_frame["after_trial"].tolist()) == (["rule", ""], [1, -1])


def test_the_conditions_table_and_none_when_no_condition_is_known(tmp_path):
    from wl_xpreproc.nwb.intervals import add_conditions

    conditions = [{"name": "contrast-50", "code": None, "settings": {"contrast": 0.5},
                   "varying": {"hold": {"min": 0.3, "max": 0.35}}, "trials": {"total": 2, "by_outcome": {"correct": 2}}},
                  {"name": None, "code": 7, "settings": None, "varying": None,
                   "trials": {"total": 1, "by_outcome": {"correct": 1}}}]
    _path, io, nwb = _write(tmp_path, lambda nwb: add_conditions(nwb, conditions))
    with io:
        frame = nwb.processing["behavior"]["conditions"].to_dataframe()
        assert frame["condition"].tolist() == ["", "contrast-50"]
        assert frame["code"].tolist() == [7, -1]
        assert frame["settings"].tolist() == ["", '{"contrast": 0.5}']
        assert frame["varying"].tolist() == ["", '{"hold": {"max": 0.35, "min": 0.3}}']
        assert frame["n_trials"].tolist() == [1, 2]
        assert "drawn" not in frame and "n_eased" not in frame
    (tmp_path / "empty").mkdir()
    _path, io, nwb = _write(tmp_path / "empty", lambda nwb: add_conditions(nwb, []))
    with io:
        assert "behavior" not in nwb.processing


def test_the_conditions_table_carries_drawn_and_person_held_values_where_recorded(tmp_path):
    """Design spec `2026-11-07-rig-record-fields-design.md` section 6."""
    from wl_xpreproc.nwb.intervals import add_conditions

    conditions = [{"name": "c", "code": None, "settings": {}, "varying": {},
                   "drawn": {"hold": {"sources": ["task"], "min": 0.2, "max": 0.8}}, "live": {},
                   "trials": {"total": 4, "by_outcome": {"correct": 4}, "eased": 1}},
                  {"name": "d", "code": None, "settings": {}, "varying": {}, "drawn": None, "live": None,
                   "trials": {"total": 1, "by_outcome": {"correct": 1}}}]
    _path, io, nwb = _write(tmp_path, lambda nwb: add_conditions(nwb, conditions))
    with io:
        frame = nwb.processing["behavior"]["conditions"].to_dataframe()
        assert frame["drawn"].tolist() == ['{"hold": {"max": 0.8, "min": 0.2, "sources": ["task"]}}', ""]
        assert frame["live"].tolist() == ["{}", ""]
        assert frame["n_eased"].tolist() == [1, 0]
        # Each says what an empty value and a missing one are (the review's M1).
        table = nwb.processing["behavior"]["conditions"]
        assert all("'{}'" in table[name].description and "''" in table[name].description for name in ("drawn", "live"))

def test_the_timebase_tables(tmp_path):
    from wl_xpreproc.nwb.timebase import add_timebase

    provenance = {"tier": "A", "n_systems_aligned": 2, "n_segments": 2, "n_rejected_segments": 0,
                  "worst_residual_us": 12.0, "worst_drift_ppm": 3.0}
    clocks = [{"system": "ohdpi", "fit_status": "fitted", "nominal_rate_hz": 500.0, "fitted_rate_hz": 498.55,
               "drift_ppm": 2.0, "residual_us_rms": 10.0}]
    segments = [{"system": "ohdpi", "file_path": "ohdpi/x.txt", "first_sample": 7, "offset_s": 0.1,
                 "start_s": 0.1, "end_s": 60.1, "n_samples": 30000}]
    reference = {"source": "barcode", "reference_datetime": T0.isoformat(), "manifest_started_at": T0.isoformat(),
                 "started_at_difference_s": 0.4}
    _path, io, nwb = _write(tmp_path, lambda nwb: add_timebase(nwb, provenance, clocks, segments, reference,
                                                               clock="syncbox"))
    with io:
        module = nwb.processing["timebase"]
        assert module["timing_provenance"].to_dataframe()["tier"].tolist() == ["A"]
        assert module["system_clocks"].to_dataframe()["fitted_rate_hz"].tolist() == [498.55]
        assert module["segments"].to_dataframe()["n_samples"].tolist() == [30000]
        assert module["clock_reference"].to_dataframe()["source"].tolist() == ["barcode"]


def _timebase_texts(tmp_path, clock: str, reference: dict) -> dict:
    """The texts `add_timebase` writes under `clock`: the module's
    description, and each column's of the tables whose texts depend on it."""
    from wl_xpreproc.nwb.timebase import add_timebase

    provenance = {"tier": "N", "n_systems_aligned": 1, "n_segments": 1, "n_rejected_segments": 0,
                  "worst_residual_us": 0.0, "worst_drift_ppm": 0.0}
    clocks = [{"system": "spikeglx", "fit_status": "fitted", "nominal_rate_hz": 30000.0, "fitted_rate_hz": 30000.0,
               "drift_ppm": 0.0, "residual_us_rms": 0.0, "time_source": "clock"}]
    segments = [{"system": "spikeglx", "file_path": "x.nidq.bin", "first_sample": 0, "offset_s": 0.0,
                 "start_s": 0.0, "end_s": 60.0, "n_samples": 1800000}]
    _path, io, nwb = _write(tmp_path, lambda nwb: add_timebase(nwb, provenance, clocks, segments, reference,
                                                               clock=clock))
    with io:
        module = nwb.processing["timebase"]
        return {"module": module.description,
                **{f"{table}.{name}": module[table][name].description
                   for table, name in (("timing_provenance", "tier"), ("timing_provenance", "worst_residual_us"),
                                       ("system_clocks", "fitted_rate_hz"), ("system_clocks", "drift_ppm"),
                                       ("system_clocks", "residual_us_rms"), ("segments", "file_path"),
                                       ("segments", "first_sample"), ("clock_reference", "source"),
                                       ("clock_reference", "started_at_difference_s"))},
                "difference": module["clock_reference"].to_dataframe()["started_at_difference_s"].tolist()}


def _time_source_text(tmp_path) -> str:
    """`system_clocks.time_source`'s text under the NI: a column only the
    NI's file has, so read apart from `_timebase_texts`, whose keys the sync
    box's file holds too."""
    from pynwb import NWBHDF5IO

    (path,) = tmp_path.glob("f.nwb")
    with NWBHDF5IO(str(path), "r") as io:
        return io.read().processing["timebase"]["system_clocks"]["time_source"].description


def test_a_sync_box_nwb_file_is_unchanged(tmp_path):
    """Under the sync box every text is as it was before the NI could keep
    time (part 3b-1's Task 6), but `file_path`'s, corrected under both
    clocks: a segment's path is within its system's folder (`core.Segment.
    segment_id`), not the session's (the final review's M1)."""
    reference = {"source": "barcode", "reference_datetime": T0.isoformat(), "manifest_started_at": T0.isoformat(),
                 "started_at_difference_s": 0.4}
    assert _timebase_texts(tmp_path, "syncbox", reference) == {
        "module": ("How every time in this file was placed on session time: t = 0 is the sync box's first "
                   "barcode, the authoritative clock. PTP, where present, is a cross-check only."),
        "timing_provenance.tier": "A to D (parent spec section 4.7).",
        "timing_provenance.worst_residual_us": "Largest barcode residual, microseconds.",
        "system_clocks.fitted_rate_hz": "The rate fitted against the barcodes.",
        "system_clocks.drift_ppm": "Clock drift against the sync box, parts per million.",
        "system_clocks.residual_us_rms": "RMS barcode residual, microseconds.",
        "segments.file_path": "The recording file, relative to its system's folder.",
        "segments.first_sample": "Native index of the segment's first barcode.",
        "clock_reference.source": ("barcode: the first barcode's own value (seconds since 2020-01-01 UTC); "
                                   "manifest: started_at."),
        "clock_reference.started_at_difference_s": "started_at minus the barcode's time of t = 0, seconds.",
        "difference": [0.4],
    }


def test_an_ni_timed_file_says_the_ni_kept_time(tmp_path):
    """Under the NI (amendments 46, 50 and 63): t = 0 is the NI's first
    sample, tier N is named, drift is against the session's clock, the
    barcodes are named where they place, and the wall clock's sources are
    all four. A manifest's start with no clock to differ
    from has no difference: NaN."""
    reference = {"source": "manifest", "reference_datetime": T0.isoformat(), "manifest_started_at": T0.isoformat(),
                 "started_at_difference_s": float("nan")}
    texts = _timebase_texts(tmp_path, "nidq", reference)
    texts["system_clocks.time_source"] = _time_source_text(tmp_path)
    assert texts["module"] == (
        "How every time in this file was placed on session time: t = 0 is the NI's first sample, the NI keeping "
        "time because the sync box did not record the session throughout. PTP, where present, is a cross-check "
        "only.")
    assert texts["timing_provenance.tier"] == (
        "A to D, or N: the NI kept time and its codes hold every run (parent spec section 4.7; design spec "
        "2026-10-18 section 7).")
    assert texts["system_clocks.drift_ppm"] == "Clock drift against the session's clock, parts per million."
    # Under the NI, SpikeGLX is on the identity map, Intan is fitted by its
    # strobes, and the sync box, the eye tracker and the cameras are placed
    # by the NI's own barcodes over the part the box covered (amendment 63).
    # Each text is true of a session whose NI decoded no barcode as well.
    assert texts["timing_provenance.worst_residual_us"] == (
        "Largest residual, microseconds: under the NI, 0 for SpikeGLX on the identity map, Intan's largest strobe "
        "residual where it was fitted, the largest barcode residual of a system the NI's barcodes placed, and the "
        "eye tracker's largest residual about its analog copy where the copy placed it.")
    assert texts["system_clocks.fitted_rate_hz"] == (
        "The rate on the session's clock: SpikeGLX's nominal rate on the identity map; Intan's rate fitted "
        "against the NI's strobes; a system the NI's barcodes placed, its rate fitted against them; the eye "
        "tracker placed by its analog copy, its rate fitted against the copy; NaN for a system not placed on the "
        "NI's clock.")
    assert texts["system_clocks.residual_us_rms"] == (
        "RMS residual, microseconds: 0 for SpikeGLX on the identity map; Intan's RMS strobe residual; a system the "
        "NI's barcodes placed, its RMS barcode residual; the eye tracker placed by its analog copy, its RMS "
        "residual about the copy; NaN for a system not placed on the NI's clock.")
    assert texts["segments.file_path"] == "The recording file, relative to its system's folder."
    assert texts["segments.first_sample"] == (
        "Native index the segment's offset is anchored to: 0 for SpikeGLX, the NI's first file being session "
        "time; for Intan, the first strobe edge matched to the NI's; for a system the NI's barcodes placed, the "
        "segment's first barcode; for the eye tracker placed by its analog copy, the eye row at the copy's first "
        "pair.")
    assert texts["system_clocks.time_source"] == (
        "How the system was placed on the NI's clock where fit_status is fitted, and how placing it was "
        "attempted where it is unfittable: clock, SpikeGLX on the identity map; strobes, Intan by its strobe "
        "edges matched to the NI's; barcode, by the NI's own barcodes, over the part the sync box covered: "
        "where fitted they placed it, where unfittable they placed none of it; analog, by its analog copy on the "
        "NI, matched over the whole recording: where fitted it placed the whole file, where unfittable the copy "
        "was found but refused and none of the file was placed; none, by no mechanism, not placed.")
    source = texts["clock_reference.source"]
    assert all(f"{name}:" in source for name in ("barcode", "manifest", "rig_clock", "nidq_meta")), source
    assert "barcode's" not in texts["clock_reference.started_at_difference_s"]
    assert np.isnan(texts["difference"]).all()


def _eye_data(n=2000, eyes=("left", "right")):
    times = 1.0 + np.arange(n) / 500.0
    gaze = {eye: np.column_stack([np.sin(times), np.cos(times)]) for eye in eyes}
    pupil = {eye: np.ones((n, 5)) for eye in ("left", "right")}
    return times, gaze, pupil


def test_the_eye_series_share_one_timestamps_dataset(tmp_path):
    from wl_xpreproc.nwb.eye import add_eye_series

    times, gaze, pupil = _eye_data()
    path, io, nwb = _write(tmp_path, lambda nwb: add_eye_series(nwb, times, gaze, pupil))
    with io:
        eye = nwb.processing["behavior"]["EyeTracking"]
        np.testing.assert_allclose(eye["gaze_left"].timestamps[:], times)
        np.testing.assert_allclose(eye["gaze_right"].data[:], gaze["right"].astype(np.float32))
        assert nwb.processing["behavior"]["PupilTracking"]["pupil_right"].data.shape == (2000, 5)
    with h5py.File(path) as handle:
        base = "processing/behavior"
        left = handle[f"{base}/EyeTracking/gaze_left/timestamps"]
        for other in ("EyeTracking/gaze_right", "PupilTracking/pupil_left", "PupilTracking/pupil_right"):
            assert handle[f"{base}/{other}/timestamps"].id == left.id, other
        data = handle[f"{base}/EyeTracking/gaze_left/data"]
        assert data.compression == "gzip" and data.chunks == (2000, 2)


def test_each_eye_has_its_true_eccentricity_and_polar_angle_beside_its_gaze(tmp_path):
    """True-angle spec section 8: a second series per eye on the gaze's own
    timestamps, NaN where the gaze is and the polar angle NaN at the centre;
    the gaze's reference frame names its convention and its partner."""
    from wl_xpreproc.eye.detect.geometry import eccentricity_polar_deg
    from wl_xpreproc.nwb.eye import add_eye_series

    times, gaze, pupil = _eye_data(n=20)
    gaze["left"][3] = [0.0, 0.0]
    gaze["left"][4] = [np.nan, np.nan]
    path, io, nwb = _write(tmp_path, lambda nwb: add_eye_series(nwb, times, gaze, pupil))
    with io:
        eye = nwb.processing["behavior"]["EyeTracking"]
        polar = eye["gaze_polar_left"]
        expected = np.column_stack(eccentricity_polar_deg(gaze["left"])).astype(np.float32)
        np.testing.assert_array_equal(polar.data[:], expected)
        assert np.isnan(polar.data[3, 1]) and polar.data[3, 0] == 0.0 and np.isnan(polar.data[4]).all()
        assert polar.unit == "degrees" and "gaze_polar_left" in eye["gaze_left"].reference_frame
        assert "per axis" in eye["gaze_left"].reference_frame
    with h5py.File(path) as handle:
        base = "processing/behavior/EyeTracking"
        assert handle[f"{base}/gaze_polar_right/timestamps"].id == handle[f"{base}/gaze_left/timestamps"].id


def test_a_polar_angle_just_below_360_is_stored_as_0_not_360(tmp_path):
    """Gaze a millionth of a degree below the right horizontal meridian has a
    polar angle of 359.99999433, which float32 rounds to 360.0: the series
    holds [0, 360)."""
    from wl_xpreproc.nwb.eye import add_eye_series

    times, gaze, pupil = _eye_data(n=4, eyes=("left",))
    gaze["left"][:] = [10.0, -1e-6]
    _path, io, nwb = _write(tmp_path, lambda nwb: add_eye_series(nwb, times, gaze, pupil))
    with io:
        polar = nwb.processing["behavior"]["EyeTracking"]["gaze_polar_left"].data[:, 1]
        assert polar.tolist() == [0.0, 0.0, 0.0, 0.0]


def test_continuous_chunks_are_about_256_kb():
    from wl_xpreproc.nwb.columns import CHUNK_BYTES, continuous

    io = continuous(np.zeros((1_000_000, 2), dtype=np.float32))
    assert io.io_settings["chunks"] == (CHUNK_BYTES // 8, 2)
    assert io.io_settings["compression"] == "gzip"


def test_an_eye_with_no_calibration_has_no_gaze(tmp_path):
    """Design spec section 10's one partial case."""
    from wl_xpreproc.nwb.eye import add_eye_series

    times, gaze, pupil = _eye_data(eyes=("left",))
    _path, io, nwb = _write(tmp_path, lambda nwb: add_eye_series(nwb, times, gaze, pupil))
    with io:
        assert sorted(nwb.processing["behavior"]["EyeTracking"].spatial_series) == ["gaze_left", "gaze_polar_left"]


def test_the_eye_tables(tmp_path):
    from wl_xpreproc.nwb.eye import add_eye_tables

    calibration = [{"eye": "left", "calibration_source": "fitted", "calibration_model": "affine",
                    "gx_const": 0.1, "gx_dx": 1.0, "gx_dy": 0.0, "gx_dx2": None, "gx_dy2": None, "gx_dxdy": None,
                    "gy_const": 0.0, "gy_dx": 0.0, "gy_dy": 1.0, "gy_dx2": None, "gy_dy2": None, "gy_dxdy": None,
                    "validation_error_deg": 0.4, "n_points": 9, "residual_deg_rms": 0.3, "residual_deg_max": 0.8,
                    "reason": ""}]
    validity = {"left": [(3.0, 3.2, "blink")], "right": []}
    repairs = {"left": [(5.0, 5.004)], "right": []}
    _path, io, nwb = _write(tmp_path, lambda nwb: add_eye_tables(nwb, calibration, validity, repairs))
    with io:
        module = nwb.processing["behavior"]
        cal = module["eye_calibration"].to_dataframe()
        assert cal["gx_const"].tolist() == [0.1] and np.isnan(cal["gx_dx2"].iloc[0])
        assert module["eye_validity_left"].to_dataframe()["label"].tolist() == ["blink"]
        assert len(module["eye_validity_right"]) == 0
        assert module["eye_glitch_repairs_left"].to_dataframe()["stop_time"].tolist() == [5.004]


def test_every_detectors_events_and_sources_and_agreement(tmp_path):
    from wl_xpreproc.nwb.eye_events import add_agreement, add_detections, add_sources

    runs = [{"start_s": 1.0, "stop_s": 1.04, "label": "saccade", "amplitude_deg": 2.0, "peak_velocity_deg_s": 150.0,
             "start_x_deg": 0.0, "start_y_deg": 0.0, "end_x_deg": 2.0, "end_y_deg": 0.0, "direction_deg": 0.0,
             "reliability": None},
            {"start_s": 1.04, "stop_s": 2.0, "label": "fixation"}]
    tables = [{"name": f"engbert_kliegl_{trace}", "description": "d", "runs": runs} for trace in ("left", "right", "conjunction")]
    sources = [{"name": "engbert_kliegl_source", "description": "d", "runs": [(0.0, 60.0, "both")]}]
    agreement = [{"detector_a": "engbert_kliegl", "detector_b": "bmd", "trace": "left", "metric": "event_f1",
                  "vocabulary": "saccadic", "pso_as": "", "value": 0.8, "n_samples_compared": 1000}]

    def build(nwb):
        add_detections(nwb, tables)
        add_sources(nwb, sources)
        add_agreement(nwb, agreement)

    _path, io, nwb = _write(tmp_path, build)
    with io:
        module = nwb.processing["eye_events"]
        left = module["engbert_kliegl_left"].to_dataframe()
        assert left["label"].tolist() == ["saccade", "fixation"]
        assert left["amplitude_deg"].iloc[0] == 2.0 and np.isnan(left["amplitude_deg"].iloc[1])
        assert np.isnan(left["reliability"].iloc[0])
        assert module["engbert_kliegl_source"].to_dataframe()["source"].tolist() == ["both"]
        assert module["detector_agreement"].to_dataframe()["value"].tolist() == [0.8]


def test_the_event_tables_carry_each_positions_eccentricity_and_polar_angle(tmp_path):
    """True-angle spec section 7: four columns beside the positions, and a
    fixation row's positions with no size."""
    from wl_xpreproc.nwb.eye_events import MEASUREMENTS, add_detections

    runs = [{"start_s": 1.0, "stop_s": 1.04, "label": "saccade", "amplitude_deg": 1.8, "start_x_deg": 20.0,
             "start_y_deg": 0.0, "end_x_deg": 20.0, "end_y_deg": 2.0, "direction_deg": 90.0,
             "start_eccentricity_deg": 20.0, "start_polar_deg": 0.0, "end_eccentricity_deg": 20.1,
             "end_polar_deg": 5.4},
            {"start_s": 1.04, "stop_s": 2.0, "label": "fixation", "start_x_deg": 0.0, "start_y_deg": 0.0,
             "end_x_deg": 0.0, "end_y_deg": 0.1, "direction_deg": 90.0, "start_eccentricity_deg": 0.0,
             "start_polar_deg": None, "end_eccentricity_deg": 0.1, "end_polar_deg": 90.0}]
    assert {"start_eccentricity_deg", "start_polar_deg", "end_eccentricity_deg", "end_polar_deg"} <= set(MEASUREMENTS)

    _path, io, nwb = _write(tmp_path, lambda nwb: add_detections(nwb, [{"name": "t", "description": "d", "runs": runs}]))
    with io:
        table = nwb.processing["eye_events"]["t"].to_dataframe()
        assert table["end_eccentricity_deg"].tolist() == [20.1, 0.1]
        assert table["end_polar_deg"].tolist() == [5.4, 90.0]
        assert np.isnan(table["start_polar_deg"].iloc[1]) and np.isnan(table["amplitude_deg"].iloc[1])


def test_a_table_with_no_rows_writes(tmp_path):
    from wl_xpreproc.nwb.intervals import add_task_events

    _path, io, nwb = _write(tmp_path, lambda nwb: add_task_events(nwb, []))
    with io:
        assert len(nwb.intervals["task_events"]) == 0


# -- Probes and areas (design spec `2026-09-30-nwb-probes-design.md` section 3.1)


def _probe(serial, **fields):
    return {"serial": serial, "probe_type": "NP1000", "insertion_number": None, "trajectory_id": None,
            "target": None, "assignment": None, "area_from": "unknown", "area": "unknown", "electrodes": [],
            **fields}


def test_a_probe_the_recording_does_not_name_has_no_model(tmp_path):
    """An Intan probe is listed from wl.works' report alone (section 5)."""
    from wl_xpreproc.nwb.probes import add_probes

    intan = _probe("R-7", probe_type=None, insertion_number=3)
    _path, io, nwb = _write(tmp_path, lambda nwb: add_probes(nwb, [intan]))
    with io:
        device = nwb.devices["probe-R-7"]
        assert (device.serial_number, device.model) == ("R-7", None)
        assert nwb.electrode_groups["insertion-3"].location == "unknown"
        assert nwb.electrodes is None  # no geometry, so no electrode table at all


def test_each_probe_says_who_named_it_and_the_sites_positions_their_unit(tmp_path):
    """The older minors' a27 and a28: a probe its .meta names without a part
    number is the .meta's, not wl.works' report's, and rel_x and rel_y are
    micrometres."""
    from wl_xpreproc.nwb.probes import add_probes

    site = {"x": 16.0, "y": 20.0, "shank": 0, "electrode": 0}
    meta_only = _probe("18194824", probe_type=None, named_by="meta", electrodes=[site])
    reported = _probe("R-7", probe_type=None, insertion_number=3, named_by="report")
    _path, io, nwb = _write(tmp_path, lambda nwb: add_probes(nwb, [meta_only, reported]))
    with io:
        assert nwb.devices["probe-18194824"].description == (
            "The probe the recording's .meta names, serial 18194824; the .meta names no part number, so its type "
            "is unknown.")
        assert nwb.devices["probe-R-7"].description.startswith("Probe R-7, as wl.works' report names it")
        assert "micrometres" in nwb.electrodes["rel_x"].description
        assert "micrometres" in nwb.electrodes["rel_y"].description


def test_a_validity_stretch_says_a_lost_one_is_carried(tmp_path):
    """The older minors' a7: `lost` is a validity label, carried, not withheld."""
    from wl_xpreproc.nwb.eye import add_eye_tables

    validity = {"left": [(3.0, 3.2, "lost")], "right": []}
    _path, io, nwb = _write(tmp_path, lambda nwb: add_eye_tables(nwb, [], validity, {"left": [], "right": []}))
    with io:
        table = nwb.processing["behavior"]["eye_validity_left"]
        assert "a lost one is carried, not withheld" in table.description
        assert table["label"].description == "blink, invalid or lost."


@pytest.mark.parametrize("source, words", [
    ("histology", "assigned by histology: V4v"), ("functional_mapping", "assigned by functional mapping: V4v"),
    ("waveform_depth", "assigned by waveform depth: V4v"), ("structural_imaging", "assigned by structural imaging: V4v"),
    ("at_rig", "assigned at rig: V4v"), ("other", "assigned otherwise: V4v"),
])
def test_a_groups_description_names_both_areas(source, words):
    from wl_xpreproc.nwb.probes import area_text

    probe = _probe("1", target={"area": "V4d", "atlas": "CHARM", "atlas_level": 6},
                   assignment={"area": "V4v", "source": source, "asserted_at": T0})
    assert area_text(probe) == (f"target: V4d (CHARM, level 6); {words} (2026-09-28). "
                                "The insertion's area, not depth-resolved.")
    assert area_text(_probe("2")).startswith("no area reported")


def test_a_serial_an_hdf5_name_cannot_hold_is_kept_whole_under_a_safe_name(tmp_path):
    """The final review's M4: HDMF refuses `/` and `:` in an object's name,
    and an Intan probe's serial comes from wl.works unchecked. The device
    and group names are made safe; the serial itself is kept whole."""
    from wl_xpreproc.nwb.probes import add_probes

    odd = _probe("A1x32/5:mm", probe_type=None)
    _path, io, nwb = _write(tmp_path, lambda nwb: add_probes(nwb, [odd]))
    with io:
        assert list(nwb.devices) == ["probe-A1x32_5_mm"]
        assert nwb.devices["probe-A1x32_5_mm"].serial_number == "A1x32/5:mm"
        assert list(nwb.electrode_groups) == ["probe-A1x32_5_mm"]


def test_runs_that_hold_no_block_add_no_block_table(tmp_path):
    """A run that stopped before its first trial has no block; an empty
    table is not written."""
    from wl_xpreproc.nwb.intervals import add_blocks, add_runs

    def build(nwb):
        add_runs(nwb, RUNS[:1], ["ohdpi"])
        add_blocks(nwb, [])

    _path, io, nwb = _write(tmp_path, build)
    with io:
        assert "blocks" not in nwb.intervals and "runs" in nwb.intervals


# -- What wl-xcon's record says the session was (design spec
# `2026-10-14-session-kind-and-warnings-design.md` section 5).

RIG_RECORD = {
    "session_kind": "training",
    "calibration": {"id": "rig-a-2026-10-01", "standard": False, "measured_on": "2026-10-01",
                    "cones": {"observer": {"name": "CIE2006_10"}, "via": None, "luminance": None, "dkl": "unit"}},
    "warnings": [
        {"code": "default-calibration", "detail": "the default-calibration sentence",
         "accepted_in": ["training", "piloting"], "how": "open", "run_number": None,
         "at_local": "2026-10-09T09:00:00+02:00"},
        {"code": "luminance-step", "detail": "the luminance-step sentence", "accepted_in": ["training"],
         "how": "start", "run_number": 2, "at_local": "2026-10-09T09:05:00+02:00"},
    ],
    "parameter_changes": [],
    "controls": [],
}


def test_each_run_carries_the_calibration_it_ran_against(tmp_path):
    from wl_xpreproc.nwb.intervals import add_runs

    runs = [{**RUNS[0], "calibration": "rig-a-2026-10-01"}, RUNS[1]]
    _path, io, nwb = _write(tmp_path, lambda nwb: add_runs(nwb, runs, ["ohdpi"]))
    with io:
        assert nwb.intervals["runs"].to_dataframe()["calibration"].tolist() == ["rig-a-2026-10-01", ""]


def test_the_rig_record_holds_the_session_and_the_warnings_it_accepted(tmp_path):
    import json

    from wl_xpreproc.nwb.rig_record import add_rig_record

    _path, io, nwb = _write(tmp_path, lambda nwb: add_rig_record(nwb, RIG_RECORD))
    with io:
        module = nwb.processing["rig_record"]
        (session,) = module["session"].to_dataframe().to_dict("records")
        assert {name: session[name] for name in ("session_kind", "calibration_id", "calibration_standard",
                                                 "calibration_measured_on")} == {
            "session_kind": "training", "calibration_id": "rig-a-2026-10-01", "calibration_standard": 0,
            "calibration_measured_on": "2026-10-01"}
        assert json.loads(session["calibration_cones"]) == RIG_RECORD["calibration"]["cones"]
        warnings = module["accepted_warnings"].to_dataframe()
        assert warnings[["code", "accepted_in", "how", "run_number", "accepted_at_local"]].values.tolist() == [
            ["default-calibration", "training,piloting", "open", -1, "2026-10-09T09:00:00+02:00"],
            ["luminance-step", "training", "start", 2, "2026-10-09T09:05:00+02:00"]]
        assert warnings["detail"].tolist() == ["the default-calibration sentence", "the luminance-step sentence"]


def test_the_rig_record_holds_its_training_records_with_who_acted_by_kind_only(tmp_path):
    """Design spec `2026-10-18-training-records-and-backup-clock-design.md`
    section 3.2: each change and control at its session time (NaN where
    untimed), its values and detail as JSON text, and the kind of actor."""
    import math

    from wl_xpreproc.nwb.rig_record import add_rig_record

    record = {**RIG_RECORD, "parameter_changes": [
        {"session_time": 2.5, "run_number": 1, "name": "reward_ml", "was": "0.2", "now": "0.25", "sequence": 1,
         "by_kind": "member", "fields": a_set(), "time_source": "code"},
        {"session_time": None, "run_number": None, "name": "seed", "was": None, "now": "[8, 9]", "sequence": None,
         "by_kind": None, "fields": a_set(), "time_source": ""}],
        "controls": [
        {"session_time": 4.0, "time_source": "code", "at": 1773478804.0, "kind": "pause", "run_number": 1,
         "trial_index": 1, "detail": "{}", "by_kind": "box"},
        {"session_time": None, "time_source": None, "at": None, "kind": "note", "run_number": None,
         "trial_index": None, "detail": '{"note": "lid droop"}', "by_kind": None}]}
    _path, io, nwb = _write(tmp_path, lambda nwb: add_rig_record(nwb, record))
    with io:
        module = nwb.processing["rig_record"]
        changes = module["parameter_changes"].to_dataframe()
        assert changes[["run_number", "setting", "was", "now", "sequence", "by_kind"]].values.tolist() == [
            [1, "reward_ml", "0.2", "0.25", 1, "member"], [-1, "seed", "", "[8, 9]", -1, ""]]
        assert changes["session_time"].iloc[0] == 2.5 and math.isnan(changes["session_time"].iloc[1])
        controls = module["controls"].to_dataframe()
        assert controls[["time_source", "kind", "run_number", "trial_index", "detail", "by_kind"]].values.tolist() == [
            ["code", "pause", 1, 1, "{}", "box"], ["", "note", -1, -1, '{"note": "lid droop"}', ""]]
        assert controls["rig_at"].iloc[0] == 1773478804.0 and math.isnan(controls["rig_at"].iloc[1])


def a_set(**fields):
    """A change line's fields as `events/rigrecords.py::change_fields` reads
    them: a person's value, as every row before wl-xcon's engine build C3."""
    from wl_xpreproc.events.rigrecords import ChangeFields

    return ChangeFields(**{"kind": "set", "change": None, "trial_number": None, "went": None, "step": None,
                           "to": None, "from_draw": None, "block": None, "moment": None, "strobed_nothing": False,
                           **fields})


def test_the_change_log_is_published_by_kind_and_act(tmp_path):
    """Design spec `2026-11-07-rig-record-fields-design.md` section 7: a
    revert's rows share their act; a clear, which strobed nothing, is timed
    by the rig's clock; a range's values are draws."""
    from wl_xpreproc.nwb.rig_record import add_rig_record

    def change(name, fields, time_source="code"):
        return {"session_time": 1.0, "run_number": 1, "name": name, "was": "1", "now": "2", "sequence": None,
                "by_kind": "member", "fields": fields, "time_source": time_source}

    record = {**RIG_RECORD, "parameter_changes": [
        change("contrast", a_set(change=3, trial_number=12, went="easier", step=-0.1)),
        change("hold", a_set(kind="range", change=4, from_draw="block", block="easy")),
        change("contrast", a_set(kind="revert", change=5, moment=0)),
        change("hold", a_set(kind="revert", change=5, moment=0)),
        change("owed", a_set(kind="clear", change=6, strobed_nothing=True,
                             detail='{"block": "easy", "condition": "c-50", "rest": true}'), "rig_clock")],
        "controls": []}
    _path, io, nwb = _write(tmp_path, lambda nwb: add_rig_record(nwb, record))
    with io:
        changes = nwb.processing["rig_record"]["parameter_changes"].to_dataframe()
        assert changes["kind"].tolist() == ["set", "range", "revert", "revert", "clear"]
        assert changes["detail"].tolist() == ["{}"] * 4 + ['{"block": "easy", "condition": "c-50", "rest": true}']
        # A change that strobed nothing is timed by the rig's clock, and its
        # time's description says so (the final review's M3).
        assert "rig's clock" in nwb.processing["rig_record"]["parameter_changes"]["session_time"].description
        assert changes["change"].tolist() == [3, 4, 5, 5, 6]
        assert (changes["trial_id"].tolist()[:2], changes["went"].tolist()[0], changes["step"].iloc[0]) == (
            [12, -1], "easier", -0.1)
        assert (changes["from_draw"].tolist()[1], changes["block"].tolist()[1], changes["moment"].tolist()) == (
            "block", "easy", [-1, -1, 0, 0, -1])
        assert changes["time_source"].tolist() == ["code", "code", "code", "code", "rig_clock"]


def test_a_kind_and_calibration_not_recorded_are_empty_and_no_warnings_mean_no_table(tmp_path):
    """A `config.json` written before wl-xcon's engine build B: the session
    row says nothing was recorded, and a session that accepted no warning
    has no warnings table."""
    from wl_xpreproc.nwb.rig_record import add_rig_record

    record = {"session_kind": None, "calibration": None, "warnings": [], "parameter_changes": [], "controls": []}
    _path, io, nwb = _write(tmp_path, lambda nwb: add_rig_record(nwb, record))
    with io:
        module = nwb.processing["rig_record"]
        (session,) = module["session"].to_dataframe().to_dict("records")
        assert (session["session_kind"], session["calibration_id"], session["calibration_standard"],
                session["calibration_cones"]) == ("", "", -1, "")
        assert "accepted_warnings" not in module.data_interfaces
        assert "parameter_changes" not in module.data_interfaces and "controls" not in module.data_interfaces


def test_each_event_carries_its_lost_samples_and_its_flag(tmp_path):
    """Design spec `2026-11-06-eye-lost-data-and-region-design.md` section 10."""
    from wl_xpreproc.nwb.eye_events import add_detections
    from wl_xpreproc.nwb.gather import MASK_LABELS

    runs = [{"start_s": 1.0, "stop_s": 1.04, "label": "saccade", "n_lost": 4, "flagged": 1},
            {"start_s": 1.04, "stop_s": 2.0, "label": "fixation", "n_lost": 0, "flagged": 0}]

    _path, io, nwb = _write(tmp_path, lambda nwb: add_detections(nwb, [{"name": "t", "description": "d", "runs": runs}]))
    with io:
        table = nwb.processing["eye_events"]["t"].to_dataframe()
        assert table["n_lost"].tolist() == [4, 0] and table["flagged"].tolist() == [1, 0]
    assert MASK_LABELS == ("blink", "invalid", "lost")


def test_the_change_logs_descriptions_say_what_a_suggestion_is(tmp_path):
    """A pop-out search's suggestion or decline changes nothing: its setting is
    `block`, its was and now stages, its block the stage it was judged in, and
    a suggestion is by nobody; the table and its columns say so (the pop-out
    review's items 1 and 2)."""
    from wl_xpreproc.nwb.rig_record import add_rig_record

    change = {"session_time": 1.0, "run_number": 1, "name": "block", "was": '"Alone"', "now": '"Fade-in"',
              "sequence": None, "by_kind": None, "time_source": "rig_clock",
              "fields": a_set(kind="suggested", change=2, block="Alone", strobed_nothing=True,
                              detail='{"at_hardest": false, "bar": {"correct": 8, "of": 10}, "block": "Alone", '
                                     '"move": "up"}')}
    record = {**RIG_RECORD, "parameter_changes": [change], "controls": []}
    _path, io, nwb = _write(tmp_path, lambda nwb: add_rig_record(nwb, record))
    with io:
        table = nwb.processing["rig_record"]["parameter_changes"]
        assert table["block"].data[:] == ["Alone"]
        assert "suggest" in table.description and "control" in table.description
        assert all("suggestion" in table[name].description for name in ("block", "setting", "by_kind"))


def test_a_withdrawals_stager_is_published_by_kind_only(tmp_path):
    """A withdrawn row changes nothing; `staged_by_kind` says who had sent it, never their name or account (D2)."""
    from wl_xpreproc.nwb.rig_record import add_rig_record

    def change(name, fields):
        return {"session_time": 1.0, "run_number": 1, "name": name, "was": "0.5", "now": "0.5", "sequence": None,
                "by_kind": "member", "time_source": "rig_clock", "fields": fields}

    record = {**RIG_RECORD, "controls": [], "parameter_changes": [
        change("a", a_set(kind="withdrawn", staged_by_kind="member", strobed_nothing=True,
                          detail='{"cid": "c-9f3a2b7e41", "withdrawn": {"kind": "set", "now": 0.8}}')),
        change("b", a_set())]}
    _path, io, nwb = _write(tmp_path, lambda nwb: add_rig_record(nwb, record))
    with io:
        table = nwb.processing["rig_record"]["parameter_changes"]
        assert list(table["staged_by_kind"].data[:]) == ["member", ""]
        assert all(word in table["kind"].description for word in ("form", "shaping", "withdrawn"))
        assert all(word in table["detail"].description for word in ("shape", "cid", "withdrawn"))
        assert "shaping" in table["setting"].description
        assert "took back" in table.description
        assert "Ada" not in repr(table.to_dataframe().to_dict())


def test_a_stop_says_when_it_is_the_tightest_bound_and_not_a_measured_end(tmp_path):
    """A trial's stop is its TRIAL_END, or when that was lost the tightest bound the recording gives
    (`schema/events.py::_trial_stop_time`), and a block's its BLOCK_END or its last event; neither description may
    claim the accuracy of a measured start (the final review's Important 1; design spec
    `2026-11-17-full-precision-trial-times-design.md` item 7)."""
    from wl_xpreproc.nwb.intervals import add_blocks, add_trials

    def build(nwb):
        add_blocks(nwb, BLOCKS)
        add_trials(nwb, TRIALS, ["ohdpi"])

    _path, io, nwb = _write(tmp_path, build)
    with io:
        for table, marker in (("trials", "TRIAL_END"), ("blocks", "BLOCK_END")):
            stop = nwb.intervals[table]["stop_time"].description
            assert marker in stop and "lost" in stop and "tightest bound" in stop, stop
            assert "accurate as its start" not in stop, stop


def test_the_stimulus_tables_write_the_console_columns_only_when_their_rows_carry_them(tmp_path):
    from wl_xpreproc.nwb.rig_record import add_rig_tables

    nan = float("nan")
    entry = {"trial_id": 1, "entry": 0, "stimulus": "fix", "kind": "show", "frame": 1, "off": -1, "changed": "",
             "drawn": 1, "unresolved": "", "x_deg": 0.0, "y_deg": 0.0, "eccentricity_deg": 0.0,
             "polar_deg": nan, "target": -1, "n_objects": 1, "left": "", "right": ""}
    carrying = [{**entry, "size_deg": 0.3, "light_xy": [0.3, 0.6]}, {**entry, "entry": 1, "size_deg": nan,
                                                                     "light_xy": [nan, nan]}]
    objects = [{"trial_id": 1, "entry": 1, "eye": "", "object": 0, "x_deg": 1.0, "y_deg": 0.0,
                "eccentricity_deg": 1.0, "polar_deg": 0.0, "size_deg": 2.4, "window_deg": 3.6,
                "light_xy": [nan, nan]}]
    _path, io, nwb = _write(tmp_path, lambda nwb: add_rig_tables(nwb, {"stimuli": carrying,
                                                                       "stimulus_objects": objects}))
    with io:
        module = nwb.processing["rig_record"]
        light = module["stimuli"]["light_xy"].data[:]
        assert light.shape == (2, 2) and light[0].tolist() == [0.3, 0.6] and np.isnan(light[1]).all()
        assert "drawn chromaticity" in module["stimuli"]["light_xy"].description
        assert "multiple of the object's radius" in module["stimulus_objects"]["window_deg"].description
        assert module["stimulus_objects"]["window_deg"].data[:].tolist() == [3.6]
    (tmp_path / "none").mkdir()
    _path, io, nwb = _write(tmp_path / "none", lambda nwb: add_rig_tables(nwb, {"stimuli": [entry]}))
    with io:
        assert "light_xy" not in nwb.processing["rig_record"]["stimuli"].colnames


def test_only_the_console_columns_are_optional_in_the_stimulus_tables(tmp_path):
    from wl_xpreproc.nwb.rig_record import add_rig_tables

    entry = {"trial_id": 1, "entry": 0, "stimulus": "fix", "kind": "show", "frame": 1, "off": -1, "changed": "",
             "drawn": 1, "unresolved": "", "x_deg": 0.0, "y_deg": 0.0, "eccentricity_deg": 0.0,
             "polar_deg": float("nan"), "target": -1, "n_objects": 0, "left": "", "right": ""}
    _path, io, nwb = _write(tmp_path, lambda nwb: add_rig_tables(nwb, {"stimuli": [entry]}))
    with io:
        assert tuple(nwb.processing["rig_record"]["stimuli"].colnames) == tuple(entry)
    broken = {key: value for key, value in entry.items() if key != "frame"}
    (tmp_path / "bad").mkdir()
    with pytest.raises(KeyError):
        _write(tmp_path / "bad", lambda nwb: add_rig_tables(nwb, {"stimuli": [broken]}))


def test_protocol_text():
    """The file's protocol (the ethics approval design's goal 2)."""
    from wl_xpreproc.nwb.session import protocol_text

    assert protocol_text("ECD-1", "NTS-BE-2") == "ECD ECD-1; NTS NTS-BE-2"
    assert protocol_text("ECD-1", None) == "ECD ECD-1"
    assert protocol_text(None, "NTS-BE-2") == "NTS NTS-BE-2"
    assert protocol_text(None, None) is None


def test_a_file_states_its_ethics_approval_and_none_without_one():
    from wl_xpreproc.nwb.session import new_file

    assert new_file({**SESSION, "ethics_approval": "ECD-1", "nts_identifier": "NTS-BE-2"}).protocol == (
        "ECD ECD-1; NTS NTS-BE-2")
    assert new_file(SESSION).protocol is None


def test_a_request_stored_without_the_ethics_fields_states_none():
    """The ethics approval piece's final review, I1: a request stored before
    the fields existed has no key, and a payload with no metadata none; each
    reads as none (the design's goal 4)."""
    from wl_xpreproc.nwb.gather import request_ethics

    assert request_ethics({}) == (None, None)
    assert request_ethics({"metadata": {}}) == (None, None)
    assert request_ethics({"metadata": {"experimenter": "", "subject": "pico", "runs": []}}) == (None, None)
    assert request_ethics({"metadata": {"ethics_approval": "ECD-1", "nts_identifier": None}}) == ("ECD-1", None)
    assert request_ethics({"metadata": {"ethics_approval": "ECD-1", "nts_identifier": "NTS-BE-2"}}) == (
        "ECD-1", "NTS-BE-2")
