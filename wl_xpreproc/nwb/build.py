"""Build one activation's NWB file, and record what was written (design spec
`2026-09-28-nwb-builder-design.md` section 2)."""

from __future__ import annotations

import dataclasses
import datetime
from pathlib import Path

from wl_xpreproc.nwb.checksums import dataset_checksums
from wl_xpreproc.nwb.describe import _commit, describe
from wl_xpreproc.nwb.eye import add_eye_series, add_eye_tables
from wl_xpreproc.nwb.eye_events import add_agreement, add_detections, add_sources
from wl_xpreproc.nwb.gather import Refused, gather, readiness
from wl_xpreproc.nwb.identity import add_file_identity, identity_row
from wl_xpreproc.nwb.intervals import add_blocks, add_conditions, add_runs, add_task_events, add_trials
from wl_xpreproc.nwb.probes import add_probes
from wl_xpreproc.nwb.rig_record import add_rig_record, add_rig_tables
from wl_xpreproc.nwb.session import new_file
from wl_xpreproc.nwb.timebase import add_timebase
from wl_xpreproc.nwb.validate import inspect_file, n_critical
from wl_xpreproc.nwb.write import write_atomically


@dataclasses.dataclass
class BuildResult:
    status: str  # written, invalid or refused
    path: Path | None = None
    reason: str = ""
    n_bytes: int | None = None
    identifier: str = ""
    clock: dict | None = None
    findings: list = dataclasses.field(default_factory=list)
    checksums: list = dataclasses.field(default_factory=list)
    # The file's description (design spec
    # `2026-09-29-nwb-publishing-design.md` section 2); None when refused.
    description: dict | None = None
    built_at: datetime.datetime = dataclasses.field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc))


def nwb_path(nwb_root: Path, subject: str, session_id: str, identifier: str) -> Path:
    """`{nwb_root}/{subject}/{session_id}/{identifier}.nwb` (section 6). The
    subject scopes it, as it scopes the NAS copy
    (`archive/stage.py::nas_root_for_subject`): two animals can share a
    session id (the final review's C1)."""
    return Path(nwb_root) / subject / session_id / f"{identifier}.nwb"


def _recorded_for_another(activation_key: dict, path: Path) -> dict | None:
    """The key of another activation whose recorded file is `path`, if any."""
    from wl_xpreproc.schema import nwb as nwb_schema

    own = {k: activation_key[k] for k in ("subject", "session_datetime", "montage_id", "activation_id")}
    for row in (nwb_schema.NwbFile & {"path": str(path)}).keys():
        if row != own:
            return row
    return None


def build(activation_key: dict, nwb_root: Path) -> BuildResult:
    """Gather, write atomically, checksum and inspect one activation's file.
    A refusal writes nothing."""
    try:
        data = gather(activation_key)
    except Refused as refusal:
        return BuildResult(status="refused", reason=str(refusal))
    nwb = new_file(data.session)
    add_runs(nwb, data.runs, data.systems)
    add_blocks(nwb, data.blocks)
    add_trials(nwb, data.trials, data.systems)
    add_conditions(nwb, data.conditions)
    add_task_events(nwb, data.events)
    # Taken before the file is written: the file's identity record carries it,
    # and the description says the same (design spec
    # `2026-12-08-nwb-reader-design.md` section 4).
    built_at = datetime.datetime.now(datetime.timezone.utc)
    add_file_identity(nwb, identity_row(data, built_at, _commit()))
    add_timebase(nwb, **data.timebase)
    add_probes(nwb, data.probes)
    if data.rig_record is not None:
        add_rig_record(nwb, data.rig_record)
    add_rig_tables(nwb, data.rig_tables)
    if data.eye is not None:
        add_eye_series(nwb, data.eye["times"], data.eye["gaze"], data.eye["pupil"])
        add_eye_tables(nwb, data.eye["calibration"], data.eye["validity"], data.eye["repairs"])
        add_detections(nwb, data.eye["detections"])
        add_sources(nwb, data.eye["sources"])
        add_agreement(nwb, data.eye["agreement"])
    path = nwb_path(nwb_root, data.session["subject"]["subject_id"], data.session["session_id"],
                    data.session["identifier"])
    other = _recorded_for_another(activation_key, path)
    if other is not None:
        # Never replace another activation's recorded file (the final
        # review's C1, second line): one subject's two rigs can number the
        # same day's sessions alike.
        return BuildResult(status="refused", reason=f"{path} is already recorded for {other}")
    write_atomically(nwb, path)
    findings = inspect_file(path)
    status = "invalid" if n_critical(findings) else "written"
    checksums = dataset_checksums(path)
    return BuildResult(
        status=status,
        path=path,
        n_bytes=path.stat().st_size,
        identifier=data.session["identifier"],
        clock=data.session["clock"],
        findings=findings,
        checksums=checksums,
        description=describe(data, status=status, n_critical=n_critical(findings), checksums=checksums,
                             built_at=built_at),
        built_at=built_at,
    )


def record(activation_key: dict, result: BuildResult) -> None:
    """One `NwbFile` row and its `Dataset` rows, in one transaction."""
    import datajoint as dj

    from wl_xpreproc.schema import nwb as nwb_schema

    key = {k: activation_key[k] for k in ("subject", "session_datetime", "montage_id", "activation_id")}
    clock = result.clock or {}
    row = {
        **key,
        "status": result.status,
        "path": str(result.path or ""),
        "n_bytes": result.n_bytes,
        "built_at": result.built_at.astimezone(datetime.timezone.utc).replace(tzinfo=None),
        "nwb_identifier": result.identifier,
        "reference_time": clock["reference_time"].astimezone(datetime.timezone.utc).replace(tzinfo=None) if clock else None,
        "reference_source": clock.get("source"),
        "started_at_difference_s": clock.get("started_at_difference_s"),
        "n_critical": None if result.status == "refused" else n_critical(result.findings),
        "inspector_findings": result.findings or None,
        "description": result.description,
        "reason": result.reason,
    }
    connection = dj.conn()
    with connection.transaction:
        nwb_schema.NwbFile.insert1(row)
        nwb_schema.NwbFile.Dataset.insert({**key, **checksum} for checksum in result.checksums)
        # What GET /nwb's cursor sees first (design spec
        # `2026-09-29-nwb-publishing-design.md` section 6).
        nwb_schema.NwbChange.insert1({**key, "kind": "built", "changed_at": row["built_at"]})


def note_superseded() -> int:
    """A `superseded` change, once, for every activation with a row that a
    replacement canonical names, so `GET /nwb`'s cursor carries it (design
    spec `2026-09-30-canonical-lifecycle-design.md` section 4); and one for
    every activation with a row whose montage a positions reopen retired
    (`_note_retired`). Recorded by the daemon, under the NWB lock with every
    other `NwbChange` writer, rather than by the responder when it accepts
    the replacement: a second writer outside the lock could commit a sequence
    number out of order and leave a hole in the cursor. Returns how many it
    recorded."""
    from wl_xpreproc.nwb.publish import record_change
    from wl_xpreproc.schema import nwb as nwb_schema
    from wl_xpreproc.schema import request

    named = [{"subject": row["subject"], "session_datetime": row["session_datetime"],
              "montage_id": row["montage_id"], "activation_id": row["supersedes"]}
             for row in (request.Activation & "supersedes IS NOT NULL").to_dicts()]
    keys = []
    if named:
        noted = (nwb_schema.NwbChange & {"kind": "superseded"}).proj(
            "subject", "session_datetime", "montage_id", "activation_id")
        keys = ((nwb_schema.NwbFile & named) - noted).keys()
        for key in keys:
            record_change(key, "superseded")
    return len(keys) + _note_retired()


def _note_retired() -> int:
    """A `superseded` change for every activation with a row whose montage is
    retired (`core.RetiredMontage`), unless it already has one at or after
    the montage's `retired_at` (reopen-positions spec 2026-11-28 section 4.3;
    plan decision D13). A file a replacement superseded before the reopen
    gets a second change, so the cursor carries the correction's mark too.
    A retired group's `SharedActivation`s have no file, so nothing to note."""
    from wl_xpreproc.nwb.publish import record_change
    from wl_xpreproc.schema import core
    from wl_xpreproc.schema import nwb as nwb_schema

    def montage(row: dict) -> tuple:
        return row["subject"], row["session_datetime"], row["montage_id"]

    def activation(row: dict) -> tuple:
        return (*montage(row), row["activation_id"])

    retired = core.RetiredMontage.proj("retired_at")
    retired_at = {montage(row): row["retired_at"] for row in retired.to_dicts()}
    if not retired_at:
        return 0
    latest: dict[tuple, datetime.datetime] = {}
    for row in (nwb_schema.NwbChange & {"kind": "superseded"} & retired.proj()).proj(
            "subject", "session_datetime", "montage_id", "activation_id", "changed_at").to_dicts():
        latest[activation(row)] = max(latest.get(activation(row), row["changed_at"]), row["changed_at"])
    keys = [key for key in (nwb_schema.NwbFile & retired.proj()).keys()
            if activation(key) not in latest or latest[activation(key)] < retired_at[montage(key)]]
    for key in keys:
        record_change(key, "superseded")
    return len(keys)


def resolved_invalid() -> list[dict]:
    """Every `invalid` activation whose subject's details differ from those
    its file was built with -- the date of birth arrived, say (design spec
    `2026-09-30-canonical-lifecycle-design.md` section 5). Compared by value:
    `responder/jobs.py::_record_subject_details` keeps no timestamp. A
    rebuild that is still invalid now matches, so it is not rebuilt again
    until the details change once more."""
    from wl_xpreproc.nwb.gather import described_subject
    from wl_xpreproc.schema import nwb as nwb_schema

    resolved, subjects = [], {}
    for row in (nwb_schema.NwbFile & {"status": "invalid"}).proj("description").to_dicts():
        # Once per subject per pass, not once per file (the 2b final
        # review's M5): every real file is invalid until wl.works sends
        # subject details.
        if row["subject"] not in subjects:
            subjects[row["subject"]] = described_subject(row["subject"])
        now = subjects[row["subject"]]
        built_with = (row["description"] or {}).get("subject") or {}
        if {field: built_with.get(field) for field in now} != now:
            resolved.append({k: row[k] for k in ("subject", "session_datetime", "montage_id", "activation_id")})
    return resolved


def _discard(key: dict) -> None:
    """An `invalid` activation's row and scratch file, so the stage rebuilds
    it. Never published (publishing takes only `written`), so no one has
    annotated it."""
    from wl_xpreproc.schema import nwb as nwb_schema

    path = (nwb_schema.NwbFile & key).fetch1("path")
    (nwb_schema.NwbFile & key).delete(prompt=False)
    if path:
        Path(path).unlink(missing_ok=True)


def run_stage(nwb_root: Path, freed: list[dict] | None = None) -> tuple[int, list[str]]:
    """The daemon's `_nwb_stage`: every activation without an `NwbFile` row,
    skipping freed sessions, superseded activations (a replacement arrived
    before this one was built: design spec
    `2026-09-30-canonical-lifecycle-design.md` section 4), activations of a
    montage a positions reopen retired (`request.retired_by`: never built,
    reopen-positions spec 2026-11-28 section 4.3) and, without
    recording anything, those whose inputs are not all computed yet
    (`gather.readiness`). Returns
    `(activations recorded, per-activation failures)`, the archive stage's
    shape."""
    from wl_xpreproc.schema import nwb as nwb_schema
    from wl_xpreproc.schema import request

    freed = freed or []
    recorded, errors = 0, []
    try:
        note_superseded()
    except Exception as exc:  # the builds below must still run
        errors.append(f"NwbChange superseded: {exc}")
    # Only what this same pass rebuilds is discarded (the final review's I1):
    # a superseded activation "stays as it is" (spec section 4), a freed
    # session cannot be built, and one not ready would vanish from GET /nwb
    # until it is. Each is kept, invalid and listed, for a later pass.
    try:
        resolved = resolved_invalid()
    except Exception as exc:  # the builds below must still run
        resolved, errors = [], [*errors, f"NwbFile invalid: {exc}"]
    for key in resolved:
        try:
            if ({"subject": key["subject"], "session_datetime": key["session_datetime"]} in freed
                    or request.is_superseded(key) or request.retired_by(key) is not None
                    or readiness(key) is not None):
                continue
            _discard(key)
        except Exception as exc:  # one file must not stop the others
            errors.append(f"NwbFile invalid {key}: {exc}")
    for key in (request.Activation - nwb_schema.NwbFile.proj()).keys():
        if {"subject": key["subject"], "session_datetime": key["session_datetime"]} in freed:
            # Accepted after its session was reclaimed -- a replacement a
            # researcher asked for weeks later, say -- and never built until
            # someone rehydrates it: each pass says so (the 2b final
            # review's M9).
            if not request.is_superseded(key) and request.retired_by(key) is None:
                errors.append(f"NwbFile {key}: its session's scratch was reclaimed; rehydrate it "
                              "(wlxpp rehydrate) to build this activation")
            continue
        try:
            if request.is_superseded(key) or request.retired_by(key) is not None or readiness(key) is not None:
                continue
            record(key, build(key, nwb_root))
            recorded += 1
        except Exception as exc:  # one bad activation must not take down the run
            errors.append(f"NwbFile {key}: {exc}")
    return recorded, errors
