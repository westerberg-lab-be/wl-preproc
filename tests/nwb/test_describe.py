"""The file's description, on plain data (design spec
`2026-09-29-nwb-publishing-design.md` section 2)."""

from __future__ import annotations

import datetime

import pytest

BUILT_AT = datetime.datetime(2026, 9, 29, 12, 0, tzinfo=datetime.timezone.utc)
SESSION = {
    "identifier": "monk01.2026-09-28_01.montage-0.activation-0",
    "session_id": "2026-09-28_01",
    "session_datetime": datetime.datetime(2026, 9, 28, 9, 0, tzinfo=datetime.timezone.utc),
    "montage_id": 0,
    "activation_id": 0,
    "role": "canonical",
    "supersedes_activation_id": None,
    "rig": "rig-a",
    "timing_tier": "B",
    "clock": {"source": "manifest"},
    "session_clock": "syncbox",
    "subject": {"subject_id": "monk01", "species": "Macaca mulatta", "sex": "F",
                "date_of_birth": datetime.date(2016, 3, 2)},
}
CONDITION = {"name": "contrast-50", "code": None, "settings": {"contrast": 0.5}, "varying": {},
             "trials": {"total": 1, "by_outcome": {"correct": 1}}}
RUN = {"run_number": 1, "start_s": 0.5, "end_s": 29.5, "task_type": 2, "task": None, "works_run_id": "wr-1",
       "closed": True, "coverage": {"ohdpi": ("full", 29.0)},
       "trials": {"total": 1, "by_outcome": {"correct": 1}}, "conditions": [CONDITION]}
BLOCK = {"block_number": 1, "run_number": 1, "block_in_run": 1, "block_type": "Bt1", "start_s": 0.6,
         "stop_s": 29.4, "closed": None, "n_trials": 1}
CHECKSUM = {"dataset_path": "/intervals/trials/start_time", "dtype": "float64", "shape": "(1,)",
            "sha256": "0" * 64, "paired_with": ""}


def _gathered(eye=None, notes=(), probes=(), probe_notes=(), trial_notes=(), runs=(RUN,), rig_record=None):
    from wl_xpreproc.nwb.gather import Gathered

    return Gathered(session=SESSION, systems=["ohdpi"], runs=list(runs), blocks=[BLOCK], trials=[{"trial_id": 1}],
                    events=[{}, {}], timebase={}, eye=eye, conditions=[CONDITION], condition_notes=list(notes),
                    probes=list(probes), probe_notes=list(probe_notes), trial_notes=list(trial_notes),
                    rig_record=rig_record)


def test_the_description_of_a_file_without_eye_data():
    from wl_xpreproc.nwb.describe import describe

    out = describe(_gathered(notes=["no rig trial record (xcon/trials.jsonl)"]), status="written", n_critical=0,
                   checksums=[CHECKSUM], built_at=BUILT_AT)
    assert out["schema_version"] == 3
    assert out["identity"]["identifier"] == SESSION["identifier"]
    assert (out["identity"]["rig"], out["identity"]["role"], out["identity"]["status"]) == ("rig-a", "canonical", "written")
    assert out["identity"]["pipeline"]["name"] == "wl-xpreproc"
    assert out["subject"] == {"species": "Macaca mulatta", "sex": "F", "date_of_birth": "2016-03-02",
                              "age_days": (datetime.date(2026, 9, 28) - datetime.date(2016, 3, 2)).days,
                              "nickname": None}
    assert out["data_types"]["eye"] is None and out["data_types"]["eye_events"] is None
    assert out["data_types"]["behaviour"] == {"trials": 1, "events": 2}
    assert out["data_types"]["ephys"] is None and out["probes"] == [] and out["processing"] == {}
    (run,) = out["runs"]
    assert (run["run_number"], run["works_run_id"], run["closed"]) == (1, "wr-1", True)
    # No rig name: the code stands for it (codes 1-7 retired, the paradigms piece).
    assert run["task"] == {"code": "2", "name": "2"}
    assert run["measured"] == {"start_s": 0.5, "stop_s": 29.5}
    assert run["coverage"] == {"ohdpi": {"coverage": "full", "covered_s": 29.0}}
    assert run["conditions"] == [{**CONDITION, "trials": {**CONDITION["trials"], "eased": 0}, "drawn": None,
                                  "live": None}]
    # The measured blocks inside the run (design spec
    # `2026-10-01-session-listing-and-run-requests-design.md` section 4).
    assert run["blocks"] == [{"block_number": 1, "block_in_run": 1, "block_type": "Bt1",
                              "measured": {"start_s": 0.6, "stop_s": 29.4}, "closed": None, "trials": 1,
                              "ended": None}]
    assert out["quality"] == {"timing_tier": "B", "reference_source": "manifest",
                              "eye_usable_fraction": {"left": None, "right": None}, "clock": "syncbox"}
    assert out["notes"] == ["no rig trial record (xcon/trials.jsonl)"]
    assert out["checksums"] == {"algorithm": "sha256", "datasets": [CHECKSUM]}


def test_an_ni_timed_file_names_its_clock_and_where_t_zero_came_from(monkeypatch):
    """Part 3b-1: the clock that kept the file's time, and the NI's two
    sources of the wall-clock time of t = 0 (amendment 46), added within
    version 3; a description recorded before `clock` existed reads as the
    sync box's, the only clock there was."""
    from wl_xpreproc.contracts.nwb_description import NwbDescription
    from wl_xpreproc.nwb import describe as describe_module

    monkeypatch.setitem(SESSION, "session_clock", "nidq")
    for source in ("rig_clock", "nidq_meta"):
        monkeypatch.setitem(SESSION, "clock", {"source": source})
        out = describe_module.describe(_gathered(), status="written", n_critical=0, checksums=[CHECKSUM],
                                       built_at=BUILT_AT)
        assert (out["quality"]["clock"], out["quality"]["reference_source"], out["quality"]["timing_tier"]) == (
            "nidq", source, "B")
    older = {**out, "quality": {key: value for key, value in out["quality"].items() if key != "clock"}}
    assert NwbDescription.model_validate(older).quality.clock == "syncbox"


def test_the_eye_is_described_by_the_series_and_detectors_it_has():
    from wl_xpreproc.nwb.describe import describe

    eye = {"gaze": {"left": [1], "right": None}, "pupil": {"left": [1], "right": [1]},
           "detections": [{"name": "engbert_kliegl_left"}, {"name": "engbert_kliegl_conjunction"}, {"name": "bmd_left"}],
           "usable_fraction": {"left": 0.9, "right": None}}
    out = describe(_gathered(eye=eye), status="invalid", n_critical=1, checksums=[], built_at=BUILT_AT)
    assert out["data_types"]["eye"] == {"gaze": ["left"], "gaze_polar": ["left"], "pupil": ["left", "right"]}
    assert out["data_types"]["eye_events"] == {"detectors": ["bmd", "engbert_kliegl"]}
    assert out["quality"]["eye_usable_fraction"] == {"left": 0.9, "right": None}
    assert (out["identity"]["status"], out["identity"]["n_critical"]) == ("invalid", 1)


def test_the_description_is_held_to_its_contract():
    """Strict on this side, so what is published is exactly the exported
    schema; a reader ignores what it does not know."""
    from pydantic import ValidationError

    from wl_xpreproc.nwb.describe import describe

    with pytest.raises(ValidationError):
        describe(_gathered(), status="refused", n_critical=0, checksums=[], built_at=BUILT_AT)


def test_each_probe_is_described_with_both_areas_and_where_its_label_came_from():
    """Design spec `2026-09-30-nwb-probes-design.md` section 3.2: version 2
    gives `probes` its shape, and the probe notes follow the condition
    notes."""
    from wl_xpreproc.nwb.describe import describe

    assigned = {"serial": "19011110001", "probe_type": "NP1032", "insertion_number": 1, "trajectory_id": "T-1",
                "target": {"area": "V4d", "atlas": "CHARM", "atlas_level": 6},
                "assignment": {"area": "V4v", "source": "histology", "asserted_at": BUILT_AT},
                "area_from": "assignment", "area": "V4v",
                "electrodes": [{"electrode": 0, "shank": 0, "x": 11.0, "y": 0.0}]}
    unknown = {"serial": "R-7", "probe_type": None, "insertion_number": None, "trajectory_id": None,
               "target": None, "assignment": None, "area_from": "unknown", "area": "unknown", "electrodes": []}
    out = describe(_gathered(notes=["a condition note"], probes=[assigned, unknown], probe_notes=["a probe note"]),
                   status="written", n_critical=0, checksums=[], built_at=BUILT_AT)
    assert out["probes"] == [
        {"serial": "19011110001", "probe_type": "NP1032", "insertion_number": 1, "trajectory_id": "T-1",
         "n_electrodes": 1, "target": {"area": "V4d", "atlas": "CHARM", "atlas_level": 6},
         "assignment": {"area": "V4v", "source": "histology", "asserted_at": "2026-09-29T12:00:00Z"},
         "area_from": "assignment", "sorted_runs": []},
        {"serial": "R-7", "probe_type": None, "insertion_number": None, "trajectory_id": None, "n_electrodes": 0,
         "target": None, "assignment": None, "area_from": "unknown", "sorted_runs": []},
    ]
    assert out["notes"] == ["a condition note", "a probe note"]


def test_the_trial_notes_follow_the_condition_notes():
    """Design spec `2026-10-01-runs-and-trials-design.md` sections 3.2 and
    3.4: what the stored trials leave out, between the condition notes and
    the probe notes."""
    from wl_xpreproc.nwb.describe import describe

    out = describe(_gathered(notes=["a condition note"], trial_notes=["a trial note"], probe_notes=["a probe note"]),
                   status="written", n_critical=0, checksums=[], built_at=BUILT_AT)
    assert out["notes"] == ["a condition note", "a trial note", "a probe note"]


def test_a_run_takes_the_rigs_name_for_its_task_and_a_probe_its_sorted_runs():
    """The rig's record names a run's task (`core.RunRecord`); each probe
    carries the runs its sort covers, as the request stated them."""
    from wl_xpreproc.nwb.describe import describe

    probe = {"serial": "19011110001", "probe_type": "NP1000", "insertion_number": 1, "trajectory_id": None,
             "electrodes": [0, 1], "target": None, "assignment": None, "area_from": "unknown", "sorted_runs": [1]}
    data = _gathered(probes=[probe])
    data.runs[0] = {**RUN, "task": "fixation_detection"}
    out = describe(data, status="written", n_critical=0, checksums=[], built_at=BUILT_AT)
    assert out["runs"][0]["task"] == {"code": "2", "name": "fixation_detection"}
    assert out["probes"][0]["sorted_runs"] == [1]


def test_the_description_says_what_wl_xcons_record_says_the_session_was():
    """So a dataset can be selected by kind (design spec
    `2026-10-14-session-kind-and-warnings-design.md` section 5): the kind,
    the calibration without its colour model, each accepted warning's code
    and run, and each run's calibration. No person."""
    from tests.nwb.test_writers import RIG_RECORD
    from wl_xpreproc.nwb.describe import describe

    out = describe(_gathered(runs=[{**RUN, "calibration": "rig-a-2026-10-01"}], rig_record=RIG_RECORD),
                   status="written", n_critical=0, checksums=[CHECKSUM], built_at=BUILT_AT)
    assert out["session_kind"] == "training"
    assert out["calibration"] == {"id": "rig-a-2026-10-01", "standard": False, "measured_on": "2026-10-01"}
    assert out["accepted_warnings"] == [{"code": "default-calibration", "run_number": None},
                                        {"code": "luminance-step", "run_number": 2}]
    assert [run["calibration"] for run in out["runs"]] == ["rig-a-2026-10-01"]
    assert out["schema_version"] == 3


def test_the_description_counts_the_training_records_the_file_holds():
    """Design spec `2026-10-18-training-records-and-backup-clock-design.md`
    section 3.2: the counts, never who acted."""
    from tests.nwb.test_writers import RIG_RECORD
    from wl_xpreproc.nwb.describe import describe

    from tests.nwb.test_writers import a_set

    record = {**RIG_RECORD, "parameter_changes": [{"by_kind": "member", "fields": a_set()}] * 2,
              "controls": [{"by_kind": "box"}] * 3}
    out = describe(_gathered(rig_record=record), status="written", n_critical=0, checksums=[CHECKSUM],
                   built_at=BUILT_AT)
    assert out["training_records"] == {"parameter_changes": 2, "controls": 3}


def test_the_live_changes_counted_are_a_persons_acts_on_a_setting():
    """Design spec `2026-11-07-rig-record-fields-design.md` section 7, the
    requester's decision of 2026-11-07: a revert of two settings is one act;
    a clear and a switch are not changes of a setting; a row written before
    wl-xcon's engine build C3, with no act id, is an act of its own."""
    from tests.nwb.test_writers import RIG_RECORD, a_set
    from wl_xpreproc.nwb.describe import describe

    fields = [a_set(), a_set(change=3), a_set(kind="hand_back", change=4), a_set(kind="range", change=5),
              a_set(kind="revert", change=6), a_set(kind="revert", change=6), a_set(kind="clear", change=7),
              a_set(kind="drum", change=8), a_set(kind="training", change=9)]
    record = {**RIG_RECORD, "parameter_changes": [{"fields": these} for these in fields], "controls": []}
    out = describe(_gathered(rig_record=record), status="written", n_critical=0, checksums=[CHECKSUM],
                   built_at=BUILT_AT)
    assert out["training_records"] == {"parameter_changes": 5, "controls": 0}


def test_a_file_of_a_session_wl_xcon_did_not_run_describes_no_kind():
    from wl_xpreproc.nwb.describe import describe

    out = describe(_gathered(), status="written", n_critical=0, checksums=[CHECKSUM], built_at=BUILT_AT)
    assert (out["session_kind"], out["calibration"], out["accepted_warnings"], out["training_records"]) == (
        None, None, [], None)
    assert [run["calibration"] for run in out["runs"]] == [None]


def test_a_description_recorded_before_the_polar_series_reads_back_without_it():
    """True-angle spec section 8: `gaze_polar` was added within version 3, so a
    description recorded before it reads back with it empty -- the truth for
    a file that holds no such series -- as every field added within a version
    does (`nwb/correct.py::as_described_now`)."""
    from wl_xpreproc.nwb.correct import as_described_now
    from wl_xpreproc.nwb.describe import describe

    eye = {"gaze": {"left": [1], "right": None}, "pupil": {"left": [1], "right": [1]},
           "detections": [{"name": "engbert_kliegl_left"}], "usable_fraction": {"left": 0.9, "right": None}}
    out = describe(_gathered(eye=eye), status="written", n_critical=0, checksums=[], built_at=BUILT_AT)
    del out["data_types"]["eye"]["gaze_polar"]
    assert as_described_now(out)["data_types"]["eye"]["gaze_polar"] == []


def test_a_description_without_a_nickname_reads():
    """`subject.nickname` was added within version 3: a description stored
    before it validates, with None."""
    from wl_xpreproc.contracts.nwb_description import NwbDescription
    from wl_xpreproc.nwb.describe import describe

    out = describe(_gathered(), status="written", n_critical=0, checksums=[CHECKSUM], built_at=BUILT_AT)
    out["subject"].pop("nickname", None)
    assert NwbDescription.model_validate(out).subject.nickname is None


def test_a_description_without_marks_reads():
    """`marked_bad` and `bad_reason` were added within version 3: a run
    without them validates with the defaults, and a marked one says why."""
    from wl_xpreproc.contracts.nwb_description import NwbDescription
    from wl_xpreproc.nwb.describe import describe

    out = describe(_gathered(), status="written", n_critical=0, checksums=[CHECKSUM], built_at=BUILT_AT)
    assert (out["runs"][0]["marked_bad"], out["runs"][0]["bad_reason"]) == (False, None)
    for name in ("marked_bad", "bad_reason"):
        out["runs"][0].pop(name)
    run = NwbDescription.model_validate(out).runs[0]
    assert (run.marked_bad, run.bad_reason) == (False, None)
    out = describe(_gathered(runs=({**RUN, "marked_bad": True, "bad_reason": "eye lost"},)), status="written",
                   n_critical=0, checksums=[CHECKSUM], built_at=BUILT_AT)
    assert (out["runs"][0]["marked_bad"], out["runs"][0]["bad_reason"]) == (True, "eye lost")


def test_a_run_says_its_plan_and_end_reason_and_a_block_how_it_ended():
    """Design spec `2026-11-07-rig-record-fields-design.md` section 8: within
    version 3, each defaulted to null where the rig's record says none."""
    from wl_xpreproc.nwb.describe import describe

    def described(run, block):
        from wl_xpreproc.nwb.gather import Gathered

        data = Gathered(session=SESSION, systems=["ohdpi"], runs=[run], blocks=[block], trials=[{"trial_id": 1}],
                        events=[{}, {}], timebase={}, eye=None, conditions=[CONDITION])
        return describe(data, status="written", n_critical=0, checksums=[CHECKSUM], built_at=BUILT_AT)["runs"][0]

    run = described({**RUN, "plan": "training", "end_reason": "plan_done"}, {**BLOCK, "ended": "rule"})
    assert (run["plan"], run["end_reason"], run["blocks"][0]["ended"]) == ("training", "plan_done", "rule")
    run = described(RUN, BLOCK)
    assert (run["plan"], run["end_reason"], run["blocks"][0]["ended"]) == (None, None, None)


def test_a_condition_says_its_drawn_and_person_held_values_and_its_eased_trials():
    """Design spec `2026-11-07-rig-record-fields-design.md` sections 6 and 8."""
    from wl_xpreproc.nwb.describe import describe
    from wl_xpreproc.nwb.gather import Gathered

    condition = {**CONDITION, "drawn": {"hold": {"sources": ["task"], "min": 0.2, "max": 0.8}},
                 "live": {"contrast": {"trials": 1, "min": 0.25, "max": 0.25}},
                 "trials": {**CONDITION["trials"], "eased": 1}}
    data = Gathered(session=SESSION, systems=["ohdpi"], runs=[{**RUN, "conditions": [condition]}], blocks=[BLOCK],
                    trials=[{"trial_id": 1}], events=[{}, {}], timebase={}, eye=None, conditions=[condition])
    (described,) = describe(data, status="written", n_critical=0, checksums=[CHECKSUM],
                            built_at=BUILT_AT)["runs"][0]["conditions"]
    assert (described["drawn"], described["live"], described["trials"]["eased"]) == (
        condition["drawn"], condition["live"], 1)


def test_a_task_is_named_by_the_rig_else_by_its_code():
    """The paradigms piece: codes 1-7 were retired, so no code has a name
    here; a run's task is the rig's declared name, else its code."""
    from wl_xpreproc.nwb.describe import task_name

    assert task_name(2) == "2"
    assert task_name(0) == "0"
    assert task_name(150, "rf_map") == "rf_map"


def test_the_description_echoes_the_ethics_approval():
    """`GET /nwb` shows what the file states (the ethics approval design's goal 3)."""
    from wl_xpreproc.contracts.nwb_description import NwbDescription
    from wl_xpreproc.nwb import describe as describe_module

    import dataclasses

    gathered = dataclasses.replace(_gathered(), session={**SESSION, "ethics_approval": "ECD-1",
                                                         "nts_identifier": "NTS-BE-2"})
    out = describe_module.describe(gathered, status="written", n_critical=0, checksums=[CHECKSUM],
                                   built_at=datetime.datetime(2026, 12, 3, tzinfo=datetime.UTC))
    assert (out["identity"]["ethics_approval"], out["identity"]["nts_identifier"]) == ("ECD-1", "NTS-BE-2")
    NwbDescription.model_validate(out)
    plain = describe_module.describe(_gathered(), status="written", n_critical=0, checksums=[CHECKSUM],
                                     built_at=datetime.datetime(2026, 12, 3, tzinfo=datetime.UTC))
    assert (plain["identity"]["ethics_approval"], plain["identity"]["nts_identifier"]) == (None, None)


def test_a_demo_says_what_stood_in_for_the_eye():
    """The demo marking (design spec `2026-12-05-demo-marking-design.md` goal 4)."""
    from wl_xpreproc.nwb.describe import demo_sentence

    assert demo_sentence({"gaze": "mouse", "noise_deg": 0.02, "stand_in_housings": True}) == (
        "This session is a wl-xcon demo, not an animal's data: a mouse stood in for the eye, 0.02 deg of noise "
        "was added to each of its samples, and the light sensors' housings were stand-ins.")
    # False is measured housings or a stereoscope view, which hides them: the
    # file says only that they were not stand-ins (the final review's I1).
    assert demo_sentence({"gaze": "mouse", "noise_deg": 0.02, "stand_in_housings": False}).endswith(
        "and the light sensors' housings were not stand-ins.")
    # Each part not recorded is its own clause (the final review's M1).
    assert demo_sentence({"gaze": None, "noise_deg": 0.02, "stand_in_housings": True}) == (
        "This session is a wl-xcon demo, not an animal's data: what stood in for the eye is not recorded, 0.02 deg "
        "of noise was added to each of its samples, and the light sensors' housings were stand-ins.")
    assert demo_sentence({"gaze": "mouse", "noise_deg": None, "stand_in_housings": None}) == (
        "This session is a wl-xcon demo, not an animal's data: a mouse stood in for the eye, the noise added to "
        "each of its samples is not recorded, and whether the light sensors' housings were stand-ins is not "
        "recorded.")
    assert demo_sentence({"gaze": None, "noise_deg": None, "stand_in_housings": None}) == (
        "This session is a wl-xcon demo, not an animal's data: what stood in for the eye is not recorded, nor the "
        "noise added to each sample, nor whether the light sensors' housings were stand-ins.")


def test_the_description_says_a_demo_and_a_session_that_is_not_says_null():
    import dataclasses

    from wl_xpreproc.contracts.nwb_description import NwbDescription
    from wl_xpreproc.nwb import describe as describe_module

    when = datetime.datetime(2026, 12, 5, tzinfo=datetime.UTC)
    demo = {"gaze": "mouse", "noise_deg": 0.02, "stand_in_housings": True}
    out = describe_module.describe(dataclasses.replace(_gathered(), session={**SESSION, "demo": demo}),
                                   status="written", n_critical=0, checksums=[CHECKSUM], built_at=when)
    assert out["demo"] == demo
    NwbDescription.model_validate(out)
    plain = describe_module.describe(_gathered(), status="written", n_critical=0, checksums=[CHECKSUM], built_at=when)
    assert plain["demo"] is None
