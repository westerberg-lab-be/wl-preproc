# wl_xpreproc/schema/events.py
"""Population of the adopted event and trial tables. Declares no table of its own.

**This module adds no `@schema` class**, and that is a finding rather than an
omission: every table Phase 1c-5 fills already exists. `BehaviorRecording`,
`EventType`, `Event`, `Trial`, `TrialType`, `Block` and `BlockTrial` come from
element-event; `TrialCoverage` was declared in 1c-1 and converted to `Computed`
in 1c-4 specifically so this phase would not have to migrate it.

**element-event's Imported tables are filled by direct insert, not by
`populate()`.** `Event.make()` raises `NotImplementedError("For `insert`, use
`allow_direct_insert=True`")` -- checked against the installed package. So this
module inserts, and nothing here defines a `make()` for them.

**`populate_session` builds the canonical trial list from the sync box (the
Pi) alone.** Design spec 2026-08-23-phase-1c5-events-design.md section 7 names
`event_code_agreement` -- the Pi-versus-NI comparison -- as a TIER input fed to
`TimingProvenance` by `events/agreement.py`, wired in by Task 9, not built here.
The sync box is the one system guaranteed present at every session
(`SessionRecipe._coherent`: "syncbox is present at every session") and its own
clock IS session time (spec section 4.5, and section 3's whole argument for
`BehaviorRecording` being one-per-session), so it is also the only system this
module needs in order to decode a complete, correctly-timed trial/block list on
its own, with no dependency on `core.Segment` / `timebase.SystemTimebase`
already having populated for this session.

**That independence fixes WHERE the daemon runs this module, not whether it
runs at all.** `populate_session` is a plain function over
`(key, session_dir)` rather than a `dj.Computed`, so it is not in
`daemon._computed_tables()` -- but it is a daemon stage all the same:
`daemon.run_once` calls it, via `daemon._populate_event_stage()`, FIRST,
ahead of that whole list. First precisely because of the paragraph above --
it needs none of those tables -- while two of them need it:
`coverage.TrialCoverage.key_source` reads `pipeline.trial.Trial`, and
`TimingProvenance.make()` counts that same table for
`trial_count_agreement`. Until 1c-5's fix round this function had no
production caller at all, so `trial.Trial` stayed empty, that count came out
0 against a non-zero task file, and every session in production resolved to
tier D.
"""

from __future__ import annotations

import json
from pathlib import Path

from wl_xpreproc.contracts.events import (
    DecodeError,
    Escape,
    Marker,
    PayloadEvent,
    SimpleEvent,
)
from wl_xpreproc.events.assemble import AssembledBlock, AssembledTrial, assemble
from wl_xpreproc.events.rigrecords import read_rig_records
from wl_xpreproc.events.rigruns import read_rig_runs, task_code_notes
from wl_xpreproc.events.rigsession import read_rig_session
from wl_xpreproc.events.rigtiming import code_times, run_instants, time_records
from wl_xpreproc.events.rigtrials import read_rig_trials
from wl_xpreproc.schema import DEFAULT_PREFIX, core, pipeline
from wl_xpreproc.timebase.clock import clock_for


def activate(prefix: str = DEFAULT_PREFIX) -> None:
    """Ensure the tables this module fills are bound. Idempotent.

    No `schema.activate` of its own -- there is no schema to activate, because
    this module declares no table. `timebase` is among them: the stage reads
    the session's codes through its clock, which records `timebase.SessionClock`
    on first ask (design spec
    `2026-10-18-training-records-and-backup-clock-design.md` amendment 3).
    Until part 1 of that design this bound `pipeline` and `core` only, and a
    process that activated this module alone failed at the clock.
    """
    from wl_xpreproc.schema import timebase

    pipeline.activate(prefix=prefix)
    core.activate(prefix=prefix)
    timebase.activate(prefix=prefix)


def sync_event_types() -> None:
    """Project `contracts.events.Marker` into element-event's `EventType`.

    A projection rather than a hand-written list: the contract is frozen (spec
    section 3.5 item 4), so a marker added there must appear here without
    anyone remembering to. The hand-listed alternative is the shape this
    repository has missed three times.
    """
    pipeline.event.EventType.insert(
        [{"event_type": marker.name, "event_type_description": ""} for marker in Marker],
        skip_duplicates=True,
    )


def _ensure_event_type(event_type: str) -> None:
    """Make sure `event_type` exists in `EventType` before an `Event` row cites
    it, for a name `sync_event_types()` does not cover: an `Escape` payload's
    name, or a task-specific code outside the frozen `Marker` set (see
    `populate_session`).

    `test_event_types_are_projected_from_the_frozen_marker_enum` asserts a
    SUBSET (`<=`), by construction, of exactly the Marker names -- not
    equality -- precisely so this function's supplementary entries can coexist
    with `sync_event_types()` rather than contradict it.
    """
    pipeline.event.EventType.insert1(
        {"event_type": event_type, "event_type_description": ""}, skip_duplicates=True
    )


def _u32(words: tuple[int, ...]) -> int:
    """Two 16-bit words, high word first.

    Restated rather than imported from `events/assemble.py`'s own `_u32`:
    that name is private to its module, and the convention itself is the
    frozen protocol's (`contracts/events.py`'s `PAYLOAD_WORD_COUNTS` comment:
    "uint32, high word first"), not something free to drift independently
    between the two places it is used.
    """
    return (words[0] << 16) | words[1]


def _containing_block(
    trial: AssembledTrial, blocks: list[AssembledBlock], stream_end_s: float
) -> AssembledBlock | None:
    """Which measured block a trial falls inside, by interval containment.

    `AssembledTrial` carries no `block_id` of its own -- only the task file's
    `TaskTrial` does, and this module does not read the task file: spec
    section 4.1's populated-table list has no place for `condition` /
    `reward_ms`, and cross-checking trial counts against it is
    `events/agreement.py`'s job, fed into tier resolution by Task 9, not this
    module's. So the containing block is recovered from the two assembled
    interval lists directly.

    **A block that never closed ends where the next one starts** (design spec
    `2026-10-01-runs-and-trials-design.md` section 2.3). A run that faults
    sends no BLOCK_END (wl-xcon's rule), and reaching to the end of the
    stream instead made it the first block holding every later trial's start.
    """
    for position, block in enumerate(blocks):
        if block.end_s is not None:
            block_end = block.end_s
        elif position + 1 < len(blocks):
            block_end = blocks[position + 1].start_s
        else:
            block_end = stream_end_s
        if block.start_s <= trial.start_s < block_end:
            return block
    return None


def _trial_stop_time(
    trial: AssembledTrial,
    trial_index: int,
    ordered_trials: list[AssembledTrial],
    containing_block: AssembledBlock | None,
    stream_end_s: float,
) -> float:
    """`trial.end_s`, or the tightest verified bound available when the
    stream never explicitly closed it.

    **`end_s=None` arises from two distinct routes, not one -- fix round 2
    corrects a docstring that named only the first.** The first is a stream
    that ends mid-trial: a genuinely truncated recording (a killed process, a
    full disk), closed by the final, unconditional `close_trial(end_s=None)`
    in `events/assemble.py`, run once after its main loop. The second is a
    **dropped `TRIAL_END` mid-stream**: that same `close_trial(end_s=None)`
    also fires the moment the NEXT `TRIAL_START` arrives, whether or not that
    next trial belongs to the same block -- a dropped marker is exactly the
    lossy case this protocol is designed around (spec section 4.2
    requirement 1), not merely an end-of-recording artifact. `synth/
    timeline.py` now always emits `TRIAL_END` (fix round 1), so NEITHER route
    is reachable against any fixture in this repository today -- but both are
    real operational scenarios for this pipeline, which is why the fallback
    stays rather than being deleted.

    **Fix round 2: the containing block's own end is checked BEFORE the next
    trial's start, not after.** A previous version preferred "next trial's
    start" first, reasoning it was "exact, by synth/timeline.py's own
    construction" -- true only while every trial closed for real, which was
    the very premise fix round 1 removed. For a trial abandoned by a dropped
    `TRIAL_END`, checking "next trial's start" first is wrong exactly when
    the abandoned trial's OWN block closes (`BLOCK_END` received) before any
    later trial starts: `assemble()`'s `BLOCK_END` handling does not close an
    open trial (see that function's own docstring and its handling of
    `Marker.BLOCK_END`), so the abandoned trial stays open until the NEXT
    `TRIAL_START` -- which can belong to a LATER block. The old order would
    then return that later trial's start, overshooting the abandoned trial's
    own, already-known block boundary. Task 9 computes per-trial coverage as
    a fraction of a trial's own duration, so an overshot end silently
    UNDERSTATES every such trial's coverage, and nothing raises: the interval
    is still positive. A verified block boundary is a harder guarantee than a
    same-list index lookup, and checked first, it cannot place a trial's end
    outside its own block. `tests/schema/test_events.py::
    test_an_abandoned_trial_whose_block_closed_prefers_the_block_boundary`
    and `test_an_abandoned_trial_whose_block_never_closed_falls_to_the_next_trial`
    build both shapes through the real codec and `assemble()`, name which
    condition each produces, and are each confirmed to fail against the
    branch order this replaces.

    The order, tightest verified bound first:

    1. The trial's own `end_s`, when `TRIAL_END` (or the final flush) closed
       it for real.
    2. Its containing block's own end, when that block itself closed.
    3. The next trial's own start, when there is one.
    4. The last event time in the whole decoded stream -- the only branch a
       trial truncated with nothing recorded after it can ever reach.

    **Branches 3 and 4 are capped at the containing block's stop, closed or
    not** (design spec `2026-10-01-runs-and-trials-design.md` section 3.3).
    A trial that faults is in a run that faulted, which sent no BLOCK_END, so
    branch 2 does not apply and the next trial is in the next run, after the
    gap between runs. An unclosed block's stop is its last event, so the
    inferred stop stays inside the trial's own run.

    **Fix round 3: branch 1 is exempt from the invariant below, and returns
    before reaching it.** `_containing_block` decides containment by START
    time alone (`block.start_s <= trial.start_s < block_end`), and -- as fix
    round 2 already established -- `assemble()`'s `BLOCK_END` handling does
    not close an open trial. So a trial can legitimately start inside block
    N, have block N close around it, and only afterwards receive its own
    real `TRIAL_END` -- an ordinary behavioural-rig pattern (a block ending
    on a time or trial limit while a trial is still running), not a corrupt
    stream. Branch 1's `stop` is that transmitted value: ground truth from
    the recording, not this function's own inference, so it is accepted as
    authoritative and is not compared against the block boundary at all.
    Round 2's assertion did not distinguish this from the three inferred
    branches, so it would have crashed a real session's entire ingest on
    exactly this ordinary pattern the moment production data contained it
    (`tests/schema/test_events.py::
    test_a_trial_whose_real_end_arrives_after_its_block_closed` builds it and
    confirms both that no exception is raised and that reverting this
    exemption makes the test fail).

    **Invariant, asserted below on the INFERRED branches only (2-4):**
    whenever the containing block has closed, an inferred stop time can
    never exceed it -- the cheap check that turns a repeat of fix round 2's
    class of error from silent into loud, without also refusing branch 1's
    legitimate, transmitted values.
    """
    if trial.end_s is not None:
        # Ground truth from the recording, never this function's own
        # inference -- exempt from the invariant below by construction,
        # returned before that check is even reached. See the docstring's
        # "Fix round 3" paragraph for why this can legitimately fall after
        # the containing block's own end.
        return trial.end_s

    if containing_block is not None and containing_block.end_s is not None:
        stop = containing_block.end_s
    elif trial_index + 1 < len(ordered_trials):
        stop = ordered_trials[trial_index + 1].start_s
    else:
        stop = stream_end_s
    if containing_block is not None:
        stop = min(stop, _block_stop_time(containing_block))

    if containing_block is not None and containing_block.end_s is not None:
        assert stop <= containing_block.end_s, (
            f"trial {trial.trial_id} INFERRED stop time {stop} exceeds its own "
            f"containing block {containing_block.block_id}'s stop time "
            f"{containing_block.end_s} -- an inferred trial stop time can never "
            "exceed its containing block's stop time"
        )
    return stop


def _block_stop_time(block: AssembledBlock) -> float:
    """`block.end_s`, or the block's own last event when `BLOCK_END` never
    arrived: the tightest bound the recording gives (design spec
    `2026-10-01-runs-and-trials-design.md` section 2.3). A block's stop is
    not nullable, so something concrete must be written however the run
    ended.

    *This used to fall back to the last event of the whole stream, reasoning
    that every fixture's blocks closed. A run that faults sends no BLOCK_END,
    and the stream's last event is then in a later run.*
    """
    return block.end_s if block.end_s is not None else block.last_s


# element-event's `trial_id` is a smallint (`trial_id : smallint # trial
# number (1-based indexing)`), and the stream's TRIAL_NUMBER is a uint32.
# MySQL refuses a larger id ("Out of range value for column 'trial_id'",
# 1264, measured 2026-10-01), which failed the whole batch. Such trials are
# left out instead (design spec `2026-10-01-runs-and-trials-design.md`
# section 3.4).
TRIAL_ID_MAX = 32767


# How many problems with the rig's run record are kept per session: a record
# damaged on every line would otherwise flag every line.
_RIG_PROBLEMS_KEPT = 20


def _clip(value: str | None, width: int) -> str | None:
    """A rig-record value cut to its column: a value too long would fail the
    session's whole event stage on every pass. So would a lone UTF-16
    surrogate, which utf8mb4 cannot store: wl-xcon writes ASCII lines, so half
    an emoji arrives as a `\\ud83d` escape, which `json.loads` makes one. It is
    kept as that escape (the training records' final review, I1)."""
    return None if value is None else value.encode("utf-8", "backslashreplace").decode("utf-8")[:width]


def _run_index(value: int | None) -> int | None:
    """wl-xcon's 0-based run, or `None` where it will not fit its column: a
    value that does not would fail the session's whole event stage on every
    pass, as a value too long would."""
    return value if value is not None and 0 <= value <= 65535 else None


def _block_type_rows(session_key: dict, block_trial_rows: list[dict], record) -> list[dict]:
    """Each block's type: the `block` its trials' rig-record lines name, when
    they name one (design spec
    `2026-10-01-session-listing-and-run-requests-design.md` section 2.3).
    Joined by trial number, as conditions are. A block none of whose trials
    has a line, or whose lines name two types, has none."""
    if record is None:
        return []
    by_number: dict[int, object] = {}
    for trial in record.trials:
        by_number.setdefault(trial.number, trial)
    names: dict[int, set[str]] = {}
    for row in block_trial_rows:
        trial = by_number.get(row["trial_id"])
        if trial is not None:
            names.setdefault(row["block_id"], set()).add(trial.block)
    return [
        {**session_key, "block_id": block_id, "attribute_name": "block_type",
         "attribute_value": _clip(next(iter(found)), 2000)}
        for block_id, found in sorted(names.items())
        if len(found) == 1
    ]


def _actor_columns(record) -> dict:
    return {"by_kind": _clip(record.by_kind, 16), "by_name": _clip(record.by_name, 255),
            "by_account": _clip(record.by_account, 255), "by_issuer": _clip(record.by_issuer, 255),
            "by_token_id": _clip(record.by_token_id, 255)}


def _keep_training_records(session_key: dict, session_dir: Path, decoded, rig_runs, run_rows: list[dict],
                           measured: set[int]) -> list[str]:
    """`core.ParameterChange`, `core.RigControl` and `core.RigClock`: wl-xcon's
    training records, each timed by its code or the rig's clock fit (design
    spec `2026-10-18-training-records-and-backup-clock-design.md` sections
    3.1 and 3.3). Returns what could not be read or timed, for the problem
    rows."""
    records = read_rig_records(session_dir)
    first_runs: dict[int, tuple[float, float | None]] = {}
    for row in run_rows:
        first_runs.setdefault(row["run_number"],
                              (row["run_start_time"], row["run_stop_time"] if row["closed"] else None))
    timing = time_records(records, code_times(decoded),
                          run_instants(rig_runs.runs if rig_runs is not None else (), first_runs))
    numbers = rig_runs.run_numbers if rig_runs is not None else {}
    problems = [*records.problems]

    def run_columns(record, name: str, what: str) -> dict:
        if record.run_index is not None and _run_index(record.run_index) is None:
            problems.append(f"{name} line {record.line}: run {record.run_index} cannot be stored (0 to 65535), so "
                            f"the {what} names no run")
        number = numbers.get(record.run_index) if record.run_index is not None else None
        return {"run_index": _run_index(record.run_index), "run_number": number if number in measured else None}

    change_rows = [{
        **session_key, "change_line": change.line, "sequence": change.sequence, "name": _clip(change.name, 255),
        "was": change.was, "now": change.now, "event_code": change.event_code,
        **run_columns(change, "parameter_changes.jsonl", "change"), **_actor_columns(change),
        "session_time": time, "row": change.row,
    } for change, time in zip(records.changes, timing.changes, strict=True)]
    control_rows = [{
        **session_key, "control_line": control.line, "kind": _clip(control.kind, 64), "at": control.at,
        "at_local": _clip(control.at_local, 64), "trial_index": control.trial_index,
        "event_code": control.event_code, **run_columns(control, "controls.jsonl", "control"),
        "detail": control.detail, **_actor_columns(control), "session_time": time, "time_source": source,
        "row": control.row,
    } for control, (time, source) in zip(records.controls, timing.controls, strict=True)]
    if change_rows:
        core.ParameterChange.insert(change_rows, skip_duplicates=True)
    if control_rows:
        core.RigControl.insert(control_rows, skip_duplicates=True)
    if timing.clock is not None:
        clock = timing.clock
        core.RigClock.insert1({**session_key, "rig_at_zero": clock.rig_at_zero, "drift_ppm": clock.drift_ppm,
                               "n_matched": clock.n_matched, "residual_ms_rms": clock.residual_ms_rms,
                               "residual_ms_max": clock.residual_ms_max}, skip_duplicates=True)
    return [*problems, *timing.problems]


def populate_session(key: dict, session_dir: Path) -> None:
    """Populate one session's `BehaviorRecording`, `EventType`, `Event`,
    `Trial`, `TrialType`, `Block` and `BlockTrial` from the sync box's decoded
    code stream.

    `key` need only contain `pipeline.Session.primary_key` (`subject`,
    `session_datetime`); a caller passing a superset (e.g. an
    `AcquisitionSystem` key) is handled the same way `core.Segment.make()`
    narrows its own key.

    **Scalars only into `Event`/`Block`/`Trial` attribute rows.**
    `*.Attribute.attribute_blob` is a bare `longblob` on all three (one of
    four `_KNOWN_UPSTREAM_BARE_LONGBLOBS` entries `tests/schema/
    test_guardrails.py` allow-lists by exact name) -- nothing here ever writes
    to it; every attribute value below is a stringified scalar written to
    `attribute_value` instead.

    **Nothing wl.works asserts is written here.** Its copy of a run lives in
    `core.RunAssertion`, recorded by `responder/jobs.py::accept`; this
    function writes only the MEASURED boundaries, into `trial.Block` and
    `core.Run`.
    """
    session_key = {k: key[k] for k in pipeline.Session.primary_key}

    # Decoded through the clock: under the sync box, a restart left unfilled
    # is decoded one placed clock at a time (ruling R9).
    decoded = clock_for(session_key, session_dir).decoded()
    assembly = assemble(decoded)

    stream_end_s = max(
        (item.time_s for item in decoded if not isinstance(item, DecodeError)),
        default=0.0,
    )

    # -- BehaviorRecording: one per session (its primary key IS the session's,
    # see tests/schema/test_events.py). "recording start" is the session's own
    # datetime, matching spec section 3's whole point: element-event's
    # "relative to recording start" and this project's session time (t=0 at
    # the sync box's first barcode) are then the same origin.
    pipeline.event.BehaviorRecording.insert1(
        {
            **session_key,
            "recording_start_time": session_key["session_datetime"],
            "recording_duration": stream_end_s,
        },
        skip_duplicates=True,
    )

    sync_event_types()

    # -- Event: the full decoded stream, one row per decoded event (not per
    # raw code word -- a payload's escape+words+checksum decodes to ONE
    # PayloadEvent). DecodeErrors are not events and have no element-event
    # table of their own; 1c-5 Task 9 (TimingProvenance) is what counts them
    # towards tier D, by re-decoding, not something this function persists.
    event_rows: list[dict] = []
    attribute_rows: list[dict] = []
    for item in decoded:
        if isinstance(item, DecodeError):
            continue

        if isinstance(item, SimpleEvent):
            try:
                event_type = Marker(item.code).name
            except ValueError:
                # contracts/events.py's own range table reserves 256-4095 for
                # task-specific events outside the frozen Marker set. No
                # fixture in this repository emits one today (checked:
                # synth/timeline.py names only Marker and Escape values), so
                # this fallback is defensive and, so far, unexercised.
                event_type = f"CODE_{item.code}"
                _ensure_event_type(event_type)
            event_rows.append(
                {**session_key, "event_type": event_type, "event_start_time": item.time_s}
            )
            continue

        # PayloadEvent: an escape's name is never a Marker name (Escape and
        # Marker are disjoint code ranges), so this cannot collide with a
        # `sync_event_types()` entry.
        event_type = item.escape.name
        _ensure_event_type(event_type)
        event_rows.append(
            {**session_key, "event_type": event_type, "event_start_time": item.time_s}
        )
        attribute_base = {
            **session_key,
            "event_type": event_type,
            "event_start_time": item.time_s,
        }
        if item.escape is Escape.TRIAL_NUMBER:
            attribute_rows.append(
                {**attribute_base, "attribute_name": "trial_id",
                 "attribute_value": str(_u32(item.words))}
            )
        elif item.escape is Escape.BLOCK_START:
            attribute_rows.append(
                {**attribute_base, "attribute_name": "block_id",
                 "attribute_value": str(item.words[0])}
            )
            attribute_rows.append(
                {**attribute_base, "attribute_name": "task_type",
                 "attribute_value": str(item.words[1])}
            )
        elif item.escape is Escape.RUN_START:
            # Kept per occurrence, as BLOCK_START's are: `core.Run` holds the
            # first run with a number, and a repeat (a crash restart before
            # wl-xcon's XC-026) stays recoverable here (design spec
            # `2026-10-01-runs-and-trials-design.md` amendment 8).
            attribute_rows.append(
                {**attribute_base, "attribute_name": "run_number",
                 "attribute_value": str(item.words[0])}
            )
            attribute_rows.append(
                {**attribute_base, "attribute_name": "task_type",
                 "attribute_value": str(item.words[1])}
            )
        elif item.escape is Escape.CONDITION:
            # Never emitted by this project's synthetic generator today
            # (checked: synth/timeline.py builds no CONDITION payload); kept
            # for the same reason EventType covers every Marker rather than
            # only the ones a given fixture happens to exercise.
            attribute_rows.append(
                {**attribute_base, "attribute_name": "condition",
                 "attribute_value": str(_u32(item.words))}
            )

    if event_rows:
        pipeline.event.Event.insert(event_rows, allow_direct_insert=True, skip_duplicates=True)
    if attribute_rows:
        # Event.Attribute is a plain dj.Part (not also AutoPopulate), so
        # `_allow_insert`'s guard never applies to it -- verified directly
        # against datajoint/table.py before relying on it: only Event itself
        # needs `allow_direct_insert=True`.
        pipeline.event.Event.Attribute.insert(attribute_rows, skip_duplicates=True)

    # -- TrialType carries the outcome (design spec section 4, "4.1 Populated,
    # not declared": "trial.Trial -- the canonical trial list. TrialType
    # carries the outcome."), populated reactively from whatever outcomes this
    # session's trials actually produced rather than from a second hand-typed
    # vocabulary -- events/assemble.py's own `_OUTCOMES` mapping is private to
    # that module, and reactive population with skip_duplicates converges to
    # the same set across sessions without reaching into it.
    outcome_types = sorted({trial.outcome for trial in assembly.trials if trial.outcome is not None})
    if outcome_types:
        pipeline.trial.TrialType.insert(
            [{"trial_type": outcome, "trial_type_description": ""} for outcome in outcome_types],
            skip_duplicates=True,
        )

    # -- Trial (the canonical trial list) and BlockTrial together, since both
    # need each trial's containing block.
    trial_rows: list[dict] = []
    block_trial_rows: list[dict] = []
    stored: set[int] = set()
    for index, trial in enumerate(assembly.trials):
        # The first trial with a number is stored and a repeat is not; a
        # number element-event cannot hold is left out. Both stay in Event,
        # where the file's notes find them (design spec
        # `2026-10-01-runs-and-trials-design.md` sections 3.2 and 3.4).
        # Nothing is renumbered.
        if trial.trial_id in stored or trial.trial_id > TRIAL_ID_MAX:
            continue
        stored.add(trial.trial_id)
        containing_block = _containing_block(trial, assembly.blocks, stream_end_s)
        trial_rows.append(
            {
                **session_key,
                "trial_id": trial.trial_id,
                "trial_type": trial.outcome,
                "start_s": trial.start_s,
                "stop_s": _trial_stop_time(
                    trial, index, assembly.trials, containing_block, stream_end_s
                ),
            }
        )
        if containing_block is not None:
            block_trial_rows.append(
                {**session_key, "block_id": containing_block.block_id, "trial_id": trial.trial_id}
            )

    # As measured into `core.TrialTime`, and element-event's float32 copy.
    core.insert_trials(trial_rows)

    # -- Block: the MEASURED boundary (design spec section 5).
    block_rows = [
        {
            **session_key,
            "block_id": block.block_id,
            "start_s": block.start_s,
            "stop_s": _block_stop_time(block),
        }
        for block in assembly.blocks
    ]
    core.insert_blocks(block_rows)

    # Block has no task_type column of its own (only its start and stop
    # times) -- BLOCK_START's own payload already carries it into
    # Event/Event.Attribute above, but the measured Block row is where a
    # consumer of trial.Block alone would look for it, so it is written here
    # too, as a scalar attribute rather than a schema change to an adopted
    # Element.
    block_attribute_rows = [
        {
            **session_key,
            "block_id": block.block_id,
            "attribute_name": "task_type",
            "attribute_value": str(block.task_type),
        }
        for block in assembly.blocks
    ]
    # Whether each block closed, and its block type from the rig's record
    # (design spec `2026-10-01-session-listing-and-run-requests-design.md`
    # section 2.3): trial.Block holds neither, and the session listing
    # reports both.
    block_attribute_rows += [
        {**session_key, "block_id": block.block_id, "attribute_name": "closed",
         "attribute_value": str(int(block.end_s is not None))}
        for block in assembly.blocks
    ]
    block_attribute_rows += _block_type_rows(session_key, block_trial_rows,
                                             read_rig_trials(session_dir, session_key["subject"]))
    if block_attribute_rows:
        pipeline.trial.Block.Attribute.insert(block_attribute_rows, skip_duplicates=True)

    if block_trial_rows:
        pipeline.trial.BlockTrial.insert(
            block_trial_rows, allow_direct_insert=True, skip_duplicates=True
        )

    # -- core.Run: each run, measured as blocks are (design spec
    # `2026-10-01-runs-and-trials-design.md` section 2.2). A run that faulted
    # sent no RUN_END, and its stop is its last event.
    run_rows = [
        {**session_key, "run_number": run.run_number, "task_type": run.task_type, "run_start_time": run.start_s,
         "run_stop_time": run.end_s if run.end_s is not None else run.last_s, "closed": int(run.end_s is not None)}
        for run in assembly.runs
    ]
    if run_rows:
        core.Run.insert(run_rows, skip_duplicates=True)

    # -- core.RunRecord: the rig's record of each measured run (design spec
    # `2026-10-01-session-listing-and-run-requests-design.md` section 2.3).
    # Read here, once, because the raw files are later archived.
    rig_runs = read_rig_runs(session_dir, session_key["subject"])
    measured = {row["run_number"] for row in run_rows}
    record_rows = [
        {**session_key, "run_number": run.number, "task": _clip(run.task, 255),
         "stopped_because": _clip(run.stopped_because, 1024), "stop_kind": _clip(run.stop_kind, 64),
         "task_hash": _clip(run.task_hash, 255)}
        for run in (rig_runs.runs if rig_runs is not None else ())
        if run.number in measured
    ]
    if record_rows:
        core.RunRecord.insert(record_rows, skip_duplicates=True)
    # -- core.RunConfig: each new-form run's paradigm and config (the
    # paradigms piece), read here once for the same reason.
    config_rows = [
        {**session_key, "run_number": run.number, "task_file": _clip(run.task_file, 1024),
         "paradigm_home": _clip(run.paradigm_home, 255), "config": _clip(run.config, 255),
         "config_version": _clip(run.config_version, 255),
         **{name: None if getattr(run, name) is None else json.dumps(
             list(getattr(run, name)) if name == "paradigm_also_in" else getattr(run, name), sort_keys=True)
            for name in ("paradigm_also_in", "config_settings", "config_changed_at_start", "config_changed_at_end",
                         "paradigm_versions", "part_versions")}}
        for run in (rig_runs.runs if rig_runs is not None else ())
        if run.number in measured and run.new_form
    ]
    if config_rows:
        core.RunConfig.insert(config_rows, skip_duplicates=True)

    # -- core.RunCalibration, core.SessionRecord and core.AcceptedWarning:
    # what wl-xcon's record says the session was, its kind, its calibrations
    # and the warnings it accepted (design spec
    # `2026-10-14-session-kind-and-warnings-design.md` sections 2 and 3).
    # Carried, never acted on. Then its training records, each timed by the
    # code it strobed or the rig's clock (`_keep_training_records`).
    calibration_rows = [
        {**session_key, "run_number": run.number, "calibration_id": _clip(run.calibration, 255)}
        for run in (rig_runs.runs if rig_runs is not None else ())
        if run.number in measured and run.calibration is not None
    ]
    if calibration_rows:
        core.RunCalibration.insert(calibration_rows, skip_duplicates=True)
    rig_session = read_rig_session(session_dir, session_key["subject"])
    unfitting = []
    if rig_session is not None and rig_session.of_this_session:
        calibration = rig_session.calibration
        core.SessionRecord.insert1({
            **session_key, "session_kind": rig_session.kind,
            "calibration_id": None if calibration is None else _clip(calibration.id, 255),
            "calibration_standard": None if calibration is None or calibration.standard is None
            else int(calibration.standard),
            "calibration_measured_on": None if calibration is None else _clip(calibration.measured_on, 32),
            "calibration_cones": None if calibration is None else calibration.cones,
        }, skip_duplicates=True)
        if rig_session.demo is not None:
            demo = rig_session.demo
            core.SessionDemo.insert1({
                **session_key, "gaze": _clip(demo.gaze, 32), "noise_deg": demo.noise_deg,
                "stand_in_housings": None if demo.stand_in_housings is None else int(demo.stand_in_housings),
            }, skip_duplicates=True)
        if rig_session.setup is not None:
            core.SessionSetup.insert1({
                **session_key, "view": _clip(rig_session.setup.view, 16),
                "half_field_h_deg": rig_session.setup.half_field_deg[0],
                "half_field_v_deg": rig_session.setup.half_field_deg[1],
            }, skip_duplicates=True)
        numbers = rig_runs.run_numbers if rig_runs is not None else {}
        warning_rows = []
        for number, warning in enumerate(rig_session.warnings, start=1):
            run_number = numbers.get(warning.run_index) if warning.run_index is not None else None
            if warning.run_index is not None and _run_index(warning.run_index) is None:
                unfitting.append(f"warnings.jsonl line {warning.line}: run {warning.run_index} cannot be stored "
                                 "(0 to 65535), so the warning names no run")
            warning_rows.append({
                **session_key, "warning_number": number, "code": _clip(warning.code, 64),
                "detail": _clip(warning.detail, 1024), "accepted_in": _clip(",".join(warning.accepted_in), 64),
                "session_kind": _clip(warning.session_kind, 16), "how": _clip(warning.how, 64),
                "run_index": _run_index(warning.run_index),
                "run_number": run_number if run_number in measured else None,
                "at": warning.at, "at_local": _clip(warning.at_local, 64),
                "by_kind": _clip(warning.by_kind, 16), "by_name": _clip(warning.by_name, 255),
                "by_account": _clip(warning.by_account, 255), "by_issuer": _clip(warning.by_issuer, 255),
                "by_token_id": _clip(warning.by_token_id, 255),
            })
        if warning_rows:
            core.AcceptedWarning.insert(warning_rows, skip_duplicates=True)
        unfitting += _keep_training_records(session_key, session_dir, decoded, rig_runs, run_rows, measured)

    if rig_runs is not None:
        problems = list(rig_runs.problems) + task_code_notes(
            rig_runs, {row["run_number"]: row["task_type"] for row in run_rows})
    elif run_rows:
        problems = ["the session has no xcon/runs.jsonl, so its runs have no task or stop reason"]
    else:
        problems = []
    if rig_session is not None:
        problems += rig_session.problems
    # Under lab time, what reading the rig's timed event log could not use:
    # each loss (any makes the session tier D), an unjoined process, a torn
    # line and a killed process (part 4a; the final review's I2). First, so
    # the cap keeps them.
    from wl_xpreproc.schema import timebase as timebase_schema
    from wl_xpreproc.timebase.labtime import read_lab_timeline

    if (timebase_schema.SessionClock & session_key & {"source": "lab"}):
        timeline = read_lab_timeline(session_dir)
        if timeline is not None:
            problems = [*(f"xcon/words.jsonl: {loss}" for loss in timeline.losses),
                        *(f"xcon lab time: {problem}" for problem in timeline.problems), *problems]
    problems += unfitting
    if len(problems) > _RIG_PROBLEMS_KEPT:
        problems = [*problems[:_RIG_PROBLEMS_KEPT - 1], f"and {len(problems) - _RIG_PROBLEMS_KEPT + 1} more"]
    if problems:
        core.RunRecordProblem.insert(
            [{**session_key, "problem_number": number, "problem": _clip(problem, 1024)}
             for number, problem in enumerate(problems, start=1)], skip_duplicates=True)
