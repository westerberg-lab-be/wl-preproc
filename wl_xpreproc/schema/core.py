# wl_xpreproc/schema/core.py
"""The custom core tables: montages, runs, acquisition systems and segments.

Segments and runs are orthogonal and both are required (spec section 5.2.1).
A run is one stretch of one task; a segment is one recording file's extent,
forced by an RHS stim-parameter change, a crash or a restart. A run can span
segments and a segment can span runs, so neither is derivable from the other.
`core.Block`, wl.works' assertion of what was then called a block, is retired
(design spec `2026-10-01-session-listing-and-run-requests-design.md` section
5): a request asserts runs, kept in `RunAssertion`.
"""

from __future__ import annotations

import logging
import pathlib

import datajoint as dj

from wl_xpreproc.contracts.paths import SYSTEMS
from wl_xpreproc.schema import DEFAULT_PREFIX, pipeline

schema = dj.Schema()
logger = logging.getLogger(__name__)

_SYSTEM_ENUM = "enum(" + ",".join(f"'{s}'" for s in SYSTEMS) + ")"


@schema
class Montage(dj.Manual):
    definition = """
    # A maximal interval with no probe movement and no change of channel
    # selection; the grain of unit identity. Derived here, by the daemon's
    # montage stage (`montage/stage.py`), from wl.works' probe positions and
    # the probe census; never sent (design spec 2026-11-24-montages-design.md
    # section 4.3). Numbered 1, 2, ... by first run when first derived, and fixed
    # once the session's first request is accepted; a later positions reopen
    # keeps an unchanged montage's id and gives a new one an id never used
    # (reopen-positions plan D7, D8). Its runs are not stored: they are
    # the runs whose start lies in [start_s, end_s).
    # Key: (subject, session_datetime, montage_id).
    -> pipeline.Session
    montage_id : tinyint
    ---
    start_s : double  # session-time seconds
    end_s   : double
    """


@schema
class Run(dj.Manual):
    definition = """
    # One run of one task, MEASURED from the recording's RUN_START escape and
    # RUN_END marker by `schema/events.py::populate_session` (design spec
    # 2026-10-01-runs-and-trials-design.md section 2.2). element-event has no
    # run level, so this table holds what trial.Block holds for blocks. Blocks
    # sit inside runs by time. Key: (subject, session_datetime, run_number).
    -> pipeline.Session
    run_number : smallint  # from 1 in the session: wl-xcon's run_in_session
    ---
    task_type      : smallint unsigned  # the escape's task code; 0 until wl-xtasks allocates one
    run_start_time : double             # (s) session time
    run_stop_time  : double             # (s) its RUN_END, or its last event when it faulted
    closed         : tinyint(1)         # 1 when a RUN_END arrived
    """


# What the montage stage derives (design spec 2026-11-24-montages-design.md
# sections 4.1-4.4; plan decision D9), written by `montage/stored.py::write`
# and read by `montage/stored.py::read_stored`. Declared after `Run`, which
# two of them reference. Core cannot reference ephys, so every
# `electrode_config_hash` below is a soft reference to `ephys.ElectrodeConfig`.


@schema
class MontageDerivation(dj.Manual):
    definition = """
    # What the montage stage last derived for a session: whether its montages
    # could be placed (`waiting` for positions, t = 0, the census or a run;
    # `ambiguous` while an edge cannot be placed; `reopening` from a reopen's
    # PUT /positions until a pass places it), and from which positions,
    # whatever the status (montages plan decision D13). Rewritten only when
    # the result changes. Once the session has an accepted request it is
    # derived again only while a reopen is pending (reopen-positions plan
    # decision D4). Two seqs (that plan's D3): `derived_seq` is the
    # PositionSet.set_seq the montages came from; `positions_seq` is the
    # listed seq, the latest known to give these montages, which a same-set
    # PUT /positions raises, before the first request and after it, unless a
    # reopen is pending (before it, only while the row lists the stored seq:
    # `responder/positions.py::put_positions`). Key: (subject,
    # session_datetime).
    -> pipeline.Session
    ---
    positions_status : enum('not_needed','waiting','placed','ambiguous','reopening')
    positions_seq = null : int unsigned  # null when no positions were stored
    derived_seq = null : int unsigned  # null when derived with no positions stored
    derived_at : datetime(6)  # naive UTC, when these rows were written
    """

    class Flag(dj.Part):
        definition = """
        # One flag the derivation raised, in the order it raised them.
        # Key: (subject, session_datetime, flag_number).
        -> master
        flag_number : smallint unsigned  # from 1
        ---
        code : varchar(32)
        message : varchar(1024)
        run_number = null : smallint
        probe_serial = null : varchar(32)  # the position a position flag names (D16)
        insertion_number = null : tinyint unsigned
        edge = null : enum('start','end')  # its insertion (start) or its end
        """


@schema
class MontageProbe(dj.Manual):
    definition = """
    # One probe in one montage: its position (wl.works' insertion number) and
    # its one selection there. The hash is null for a serial the census never
    # names (plan decision D10). Key: (subject, session_datetime, montage_id,
    # probe_serial).
    -> Montage
    probe_serial : varchar(32)
    ---
    insertion_number : tinyint unsigned
    electrode_config_hash = null : varchar(32)
    probe_type = null : varchar(32)
    """


@schema
class MontageSortableRun(dj.Manual):
    definition = """
    # A run the probe can be sorted on in the montage: one its position covers,
    # less a run an edge falls inside and a run its selection changed inside
    # (spec section 4.4). Key: (subject, session_datetime, montage_id,
    # probe_serial, run_number).
    -> MontageProbe
    -> Run
    """


@schema
class PlacedPosition(dj.Manual):
    definition = """
    # One of wl.works' positions, placed between runs: from its first covered
    # run's start to its last covered run's end, both null when it covers no
    # run. Key: (subject, session_datetime, insertion_number).
    -> pipeline.Session
    insertion_number : tinyint unsigned
    ---
    probe_serial : varchar(32)
    start_s = null : double  # (s) session time
    end_s = null : double  # (s) session time
    """


@schema
class SharedGroup(dj.Manual):
    definition = """
    # A set of two or more montages in which some electrodes of one probe, at
    # one position, were all selected; it sorts every electrode selected in
    # all of them (spec section 4.4). The hash is the intersection minted by
    # `ephys.intersect_electrode_configs`, null with `n_electrodes` for a
    # probe this host reads no channel map for, meaning every channel.
    # Key: (subject, session_datetime, group_id).
    -> pipeline.Session
    group_id : smallint unsigned  # from 1
    ---
    probe_serial : varchar(32)
    insertion_number : tinyint unsigned
    electrode_config_hash = null : varchar(32)
    probe_type = null : varchar(32)
    n_electrodes = null : int unsigned
    """

    class Member(dj.Part):
        definition = """
        # One of the group's montages. Key: (subject, session_datetime,
        # group_id, montage_id).
        -> master
        -> Montage
        """

    class SortableRun(dj.Part):
        definition = """
        # A run the group can be sorted on: its members' sortable runs for its
        # probe. Key: (subject, session_datetime, group_id, run_number).
        -> master
        -> Run
        """


@schema
class RetiredMontage(dj.Manual):
    definition = """
    # A montage a positions reopen retired: the re-derivation that placed the
    # reopen does not contain it (reopen-positions spec 2026-11-28 section
    # 4.2; plan decision D2). Its rows stay, `Montage`, `MontageProbe` and
    # `MontageSortableRun`, so its activations still name what they named;
    # it is no longer listed, and nothing new may name it. The seq is the
    # latest reopen the pass placed (D6).
    # Key: (subject, session_datetime, montage_id).
    -> Montage
    ---
    positions_seq : int unsigned
    retired_at : datetime(6)  # naive UTC
    """


@schema
class RetiredGroup(dj.Manual):
    definition = """
    # A shared group a positions reopen retired, as `RetiredMontage` is a
    # montage (plan decision D2): its rows and its parts stay, so its
    # `SharedActivation`s still name what they named.
    # Key: (subject, session_datetime, group_id).
    -> SharedGroup
    ---
    positions_seq : int unsigned
    retired_at : datetime(6)  # naive UTC
    """


@schema
class TrialTime(dj.Manual):
    definition = """
    # A trial's start and stop as written, the times every reader uses (design
    # spec 2026-11-17-full-precision-trial-times-design.md). element-event's
    # trial.Trial keeps a float32 copy, 3.9 ms a step from 9.1 hours on, which
    # nothing reads. Written with it by `insert_trials`.
    # Key: (subject, session_datetime, trial_id).
    -> pipeline.trial.Trial
    ---
    start_s : double  # (s) session time: its TRIAL_START, as measured
    stop_s  : double  # (s) session time: its TRIAL_END, or when lost the tightest bound
    """


@schema
class BlockTime(dj.Manual):
    definition = """
    # A block's start and stop as written, the times every reader uses (design
    # spec 2026-11-17-full-precision-trial-times-design.md). element-event's
    # trial.Block keeps a float32 copy, which nothing reads. Written with it by
    # `insert_blocks`. Key: (subject, session_datetime, block_id).
    -> pipeline.trial.Block
    ---
    start_s : double  # (s) session time: its BLOCK_START, as measured
    stop_s  : double  # (s) session time: its BLOCK_END, or when lost its last event
    """


class MissingTimeRows(RuntimeError):
    """A trial or block in element-event's tables has no row in `TrialTime` or `BlockTime`: its writer stopped
    between the two inserts, outside the daemon's transaction. The daemon does not re-run a session's event stage
    (`daemon._event_stage_keys`), so `schema.events.populate_session(key, session_dir)`, idempotent, is called for
    it by hand."""


def insert_trials(rows: list[dict]) -> None:
    """Each trial (the session key, `trial_id`, `trial_type` or None, `start_s`, `stop_s`) into `trial.Trial`, with
    its float32 copy of the times, and into `TrialTime` as measured. Idempotent, as every event-stage insert is."""
    if not rows:
        return
    pipeline.trial.Trial.insert(
        [{**{k: v for k, v in row.items() if k not in ("start_s", "stop_s")},
          "trial_start_time": row["start_s"], "trial_stop_time": row["stop_s"]} for row in rows],
        allow_direct_insert=True, skip_duplicates=True)
    TrialTime.insert([{k: row[k] for k in (*TrialTime.primary_key, "start_s", "stop_s")} for row in rows],
                     skip_duplicates=True)


def insert_blocks(rows: list[dict]) -> None:
    """Each block (the session key, `block_id`, `start_s`, `stop_s`) into `trial.Block`, with its float32 copy of
    the times, and into `BlockTime` as measured. Idempotent."""
    if not rows:
        return
    pipeline.trial.Block.insert(
        [{**{k: v for k, v in row.items() if k not in ("start_s", "stop_s")},
          "block_start_time": row["start_s"], "block_stop_time": row["stop_s"]} for row in rows],
        allow_direct_insert=True, skip_duplicates=True)
    BlockTime.insert([{k: row[k] for k in (*BlockTime.primary_key, "start_s", "stop_s")} for row in rows],
                     skip_duplicates=True)


def _measured(parent, times, restriction, kept: tuple[str, ...], noun: str) -> list[dict]:
    """`parent`'s rows under `restriction`, each with its measured `start_s` and `stop_s` from `times`; raises
    `MissingTimeRows` naming each session where a row has none, rather than joining and dropping it."""
    session = tuple(pipeline.Session.primary_key)
    present = parent & restriction
    missing: dict[tuple, int] = {}
    for row in (present - times).proj().to_dicts():
        missing[tuple(row[k] for k in session)] = missing.get(tuple(row[k] for k in session), 0) + 1
    if missing:
        totals: dict[tuple, int] = {}
        for row in (present & [dict(zip(session, key)) for key in missing]).proj().to_dicts():
            totals[tuple(row[k] for k in session)] = totals.get(tuple(row[k] for k in session), 0) + 1
        named = "; ".join(f"{' '.join(str(part) for part in key)}: {count} of {totals[key]} {noun}(s)"
                          for key, count in sorted(missing.items()))
        raise MissingTimeRows(f"no measured time for {named}; the daemon does not re-run a session's event stage, "
                              "so call schema.events.populate_session(key, session_dir) for it, which fills them")
    order = [*parent.primary_key]
    return (present.proj(*kept) * (times & restriction)).to_dicts(order_by=order)


def measured_trials(restriction) -> list[dict]:
    """Each trial under `restriction` (a key or a list of keys): its key, `trial_type`, and `start_s` and `stop_s`
    as measured, ordered by session and `trial_id`."""
    return _measured(pipeline.trial.Trial, TrialTime, restriction, ("trial_type",), "trial")


def measured_blocks(restriction) -> list[dict]:
    """Each block under `restriction`: its key and `start_s` and `stop_s` as measured, ordered by session and
    `block_id`."""
    return _measured(pipeline.trial.Block, BlockTime, restriction, (), "block")


@schema
class RunRecord(dj.Manual):
    definition = """
    # wl-xcon's own record of one run, from `xcon/runs.jsonl`, read by
    # `schema/events.py::populate_session` (design spec
    # 2026-10-01-session-listing-and-run-requests-design.md section 2.3). The
    # rig's word, kept apart from the measured Run, as an assertion is kept
    # apart from a measurement throughout. Only a measured run has one. A
    # value longer than its column is cut to it. Key: (subject,
    # session_datetime, run_number).
    -> Run
    ---
    task = null            : varchar(255)   # the start row's task
    stopped_because = null : varchar(1024)  # the end row's; null when its process was killed
    stop_kind = null       : varchar(64)    # the end row's, e.g. completed, operator, limit
    task_hash = null       : varchar(255)   # the start row's `versions.task` where it is a content hash
    """


@schema
class RunConfig(dj.Manual):
    definition = """
    # A run's paradigm and config, from wl-xcon's `xcon/runs.jsonl`, read by
    # `schema/events.py::populate_session` (design spec
    # `2026-12-03-paradigms-design.md` goal 5; wl-xcon's paradigm design
    # section 5.9). A row only for a measured run whose start row carries
    # `task_file`: no row is the old form, not recorded. The lists and objects
    # are JSON text; null where the record has none (a run started from no
    # config, or one with no end row). Key: (subject, session_datetime,
    # run_number).
    -> Run
    ---
    task_file                      : varchar(1024)  # '' where the row's is not text
    paradigm_home = null           : varchar(255)
    paradigm_also_in = null        : mediumtext     # a list of names
    config = null                  : varchar(255)   # null: started from no config
    config_version = null          : varchar(255)
    config_settings = null         : mediumtext
    config_changed_at_start = null : mediumtext     # [{name, config, run}]
    config_changed_at_end = null   : mediumtext     # [{name, config, run}]
    paradigm_versions = null       : mediumtext     # {name: version or null}
    part_versions = null           : mediumtext     # {name: version}
    """


@schema
class RunRecordProblem(dj.Manual):
    definition = """
    # What reading wl-xcon's record could not use, kept by the event stage for
    # the session listing (final review M2 of the listing): a line of its run
    # record or of its accepted warnings it could not read, a config.json that
    # is not a JSON object or whose calibration is neither an object nor
    # null, a session kind it does not know, a warning's run that will not fit
    # its column, a training record it could not read or time, a record of
    # another animal, or no run record at all for a session with measured
    # runs. At most 20, the last saying how many more.
    # Key: (subject, session_datetime, problem_number).
    -> pipeline.Session
    problem_number : smallint unsigned  # from 1, in the reader's order
    ---
    problem : varchar(1024)
    """


@schema
class SessionSetup(dj.Manual):
    definition = """
    # The display a session ran on, from `xcon/config.json`'s `setup`, read by
    # `schema/events.py::populate_session`: its view, and each eye's visible
    # field as wl-xcon records it, half-angles in per-axis degrees capped by
    # the stereoscope's mask (wl-xcon's `taskd.Session._fixed_config`, since
    # its `c634749`, 2026-09-29). The validity mask's screen region is that
    # field plus a margin (`schema/detect.py::EyeValidity`; design spec
    # 2026-11-06-eye-lost-data-and-region-design.md section 7). Its own table
    # rather than columns of `SessionRecord`, so a database declared before it
    # needs no ALTER. Only a session whose config.json of its own animal
    # records one has a row.
    # Key: (subject, session_datetime).
    -> pipeline.Session
    ---
    view = null      : varchar(16)  # stereoscope or direct, as written
    half_field_h_deg : double       # each eye's horizontal half-field
    half_field_v_deg : double       # each eye's vertical half-field
    """


@schema
class SessionRecord(dj.Manual):
    definition = """
    # What wl-xcon's record says the session was, from `xcon/config.json`: the
    # kind it was run as and the display calibration it opened with, read by
    # `schema/events.py::populate_session` (design spec
    # 2026-10-14-session-kind-and-warnings-design.md section 3). Carried, never
    # acted on. Null where not recorded: a config.json written before wl-xcon's
    # engine build B has neither, and a calibration that would not load is
    # null. Only a session with a config.json of its own animal has one.
    # Key: (subject, session_datetime).
    -> pipeline.Session
    ---
    session_kind = null            : varchar(16)   # training, piloting or recording
    calibration_id = null          : varchar(255)
    calibration_standard = null    : tinyint       # 1 for the sRGB standard, which nobody measured
    calibration_measured_on = null : varchar(32)   # YYYY-MM-DD; empty for the standard
    calibration_cones = null       : <blob>        # how its cone colours became light, as given
    """


@schema
class SessionDemo(dj.Manual):
    definition = """
    # A demo session's record of what it is, from wl-xcon's `xcon/config.json`
    # `demo` (its XC-502), read by `schema/events.py::populate_session` (design
    # spec `2026-12-05-demo-marking-design.md` goal 2). A row only for a demo,
    # which is processed as any session and says it is one wherever it is
    # published. A part that could not be read is null. Key: (subject,
    # session_datetime).
    -> pipeline.Session
    ---
    gaze = null              : varchar(32)   # what stood in for the eye, e.g. mouse
    noise_deg = null         : double        # the noise added to each of its samples, in degrees
    stand_in_housings = null : tinyint       # 1 if the light sensors' housings were stand-ins
    """


@schema
class RunCalibration(dj.Manual):
    definition = """
    # The display calibration a measured run ran against, from its start row
    # in `xcon/runs.jsonl` (design spec
    # 2026-10-14-session-kind-and-warnings-design.md section 3). It can differ
    # from the session's: a resume after the rig's calibration changed is not
    # refused. Only a run whose start row names one has a row.
    # Key: (subject, session_datetime, run_number).
    -> Run
    ---
    calibration_id : varchar(255)
    """


@schema
class AcceptedWarning(dj.Manual):
    definition = """
    # One warning the session accepted, from `xcon/warnings.jsonl`, as wl-xcon
    # wrote it (design spec 2026-10-14-session-kind-and-warnings-design.md
    # section 3). `at` is the rig's wall clock, its bookkeeping, not a time on
    # the recording's clock. Who accepted it is kept here and listed for
    # wl.works without the issuer or the token id; the NWB file names no one.
    # Key: (subject, session_datetime, warning_number).
    -> pipeline.Session
    warning_number : smallint unsigned  # from 1, in the file's order
    ---
    code                : varchar(64)
    detail = null       : varchar(1024)  # the warning's sentence
    accepted_in = ''    : varchar(64)    # the kinds it is acceptable in, comma-joined
    session_kind = null : varchar(16)
    how = null          : varchar(64)    # open, start or --accept-warnings
    run_index = null    : smallint unsigned  # wl-xcon's run, from 0; null at the open, or when it will not fit
    run_number = null   : smallint       # the measured run's; null at the open or when not measured
    at = null           : double         # the rig's wall clock, seconds
    at_local = null     : varchar(64)
    by_kind = null      : varchar(16)    # box, member or system (the rig itself); null for nobody
    by_name = null      : varchar(255)
    by_account = null   : varchar(255)
    by_issuer = null    : varchar(255)
    by_token_id = null  : varchar(255)
    """


@schema
class ParameterChange(dj.Manual):
    definition = """
    # One live change the rig applied, from `xcon/parameter_changes.jsonl`, as
    # wl-xcon wrote it, read by `schema/events.py::populate_session` (design
    # spec 2026-10-18-training-records-and-backup-clock-design.md section 3.1).
    # Timed by the code its act strobed (section 3.3), and one that strobed
    # nothing by the rig's clock fit (design spec
    # 2026-11-07-rig-record-fields-design.md section 7).
    # Its values and its line are JSON text as written: MySQL's json type
    # rounds a double's seventeenth digit and refuses NaN (amendment 9). Who
    # made it is kept here, never in the NWB file. Key: (subject,
    # session_datetime, change_line).
    -> pipeline.Session
    change_line : int unsigned  # its line in the file, from 1
    ---
    sequence = null     : int unsigned       # wl-xcon's change number; null when the row has none
    name                : varchar(255)       # the setting
    was = null          : mediumtext         # its old value, as JSON text; null when the row has none
    now = null          : mediumtext         # its new value, likewise
    event_code = null   : smallint unsigned  # the code its act strobed; null for none, or when the row does not say
    run_index = null    : smallint unsigned  # wl-xcon's run, from 0; null for none, or when it will not fit
    run_number = null   : smallint           # the measured run's; null when the run was not measured
    by_kind = null      : varchar(16)        # box, member or system (the rig itself)
    by_name = null      : varchar(255)
    by_account = null   : varchar(255)
    by_issuer = null    : varchar(255)
    by_token_id = null  : varchar(255)
    session_time = null : double             # (s) session time; null when untimed
    row                 : mediumtext         # the line as written
    """


@schema
class RigControl(dj.Manual):
    definition = """
    # One console control, from `xcon/controls.jsonl`, as wl-xcon wrote it,
    # read by `schema/events.py::populate_session` (design spec
    # 2026-10-18-training-records-and-backup-clock-design.md section 3.1).
    # Timed by the code its act strobed, or, for one that strobed nothing,
    # through the rig's clock fit (`RigClock`); otherwise untimed. Its detail
    # and its line are JSON text as written. Key: (subject, session_datetime,
    # control_line).
    -> pipeline.Session
    control_line : int unsigned  # its line in the file, from 1
    ---
    kind                : varchar(64)        # as written: pause, resume, reward and the others amendment 1 lists
    at = null           : double             # the rig's anchored wall clock, POSIX seconds
    at_local = null     : varchar(64)
    trial_index = null  : int unsigned       # wl-xcon's, from 0 within its run: the trial it happened in, or next
    event_code = null   : smallint unsigned  # the code its act strobed; null for none, or when the row does not say
    run_index = null    : smallint unsigned  # wl-xcon's run, from 0; null for none, or when it will not fit
    run_number = null   : smallint           # the measured run's; null when the run was not measured
    detail              : mediumtext         # the row's own fields, as JSON text
    by_kind = null      : varchar(16)        # box, member or system (the rig itself); null for nobody
    by_name = null      : varchar(255)
    by_account = null   : varchar(255)
    by_issuer = null    : varchar(255)
    by_token_id = null  : varchar(255)
    session_time = null : double             # (s) session time; null when untimed
    time_source = null  : enum('code', 'rig_clock')  # its own code, or the rig's clock fit
    row                 : mediumtext         # the line as written
    """


@schema
class RigClock(dj.Manual):
    definition = """
    # The rig's anchored wall clock fitted to session time: its run rows' and
    # its coded controls' instants against their codes (design spec
    # 2026-10-18-training-records-and-backup-clock-design.md section 3.3),
    # and its coded change rows' unless with them it would not fit (design spec
    # 2026-11-07-rig-record-fields-design.md section 7),
    # rig_s = rig_at_zero + session_s * (1 + drift_ppm / 1e6). Written by the
    # event stage with the records it times. None when fewer than two instants
    # matched, or one missed its code by more than 50 ms
    # (`events/rigtiming.py::RIG_CLOCK_LIMIT_S`). Key: (subject,
    # session_datetime).
    -> pipeline.Session
    ---
    rig_at_zero     : double        # (s) POSIX seconds on the rig's clock at session t = 0
    drift_ppm       : double
    n_matched       : int unsigned  # instants matched to a code
    residual_ms_rms : double
    residual_ms_max : double
    """


@schema
class RunAssertion(dj.Manual):
    definition = """
    # wl.works' assertion of one measured run: its own id for the run, and the
    # times it holds for it, recorded by accept() when a request names the
    # run (design spec 2026-10-01-session-listing-and-run-requests-design.md
    # section 3.3). Kept apart from the measured Run, against which accept()
    # checks it as the request arrives. Recorded if absent; a request naming
    # another id for the same run is refused. Key: (subject,
    # session_datetime, run_number).
    -> Run
    ---
    works_run_id : varchar(64)  # wl.works' animal_session_run id
    start_s      : double       # (s) session time, as wl.works holds it
    end_s        : double
    """


@schema
class AcquisitionSystem(dj.Manual):
    definition = f"""
    # One acquisition system present at a session. The segment unit is an
    # acquisition *run*: one SpikeGLX run stops imec0, imec1 and nidq together,
    # while RHS stops independently. Key: (subject, session_datetime, system).
    -> pipeline.Session
    system : {_SYSTEM_ENUM}
    """


@schema
class Segment(dj.Computed):
    definition = """
    # One recording file's extent, in session time. Keyed on the file's path
    # within its system's folder: unique within a system by construction, the
    # same under every clock (a session without the sync box has no barcode on
    # any device), never changed once landed -- so discovering a previously-
    # missed file shifts no existing key. The path is the one copy of the
    # file's name. Key: (subject, session_datetime, system, segment_id).
    #
    # Computed, not Manual: it was declared Manual in 1c-1 when nothing computed
    # it. Every attribute below is derived from the file and the sync box's log.
    -> AcquisitionSystem
    segment_id   : varchar(255)  # the file's path relative to the system directory
    ---
    start_s      : double
    end_s        : double
    n_samples    : bigint
    first_sample : bigint  # this segment's first eye row (an eye sample index), as the NWB text says
    offset_s     : double  # session_s = native_s / timebase.scale + offset_s
    residual_us  : double  # RMS about this segment's own offset
    n_barcodes   : int unsigned
    n_frame_gaps      : int unsigned  # dropped-frame discontinuities in this recording
    n_frames_missing  : int unsigned  # frames absent across those gaps
    n_barcodes_dropped: int unsigned  # words discarded because a gap fell inside them
    box_clock=null    : tinyint unsigned  # the sync box clock its barcodes fall on, where not session time's own
    """

    # `box_clock` (design spec `2026-12-01-syncbox-bridges-design.md` section
    # 5.5, ruling R19): the lowest-numbered later clock among the barcodes the
    # reference matched, its row in `timebase.SyncBoxSegment` saying which
    # bridge placed it and how well; null where every one is session time's
    # own, and for every file placed under the NI, by strobes, or by a copy.

    # first_sample, offset_s and residual_us are here because spec 4.5 requires
    # that "fit parameters, residuals, and native stream timestamps [are]
    # retained so every transform is reversible and auditable". On the row, that
    # is a property of the data; in a document, it is a promise. The rate half
    # of the transform is on SystemTimebase, once per session rather than
    # copied onto every segment -- a per-segment copy is a second definition
    # free to drift from the one the fit produced.

    @property
    def key_source(self):
        """Systems whose clock fit has been ATTEMPTED and which had recordings.

        `SystemTimebase` rather than `AcquisitionSystem`, and it is safe to key
        off it precisely because that table records an attempt for every system
        -- `fit_status` of `unfittable` as readily as `fitted`. So a system with
        no fit still reaches here and still records why each of its files could
        not be used, which was the whole objection to keying off it.

        `no_recording` is excluded because there is nothing to scan: including
        it would leave a key that can never insert a row, and DataJoint
        re-attempts such a key on every pass forever (measured -- see
        `SystemTimebase`'s `_FIT_STATUS_ENUM` comment).

        > A system whose files are ALL rejected is still re-scanned each pass,
        > for the same reason: no `Segment` row appears, so the key stays
        > outstanding. That one is deliberate. It is what lets a corrected or
        > re-transferred file be picked up with no manual step, which is the
        > property closed open item 9 requires of anything waiting on data that
        > lands late.

        Imported locally because `timebase` imports this module.
        """
        from wl_xpreproc.schema import timebase

        return timebase.SystemTimebase & "fit_status != 'no_recording'"

    def make(self, key: dict) -> None:
        """One row per alignable recording, and a RejectedSegment for the rest.

        Both halves are written here, from one scan. Splitting them into two
        populates would extract and decode every recording twice -- the largest
        files in the pipeline -- to reach the same verdict, and would let the
        two disagree about which files exist.

        A rejected file structurally CANNOT become a Segment: this table is
        refused for its own reasons (`RejectedSegment`, keyed on the same path):
        a file the clock cannot place has no extent in session time to record.
        An implementation that wants to invent a placeholder has found the rule,
        not a limitation.
        """
        from wl_xpreproc.schema import ingest, timebase
        from wl_xpreproc.timebase import bridges, segments
        from wl_xpreproc.timebase.clock import clock_for, nidq_files
        from wl_xpreproc.timebase.fit import fit_offset, fit_offset_to_pairs
        from wl_xpreproc.timebase.intan import place_intan
        from wl_xpreproc.timebase.strobes import Unanchored

        session_key = {k: key[k] for k in pipeline.Session.primary_key}
        key = {k: key[k] for k in AcquisitionSystem.primary_key}
        session_dir = pathlib.Path(
            (ingest.Ingestion & session_key).fetch1("session_dir")
        )
        system_dir = session_dir / key["system"]
        scans = segments.scan_system(key["system"], system_dir)
        if not scans:
            return
        # The key compares case-insensitively (MySQL's default collation), so
        # two files differing only in case are refused by name, never merged
        # (the older minors' b14).
        collisions = segments.case_collisions(
            [str(scan.path.relative_to(system_dir)) if scan.path != system_dir else "." for scan in scans])
        if collisions:
            raise ValueError(f"{system_dir}: files whose paths differ only in case would share one segment_id: "
                             + "; ".join(f"{a} and {b}" for a, b in collisions))

        fit = (timebase.SystemTimebase & key).fetch1()
        # A row exists for every attempted system, fitted or not, so the check
        # is on the status rather than on the row's presence. An unfitted
        # system's files are each unusable for a reason worth recording.
        rate = (
            segments.rate_fit_from_row(fit) if fit["fit_status"] == "fitted" else None
        )
        clock = clock_for(session_key, session_dir)
        if clock.source == "lab":
            # Lab time places no system (part 4a): each file is left out and
            # named, never failed, and the sync box's log, which a lab-time
            # session may lack, is never read (the final review's C2).
            RejectedSegment.insert(
                [{**key, "file_path": str(scan.path.relative_to(system_dir)) if scan.path != system_dir else ".",
                  "reason": segments.NOT_ON_LAB_TIME} for scan in scans], skip_duplicates=True)
            return
        # Under the NI's clock (design spec
        # `2026-10-18-training-records-and-backup-clock-design.md`, amendments
        # 40, 50, 51 and 54 to 57) SpikeGLX's first NI file, by gate and
        # trigger and never by path, is session time itself, and Intan is
        # placed by its strobes. The systems carrying the sync box's barcodes
        # are placed by the NI's own, in the barcode loop below, where
        # `SystemTimebase` fitted them by those (`time_source` 'barcode');
        # where it did not, the NI decoded none, and they are unfitted, as in
        # 3b-1 (the plan's decision 2).
        on_the_ni = clock.source == "nidq"
        by_the_nis_barcodes = on_the_ni and fit["time_source"] == "barcode"
        reference = clock.barcode_reference() if not on_the_ni or by_the_nis_barcodes else {}
        first_ni = nidq_files(session_dir)[0] if on_the_ni else None
        # Under the box's clock, each barcode's box clock and session time's,
        # to name the later clock a file's matched barcodes fall on (R19).
        if on_the_ni:
            box_clocks, session_clock = {}, None
        else:
            box = bridges.bridged_session(session_dir)
            box_clocks, session_clock = box.barcode_clocks(), box.timed

        accepted, rejected = [], []
        for scan in scans:
            # Relative to the system directory, matching DoneMarker's own
            # convention, so the two name the same file the same way.
            file_path = str(scan.path.relative_to(system_dir)) if scan.path != system_dir else "."
            if on_the_ni and key["system"] == "rhs":
                # Intan's own strobes place it (part 3b-2). Under strobes the
                # system is unfittable only when no recording anchored
                # (`SystemTimebase._make_by_strobes`: one anchored recording
                # holds far more than the two pairs a rate needs), so every
                # file's reason is already known, no anchor, and is truer
                # than the system's. It is not searched again: the key stays
                # outstanding, and a 12 h recording that cannot anchor would
                # cost minutes on every daemon pass.
                if rate is None:
                    rejected.append({**key, "file_path": file_path, "reason": segments.NO_STROBE_ANCHOR})
                    continue
                try:
                    placement = place_intan(session_dir, scan.path)
                except Unanchored:
                    rejected.append({**key, "file_path": file_path, "reason": segments.NO_STROBE_ANCHOR})
                    continue
                offset = fit_offset_to_pairs(placement.pairs, rate)
                accepted.append({
                    **key, "segment_id": file_path, "start_s": offset.offset_s,
                    "end_s": scan.duration_s / rate.scale + offset.offset_s,
                    "n_samples": scan.stream.n_samples, "first_sample": placement.first_sample,
                    "offset_s": offset.offset_s, "residual_us": offset.residual_us, "n_barcodes": 0,
                    "n_frame_gaps": scan.n_frame_gaps, "n_frames_missing": scan.n_frames_missing,
                    "n_barcodes_dropped": scan.n_barcodes_dropped,
                })
                continue
            if on_the_ni and fit["time_source"] == "analog":
                # The eye tracker by its analog copy (amendments 77-80), before
                # SpikeGLX's identity map below, which `by_the_nis_barcodes`
                # being false would otherwise send it to.
                copy = (timebase.SystemTimebase.Copy & key).fetch1() if rate is not None else None
                placed, row = self._place_by_copy(key, file_path, scan, clock.barcode_reference(), rate, copy,
                                                  timebase.copy_identity(scan, session_dir))
                (accepted if placed else rejected).append(row)
                continue
            if on_the_ni and not by_the_nis_barcodes:
                if rate is None:
                    rejected.append({**key, "file_path": file_path, "reason": segments.UNFITTED_SYSTEM})
                elif scan.path != first_ni:
                    rejected.append({**key, "file_path": file_path, "reason": segments.NI_RESTARTED})
                else:
                    # The identity map: t = 0 at its first sample, at its
                    # `.meta`'s rate, and every SpikeGLX stream of the run on
                    # it. No barcode places it, so none is counted.
                    accepted.append({
                        **key, "segment_id": file_path, "start_s": 0.0,
                        "end_s": scan.duration_s / rate.scale, "n_samples": scan.stream.n_samples,
                        "first_sample": 0, "offset_s": 0.0, "residual_us": 0.0, "n_barcodes": 0,
                        "n_frame_gaps": scan.n_frame_gaps, "n_frames_missing": scan.n_frames_missing,
                        "n_barcodes_dropped": scan.n_barcodes_dropped,
                    })
                continue
            if scan.verdict != segments.ALIGNABLE:
                # Not two competing causes -- the only one available here.
                # `classify_segment` (timebase/segments.py) returns ALIGNABLE
                # whenever n_barcodes >= 1, so this branch is reached only
                # when the file's surviving count is zero. A positive
                # `n_barcodes_dropped` in that situation means every barcode
                # this file ever decoded was one the gaps then removed, and
                # but for the gap `classify_segment` would have returned
                # ALIGNABLE. `scan.verdict` at that point can only be
                # `too_short` or `no_barcode` -- both honest about the zero
                # count and silent about why it is zero -- so GAP_CORRUPTED
                # replaces it rather than adding to it.
                reason = (
                    segments.GAP_CORRUPTED
                    if scan.n_barcodes_dropped
                    else scan.verdict
                )
                rejected.append({**key, "file_path": file_path, "reason": reason})
                continue
            # Before the unfitted system's: a recording that began after a sync
            # box restart shares no barcode with session time where no bridge
            # placed the box's clock after it (design spec
            # `2026-12-01-syncbox-bridges-design.md` section 5.1), and a
            # system whose every recording did has no fit for that reason,
            # not for a mostly-dead cable (design spec
            # `2026-10-22-syncbox-records-and-segments-design.md` section 4).
            # Under the NI's clock the reference is the NI's barcodes, and a
            # file sharing none was recorded outside the NI's record of the
            # box's (amendment 57) only where every value lies outside the
            # reference's range (ruling R14, `segments.unshared_reason`).
            if not any(barcode.value in reference for barcode in scan.barcodes):
                reason = segments.unshared_reason([barcode.value for barcode in scan.barcodes], reference, on_the_ni)
                rejected.append({**key, "file_path": file_path, "reason": reason})
                continue
            if rate is None:
                rejected.append(
                    {**key, "file_path": file_path, "reason": segments.UNFITTED_SYSTEM}
                )
                continue
            offset = fit_offset(scan.barcodes, reference, rate)
            first_barcode_us = min(barcode.start_us for barcode in scan.barcodes)
            later_clocks = {box_clocks[barcode.value] for barcode in scan.barcodes
                            if barcode.value in reference and barcode.value in box_clocks} - {session_clock}
            accepted.append(
                {
                    **key,
                    "segment_id": file_path,
                    # Native extent, converted with this segment's own offset.
                    "start_s": offset.offset_s,
                    "end_s": scan.duration_s / rate.scale + offset.offset_s,
                    "n_samples": scan.stream.n_samples,
                    # The NATIVE sample index of this segment's first
                    # barcode -- the instant the offset was anchored to.
                    # Spec 4.5 requires native stream timestamps be retained,
                    # and this is the auditable one: it says which sample the
                    # row's own offset was computed from, so the transform can
                    # be checked against the sync box's log rather than only
                    # against itself.
                    "first_sample": round(first_barcode_us * 1e-6 * scan.stream.fs_hz),
                    "offset_s": offset.offset_s,
                    "residual_us": offset.residual_us,
                    "n_barcodes": offset.n_barcodes,
                    # Three columns rather than one summary, for the reason
                    # Phase 1c-5's TimingProvenance gives: spec section 4.7's
                    # "derived, not asserted" holds on the row itself only if
                    # each input is stored separately. They answer different
                    # questions -- how fragmented, how much time is absent,
                    # what it cost the alignment -- and none is derivable from
                    # the others.
                    "n_frame_gaps": scan.n_frame_gaps,
                    "n_frames_missing": scan.n_frames_missing,
                    "n_barcodes_dropped": scan.n_barcodes_dropped,
                    "box_clock": min(later_clocks, default=None),
                }
            )

        self.insert(accepted)
        # RejectedSegment is Manual and is written from here rather than by its
        # own populate, because its key -- file_path -- is the one thing a
        # computation over a barcode-keyed table cannot produce. It is the
        # negative half of this same scan, and 1c-1's comment says why it
        # exists at all: recorded rather than dropped, so "why is this session
        # short" has an answer.
        #
        # `REJECTION_REASONS` documents every value this column may hold, but
        # a documented vocabulary nothing checks is a comment, not a contract
        # -- so it is enforced here, at the one place that writes the column,
        # immediately before the write reaches it. A reason outside the set is
        # a programming error in this method (a branch that names a reason it
        # never registered), not data to drop, so it raises rather than
        # filtering the row out.
        for row in rejected:
            if row["reason"] not in segments.REJECTION_REASONS:
                raise ValueError(
                    f"{row['reason']!r} is not in segments.REJECTION_REASONS "
                    f"{sorted(segments.REJECTION_REASONS)} -- add it there "
                    "before writing it to RejectedSegment.reason"
                )
        RejectedSegment.insert(rejected, skip_duplicates=True)

    @staticmethod
    def _place_by_copy(key: dict, file_path: str, scan, reference: dict, rate, copy: dict | None,
                       identity: tuple[str, int, int]) -> tuple[bool, dict]:
        """`(True, row)`, the eye file's `Segment` row, placed as
        `SystemTimebase._make_by_copy` placed it: the offset, residual and
        first sample its `Copy` row stored, the rate `rate`, the extent
        `scan`'s; or `(False, row)`, its `RejectedSegment` row. The copy is
        not matched again (fix round 1, finding 1): on a 12 h file that is a
        channel search and a read of the whole NI file.

        - With no rate, the copy was refused and no barcode places the file:
          `no_analog_match`.
        - **The placement is the placed file's alone** (fix round 2): a file
          whose `identity` (`timebase.copy_identity`) is not the one the
          `Copy` row records, another eye file landed since, or the same
          path changed since, is `no_analog_match`, and the log says it is
          not the file the copy placed and names that one. The reason is a
          fixed word, as `RejectedSegment.reason` holds only those
          (`segments.REJECTION_REASONS`), and its detail is the log's, as
          `no_strobe_anchor`'s is. Deleting the session's timing rows places
          it again, matched afresh.
        - A file whose barcodes the NI's `reference` holds none of, though
          they lie between its first and last, is `no_shared_barcode` and
          fails, whatever the copy says (amendment 77, after amendment 76): a
          hole in the NI's own decode, which the eye's copy cannot vouch for.
        """
        from wl_xpreproc.timebase import segments

        refused = {**key, "file_path": file_path, "reason": segments.NO_ANALOG_MATCH}
        if rate is None:
            return False, refused
        placed = (copy["placed_file"], copy["placed_rows"], copy["placed_bytes"])
        if tuple(identity) != placed:
            logger.warning(
                "%s (%s rows, %s bytes) is not the file the copy placed (%s, %s rows, %s bytes); delete the "
                "session's timing rows to place it again", *identity, *placed)
            return False, refused
        values = [barcode.value for barcode in scan.barcodes]
        if reference and values and not set(values) & reference.keys():
            reason = segments.unshared_reason(values, reference, True)
            if reason == segments.NO_SHARED_BARCODE:
                return False, {**key, "file_path": file_path, "reason": reason}
        return True, {
            **key, "segment_id": file_path, "start_s": copy["offset_s"],
            "end_s": scan.duration_s / rate.scale + copy["offset_s"],
            "n_samples": scan.stream.n_samples, "first_sample": copy["first_sample"],
            "offset_s": copy["offset_s"], "residual_us": copy["residual_us"], "n_barcodes": 0,
            "n_frame_gaps": scan.n_frame_gaps, "n_frames_missing": scan.n_frames_missing,
            "n_barcodes_dropped": scan.n_barcodes_dropped,
        }


@schema
class RejectedSegment(dj.Manual):
    definition = """
    # A file that looked like a segment and was not usable, with the reason.
    # Recorded rather than dropped so that "why is this session short" has an
    # answer. Key: (subject, session_datetime, system, file_path).
    -> AcquisitionSystem
    file_path : varchar(255)
    ---
    reason : varchar(255)
    """


def activate(prefix: str = DEFAULT_PREFIX) -> None:
    """Bind these tables to `{prefix}core`. Idempotent."""
    pipeline.activate(prefix=prefix)
    if not schema.is_activated():
        schema.activate(f"{prefix}core", create_tables=True)
