"""The file's description, made from the same gathered data as the file
(design spec `2026-09-29-nwb-publishing-design.md` section 2): validated
against `contracts/nwb_description.py` and returned as plain JSON, which is
what `nwb.NwbFile.description` stores and what is published beside the file."""

from __future__ import annotations

import datetime
import subprocess
from pathlib import Path

from wl_xpreproc.contracts.nwb_description import NwbDescription


def _commit() -> str | None:
    """The commit the running code was checked out at, or None when it is
    not a git checkout."""
    try:
        out = subprocess.run(["git", "-C", str(Path(__file__).resolve().parent), "rev-parse", "HEAD"],
                             capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    commit = out.stdout.strip()
    return commit if out.returncode == 0 and len(commit) == 40 else None


def task_name(code, rig_name: str | None = None) -> str:
    """A run's task name: the rig's name for it when its record gives one (its
    declared name since the paradigms piece), else its code as text. No code
    has a name here: 1-7 were retired on 2026-12-03, and wl-xtasks' codes are
    named by the rig. The file's session description names its runs' tasks by
    this too (`gather.py`)."""
    return rig_name if rig_name else str(code)


def _task(value, rig_name: str | None = None) -> dict:
    """A run's task, by code and name (`task_name`)."""
    return {"code": str(value), "name": task_name(value, rig_name)}


def _age_days(date_of_birth: datetime.date | None, session_datetime: datetime.datetime) -> int | None:
    return None if date_of_birth is None else (session_datetime.date() - date_of_birth).days


def demo_sentence(demo: dict) -> str:
    """The sentence a demo's file ends its session description with: it is a
    wl-xcon demo, not an animal's data, and what stood in for the eye (design
    spec `2026-12-05-demo-marking-design.md` goal 4). Each part is its own
    clause, and one not recorded is said to be so. `stand_in_housings` false
    says only that they were not stand-ins: wl-xcon writes false for measured
    housings and for every stereoscope view, whose mask hides them (the final
    review's I1)."""
    head = "This session is a wl-xcon demo, not an animal's data: "
    gaze, noise, housings = demo.get("gaze"), demo.get("noise_deg"), demo.get("stand_in_housings")
    if gaze is None and noise is None and housings is None:
        return (head + "what stood in for the eye is not recorded, nor the noise added to each sample, nor whether "
                "the light sensors' housings were stand-ins.")
    clauses = [
        f"a {gaze} stood in for the eye" if gaze is not None else "what stood in for the eye is not recorded",
        f"{noise:g} deg of noise was added to each of its samples" if noise is not None
        else "the noise added to each of its samples is not recorded",
        "the light sensors' housings were stand-ins" if housings
        else "the light sensors' housings were not stand-ins" if housings is False
        else "whether the light sensors' housings were stand-ins is not recorded",
    ]
    return head + ", ".join(clauses[:-1]) + ", and " + clauses[-1] + "."


def _rig_record(record: dict | None) -> dict:
    """What wl-xcon's record says the session was, for selecting a dataset by
    kind: the calibration without its colour model, and each warning by its
    code and run (design spec `2026-10-14-session-kind-and-warnings-design.md`
    section 5); and how many training records the file holds (design spec
    `2026-10-18-training-records-and-backup-clock-design.md` section 3.2), its
    live parameter changes counted as a person's acts on a setting (design
    spec `2026-11-07-rig-record-fields-design.md` section 7)."""
    from wl_xpreproc.events.rigrecords import acts

    if record is None:
        return {"session_kind": None, "calibration": None, "accepted_warnings": [], "training_records": None}
    calibration = record["calibration"]
    return {
        "session_kind": record["session_kind"],
        "calibration": None if calibration is None else {
            name: calibration[name] for name in ("id", "standard", "measured_on")},
        "accepted_warnings": [{"code": warning["code"], "run_number": warning["run_number"]}
                              for warning in record["warnings"]],
        "training_records": {"parameter_changes": acts([change["fields"] for change in record["parameter_changes"]]),
                             "controls": len(record["controls"])},
    }


def describe(data, *, status: str, n_critical: int, checksums: list[dict], built_at: datetime.datetime) -> dict:
    """The description of one built file. `data` is `gather.Gathered`."""
    session, subject, eye = data.session, data.session["subject"], data.eye
    description = {
        "identity": {
            "identifier": session["identifier"],
            "subject": subject["subject_id"],
            "session_id": session["session_id"],
            "session_datetime": session["session_datetime"],
            "rig": session["rig"],
            "montage_id": session["montage_id"],
            "activation_id": session["activation_id"],
            "role": session["role"],
            "supersedes_activation_id": session["supersedes_activation_id"],
            "built_at": built_at,
            "pipeline": {"name": "wl-xpreproc", "commit": _commit()},
            "status": status,
            "n_critical": n_critical,
            "ethics_approval": session.get("ethics_approval"),
            "nts_identifier": session.get("nts_identifier"),
        },
        "subject": {
            "species": subject["species"],
            "sex": subject["sex"],
            "date_of_birth": subject["date_of_birth"],
            "age_days": _age_days(subject["date_of_birth"], session["session_datetime"]),
            "nickname": subject.get("nickname"),
        },
        "data_types": {
            "eye": None if eye is None else {
                "gaze": sorted(side for side, gaze in eye["gaze"].items() if gaze is not None),
                "gaze_polar": sorted(side for side, gaze in eye["gaze"].items() if gaze is not None),
                "pupil": sorted(eye["pupil"]),
            },
            "eye_events": None if eye is None else {
                "detectors": sorted({table["name"].rsplit("_", 1)[0] for table in eye["detections"]}),
            },
            "behaviour": {"trials": len(data.trials), "events": len(data.events)},
        },
        "probes": [{
            "serial": probe["serial"],
            "probe_type": probe["probe_type"],
            "insertion_number": probe["insertion_number"],
            "trajectory_id": probe["trajectory_id"],
            "n_electrodes": len(probe["electrodes"]),
            "target": probe["target"],
            "assignment": probe["assignment"],
            "area_from": probe["area_from"],
            "sorted_runs": probe.get("sorted_runs", []),
        } for probe in data.probes],
        "runs": [{
            "run_number": run["run_number"],
            "works_run_id": run["works_run_id"],
            "task": _task(run["task_type"], run["task"]),
            "measured": {"start_s": run["start_s"], "stop_s": run["end_s"]},
            "closed": run["closed"],
            "trials": run["trials"],
            "coverage": {system: {"coverage": verdict, "covered_s": covered}
                         for system, (verdict, covered) in run["coverage"].items()},
            "conditions": run["conditions"],
            "blocks": [{
                "block_number": block["block_number"],
                "block_in_run": block["block_in_run"],
                "block_type": block["block_type"],
                "measured": {"start_s": block["start_s"], "stop_s": block["stop_s"]},
                "closed": block["closed"],
                "trials": block["n_trials"],
                "ended": block.get("ended"),
            } for block in data.blocks if block["run_number"] == run["run_number"]],
            "calibration": run.get("calibration"),
            "plan": run.get("plan"),
            "end_reason": run.get("end_reason"),
            "marked_bad": bool(run.get("marked_bad", False)),
            "bad_reason": (run.get("bad_reason") or None) if run.get("marked_bad") else None,
        } for run in data.runs],
        "quality": {
            "timing_tier": session["timing_tier"],
            "reference_source": session["clock"]["source"],
            "clock": session["session_clock"],
            "eye_usable_fraction": (eye or {}).get("usable_fraction") or {"left": None, "right": None},
        },
        "notes": [*data.condition_notes, *data.trial_notes, *data.probe_notes, *data.span_notes,
                  *data.order_notes],
        "checksums": {"algorithm": "sha256", "datasets": checksums},
        **_rig_record(data.rig_record),
        # A demo, or null (the demo marking, wl-xcon's XC-502).
        "demo": session.get("demo"),
    }
    return NwbDescription.model_validate(description).model_dump(mode="json")
