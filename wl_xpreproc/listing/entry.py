"""One landed session's entry in `GET /sessions` (design spec
`2026-10-01-session-listing-and-run-requests-design.md` sections 2.2 and 2.4).

**Gathered, then built.** `gather_all` reads the database into plain rows,
each table once for every session asked for; `build_entry` turns one
session's rows into its entry, with no database, so every flag is tested on
rows made by hand. The listing stage and `GET /sessions` both build entries
this way, and `session_entry` is the two for one session, so they cannot
disagree.

**A block belongs to the run its start lies in**, and a segment to every run
it overlaps: runs and segments do not align, since a bank change needs a
SpikeGLX restart and a run need not stop for one. A block's start and a
run's are both doubles, as measured (`core.BlockTime`, `core.Run`), compared
by `events/runs.py::starts_inside`, as the NWB builder compares them.

**What ends before it starts is left out, and flagged** (design spec
`2026-11-24-wl-works-requests-design.md` section 4.5): one such run, block or
file would fail `SessionEntry`'s validation, and the page with it, for every
session on it. `listing/order.py` holds the rule, and names what it leaves out
for the NWB build too.
"""

from __future__ import annotations

import collections
import dataclasses
import datetime
from pathlib import Path

from wl_xpreproc.events.rigrecords import acts, change_fields
from wl_xpreproc.events.runs import starts_inside
from wl_xpreproc.listing import order

from wl_xpreproc.contracts.protocol import SessionEntry
from wl_xpreproc.montage.stored import StoredMontages, read_stored


# A listed run's paradigm and config (the paradigms piece), as `core.RunConfig`
# holds them: text as stored, the rest JSON text parsed.
_PARADIGM_TEXT = ("task_file", "paradigm_home", "config", "config_version")
_PARADIGM_JSON = ("paradigm_also_in", "config_settings", "config_changed_at_start", "config_changed_at_end",
                  "paradigm_versions", "part_versions")


def _paradigm(row: dict | None) -> dict:
    """A run's paradigm fields from its `core.RunConfig` row; every one null
    for a run without a row, the old form, so "not recorded" is never filled
    in (design spec `2026-12-03-paradigms-design.md` goal 6)."""
    import json

    if row is None:
        return dict.fromkeys((*_PARADIGM_TEXT, *_PARADIGM_JSON))
    return {**{name: row[name] for name in _PARADIGM_TEXT},
            **{name: None if row[name] is None else json.loads(row[name]) for name in _PARADIGM_JSON}}


@dataclasses.dataclass(frozen=True)
class SessionFacts:
    """Everything an entry is built from, as the tables hold it."""

    subject: str
    session_datetime: datetime.datetime
    session_name: str
    tier: str | None
    rejected: list[dict]  # {system, file_path, reason}
    runs: list[dict]  # core.Run rows
    records: dict[int, dict]  # run_number -> core.RunRecord row
    blocks: list[dict]  # core.measured_blocks rows: block_id, start_s, stop_s
    block_attributes: dict[int, dict[str, str]]  # block_id -> {attribute_name: attribute_value}
    trial_counts: dict[int, int]  # block_id -> trials stored in it
    segments: list[dict]  # SpikeGLX core.Segment rows
    census: list[dict]  # ephys.ProbeCensus.Probe rows
    electrodes: dict[tuple[str, str], list[int]]  # (electrode_config_hash, probe_type) -> sorted electrodes
    strobed_runs: list[int]  # every RUN_START's run number, one per occurrence
    strobed_blocks: list[int]  # every BLOCK_START's block number, one per occurrence
    censused: frozenset[str]  # the segments the probe census has read
    rig_problems: list[str]  # what reading the rig's record could not use (core.RunRecordProblem)
    # What wl-xcon's record says the session was (design spec
    # `2026-10-14-session-kind-and-warnings-design.md` section 4).
    rig_session: dict | None  # its core.SessionRecord row; None when wl-xcon did not run it
    run_calibrations: dict[int, str]  # run_number -> core.RunCalibration's calibration_id
    warnings: list[dict]  # its core.AcceptedWarning rows, by warning_number
    # How many of wl-xcon's training records it has, and the clock that kept
    # its time (design spec `2026-10-18-training-records-and-backup-clock-design.md`
    # section 3.4).
    parameter_changes: int  # a person's acts on a setting among its core.ParameterChange rows
    control_kinds: dict[str, int]  # control kind -> its core.RigControl rows, whoever sent them
    system_pauses: int  # of its `pause` rows, those the rig itself sent (by_kind "system")
    clock: str | None  # timebase.SessionClock's source; None until chosen
    # The wall-clock time of t = 0: its timebase.ClockReference row's reference_time and
    # reference_source; None until stored.
    reference: dict | None
    # What the montage stage stored for the session; None until it has passed it. `electrodes` also holds each
    # stored group's (electrode_config_hash, probe_type).
    montages: StoredMontages | None = None
    # The session's `request.PositionSet.PositionReopen` rows, by positions_seq: {positions_seq, reason, received_at}.
    reopens: list[dict] = ()
    # run_number -> its core.RunConfig row, for a run whose start row carried `task_file` (the paradigms piece).
    run_configs: dict[int, dict] = dataclasses.field(default_factory=dict)
    # Its core.SessionDemo row; None for a session that is not a demo (the demo marking).
    demo: dict | None = None


def _repeats(numbers: list[int]) -> list[tuple[int, int]]:
    return sorted((number, count) for number, count in collections.Counter(numbers).items() if count > 1)


def _flag(code: str, message: str, run_number: int | None = None, block_number: int | None = None,
          segment_id: str | None = None) -> dict:
    return {"code": code, "message": message, "run_number": run_number, "block_number": block_number,
            "segment_id": segment_id}


def build_entry(facts: SessionFacts) -> dict:
    """The entry, validated against `SessionEntry`, as JSON-ready data."""
    flags = []
    if not facts.runs:
        flags.append(_flag("waiting_for_run_markers",
                           "the recording has no measured run: waiting for the rig's run markers"))
    for number, count in _repeats(facts.strobed_runs):
        flags.append(_flag("repeated_run_number",
                           f"run number {number} appears {count} times in the recording; only the first is listed, "
                           "and the restarted runs wait for wl-xcon's XC-026", run_number=number))
    for number, count in _repeats(facts.strobed_blocks):
        flags.append(_flag("repeated_block_number",
                           f"block number {number} appears {count} times in the recording; only the first is "
                           "listed", block_number=number))
    for problem in facts.rig_problems:
        flags.append(_flag("rig_record_problem", f"the rig's record: {problem}"))

    # What ends before it starts is left out, before any listed item is built.
    # A dropped run's blocks are not dropped with it: none starts inside it
    # (`starts_inside` needs start <= t <= stop), so each is outside the runs.
    def reversed_segment(segment):
        return order.ends_before_start(segment["start_s"], segment["end_s"])

    def reversed_run(run):
        return order.ends_before_start(run["run_start_time"], run["run_stop_time"])

    def reversed_block(block):
        return order.ends_before_start(block["start_s"], block["stop_s"])

    ordered_runs = [run for run in sorted(facts.runs, key=lambda run: run["run_number"]) if not reversed_run(run)]
    for segment in sorted(facts.segments, key=lambda segment: segment["start_s"]):
        if reversed_segment(segment):
            flags.append(_flag("ends_before_start", order.segment_message(
                segment["segment_id"], segment["start_s"], segment["end_s"], where="listing"),
                segment_id=segment["segment_id"]))
    for run in sorted(facts.runs, key=lambda run: run["run_number"]):
        if reversed_run(run):
            flags.append(_flag("ends_before_start", order.run_message(
                run["run_number"], run["run_start_time"], run["run_stop_time"], where="listing"),
                run_number=run["run_number"]))
    for block in sorted(facts.blocks, key=lambda block: block["start_s"]):
        if reversed_block(block):
            run_number = next((run["run_number"] for run in ordered_runs
                               if starts_inside(block["start_s"], run["run_start_time"], run["run_stop_time"])), None)
            flags.append(_flag("ends_before_start", order.block_message(
                block["block_id"], run_number, float(block["start_s"]), float(block["stop_s"]), where="listing"),
                run_number=run_number, block_number=block["block_id"]))

    probes_of = collections.defaultdict(list)
    for part in sorted(facts.census, key=lambda part: (part["segment_id"], part["stream"])):
        config = (part["electrode_config_hash"], part["probe_type"])
        electrodes = facts.electrodes.get(config) if part["electrode_config_hash"] else None
        probes_of[part["segment_id"]].append({
            "stream": part["stream"], "serial": part["probe_serial"], "part_number": part["part_number"],
            "probe_type": part["probe_type"], "electrode_config_hash": part["electrode_config_hash"],
            "n_electrodes": None if electrodes is None else len(electrodes), "electrodes": electrodes,
            "imro_table": part["imro_table"], "problem": part["problem"],
        })
    segments = [
        {"segment_id": segment["segment_id"], "start_s": segment["start_s"], "end_s": segment["end_s"],
         "probes": probes_of[segment["segment_id"]] if segment["segment_id"] in facts.censused else None}
        for segment in sorted(facts.segments, key=lambda segment: segment["start_s"])
        if not reversed_segment(segment)
    ]

    runs, in_a_run = [], set()
    for run in ordered_runs:
        start, stop = run["run_start_time"], run["run_stop_time"]
        record = facts.records.get(run["run_number"], {})
        spanned = [segment for segment in segments if segment["start_s"] < stop and segment["end_s"] > start]
        inside = sorted((block for block in facts.blocks if starts_inside(block["start_s"], start, stop)),
                        key=lambda block: block["start_s"])
        # Numbered without the blocks left out, as the file's `_blocks` counts
        # only the blocks it holds.
        blocks = [block for block in inside if not reversed_block(block)]
        listed_blocks = []
        in_a_run.update(block["block_id"] for block in inside)
        for in_run, block in enumerate(blocks, start=1):
            attributes = facts.block_attributes.get(block["block_id"], {})
            listed_blocks.append({
                "block_number": block["block_id"], "block_in_run": in_run,
                "block_type": attributes.get("block_type"),
                "start_s": float(block["start_s"]), "end_s": float(block["stop_s"]),
                "closed": None if "closed" not in attributes else attributes["closed"] == "1",
                "n_trials": facts.trial_counts.get(block["block_id"], 0),
            })
        runs.append({
            "run_number": run["run_number"], "task_code": run["task_type"], "task": record.get("task"),
            "task_hash": record.get("task_hash"), "start_s": start, "end_s": stop, "closed": bool(run["closed"]),
            "stopped_because": record.get("stopped_because"), "stop_kind": record.get("stop_kind"),
            "calibration": facts.run_calibrations.get(run["run_number"]),
            "segments": [segment["segment_id"] for segment in spanned], "blocks": listed_blocks,
            **_paradigm(facts.run_configs.get(run["run_number"])),
        })
        # A run whose blocks were all left out did not stop before its first
        # trial: its blocks' flags say what happened instead.
        if not inside:
            flags.append(_flag("run_without_block",
                               f"run {run['run_number']} recorded no block: it stopped before its first trial",
                               run_number=run["run_number"]))
        maps = collections.defaultdict(set)
        for segment in spanned:
            for probe in segment["probes"] or ():
                if probe["serial"] and probe["electrode_config_hash"]:
                    maps[probe["serial"]].add(probe["electrode_config_hash"])
        for serial in sorted(serial for serial, found in maps.items() if len(found) > 1):
            flags.append(_flag("bank_change_in_run",
                               f"run {run['run_number']} spans segments where probe {serial} records two site "
                               "maps: a bank changed inside the run", run_number=run["run_number"]))
        if record.get("task") is None:
            flags.append(_flag("task_unknown", f"run {run['run_number']} has no recorded task",
                               run_number=run["run_number"]))
        for block in listed_blocks:
            if block["block_type"] is None:
                flags.append(_flag("block_type_unknown", f"block {block['block_number']} has no recorded block type",
                                   run_number=run["run_number"], block_number=block["block_number"]))

    # A block in no run, when the session has runs: its run's RUN_START was
    # lost, or it was strobed outside a run. With no runs at all the session
    # is already waiting for its run markers, and every block is outside one.
    if facts.runs:
        for block in sorted(facts.blocks, key=lambda block: block["start_s"]):
            if block["block_id"] not in in_a_run and not reversed_block(block):
                flags.append(_flag("block_outside_runs",
                                   f"block {block['block_id']} lies in no measured run: its run's RUN_START was "
                                   "lost, or it was strobed outside a run", block_number=block["block_id"]))

    stored = facts.montages
    # While the positions are reopened and not placed again, the flags an earlier pass stored describe positions
    # that have since been replaced: they are not listed (reopen plan, Task 4's ruling).
    if stored is not None and stored.status != "reopening":
        flags.extend(dict(flag) for flag in stored.flags)

    entry = {
        "subject": facts.subject, "session_datetime": facts.session_datetime, "session_name": facts.session_name,
        "tier": facts.tier, "rejected_segments": sorted(facts.rejected, key=lambda row: (row["system"],
                                                                                          row["file_path"])),
        "runs": runs, "segments": segments,
        "probes": sorted({part["probe_serial"] for part in facts.census if part["probe_serial"]}),
        "flags": flags,
        "clock": facts.clock,
        "t0_datetime": None if facts.reference is None else facts.reference["reference_time"],
        "t0_source": None if facts.reference is None else facts.reference["reference_source"],
        **_rig_session(facts),
        "demo": None if facts.demo is None else {
            "gaze": facts.demo["gaze"], "noise_deg": facts.demo["noise_deg"],
            "stand_in_housings": None if facts.demo["stand_in_housings"] is None
            else bool(facts.demo["stand_in_housings"])},
        **_montages(facts, ordered_runs),
    }
    return SessionEntry.model_validate(entry).model_dump(mode="json")


def _montages(facts: SessionFacts, ordered_runs: list[dict]) -> dict:
    """The stored derivation's seq and status, and at `placed` or `not_needed` its montages and shared groups
    (plan decision D13). A montage's runs are the orderly runs whose start lies in `[start_s, end_s)`; a group's
    electrodes are its configuration's, null where it has none (D10)."""
    stored = facts.montages
    reopens = [{"positions_seq": int(row["positions_seq"]), "reason": row["reason"], "at": row["received_at"]}
               for row in sorted(facts.reopens, key=lambda row: int(row["positions_seq"]))]
    if stored is None:
        return {"positions_status": "waiting", "positions_seq": None, "montages": None, "shared_groups": None,
                "retired_montages": [], "retired_groups": [], "reopens": reopens}
    listed = {"positions_status": stored.status, "positions_seq": stored.positions_seq, "montages": None,
              "shared_groups": None, "reopens": reopens,
              "retired_montages": [{"montage_id": row["montage_id"], "positions_seq": row["positions_seq"],
                                    "activation_ids": list(row["activation_ids"])}
                                   for row in stored.retired_montages],
              "retired_groups": [{"group_id": row["group_id"], "positions_seq": row["positions_seq"],
                                  "activation_ids": list(row["activation_ids"])}
                                 for row in stored.retired_groups]}
    if stored.status not in ("placed", "not_needed"):
        return listed
    listed["montages"] = [{
        "montage_id": montage["montage_id"], "start_s": montage["start_s"], "end_s": montage["end_s"],
        "run_numbers": [run["run_number"] for run in ordered_runs
                        if montage["start_s"] <= run["run_start_time"] < montage["end_s"]],
        "probes": [{"serial": probe["serial"], "insertion_number": probe["insertion_number"],
                    "electrode_config_hash": probe["electrode_config_hash"],
                    "sortable_runs": list(probe["sortable_runs"])} for probe in montage["probes"]],
    } for montage in stored.montages]
    shared = []
    for group in stored.groups:
        electrodes = (facts.electrodes.get((group["electrode_config_hash"], group["probe_type"]))
                      if group["electrode_config_hash"] else None)
        shared.append({
            "group_id": group["group_id"], "serial": group["serial"], "insertion_number": group["insertion_number"],
            "montage_ids": list(group["montage_ids"]), "n_electrodes": group["n_electrodes"],
            "electrodes": None if electrodes is None else list(electrodes),
            "sortable_runs": list(group["sortable_runs"]),
        })
    listed["shared_groups"] = shared
    return listed


_CALIBRATION_COLUMNS = ("calibration_id", "calibration_standard", "calibration_measured_on")


def _rig_session(facts: SessionFacts) -> dict:
    """The session's kind, calibration and accepted warnings, as wl-xcon's
    record gives them. Who accepted a warning is listed by name and wl.works
    account, never by the token's id or its issuer (design spec
    `2026-10-14-session-kind-and-warnings-design.md` section 0, decision 3).
    And how many training records it has, never the rows (design spec
    `2026-10-18-training-records-and-backup-clock-design.md` section 0,
    decision 7)."""
    row = facts.rig_session or {}
    recorded = any(row.get(column) is not None for column in _CALIBRATION_COLUMNS)
    return {
        "session_kind": row.get("session_kind"),
        "calibration": None if not recorded else {
            "id": row["calibration_id"],
            "standard": None if row["calibration_standard"] is None else bool(row["calibration_standard"]),
            "measured_on": row["calibration_measured_on"],
        },
        "accepted_warnings": [{
            "code": warning["code"], "detail": warning["detail"],
            "accepted_in": [kind for kind in (warning["accepted_in"] or "").split(",") if kind],
            "how": warning["how"], "run_number": warning["run_number"], "at_local": warning["at_local"],
            "by": None if warning["by_kind"] is None and warning["by_name"] is None else {
                "kind": warning["by_kind"], "name": warning["by_name"], "account": warning["by_account"]},
        } for warning in sorted(facts.warnings, key=lambda warning: warning["warning_number"])],
        "training_records": None if facts.rig_session is None else {
            "parameter_changes": facts.parameter_changes, "pauses": facts.control_kinds.get("pause", 0) - facts.system_pauses,
            "system_pauses": facts.system_pauses,
            "manual_rewards": facts.control_kinds.get("reward", 0)},
    }


def _session(row: dict) -> tuple[str, datetime.datetime]:
    return row["subject"], row["session_datetime"]


def _by_session(rows) -> collections.defaultdict:
    grouped = collections.defaultdict(list)
    for row in rows:
        grouped[_session(row)].append(row)
    return grouped


def gather_all(keys: list[dict]) -> dict[tuple[str, datetime.datetime], SessionFacts]:
    """The facts of each of `keys`' sessions that has landed, by `(subject,
    session_datetime)`, read from the database. Each table is read once for
    all of them: every daemon pass builds every listed session's entry, and
    reading each table once per session grew with the lab (the listing's
    M9)."""
    import datajoint as dj

    from wl_xpreproc.schema import core, ephys, ingest, pipeline, request, timebase

    keys = [{name: key[name] for name in ("subject", "session_datetime")} for key in keys]
    if not keys:
        return {}
    tiers = {_session(row): row["tier"] for row in (timebase.TimingProvenance & keys).proj("tier").to_dicts()}
    attributes = collections.defaultdict(lambda: collections.defaultdict(dict))
    for row in (pipeline.trial.Block.Attribute & keys).to_dicts():
        attributes[_session(row)][row["block_id"]][row["attribute_name"]] = row["attribute_value"]
    census = _by_session((ephys.ProbeCensus.Probe & keys).to_dicts())
    stored = read_stored(keys)
    configs = sorted({(part["electrode_config_hash"], part["probe_type"])
                      for parts in census.values() for part in parts if part["electrode_config_hash"]}
                     | {(group["electrode_config_hash"], group["probe_type"])
                        for found in stored.values() for group in found.groups if group["electrode_config_hash"]})
    electrodes = collections.defaultdict(list)
    if configs:
        restriction = [{"electrode_config_hash": config_hash, "probe_type": probe_type}
                       for config_hash, probe_type in configs]
        for row in (ephys.ElectrodeConfig.Electrode & restriction).to_dicts():
            electrodes[(row["electrode_config_hash"], row["probe_type"])].append(int(row["electrode"]))

    def strobed(event_type: str, name: str) -> collections.defaultdict:
        rows = pipeline.event.Event.Attribute & keys & {"event_type": event_type, "attribute_name": name}
        numbers = collections.defaultdict(list)
        for row in rows.proj("attribute_value").to_dicts():
            numbers[_session(row)].append(int(row["attribute_value"]))
        return numbers

    # Only the blocks a trial is stored in: `aggr` otherwise keeps every block
    # through a LEFT JOIN, and `count(*)` counts its one unmatched row (the
    # M9 review's C1). A block with none is listed with 0.
    trials = collections.defaultdict(dict)
    for row in (pipeline.trial.Block & keys).aggr(pipeline.trial.BlockTrial, n_trials="count(*)",
                                                  exclude_nonmatching=True).to_dicts():
        trials[_session(row)][int(row["block_id"])] = int(row["n_trials"])
    rejected = _by_session((core.RejectedSegment & keys).to_dicts())
    runs = _by_session((core.Run & keys).to_dicts())
    records = _by_session((core.RunRecord & keys).to_dicts())
    run_configs = _by_session((core.RunConfig & keys).to_dicts())
    demos = {_session(row): row for row in (core.SessionDemo & keys).to_dicts()}
    blocks = _by_session(core.measured_blocks(keys))
    segments = _by_session((core.Segment & keys & {"system": "spikeglx"}).to_dicts())
    strobed_runs, strobed_blocks = strobed("RUN_START", "run_number"), strobed("BLOCK_START", "block_id")
    censused = _by_session((ephys.ProbeCensus & keys).proj().to_dicts())
    rig_problems = _by_session((core.RunRecordProblem & keys).to_dicts(order_by="problem_number"))
    # Its colour model (`calibration_cones`, a blob) is not listed, so not read.
    rig_sessions = {_session(row): row for row in (core.SessionRecord & keys).proj(
        "session_kind", *_CALIBRATION_COLUMNS).to_dicts()}
    run_calibrations = _by_session((core.RunCalibration & keys).to_dicts())
    warnings = _by_session((core.AcceptedWarning & keys).to_dicts(order_by="warning_number"))
    # A person's acts on a setting, read from each row's stored line (design
    # spec `2026-11-07-rig-record-fields-design.md` section 7).
    lines = collections.defaultdict(list)
    for row in (core.ParameterChange & keys).proj("row").to_dicts(order_by="change_line"):
        lines[_session(row)].append(row["row"])
    changes = {session: acts(change_fields(rows)[0]) for session, rows in lines.items()}
    control_kinds = collections.defaultdict(dict)
    for row in dj.U("subject", "session_datetime", "kind").aggr(core.RigControl & keys, n="count(*)").to_dicts():
        control_kinds[_session(row)][row["kind"]] = int(row["n"])
    system_pauses = collections.Counter(
        _session(row) for row in (core.RigControl & keys & {"kind": "pause", "by_kind": "system"}).proj().to_dicts())
    reopens = _by_session((request.PositionSet.PositionReopen & keys).proj("reason", "received_at").to_dicts())
    clocks = {_session(row): row["source"] for row in (timebase.SessionClock & keys).proj("source").to_dicts()}
    references = {_session(row): row for row in (timebase.ClockReference & keys).proj(
        "reference_time", "reference_source").to_dicts()}
    facts = {}
    for ingestion in (ingest.Ingestion & keys).proj("session_dir").to_dicts():
        session = _session(ingestion)
        mine = census.get(session, [])
        facts[session] = SessionFacts(
            subject=session[0],
            session_datetime=session[1],
            session_name=Path(ingestion["session_dir"]).name,
            tier=str(tiers[session]) if session in tiers else None,
            rejected=[{"system": row["system"], "file_path": row["file_path"], "reason": row["reason"]}
                      for row in rejected.get(session, [])],
            runs=runs.get(session, []),
            records={row["run_number"]: row for row in records.get(session, [])},
            run_configs={row["run_number"]: row for row in run_configs.get(session, [])},
            demo=demos.get(session),
            blocks=blocks.get(session, []),
            block_attributes=dict(attributes.get(session, {})),
            trial_counts=trials.get(session, {}),
            segments=segments.get(session, []),
            census=mine,
            electrodes={config: sorted(electrodes[config]) for config in
                        {(part["electrode_config_hash"], part["probe_type"]) for part in mine
                         if part["electrode_config_hash"]}
                        | {(group["electrode_config_hash"], group["probe_type"])
                           for group in (stored[session].groups if session in stored else ())
                           if group["electrode_config_hash"]}},
            strobed_runs=strobed_runs.get(session, []),
            strobed_blocks=strobed_blocks.get(session, []),
            censused=frozenset(str(row["segment_id"]) for row in censused.get(session, [])),
            rig_problems=[row["problem"] for row in rig_problems.get(session, [])],
            rig_session=rig_sessions.get(session),
            run_calibrations={row["run_number"]: row["calibration_id"] for row in run_calibrations.get(session, [])},
            warnings=warnings.get(session, []),
            parameter_changes=changes.get(session, 0),
            control_kinds=dict(control_kinds.get(session, {})),
            system_pauses=system_pauses.get(session, 0),
            clock=clocks.get(session),
            reference=references.get(session),
            montages=stored.get(session),
            reopens=reopens.get(session, []),
        )
    return facts


def gather_facts(session_key: dict) -> SessionFacts:
    """One session's facts, read from the database. The session is found by
    the database, so its key may name its time in any form MySQL compares
    (the M9 review's M1)."""
    found = list(gather_all([session_key]).values())
    if len(found) != 1:
        raise LookupError(f"no landed session {session_key['subject']} at {session_key['session_datetime']}")
    return found[0]


def session_entry(session_key: dict) -> dict:
    """The session's entry as it stands now."""
    return build_entry(gather_facts(session_key))
