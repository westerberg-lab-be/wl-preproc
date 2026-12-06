"""What an NWB file holds, for wl.works' dataset builder to select on without
opening it. Frozen interface: exported to `docs/schemas/nwb_description.json`
and checked in CI (design spec `2026-09-29-nwb-publishing-design.md`
section 2).

**Versioned and open.** `schema_version` is 3: version 3 replaced `blocks`
with `runs`, each with `works_run_id` for wl.works' `animal_session_run` and
the measured blocks inside it, and gave each probe its `sorted_runs` (design
spec `2026-10-01-session-listing-and-run-requests-design.md` section 4); within
it, 2026-10-14 added what wl-xcon's record says the session was, its kind, its
display calibration and each run's, and the warnings it accepted (design spec
`2026-10-14-session-kind-and-warnings-design.md` section 5), and 2026-10-18 how
many of wl-xcon's training records the file holds (design spec
`2026-10-18-training-records-and-backup-clock-design.md` section 3.2), and
2026-10-30 the eyes whose true eccentricity and polar angle it holds (design
spec `2026-10-30-true-angle-saccades-design.md` section 8), and 2026-11-07
each run's plan and end reason, each block's end, and each condition's drawn
and person-held values and eased trials (design spec
`2026-11-07-rig-record-fields-design.md` section 8), and 2026-11-20 the clock
that kept the file's time and the NI's two sources of the wall-clock time of
t = 0 (design spec `2026-10-18-training-records-and-backup-clock-design.md`,
amendments 46 and 50), and 2026-12-03 the identity's ethics approval and NTS
identifier (design spec `2026-12-03-ethics-approval-design.md`), absent from
a description written before.
Version 2 gave `probes` their shape, each with both of its areas (design spec
`2026-09-30-nwb-probes-design.md` section 3.2). Later pieces add groups and
fields -- a processing summary with unit counts, the photodiode, video and
stimulation -- and never rename or remove one within a version. This side validates strictly (`extra="forbid"`), so what it publishes
is exactly this; a READER must ignore fields it does not know, which is what
lets a later version add them.

**Not here:** the file's location, which changes when it moves between the
fast and slow shares (`GET /nwb` reports it), and the experimenter's notes and
experiment links, which wl.works already holds."""

from __future__ import annotations

import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

SCHEMA_VERSION = 3


class _Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Pipeline(_Frozen):
    """The code that built the file. The commit is the provenance: the
    package's own version is a constant that has never moved, and reading it
    needs `importlib`, which `tests/test_cli_guardrails.py` bans outright."""

    name: str
    commit: str | None


class Identity(_Frozen):
    identifier: str
    subject: str
    session_id: str
    session_datetime: datetime.datetime
    rig: str | None
    montage_id: int
    activation_id: int
    role: Literal["canonical", "derivative"]
    # The activation this one supersedes, or null (never `supersedes`: the
    # guardrail that nothing writes `Activation.supersedes` scans for it).
    supersedes_activation_id: int | None
    built_at: datetime.datetime
    pipeline: Pipeline
    status: Literal["written", "invalid"]
    n_critical: int
    # What the file's `protocol` states, as the activation's request sent it
    # (design spec `2026-12-03-ethics-approval-design.md`); null where not sent.
    ethics_approval: str | None = None
    nts_identifier: str | None = None


class SubjectInfo(_Frozen):
    species: str | None
    sex: Literal["M", "F", "U"]
    date_of_birth: datetime.date | None
    age_days: int | None
    # Added within version 3: a description stored before it reads None.
    nickname: str | None = None


class EyeData(_Frozen):
    gaze: list[Literal["left", "right"]]
    # The eyes whose true eccentricity and polar angle are in the file,
    # `gaze_polar_{eye}`: every gazed eye (2026-10-30). Empty for a file
    # described before, which holds no such series, as every field added
    # within a version defaults (`nwb/correct.py::as_described_now`).
    gaze_polar: list[Literal["left", "right"]] = []
    pupil: list[Literal["left", "right"]]


class EyeEvents(_Frozen):
    detectors: list[str]


class Behaviour(_Frozen):
    trials: int
    events: int


class DataTypes(_Frozen):
    eye: EyeData | None
    eye_events: EyeEvents | None
    behaviour: Behaviour
    # Present and null until their pieces fill them.
    ephys: dict[str, Any] | None = None
    photodiode: dict[str, Any] | None = None
    video: dict[str, Any] | None = None
    stimulation: dict[str, Any] | None = None


class TrialCounts(_Frozen):
    total: int
    by_outcome: dict[str, int]
    # A condition's trials a live change kept out of moving up, from
    # wl-xcon's record; 0 where none is recorded (design spec
    # `2026-11-07-rig-record-fields-design.md` section 6).
    eased: int = 0


class Condition(_Frozen):
    """One condition that ran in a run: by its name in the rig's record,
    with the settings constant across its trials and a summary of those that
    varied; or, without that record, by the stream's CONDITION number with
    settings unknown (null)."""

    name: str | None
    code: int | None
    settings: dict[str, Any] | None
    varying: dict[str, dict[str, Any]] | None
    trials: TrialCounts
    # Since 2026-11-07 its settings and varying are its own values only, from
    # the trials where a setting was neither drawn nor held by a person; its
    # drawn and person-held values are summarised here, null where the rig's
    # record names none (design spec `2026-11-07-rig-record-fields-design.md`
    # section 6).
    drawn: dict[str, dict[str, Any]] | None = None
    live: dict[str, dict[str, Any]] | None = None


class Interval(_Frozen):
    start_s: float
    stop_s: float


class Coverage(_Frozen):
    coverage: str
    covered_s: float


class Task(_Frozen):
    code: str
    name: str


class RunBlock(_Frozen):
    """A measured block inside the run: consecutive trials under one block
    type. `block_number` is its number in the session, as `BLOCK_START`
    strobes it; `closed` is null when never recorded."""

    block_number: int
    block_in_run: int
    block_type: str | None
    measured: Interval
    closed: bool | None
    trials: int
    # How it ended, from its run's end row in wl-xcon's record: rule, time,
    # fall_back, next, back, run_time, run or shaping (the training switch
    # closed the stage the full task's start ends, or ended the full task's block as training was
    # switched back on); null where not recorded (design
    # spec `2026-11-07-rig-record-fields-design.md` section 8).
    ended: str | None = None


class Run(_Frozen):
    """One run the file holds, measured from the recording. `works_run_id`
    joins it to wl.works' `animal_session_run`."""

    run_number: int
    works_run_id: str | None
    task: Task
    measured: Interval
    closed: bool
    trials: TrialCounts
    coverage: dict[str, Coverage]
    conditions: list[Condition]
    blocks: list[RunBlock]
    # The display calibration the run ran against, from its start row in
    # wl-xcon's record; null where it names none (design spec
    # `2026-10-14-session-kind-and-warnings-design.md` section 5).
    calibration: str | None = None
    # The plan it played, by its name in its task, and why a completed run
    # ended (plan_done, plan_time, stalled, cannot_draw), from wl-xcon's record;
    # null where not recorded (design spec
    # `2026-11-07-rig-record-fields-design.md` section 8).
    plan: str | None = None
    end_reason: str | None = None
    # Whether wl.works' job request for this file marks the run bad for
    # behaviour, and why; null where not marked (design spec
    # `2026-11-24-wl-works-requests-design.md` section 4.1).
    marked_bad: bool = False
    bad_reason: str | None = None


class RigCalibration(_Frozen):
    """The display calibration the session opened with, as wl-xcon's
    `config.json` names it; its colour model is in the file's `rig_record`
    module, not here."""

    id: str | None
    standard: bool | None
    measured_on: str | None


class AcceptedWarning(_Frozen):
    """A warning the session accepted, by its code, and the run it was
    accepted for (null: at the session's open). Who accepted it is not
    published (design spec `2026-10-14-session-kind-and-warnings-design.md`
    section 0, decision 3)."""

    code: str
    run_number: int | None


class TrainingRecords(_Frozen):
    """How many of wl-xcon's training records the file holds: the live
    changes the rig applied and the console controls it was sent. Who acted
    is not published (design spec
    `2026-10-18-training-records-and-backup-clock-design.md` section 0,
    decision 6). Since 2026-11-07 `parameter_changes` counts a person's acts
    on a setting, one per act among a set, a hand-back, a range edit and a
    revert, since 2026-11-28 a form too, not the change log's rows (design spec
    `2026-11-07-rig-record-fields-design.md` section 7)."""

    parameter_changes: int
    controls: int


class Quality(_Frozen):
    timing_tier: str
    # Where the wall-clock time of t = 0 came from: the sync box's first
    # barcode or the manifest's start, and under the NI the rig's clock fit
    # or the first NI file's `fileCreateTime` (amendment 46, added within
    # version 3), and under lab time the rig's open: `lab_time` where its
    # computer was synchronised then, else `rig_clock` (part 4a, amendment
    # 21, added within version 3).
    reference_source: Literal["barcode", "manifest", "rig_clock", "nidq_meta", "lab_time"]
    eye_usable_fraction: dict[Literal["left", "right"], float | None]
    # The clock that kept the file's time (`timebase.SessionClock.source`),
    # added within version 3: a description recorded before it was timed by
    # the sync box, the only clock there was. `lab` since part 4a (amendment
    # 24), added within version 3.
    clock: Literal["syncbox", "nidq", "lab"] = "syncbox"


class DatasetChecksum(_Frozen):
    dataset_path: str
    dtype: str
    shape: str
    sha256: str
    paired_with: str


class Checksums(_Frozen):
    algorithm: Literal["sha256"]
    datasets: list[DatasetChecksum]


class ProbeTarget(_Frozen):
    """The insertion's aim, as wl.works reported it."""

    area: str
    atlas: str
    atlas_level: int


class ProbeAssignment(_Frozen):
    """The latest area wl.works had assigned the insertion when the file was
    built. A later one does not rewrite the file."""

    area: str
    source: Literal["histology", "functional_mapping", "waveform_depth", "structural_imaging", "at_rig", "other"]
    asserted_at: datetime.datetime


class ProbeInfo(_Frozen):
    """One probe in the file: the serial and type from the recording (or
    from wl.works' report when no recording names it), its insertion from
    the report, the active sites the file holds, and both areas. `area_from`
    says which one the file's area label came from."""

    serial: str
    probe_type: str | None
    insertion_number: int | None
    trajectory_id: str | None
    n_electrodes: int
    target: ProbeTarget | None
    assignment: ProbeAssignment | None
    area_from: Literal["assignment", "target", "unknown"]
    # The runs this probe's sort covers, as the request stated them (design
    # spec `2026-10-01-session-listing-and-run-requests-design.md` section 3.1);
    # in a derivative, all of its runs (amendment 25).
    sorted_runs: list[int] = []


class DemoInfo(_Frozen):
    """What stood in for the eye in a wl-xcon demo, the noise added to each of
    its samples in degrees, and whether the light sensors' housings were
    stand-ins; each null where not recorded."""

    gaze: str | None
    noise_deg: float | None
    stand_in_housings: bool | None


class NwbDescription(_Frozen):
    schema_version: Literal[3] = SCHEMA_VERSION
    identity: Identity
    subject: SubjectInfo
    data_types: DataTypes
    # Every probe the file holds; empty in version 1. Areas are per
    # insertion: nothing yet produces a per-channel one.
    probes: list[ProbeInfo] = []
    runs: list[Run]
    quality: Quality
    # Empty in version 1; piece 3 adds the processing summary (for example
    # the number of single units, and whether any narrow-waveform units).
    processing: dict[str, Any] = {}
    # Why any trial's condition or settings are unknown, then which trials the
    # recording strobed and the file does not hold (a repeated number, one too
    # large to store), then what the file could not place or join about a
    # probe, then, under the NI with a sync box that recorded part of the
    # session, its covered span and the stretches and files it left out.
    notes: list[str]
    checksums: Checksums
    # What wl-xcon's record says the session was (design spec
    # `2026-10-14-session-kind-and-warnings-design.md` section 5), added within
    # version 3: null, null and empty for a session wl-xcon did not run.
    session_kind: Literal["training", "piloting", "recording"] | None = None
    calibration: RigCalibration | None = None
    accepted_warnings: list[AcceptedWarning] = []
    # A demo: someone testing the chain end to end, a mouse standing in for
    # the eye; never an animal's data. Null for a session that is not one, and
    # absent from a description written before 2026-12-05 (design spec
    # `2026-12-05-demo-marking-design.md` goal 5), added within version 3.
    demo: DemoInfo | None = None
    # How many training records the file holds (design spec
    # `2026-10-18-training-records-and-backup-clock-design.md` section 3.2),
    # added within version 3: null for a session wl-xcon did not run.
    training_records: TrainingRecords | None = None
