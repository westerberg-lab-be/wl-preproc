# wl_xpreproc/schema/timebase.py
"""The clock fits and the timing provenance record.

Two tables, at the two scales design spec section 4.5 splits the problem into.
`SystemTimebase` is the once-per-`(system, session)` rate fit, pooled across
every barcode in the session; the per-segment offset lives on `core.Segment`
beside the extent it positions. `TimingProvenance` is the session-level record
section 4.7 asks for.

**These are the first Computed tables this project has declared.** That turns on
a path that was inert until now: `daemon.count_stale_jobs` reads DataJoint's
internal `~jobs` tables, which only exist once something populates.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import TYPE_CHECKING

import datajoint as dj

from wl_xpreproc.schema import DEFAULT_PREFIX, core, pipeline

if TYPE_CHECKING:
    from wl_xpreproc.timebase.segments import SyncBoxSession

schema = dj.Schema()

# 'barcode' or 'trigger', and the distinction is not decoration. A camera
# aligned by barcode is precise to one frame period -- 2 ms at 500 Hz, which
# design spec section 3.1 notes is three orders of magnitude worse than the
# 33 us at 30 kHz and larger than a whole ohdpi frame. One aligned by an
# external trigger is exact, because the sync box then stamps the frame time
# itself and the barcode's job shrinks to identifying which trigger a frame is.
# A downstream analysis that cares about 2 ms has to be able to tell which it
# got, and cannot infer it from the rate.
#
# 'clock' and 'none' are the NI's (part 3b-1; design spec
# `2026-10-18-training-records-and-backup-clock-design.md`, amendments 50 and
# 51). 'clock': the system whose own samples are session time, SpikeGLX under
# the NI, on the identity map. 'none': a system with no way onto the session's
# clock yet, every one but SpikeGLX under the NI, its row `unfittable`.
# 'strobes' is Intan's under the NI (part 3b-2; amendments 44 to 50): its own
# strobe edges, matched to the NI's, are the pairs the fit stands on, where a
# barcode's decoded value would be under the sync box.
# 'analog' is the eye tracker's under the NI (design spec
# `2026-10-18-training-records-and-backup-clock-design.md`, amendments 77-80):
# its own columns, matched to their analog copy on an NI channel, are the
# pairs, less the copy's lag (`SystemTimebase.Copy`). Fitted, it is as good
# as the lag; unfittable, the copy was refused and no barcode places the file.
_TIME_SOURCE_ENUM = "enum('barcode','trigger','clock','none','strobes','analog')"

# The system whose own timeline is session time, under each clock that keeps
# it: its fit is identity, the truth rather than a placeholder (amendment 50's
# first minor: the identity row stops assuming the sync box).
_KEEPS_TIME = {"syncbox": "syncbox", "nidq": "spikeglx"}

# The systems carrying the sync box's barcodes that, under the NI's clock, are
# fitted by them against the NI's own (part 3b-3; design spec
# `2026-10-18-training-records-and-backup-clock-design.md`, amendment 56): the
# box itself, from its `B` records, the eye tracker and the cameras. SpikeGLX
# keeps the identity map and Intan its strobes, so neither is here.
_BY_THE_NIS_BARCODES = frozenset({"syncbox", "ohdpi", "bcam"})

# 'A', 'B', 'C' or 'D' -- 'pending' retired -- or 'N', where the NI kept time
# and its codes hold every run (part 3b-1). Design spec section 8: tier D was
# always fully derivable from timing alone -- any timing check failed -- but
# tiers A/B/C each carry a code-agreement or trial-count term, and event
# decoding was 1c-5's job. 1c-4 stored 'pending' rather than defaulting to a
# passing tier for exactly that reason: a tier derived from absent inputs
# treated as satisfied is a false claim of validation.
#
# 1c-5 Task 9 is what supplies those inputs, and `TimingProvenance.make()` now
# calls `events.agreement.resolve_tier` unconditionally -- so no code path
# writes 'pending' any more, and it is dropped from the enum rather than kept
# as a value nothing can reach. A stored value with no writer left is worse
# than no value at all: the next reader who finds it has to work out whether
# it means "unreachable" or "reachable and I haven't found how yet".
# The `pending_inputs` column that named the wait goes empty for the same
# reason, and Task 10 deleted the `PENDING_TIER_INPUTS` constant that used to
# fill it: an unread constant whose name asserts "pending" is the same false
# claim in a second place. What it held, and which phase ended the wait, is
# recorded on the column itself.
_TIER_ENUM = "enum('A','B','C','D','N','L')"

# Whether this system's clock was actually fitted, and if not, why not. Every
# (system, session) gets exactly one row, including the ones that could not be
# fitted.
#
# Returning from `make()` without inserting was the first design, on the
# argument that a row of nominal values is indistinguishable from a perfect
# fit. That argument stands; the conclusion did not. **DataJoint counts a
# `make()` that inserts nothing as a SUCCESS and leaves the key outstanding**,
# so the daemon re-scanned and re-decoded every unfittable system's recordings
# on every pass, forever, reporting two keys "populated" each time. Measured
# directly: `success_count` stayed at 2 across four consecutive passes with no
# row ever appearing.
#
# An explicit status dissolves the original objection -- the row says it was
# not fitted -- and it is strictly more informative than absence, which cannot
# distinguish "checked, could not fit" from "not reached yet".
_FIT_STATUS_ENUM = "enum('fitted','no_recording','unfittable')"
# `timebase/segments.py::SEGMENT_ROLES`, which a test holds this to.
_SEGMENT_ROLE_ENUM = ("enum('session_time','no_barcode','after_restart_unbridged','bridged_by_device',"
                      "'bridged_by_task_pc')")

# `TimingProvenance` once compared the measured block boundary with wl.works'
# assertion of it (`block_agreement`), within a tolerance kept here and later
# in `events.agreement`. Retired with `core.Block` (design spec
# `2026-10-01-session-listing-and-run-requests-design.md` section 5): it was
# computed once per session, before any request existed, so it never ran in
# wl.works' flow. A request's runs are checked as it arrives instead
# (`responder/jobs.py::_check_runs`).


@schema
class SessionClock(dj.Imported):
    definition = """
    # Which clock keeps the session's time, chosen once, by the first stage
    # that asks: the daemon, before its events stage, in a short transaction
    # of its own (design spec
    # `2026-10-18-training-records-and-backup-clock-design.md`, amendments 3
    # and 8). Every stage reads it through `timebase/clock.py::clock_for`.
    # Key: (subject, session_datetime).
    -> pipeline.Session
    ---
    source : enum('syncbox','nidq','lab')
    reason : varchar(255)  # one sentence: why this clock
    """

    @property
    def key_source(self):
        """Every landed session. Imported locally, as `SystemTimebase`'s is."""
        from wl_xpreproc.schema import ingest

        return pipeline.Session & ingest.Ingestion

    # Three-part make (DataJoint 2.3's `make_fetch`/`make_compute`/
    # `make_insert`): the choice may decode the NI, which never happens
    # inside the clock's transaction (amendment 43). `populate` runs
    # `make_fetch` and `make_compute` outside any transaction, then opens one,
    # runs `make_fetch` again and refuses the insert if what it read changed
    # (`datajoint/autopopulate.py::_populate1`). `make` itself is DataJoint's,
    # never overridden here: a `make` of our own would run inside the
    # transaction.

    def make_fetch(self, key: dict) -> tuple:
        """What the choice reads: the session's folder, what it was landed
        without, whether it was already timed (`timebase/clock.py::
        landed_facts`), the digest of its inputs (`choice_inputs`), and the
        refusal recorded for it, `(reason, inputs)`, or None."""
        from wl_xpreproc.schema import ingest
        from wl_xpreproc.timebase.clock import choice_inputs, landed_facts

        session_dir = (ingest.Ingestion & key).fetch1("session_dir")
        landed_without, already_timed = landed_facts(key)
        inputs = choice_inputs(Path(session_dir), key["subject"], landed_without, already_timed=already_timed)
        refused = [(row["reason"], row["inputs"]) for row in (ClockRefusal & key).to_dicts()]
        return session_dir, landed_without, already_timed, inputs, (refused[0] if refused else None)

    def make_compute(self, key: dict, session_dir: str, landed_without: dict[str, str], already_timed: bool,
                     inputs: str, refused: tuple[str, str] | None) -> tuple:
        """`(choice, reason, inputs)`: the choice, made as `clock_for` makes it
        outside a transaction (the sync box's log first, the NI's codes only
        when it does not reach the session's last run), or None and why no
        clock built so far can time the session. A refusal recorded for these
        same inputs is given again without decoding."""
        from wl_xpreproc.timebase.clock import NoClock, choose_landed, refusal_reason

        if refused is not None and refused[1] == inputs:
            return None, refused[0], inputs
        try:
            return choose_landed(Path(session_dir), key["subject"], landed_without, already_timed), None, inputs
        except NoClock as error:
            return None, refusal_reason(error, Path(session_dir)), inputs
        except Exception as error:  # noqa: BLE001 -- the older minors' b13
            # Recorded for these inputs, so it is not retried until a file
            # changes: after a fix in a reader, delete the session's
            # `ClockRefusal` row (or bump `CHOICE_RULES`) to choose again.
            # Any other error used to escape, park the job, and leave the
            # events stage saying "not recorded yet" on every pass. It is a
            # refusal for these inputs, said by its type, and its traceback is
            # logged; the choice is made again when an input changes.
            import logging

            from wl_xpreproc.timebase.clock import clipped

            logging.getLogger(__name__).warning("%s: choosing its clock failed", session_dir, exc_info=True)
            return None, clipped(f"choosing its clock failed: {type(error).__name__}: {error}"), inputs

    def make_insert(self, key: dict, choice, reason: str | None, inputs: str) -> None:
        """The clock, its refusal cleared; or, where none can time it, its
        refusal recorded in place of any earlier one, and nothing here: the
        session is asked again on the next pass, so one a clock can time once
        its files arrive is timed then, and its events stage says why on each pass
        (part 3a's final review, I3, amendment 37)."""
        if choice is None:
            ClockRefusal.insert1({**key, "reason": reason, "inputs": inputs}, replace=True)
            return
        # A stage's `clock_for` may have recorded the same choice since this
        # pass looked.
        self.insert1({**key, "source": choice.source, "reason": choice.reason}, skip_duplicates=True)
        (ClockRefusal & key).delete_quick()


@schema
class ClockRefusal(dj.Manual):
    definition = """
    # Why no clock built so far can time the session, as the daemon's
    # `SessionClock` pass found it, and a digest of what that choice read,
    # so it is decided again only when one of those changes, never by
    # decoding the NI on every pass (`timebase/clock.py::choice_inputs`).
    # Its events stage reports it on each pass. Cleared once a clock is
    # recorded. Key: (subject, session_datetime).
    -> pipeline.Session
    ---
    reason : varchar(255)  # one sentence, as `NoClock` or an unexpected error choosing the clock gave it
    inputs : char(64)      # sha256 hex of the choice's inputs
    """


@schema
class ClockReference(dj.Computed):
    definition = """
    # The wall-clock time of session t = 0, and where it came from, worked
    # out once by `timebase/clock.py::Clock.wall_reference` (the NWB builder
    # spec section 4.2; amendment 46), so that `GET /sessions` lists it and
    # every NWB file of the session reads it, and the two cannot disagree
    # (the requester's choice of 2026-11-24). Its manifest `started_at` is the
    # session's `session_datetime`. Key: (subject, session_datetime).
    -> SessionClock
    -> pipeline.event.BehaviorRecording
    ---
    reference_time   : datetime(6)  # naive UTC
    reference_source : enum('barcode','manifest','rig_clock','nidq_meta','lab_time')
    started_at_difference_s = null : double  # (s) started_at minus the source's time; null under the NI where none gave one
    """

    # `key_source` is DataJoint's own, the join of the two parents: a session
    # whose clock is recorded and whose events stage has run. The NI's case
    # reads `core.RigClock`, which the events stage writes in the same
    # transaction as `BehaviorRecording`, its done-marker, or never: so with
    # that row here, the rig's clock fit is final. The daemon runs this first
    # of its computed tables, the earliest point all its inputs exist.
    #
    # **What can change after it is stored.** The clock is chosen once
    # (`SessionClock`), and the session's files are landed and verified, so
    # neither changes. `core.RigClock` is refitted only by doing the events
    # stage again, which takes deleting `BehaviorRecording`, this row's
    # parent: the delete takes this row with it, and the next pass works it
    # out again after the events stage. Deleting the clock does the same. The
    # NI machine's zone (`clock.NIDQ_TIMEZONE`) is read once, as the daemon's
    # pass had it, as `SystemTimebase`'s analog copy reads it: a zone set
    # later changes no stored session.

    def make(self, key: dict) -> None:
        from wl_xpreproc.schema import ingest
        from wl_xpreproc.timebase.clock import clock_for, reference_row

        session_key = {k: key[k] for k in pipeline.Session.primary_key}
        session_dir = Path((ingest.Ingestion & session_key).fetch1("session_dir"))
        rig_clock = (core.RigClock & session_key).to_dicts()
        reference = clock_for(session_key, session_dir).wall_reference(
            session_key["session_datetime"], rig_at_zero=rig_clock[0]["rig_at_zero"] if rig_clock else None)
        self.insert1({**session_key, **reference_row(reference)})


@schema
class SyncBoxSegment(dj.Computed):
    definition = f"""
    # One segment of the session's sync box log: one process's records between
    # two rolls (design specs `2026-10-22-syncbox-records-and-segments-design.md`
    # section 6 and `2026-11-04-syncbox-header-design.md` section 8).
    # Key: (subject, session_datetime, segment_index).
    -> pipeline.Session
    segment_index : int unsigned  # its header's, which orders a folder's segments
    ---
    file_path          : varchar(255)  # relative to the session's syncbox folder
    boot_id            : varchar(255)  # as its header writes it
    n_barcodes         : int unsigned  # its 'B' records
    first_barcode=null : int unsigned  # null when it logged none
    last_barcode=null  : int unsigned
    clock_trusted      : tinyint(1)    # the box's judgement of its own wall clock, as written; acted on nowhere
    clock_reason       : varchar(255)
    role               : {_SEGMENT_ROLE_ENUM}
    barcode_delay_us=null : double  # added to every 'B' tick; null while unmeasured and uncorrected (section 5)
    process_uuid=null  : char(36)  # the process that wrote it, its header's; null before 2026-10-30
    timebase=null      : varchar(64)  # the clocks its ticks count, its header's; null before 2026-10-30
    follows=null       : varchar(255)  # how it follows the segment before it on its clock; null for a clock's first
    last_code_tick_us=null : bigint unsigned  # its last code word's tick; null when it logged none
    box_clock=null     : tinyint unsigned  # its clock, where not session time's and at most 255
    bridge_through=null : varchar(64)  # the device or task_pc that placed its clock, or why none did
    bridge_offset_s=null : double  # placed: a tick t is (t - origin_us) / 1e6 + this, in session seconds
    bridge_pairs=null  : int unsigned  # the pairs that placed its clock
    bridge_residual_ms_rms=null : double  # those pairs' residuals about the offset
    bridge_residual_ms_max=null : double
    """

    # The bridge's columns (design spec `2026-12-01-syncbox-bridges-design.md`
    # section 5.5, rulings R13 and R21) are null on every segment of session
    # time's own clock, and on every segment of a session whose box placed
    # nothing in session time: a session with one clock changes in nothing
    # (spec section 4). A later clock no bridge placed carries `box_clock`
    # and, in `bridge_through`, why, and nothing else. `box_clock` is what a
    # `core.Segment` row joins to its clock by, and is null above
    # `bridges.MAX_CLOCK`, a clock never placed.

    class Loss(dj.Part):
        definition = """
        # A loss of the segment's records: an 'L' record as the box wrote it
        # (wl-sync's Loss), a gap before the segment, the box recording
        # elsewhere on the same clock (design spec
        # `2026-11-04-syncbox-header-design.md` section 6), or a restart: the
        # unfilled downtime before a placed clock's first segment (design spec
        # `2026-12-01-syncbox-bridges-design.md` section 5.6). A restart spans
        # two clocks: its before_us is the earlier clock's tick, and its
        # tick_us and after_us are the later clock's.
        # Key: (subject, session_datetime, segment_index, loss_number).
        -> master
        loss_number : int unsigned  # from 1, a restart or a gap first, then the log's order
        ---
        cause          : varchar(32)  # the record's, gap, or restart
        path           : char(1)  # W, code words, or E, edges; W for a gap or a restart
        gpio=null      : tinyint unsigned  # the line, for an edge loss that names it
        lost=null      : int unsigned  # how many, at least 1; null for a gap or a restart
        bound=null     : varchar(16)  # exact or at_least; null for a gap or a restart
        tick_us        : bigint unsigned  # where the record sits in its path; a gap's or a restart's end
        before_us=null : bigint unsigned  # the last of its path known to precede it; a restart's, the earlier clock's
        after_us=null  : bigint unsigned  # the first known to follow it; a restart's, the later clock's
        start_s=null   : double  # before_us in session time, where the segment keeps it
        stop_s=null    : double  # after_us in session time, likewise; for a desync, the first code word after it
        why=null       : varchar(255)  # why a restart's downtime was not filled; null for every other loss
        """

    class Fill(dj.Part):
        definition = """
        # A restart's downtime filled from the NI's code words (design spec
        # `2026-12-01-syncbox-bridges-design.md` section 5.6), at the first segment of the clock after it.
        # Key: (subject, session_datetime, segment_index).
        -> master
        ---
        start_s : double  # the clock before's last record, session time
        stop_s  : double  # this clock's first record, session time
        n_words : int unsigned  # the NI's words strictly inside it
        source  : enum('nidq')
        """

    @property
    def key_source(self):
        """Every landed session with a sync box. Imported locally, as
        `SystemTimebase`'s is."""
        from wl_xpreproc.schema import ingest

        return pipeline.Session & ingest.Ingestion & (core.AcquisitionSystem & {"system": "syncbox"})

    def populate(self, *args, **kwargs):
        """`AutoPopulate.populate`, refused before any job is reserved while
        this process reads the table without `_HEADER_COLUMNS`: a database
        declared before 2026-11, which DataJoint never alters (design spec
        `2026-11-04-syncbox-header-design.md` section 8). The daemon reports
        this stage's error and runs the others."""
        if _lacks_header_columns():
            raise RuntimeError(
                f"{self.full_table_name} has no columns {', '.join(_HEADER_COLUMNS)}, as read by this process: a "
                "database declared before the sync box's header named its process. Nothing is recorded until it "
                f"is altered and the daemon restarted: {_header_statement()}"
            )
        return super().populate(*args, **kwargs)

    def make(self, key: dict) -> None:
        """The session's segments as the bridges placed them
        (`timebase/bridges.py::bridged_session`). This stage so decodes the
        NI inside its own transaction, which amendment 43 forbids for the
        clock's choice alone."""
        from wl_xpreproc.schema import ingest
        from wl_xpreproc.timebase import bridges

        session_dir = Path((ingest.Ingestion & key).fetch1("session_dir"))
        rows, losses, fills = _segment_rows(key, session_dir, bridges.bridged_session(session_dir))
        self.insert(rows)
        self.Loss.insert(losses)
        self.Fill.insert(fills)


def _segment_rows(key: dict, session_dir: Path, session: SyncBoxSession) -> tuple[list[dict], list[dict], list[dict]]:
    """The rows `SyncBoxSegment.make` inserts for `session`, a
    `timebase/segments.py::SyncBoxSession` read from `session_dir`: one per
    segment, one per loss (`Loss`), and one per filled downtime (`Fill`), at
    the first segment of the clock after it. A downtime left unfilled is a
    loss of cause `restart`, with why."""
    from wl_xpreproc.timebase.bridges import MAX_CLOCK

    rows = []
    for index, (log, role, follows) in enumerate(zip(session.logs, session.roles(), session.follows, strict=True)):
        clock = session.clocks[index]
        placement = None if session.in_session_time(index) else session.placement(clock)
        placed = placement is not None and placement.placed
        rows.append({
            **key, "segment_index": log.segment_index,
            "file_path": str(log.path.relative_to(session_dir / "syncbox")), "boot_id": log.boot_id,
            "n_barcodes": len(log.barcodes),
            "first_barcode": log.barcodes[0][0] if log.barcodes else None,
            "last_barcode": log.barcodes[-1][0] if log.barcodes else None,
            "clock_trusted": log.clock_trusted, "clock_reason": log.clock_reason, "role": role,
            "barcode_delay_us": log.barcode_delay_us, "process_uuid": log.process_uuid, "timebase": log.timebase,
            "follows": follows, "last_code_tick_us": log.codes[-1][0] if log.codes else None,
            "box_clock": clock if placement is not None and clock <= MAX_CLOCK else None,
            "bridge_through": None if placement is None else placement.through,
            "bridge_offset_s": placement.offset_s if placed else None,
            "bridge_pairs": placement.n_pairs if placed else None,
            "bridge_residual_ms_rms": placement.residual_ms_rms if placed else None,
            "bridge_residual_ms_max": placement.residual_ms_max if placed else None,
        })
    numbers: dict[int, int] = {}
    losses = []
    for loss in session.losses():
        numbers[loss.index] = numbers.get(loss.index, 0) + 1
        losses.append({**key, "segment_index": session.logs[loss.index].segment_index,
                       "loss_number": numbers[loss.index], "cause": loss.cause, "path": loss.path,
                       "gpio": loss.gpio, "lost": loss.lost, "bound": loss.bound, "tick_us": loss.tick_us,
                       "before_us": loss.before_us, "after_us": loss.after_us, "start_s": loss.start_s,
                       "stop_s": loss.stop_s, "why": loss.why})
    first = {downtime.clock: downtime.index for downtime in session.downtimes()}
    fills = [{**key, "segment_index": session.logs[first[fill.clock]].segment_index, "start_s": fill.start_s,
              "stop_s": fill.stop_s, "n_words": len(fill.words), "source": fill.source}
             for fill in session.fills if fill.filled]
    return rows, losses, fills


#: `SyncBoxSegment`'s columns from the header of 2026-10-30, after
#: `barcode_delay_us` in order, as DataJoint declares them: a `char` or
#: `varchar` column's comment begins with its declared type.
_HEADER_COLUMNS = ("process_uuid", "timebase", "follows", "last_code_tick_us")
_HEADER_DECLARATIONS = (
    "char(36) DEFAULT NULL COMMENT ':char(36):the process that wrote it, its header''s; null before 2026-10-30'",
    "varchar(64) DEFAULT NULL COMMENT ':varchar(64):the clocks its ticks count, its header''s; null before "
    "2026-10-30'",
    "varchar(255) DEFAULT NULL COMMENT ':varchar(255):how it follows the segment before it on its clock; null for "
    "a clock''s first'",
    "bigint unsigned DEFAULT NULL COMMENT 'its last code word''s tick; null when it logged none'",
)


def measured_runs(session_key: dict) -> list[tuple[float, float | None]]:
    """The session's runs in `core.Run`, as the sync box's timing check takes
    them (`timebase/segments.py::timing_check_fails`): each one's start and
    stop in session time, its stop None when it faulted, with no RUN_END, its
    last event not its end."""
    return [(row["run_start_time"], row["run_stop_time"] if row["closed"] else None)
            for row in (core.Run & session_key).to_dicts(order_by="run_number")]


def _lacks_header_columns() -> bool:
    """`SyncBoxSegment`, as this process's DataJoint reads it, lacks one of
    `_HEADER_COLUMNS`. DataJoint reads a table's columns once per process."""
    return not set(_HEADER_COLUMNS) <= set(SyncBoxSegment.heading.names)


def _header_statement() -> str:
    """The statement that adds `_HEADER_COLUMNS` to a `SyncBoxSegment`
    declared before them, as DataJoint declares them."""
    after = ("barcode_delay_us", *_HEADER_COLUMNS[:-1])
    return f"ALTER TABLE {SyncBoxSegment.full_table_name} " + ", ".join(
        f"ADD COLUMN {column} {declaration} AFTER {previous}"
        for column, declaration, previous in zip(_HEADER_COLUMNS, _HEADER_DECLARATIONS, after, strict=True))


@schema
class SystemTimebase(dj.Computed):
    definition = f"""
    # The once-per-(system, session) clock fit. Rate is pooled across every
    # barcode in the session; offset is per-segment and lives on Segment.
    # Key: (subject, session_datetime, system).
    -> core.AcquisitionSystem
    ---
    fit_status         : {_FIT_STATUS_ENUM}  # read this before any column below
    time_source        : {_TIME_SOURCE_ENUM}  # the mechanism attempted
    n_barcodes_decoded : int unsigned  # decoded AND trusted -- see make()
    n_barcodes_matched : int unsigned  # of those, present in the sync box's log
    n_strobes_matched=null : int unsigned  # Intan's edges matched to the NI's; null unless time_source is strobes
    nominal_rate_hz=null : double  # what the device believes it samples at
    fitted_rate_hz=null  : double  # nominal * (1 + drift_ppm/1e6)
    drift_ppm=null       : double  # against session time, which the sync box defines
    residual_us_rms=null : double
    residual_us_max=null : double
    """

    # NULL where a fit was not reached, rather than zero. A stored drift of
    # 0.0 ppm with a 0.0 us residual is exactly what a flawless fit looks like,
    # so a system that was never fitted would read as the best-aligned one in
    # the session. `fit_status` is the column to branch on; the rest are its
    # payload.

    class Copy(dj.Part):
        definition = """
        # The eye tracker's analog copy on the NI, where it was looked for: the
        # eye tracker under the NI's clock, with one eye file (design spec
        # `2026-10-18-training-records-and-backup-clock-design.md`, amendments
        # 77-80). `outcome` is amendment 77's: placed; failed, a channel gave
        # the distinct windows but the fit was refused; or absent, none did.
        # The lag is removed from every pair's NI time before the fit. Placed,
        # the file's offset, residual and first sample are kept here for
        # `Segment.make`, which writes them without matching the copy again,
        # for that file alone: the one `placed_*` names (`copy_identity`).
        # `search_unaimed` is why the two files' clocks did not aim the channel
        # search (amendment 85), null where they did: unaimed, an eye file far
        # from the NI's start is reported absent though its copy is there.
        # Key: (subject, session_datetime, system).
        -> master
        ---
        outcome                  : enum('placed','failed','absent')
        refusal=''               : varchar(255)  # why it was refused; '' unless failed
        ni_channel=null          : smallint      # the copy's channel, XA<k>; null unless placed
        signal=null              : varchar(32)   # the eye columns it matched, a name in analog_copy.FAMILIES
        n_pairs=null             : int unsigned  # the pairs the fit stands on, after the drop
        n_dropped=null           : int unsigned  # pairs off the line, dropped (78)
        dropped_stretches=null   : varchar(255)  # placed: their eye seconds, "100.0-110.0 s, ..."; null for none
        lag_s=null               : double        # removed from each pair's NI time; 0 where unmeasured
        lag_measured=null        : tinyint(1)    # 0: no lag measured on the rig, so 0
        lag_source_datetime=null : datetime      # the session it was measured in; this one's where measured here
        agreement_us=null        : double        # the corrected copy against the file's barcodes in the span, at worst
        offset_s=null            : double        # placed: the file's, session_s = device_s / scale + offset_s
        residual_us=null         : double        # placed: the corrected pairs' RMS about that offset
        first_sample=null        : bigint        # placed: the eye row at the first pair, as Segment's first_sample
        placed_file=null         : varchar(255)  # placed: the file it placed, relative to the session's folder
        placed_rows=null         : int unsigned  # placed: that file's rows
        placed_bytes=null        : bigint unsigned  # placed: that file's size
        search_unaimed=null      : varchar(255)  # why the clocks did not aim the search (85); null where they did
        rig                      : varchar(64)   # the manifest's
        """

    @property
    def key_source(self):
        """Only systems belonging to a session that actually landed.

        `ingest.Ingestion` carries `session_dir`, which is the only record of
        where a session's files are -- so a system whose session has no
        `Ingestion` row cannot be read at all, and attempting it would fail
        inside `make()` for every such key on every daemon pass. Restricting
        here means those keys are simply not yet due.

        Imported locally: `ingest` and `timebase` are peers, and an import-time
        dependency between them would order two schema modules that have no
        ordering.
        """
        from wl_xpreproc.schema import ingest

        return core.AcquisitionSystem & ingest.Ingestion

    def make(self, key: dict) -> None:
        """Fit this system's clock against session time, pooling the session.

        The system that keeps time -- the sync box under its clock, SpikeGLX
        under the NI's (`_KEEPS_TIME`) -- is inserted with an identity fit
        rather than skipped. Session time IS its timeline, so a fit of it
        against itself is exactly zero drift with zero residual -- that is the
        truth, not a placeholder, and an absent row would read as "this system
        was never aligned", which is the one thing it certainly was.

        Under the NI's clock Intan is fitted by its strobes (`time_source`
        'strobes', part 3b-2): each recording is anchored on its own against
        the NI's (`timebase/intan.py::place_intan`), and the ones that anchor
        are pooled into one rate, each with its own intercept, as barcodes
        are. The sync box, the eye tracker and the cameras
        (`_BY_THE_NIS_BARCODES`) take the barcode path below against the NI's
        own barcodes, `clock.barcode_reference()` (part 3b-3, amendments 54
        and 56): a box that recorded part of the session places them over the
        part it covered. Where the NI decoded no barcode, that reference is
        empty, and they are `unfittable`, by no mechanism (`time_source`
        'none'), as in 3b-1: a dead NI barcode line places nothing, and never
        makes their files outside the span (the plan's decision 2). See
        design spec `2026-10-18-training-records-and-backup-clock-design.md`,
        amendments 40 and 44 to 57.

        The eye tracker under the NI, with one eye file, is first looked for
        on the NI's analog inputs, by its copy (`_make_by_copy`, amendments
        77-80): placed by it, its `time_source` is 'analog'; where the copy
        is absent, or refused while its barcodes place the file, the barcode
        path stands. Either way its `Copy` row says what was found.
        """
        from wl_xpreproc.schema import ingest
        from wl_xpreproc.timebase import segments
        from wl_xpreproc.timebase.clock import clock_for

        session_dir = Path(
            (ingest.Ingestion & {k: key[k] for k in pipeline.Session.primary_key}).fetch1(
                "session_dir"
            )
        )
        scans = segments.scan_system(key["system"], session_dir / key["system"])
        row = {**key, "time_source": "barcode", "n_barcodes_decoded": 0,
               "n_barcodes_matched": 0}

        if not scans:
            # Device absence never blocks ingest (1c-2's rule) -- but an
            # AcquisitionSystem row says this system WAS present, so finding no
            # recording under it is a real disagreement, and it is recorded as
            # one for the daily report to surface. Recorded before the clock
            # is asked, as it always was: nothing is placed, so no clock is
            # needed, and `fit_status` is read before `time_source`.
            self.insert1({**row, "fit_status": "no_recording"})
            return

        clock = clock_for(key, session_dir)
        # Under lab time no system keeps time: the rig's own clock does.
        keeps_time = key["system"] == _KEEPS_TIME.get(clock.source)
        # 'barcode' under the sync box, because nothing in this pipeline is
        # trigger-timed yet. Whether the sync box can also trigger ohdpi's
        # frames is design spec section 12's open hardware question; until it
        # is answered, claiming 'trigger' would assert a precision that was
        # never measured. Under the NI, 'clock' for SpikeGLX, 'strobes' for
        # Intan, and 'barcode' for the systems carrying the box's barcodes
        # where the NI decoded some; 'none' for them where it decoded none.
        by_strobes = clock.source == "nidq" and key["system"] == "rhs"
        # The NI's barcodes, under its clock; the sync box's reference is
        # read where it is used (`_by_barcodes`).
        reference: dict[int, float] = {}
        if clock.source == "nidq":
            reference = clock.barcode_reference() if key["system"] in _BY_THE_NIS_BARCODES else {}
            row["time_source"] = ("clock" if keeps_time else "strobes" if by_strobes
                                  else "barcode" if reference else "none")

        # `scan.barcodes` is the gap-CLEAR set, not the raw decode:
        # `segments.scan_system` drops any word a dropped-frame gap fell
        # inside, because such a word decodes to a plausible WRONG value
        # rather than failing `decode_edges`' structural checks. The filter
        # sits before this point deliberately -- `fit_rate` below maps barcode
        # VALUE to time, so one corrupt value would skew the whole session's
        # rate. On every system but ohdpi, and on any ohdpi recording with no
        # gaps, this is identical to the raw decode.
        decoded = [barcode for scan in scans for barcode in scan.barcodes]
        nominal_rate_hz = scans[0].stream.fs_hz
        row["n_barcodes_decoded"] = len(decoded)

        if keeps_time:
            # Session time IS this system's timeline, so its fit against itself
            # is exactly identity -- the truth, not a placeholder. Under the
            # sync box, matched are the barcodes the reference holds: every
            # placed clock's, a later process's once a bridge places it, and
            # never one of a clock no bridge placed (part 1's deferred finding;
            # design specs `2026-11-04-syncbox-header-design.md` section 9 and
            # `2026-12-01-syncbox-bridges-design.md` section 5.1). Under the NI's
            # clock SpikeGLX's own barcodes ARE the reference (amendment 54),
            # so nothing is matched against it and none is counted.
            reference = clock.barcode_reference() if decoded and clock.source == "syncbox" else {}
            self.insert1(
                {
                    **row,
                    "fit_status": "fitted",
                    "n_barcodes_matched": sum(1 for barcode in decoded if barcode.value in reference),
                    "nominal_rate_hz": nominal_rate_hz,
                    "fitted_rate_hz": nominal_rate_hz,
                    "drift_ppm": 0.0,
                    "residual_us_rms": 0.0,
                    "residual_us_max": 0.0,
                }
            )
            return

        if by_strobes:
            self._make_by_strobes(row, scans, session_dir, nominal_rate_hz)
            return

        # The eye tracker under the NI, by its analog copy (amendments 77-80).
        # One eye file only: a session with more keeps 3b-3's rules, and no
        # copy is looked for (amendment 77's builder's call).
        if clock.source == "nidq" and key["system"] == "ohdpi" and len(scans) == 1:
            self._make_by_copy(key, row, scans[0], session_dir, clock, reference, nominal_rate_hz)
            return

        self.insert1(self._by_barcodes(row, scans, clock, reference, nominal_rate_hz)[0])

    def _by_barcodes(self, row: dict, scans: list, clock, reference: dict, nominal_rate_hz: float) -> tuple:
        """The row the barcode path gives, and its rate fit, or None where the
        row is `unfittable`: today's path for every system but the one that
        keeps time and Intan under the NI, and 3b-3's for the eye tracker
        whose copy is absent, or failed where its barcodes place it."""
        from wl_xpreproc.timebase.fit import fit_rate_across

        if clock.source == "nidq" and row["time_source"] == "none":
            # No way onto the NI's clock: not a system carrying the box's
            # barcodes, or the NI decoded none of them (amendment 51; the
            # plan's decision 2). The fit columns stay NULL, as for any system
            # that could not be fitted.
            return {**row, "fit_status": "unfittable", "nominal_rate_hz": nominal_rate_hz}, None

        if clock.source != "nidq":
            reference = clock.barcode_reference()
        try:
            fit = fit_rate_across([scan.barcodes for scan in scans], reference, nominal_rate_hz)
        except ValueError:
            # Design spec section 10 names this as a failure path to exercise:
            # "a system with zero decodable barcodes". The row records that it
            # was checked and could not be fitted; the fit columns stay NULL,
            # because zeros there are what a flawless fit looks like.
            return {**row, "fit_status": "unfittable", "nominal_rate_hz": nominal_rate_hz}, None

        return {
            **row,
            "fit_status": "fitted",
            "n_barcodes_matched": fit.n_matched,
            "nominal_rate_hz": nominal_rate_hz,
            "fitted_rate_hz": fit.fitted_rate_hz,
            "drift_ppm": fit.drift_ppm,
            "residual_us_rms": fit.residual_us_rms,
            "residual_us_max": fit.residual_us_max,
        }, fit

    def _make_by_copy(self, key: dict, row: dict, scan, session_dir: Path, clock, reference: dict,
                      nominal_rate_hz: float) -> None:
        """The eye tracker under the NI: placed by its analog copy, with a
        `Copy` row saying how (amendments 77-80; the plan's outcome table).

        - **Absent** (`NoCopy`: no channel gave `MIN_PAIRS` distinct windows):
          3b-3's row, by the NI's barcodes or by none.
        - **Failed** (`CopyRefused`): 3b-3's row where its barcodes fit;
          else `unfittable` by the analog mechanism, and `Segment.make`
          rejects the file as `no_analog_match`.
        - **Placed:** `fitted` by the analog mechanism, the rate fitted to the
          copy's pairs less the lag. Where barcodes also place the file, the
          lag is measured over the file's own barcodes in the covered span,
          and the corrected copy is held against them there (`_cross_check`);
          else it is carried from the rig (`_carried_lag`), or is 0 and
          unmeasured. A lag once used is kept (amendment 28): nothing here
          re-places a session.

        Placed, the file's offset, its residual and its first sample are
        stored on the `Copy` row too, and `Segment.make` writes them as they
        are: the copy is matched once per session, here (fix round 1,
        finding 1), never again for the segment.
        """
        from wl_xpreproc.timebase.analog_copy import CopyRefused, NoCopy, place_eye_by_copy, stretches_text
        from wl_xpreproc.timebase.clock import clipped
        from wl_xpreproc.timebase.fit import fit_offset, fit_offset_to_pairs, fit_pairs_across

        by_barcodes, barcode_fit = self._by_barcodes(row, [scan], clock, reference, nominal_rate_hz)
        copy = {**key, "rig": _manifest_rig(session_dir)}
        try:
            placement = place_eye_by_copy(session_dir, scan.path)
        except NoCopy as absent:
            self.insert1(by_barcodes)
            self.Copy.insert1({**copy, "outcome": "absent", "search_unaimed": _unaimed(absent.search_unaimed)})
            return
        except CopyRefused as refusal:
            self.insert1(by_barcodes if barcode_fit is not None else {
                **row, "time_source": "analog", "fit_status": "unfittable", "nominal_rate_hz": nominal_rate_hz})
            self.Copy.insert1({**copy, "outcome": "failed", "refusal": clipped(str(refusal)),
                               "search_unaimed": _unaimed(refusal.search_unaimed)})
            return

        pairs = placement.match.pairs
        measured = None
        if barcode_fit is not None:
            barcode_line = (barcode_fit.scale, fit_offset(scan.barcodes, reference, barcode_fit).offset_s)
            measured = _cross_check(pairs, scan.barcodes, reference, barcode_line, clock.covered_span(),
                                    nominal_rate_hz)
        if measured is not None:
            (lag_s, agreement_us), source_datetime = measured, key["session_datetime"]
        else:
            agreement_us = None
            lag_s, source_datetime = _carried_lag(copy["rig"], key["session_datetime"]) or (0.0, None)
        corrected = [(ni_s - lag_s, device_s) for ni_s, device_s in pairs]
        fit = fit_pairs_across([corrected], nominal_rate_hz)
        offset = fit_offset_to_pairs(corrected, fit)
        self.insert1({
            **row,
            "time_source": "analog",
            "fit_status": "fitted",
            "n_barcodes_matched": 0 if barcode_fit is None else barcode_fit.n_matched,
            "nominal_rate_hz": nominal_rate_hz,
            "fitted_rate_hz": fit.fitted_rate_hz,
            "drift_ppm": fit.drift_ppm,
            "residual_us_rms": fit.residual_us_rms,
            "residual_us_max": fit.residual_us_max,
        })
        self.Copy.insert1({
            **copy, "outcome": "placed", "ni_channel": placement.match.channel, "signal": placement.match.signal,
            "n_pairs": len(pairs), "n_dropped": placement.match.n_dropped,
            "dropped_stretches": stretches_text(placement.match.dropped_stretches, limit=255) or None, "lag_s": lag_s,
            "lag_measured": source_datetime is not None, "lag_source_datetime": source_datetime,
            "agreement_us": agreement_us, "offset_s": offset.offset_s, "residual_us": offset.residual_us,
            "first_sample": placement.first_sample, "search_unaimed": _unaimed(placement.search_unaimed),
            **dict(zip(("placed_file", "placed_rows", "placed_bytes"), copy_identity(scan, session_dir), strict=True)),
        })

    def _make_by_strobes(self, row: dict, scans: list, session_dir: Path, nominal_rate_hz: float) -> None:
        """Intan under the NI: the recordings that anchor, fitted as one.

        A recording that cannot be anchored is left out of the fit, and
        `Segment.make` names it; the others still fit. With none anchored the
        row is `unfittable` and its fit columns stay NULL, for the reason the
        class gives, and `n_strobes_matched` with them: no strobe was matched.
        """
        from wl_xpreproc.timebase.fit import fit_pairs_across
        from wl_xpreproc.timebase.intan import place_intan
        from wl_xpreproc.timebase.strobes import Unanchored

        groups = []
        for scan in scans:
            try:
                groups.append(place_intan(session_dir, scan.path).pairs)
            except Unanchored:
                continue
        try:
            fit = fit_pairs_across(groups, nominal_rate_hz)
        except ValueError:
            self.insert1({**row, "fit_status": "unfittable", "nominal_rate_hz": nominal_rate_hz})
            return
        self.insert1(
            {
                **row,
                "fit_status": "fitted",
                "n_strobes_matched": sum(len(pairs) for pairs in groups),
                "nominal_rate_hz": nominal_rate_hz,
                "fitted_rate_hz": fit.fitted_rate_hz,
                "drift_ppm": fit.drift_ppm,
                "residual_us_rms": fit.residual_us_rms,
                "residual_us_max": fit.residual_us_max,
            }
        )


def copy_identity(scan, session_dir: Path) -> tuple[str, int, int]:
    """The eye file a copy's placement belongs to, as `SystemTimebase.Copy`
    records it and `Segment.make` checks it (fix round 2): its path within the
    session's folder, its rows (frames less those missing) and its size in
    bytes. The path and the size are what `timebase/clock.py::choice_inputs`
    already holds a file by; its modification time is left out, since a copy
    of the session, or the archive's rehydration, resets it (as ruling R14
    leaves it out of the eye's start)."""
    return (str(scan.path.relative_to(session_dir)), int(scan.stream.n_samples - scan.n_frames_missing),
            int(scan.path.stat().st_size))


def _unaimed(reason: str | None) -> str | None:
    """`Copy.search_unaimed`: the reason, cut to its column, or None."""
    from wl_xpreproc.timebase.clock import clipped

    return None if reason is None else clipped(reason)


def _manifest_rig(session_dir: Path) -> str:
    """The rig the session's manifest names, the one a lag is carried within
    (amendment 79), or '' where it cannot be read, from which nothing is
    carried."""
    from wl_xpreproc.contracts.manifest import SessionManifest
    from wl_xpreproc.contracts.paths import MANIFEST_FILENAME

    try:
        return SessionManifest.from_yaml((session_dir / MANIFEST_FILENAME).read_text(encoding="utf-8")).rig
    except (OSError, ValueError):
        return ""


def _cross_check(pairs, barcodes, reference: dict, barcode_line: tuple[float, float],
                 span: tuple[float, float] | None, nominal_rate_hz: float) -> tuple[float, float] | None:
    """`(lag_s, agreement_us)`: the copy's lag as the file's barcodes measure
    it, and how far, after it is removed, the copy then sits from them at
    worst (amendment 79). None where nothing measures it: no span, or no pair
    of the copy's over the file's own barcodes.

    **Over the file's own barcodes in the span** (fix round 1, finding 4):
    from the session time of its first barcode the NI holds to that of its
    last, within the span. An eye file started or stopped inside the box's
    span has no barcode past those ends, and the barcodes' line there is
    extrapolated, its rate the worst-measured thing in it (2 ms frames over a
    short stretch), so a sound session would be called D for it.

    - `lag_s = mean(ni_s - barcode_s(device_s))` over the copy's pairs whose
      NI time lies in that interval, `barcode_s` the file's placement by its
      barcodes, `barcode_line`, `(scale, offset_s)`: 3b-3's rate and offset.
    - `agreement_us` is the largest of the corrected copy's placement (its own
      rate fit and offset through every corrected pair, as the file is
      placed) less the barcodes', at the interval's two ends, where two lines
      differ most, and of each corrected pair inside it less the barcodes'
      placement of its device time."""
    from wl_xpreproc.timebase.fit import fit_offset_to_pairs, fit_pairs_across

    if span is None:
        return None
    shared = [reference[barcode.value] for barcode in barcodes if barcode.value in reference]
    low_s, high_s = max(min(shared, default=math.inf), span[0]), min(max(shared, default=-math.inf), span[1])
    scale, offset_s = barcode_line
    departures = [(ni_s, device_s, ni_s - (device_s / scale + offset_s)) for ni_s, device_s in pairs
                  if low_s <= ni_s <= high_s]
    if not departures:
        return None
    lag_s = sum(departure for _ni_s, _device_s, departure in departures) / len(departures)
    corrected = [(ni_s - lag_s, device_s) for ni_s, device_s in pairs]
    fit = fit_pairs_across([corrected], nominal_rate_hz)
    copy_offset_s = fit_offset_to_pairs(corrected, fit).offset_s
    at_ends = [abs((session_s - offset_s) * scale / fit.scale + copy_offset_s - session_s)
               for session_s in (low_s, high_s)]
    at_pairs = [abs(departure - lag_s) for _ni_s, _device_s, departure in departures]
    return lag_s, max(at_ends + at_pairs) * 1e6


def _lag_in_bounds(lag_s: float) -> bool:
    """Amendment 79's bound: the copy cannot lead its frame, nor trail it by
    more than `LAG_CEILING_S`."""
    from wl_xpreproc.timebase.analog_copy import LAG_CEILING_S

    return 0.0 <= lag_s <= LAG_CEILING_S


def _frame_us(nominal_rate_hz: float) -> float:
    """One eye frame, the cross-check's bound (amendment 79)."""
    return 1e6 / nominal_rate_hz


def copy_fails(copy: dict, nominal_rate_hz: float) -> bool:
    """A placed `Copy` row whose measured lag fails amendment 79's checks: out
    of bounds, or, measured here, a corrected copy more than a frame off the
    barcodes over the span. Such a session is tier D (`TimingProvenance`)."""
    if copy["outcome"] != "placed" or not copy["lag_measured"]:
        return False
    disagrees = copy["agreement_us"] is not None and copy["agreement_us"] > _frame_us(nominal_rate_hz)
    return disagrees or not _lag_in_bounds(copy["lag_s"])


def _carried_lag(rig: str, session_datetime) -> tuple | None:
    """`(lag_s, the session it was measured in)`: the latest lag measured on
    `rig` at or before `session_datetime` whose copy passed its own checks
    (amendment 79; ruling P2), or None. Measured there, not carried: its
    `agreement_us` is set. The copy's checks, not the session's tier, decide,
    since every session's fits are made before any tier is (ruling P2). A
    session not yet placed is not read, so one placed before its rig's
    earlier measurement is kept as placed (ruling P3, amendment 28)."""
    if not rig:
        return None
    rows = (SystemTimebase.Copy * SystemTimebase.proj("nominal_rate_hz") & {"rig": rig, "outcome": "placed"}
            & f"session_datetime <= '{session_datetime}'").to_dicts()
    good = [row for row in rows if row["lag_measured"] and row["agreement_us"] is not None
            and not copy_fails(row, row["nominal_rate_hz"])]
    if not good:
        return None
    latest = max(good, key=lambda row: (row["session_datetime"], row["subject"]))
    return latest["lag_s"], latest["session_datetime"]


@schema
class TimingProvenance(dj.Computed):
    definition = f"""
    # Session-level timing provenance (spec 4.7), and the tier -- now fully
    # resolved, not merely the part timing alone can derive (1c-5 Task 9).
    # Key: (subject, session_datetime).
    -> pipeline.Session
    ---
    tier                  : {_TIER_ENUM}
    n_barcodes_emitted=null : int unsigned  # the sync box's own log is the source; null under the NI's clock
    n_systems_aligned     : int unsigned
    n_segments            : int unsigned
    n_rejected_segments   : int unsigned
    worst_residual_us     : double  # the largest residual over every system
    worst_drift_ppm       : double  # the largest magnitude, signed as measured
    pending_inputs        : varchar(255)  # always '' -- see the note below
    # Empty on every row, and that is a finished state rather than a
    # placeholder. 1c-4 wrote "event_code_agreement,trial_count_agreement,
    # camera_trigger_count" here on every session: the three inputs tiers A, B
    # and C turn on (spec section 4.7), none of which could be computed without
    # an event decoder. 1c-5 ended that wait -- all three are measured in
    # `make()` and stored in their own columns below -- so nothing is pending
    # and the string is empty.
    #
    # Emptied rather than dropped, for the same reason 1c-2's daily report
    # names the categories it cannot yet count rather than omitting them: a
    # reader must be able to see WHAT is missing, not only that something is.
    # `''` states "nothing is pending", which an absent column could not
    # distinguish from "nobody ever checked". If a later phase has to defer one
    # of the three again, this is where it says so.
    # Every field `events.agreement.TierInputs` took to reach `tier`, kept on
    # the row: spec section 4.7 requires the tier be "derived, not asserted"
    # and re-derivable under different thresholds later, which a stored
    # verdict with the evidence discarded could never satisfy.
    event_code_agreement=null  : float    # Pi vs NI code-stream fraction; null with <2 full-code records
    trial_count_agreement=null : tinyint(1)  # codes vs task file; null when no task file existed
    camera_trigger_count=null  : int unsigned  # bcam sidecar frames actually received; null with no bcam
    n_full_code_records        : int unsigned  # independent Pi/NI records that decoded content
    n_strobe_witnesses         : int unsigned  # RHS-style witnesses whose edge count matched
    decode_errors               : int unsigned  # DecodeErrors across every full-code record
    covered_start_s=null : double  # under the NI: its first barcode, session s; null where it decoded none, or under the sync box
    covered_end_s=null   : double  # under the NI: its last barcode, session s; null where covered_start_s is
    """

    class Bridge(dj.Part):
        definition = """
        # Each sync box clock other than session time's, as the session was timed through it (design spec
        # `2026-12-01-syncbox-bridges-design.md` section 5.5): which bridge placed it and to what precision, or why
        # none did, and its downtime, filled or lost. Key: (subject, session_datetime, box_clock).
        -> master
        box_clock : tinyint unsigned  # as timebase.SyncBoxSegment.box_clock
        ---
        first_segment          : int unsigned  # its first segment's segment_index
        bridge                 : enum('device','task_pc','none')
        bridge_through         : varchar(64)
        bridge_pairs=null      : int unsigned
        bridge_residual_ms_rms=null : double
        bridge_residual_ms_max=null : double
        downtime_start_s=null  : double  # null where it is not placed
        downtime_stop_s=null   : double
        filled_words=null      : int unsigned  # the NI's words filled into it; null where it was not filled
        """

    @property
    def key_source(self):
        """Sessions that landed. Same reasoning as `SystemTimebase.key_source`."""
        from wl_xpreproc.schema import ingest

        return pipeline.Session & ingest.Ingestion

    def make(self, key: dict) -> None:
        """Record parent spec section 4.7's timing metrics, and resolve the
        tier.

        **1c-5 Task 9: every input `events.agreement.resolve_tier` needs is now
        measured here**, by re-decoding the session's own files rather than by
        reading `pipeline.event.Event` -- which holds only the Pi's already-
        merged decode (`schema/events.py`'s own docstring: "the canonical
        trial list is built from the sync box (the Pi) alone"). The NI's own
        record, the RHS strobe witness, and both cross-checks all need a
        SECOND, independent look at the raw files, which is exactly what
        `decode_errors`, `event_code_agreement`, the witness count, and
        `trial_count_agreement` are for.

        **A session whose sync box restarted earns its tier** (design spec
        `2026-12-01-syncbox-bridges-design.md` §0 decision 3, §5.5 and §5.6),
        under the box's clock: the timing check reads the bridged session's
        losses, a downtime the NI filled covered and one left unfilled a loss
        like a gap; the decode is the clock's, in groups (ruling R9); and the
        box's own words, with no fill, are held against the NI's outside
        every filled stretch (ruling R10). `Bridge` names each later clock's
        bridge, its precision and its downtime. Nothing changes under the NI.

        **The pre-1c-5 timing check still forces D on its own, unconditionally,
        checked BEFORE `resolve_tier` is consulted at all.** None of
        `TierInputs`' six fields represents an alignment failure -- folding
        one into (say) `decode_errors` would corrupt a column whose whole
        point is to mean one specific, re-derivable thing.

        **`failed` firing does not by itself skip the evidence**, for the same
        reason `worst_residual_us`/`worst_drift_ppm` already were computed
        regardless: a session already known to have failed is not any less
        worth recording the rest of. The gate on the evidence below is
        `syncbox_fitted`, never `failed` -- see the long comment on it.

        **But the two are not independent, and the docstring used to claim they
        were.** `failed` is `len(aligned) < len(systems) or bool(rejected)`, so
        it fires whenever ANY present system went unfitted -- the syncbox
        included. When the syncbox is the system that failed (`fit_status` of
        `no_recording` or `unfittable`, both reachable from
        `SystemTimebase.make()`), `syncbox_fitted` is False and all six
        evidence columns keep their zero/`None` defaults, indistinguishable
        from a genuinely uncorroborated session. So the guarantee holds
        precisely when the failure is somewhere OTHER than the syncbox -- a
        rejected segment, or another system that could not be fitted -- which
        is the case the gate was separated from `failed` to rescue.
        """
        from wl_xpreproc.contracts.events import DecodeError, decode_stream
        from wl_xpreproc.contracts.sidecar import read_sidecar
        from wl_xpreproc.events import agreement
        from wl_xpreproc.events.extract import extract_nidq_words, extract_rhs_witness
        from wl_xpreproc.events.taskfile import SyntheticTaskFileReader, UnsupportedTaskFile
        from wl_xpreproc.schema import core, ingest
        from wl_xpreproc.timebase import bridges, segments
        from wl_xpreproc.timebase.clock import _rig_record, clock_for
        from wl_xpreproc.timebase.fit import fit_offset

        session_key = {k: key[k] for k in pipeline.Session.primary_key}

        fits = (SystemTimebase & key).to_dicts()
        segment_rows = (core.Segment & key).to_dicts()
        rejected = (core.RejectedSegment & key).to_dicts()
        systems = (core.AcquisitionSystem & key).to_dicts()
        system_names = {row["system"] for row in systems}

        # The sync box emitted them; every other system is measured against it.
        emitted = max(
            (fit["n_barcodes_decoded"] for fit in fits if fit["system"] == "syncbox"),
            default=0,
        )
        aligned = [fit for fit in fits if fit["fit_status"] == "fitted"]

        session_dir = Path((ingest.Ingestion & session_key).fetch1("session_dir"))
        clocks = (SessionClock & session_key).to_dicts()
        under_the_ni = bool(clocks) and clocks[0]["source"] == "nidq"
        # Lab time (part 4a): no system carries a barcode on the rig's clock,
        # so each system is left out and named, never failed (section 6.4).
        under_lab = bool(clocks) and clocks[0]["source"] == "lab"

        # Under the NI's clock a file whose barcodes the NI did not record is
        # left out and named, not failed, and so is a system whose every file
        # is that (amendment 57). Such a system is `unfittable` with no
        # `Segment` row: `Segment.make` writes each file of a system with no
        # fit as rejected, so its reasons are every file's. Only one fitted
        # by the NI's barcodes (`time_source` 'barcode'): with no reference
        # nothing is outside it (the plan's decision 2), whatever a file's
        # reason says.
        outside = [row for row in rejected
                   if under_lab or (under_the_ni and row["reason"] == segments.OUTSIDE_COVERED_SPAN)]
        left_out = {
            fit["system"] for fit in fits
            if fit["fit_status"] == "unfittable" and fit["time_source"] == "barcode"
            and any(row["system"] == fit["system"] for row in outside)
            and all(row["reason"] == segments.OUTSIDE_COVERED_SPAN
                    for row in rejected if row["system"] == fit["system"])
        } | ({fit["system"] for fit in fits if fit["fit_status"] == "unfittable"} if under_lab else set())

        # A timing check failed if any present system could not be fitted, or
        # if any file was rejected. Both are failures of THIS phase's own
        # checks, unrelated to any of TierInputs' own fields and unchanged
        # from before 1c-5, but for what amendment 57 leaves out.
        failed = len(aligned) + len(left_out) < len(systems) or len(rejected) > len(outside)

        # And if the eye tracker's copy measured a lag that fails amendment
        # 79's checks: below 0 or past the ceiling, or a corrected copy more
        # than a frame off the barcodes over the span.
        copies = (SystemTimebase.Copy * SystemTimebase.proj("nominal_rate_hz") & session_key).to_dicts()
        failed = failed or any(copy_fails(copy, copy["nominal_rate_hz"]) for copy in copies)

        # And if the box lost code words of session time where they mattered:
        # in a measured run, or by a desync no code word follows, after which
        # nothing is measured (design spec `2026-11-04-syncbox-header-design.md`
        # section 6; wl-sync's note 8 closes one that a code word follows).
        # Not under the NI's clock (amendment 60): there the NI's codes are
        # the session's record and the box's a cross-check only, so its
        # losses are not asked, and never fail the session.
        #
        # The bridged session's losses (design spec
        # `2026-12-01-syncbox-bridges-design.md` section 5.6): every placed
        # clock's, a restart's downtime no fill filled among them, read as a
        # gap is. A downtime the NI filled is covered and loses nothing. So a
        # bridged session earns its tier within this check (decision 3), and
        # one whose box was down through a run with no NI to fill it is D.
        bridged: SyncBoxSession | None = None
        if "syncbox" in system_names and not under_the_ni and not under_lab:
            runs = measured_runs(session_key)
            try:
                session = bridges.bridged_session(session_dir)
                failed = failed or session.fails_the_timing_check(runs)
            except (FileNotFoundError, ValueError):
                pass
            else:
                bridged = session

        # -- The Pi's own canonical code stream, and everything chained off
        # comparing against it. Gated behind `syncbox` actually having a
        # FITTED `SystemTimebase` row -- not merely `"syncbox" in
        # system_names`, which only proves a Manual `AcquisitionSystem` row
        # exists, not that a real file sits behind it.
        #
        # This matters for a session this table's own `key_source`
        # (`pipeline.Session & ingest.Ingestion`) can reach that a REAL
        # landed session never is: `tests/schema/test_guardrails.py`'s blob
        # round-trip sweep inserts a bare `Session`+`Ingestion` pair with a
        # synthetic, non-existent `session_dir` ("blobprobe-session_dir") and
        # no `AcquisitionSystem` row at all, to exercise `Ingestion`'s own
        # blob column in isolation -- and this table's shared, session-scoped
        # database (`tests/conftest.py`'s `dj_conn`/`prefix`) means that row
        # is still sitting there whenever ANY test later calls
        # `TimingProvenance.populate()`. Before 1c-5 this was harmless: the
        # old `make()` touched only already-fetched DB dicts, never a file.
        # Attempting a real decode against a directory that does not exist
        # would crash this table's very first `.populate()` call in the
        # shared suite, on a session belonging to a wholly unrelated test.
        # `fit_status == "fitted"` is the exact same test `Segment.key_source`
        # already relies on to prove a file was genuinely read -- and it does
        # not depend on `failed` (see below): a `"blobprobe"`-style session
        # has no `AcquisitionSystem` row for `syncbox` at all, so
        # `syncbox_fitted` is False there regardless of `failed`'s own value.
        #
        # A second layer catches the reverse: `SystemTimebase.make()` marks
        # syncbox "fitted" even with zero decoded barcodes (a real log file
        # that happens to be empty), so the clock's decode (`Clock.decoded`)
        # and the box's own words (`SyncBoxSession.own_codes`) can still raise
        # `ValueError`. Caught here rather than left to propagate, for the
        # same reason a single trial's decode error does not lose the whole
        # session in `assemble()`.
        #
        # **`failed` is deliberately NOT part of this gate -- fix round 2
        # correction.** The first draft of this method gated on
        # `not failed and syncbox_fitted`, and this docstring claimed "every
        # measured input is still computed and stored even when [`failed`]
        # fires" -- which was false: that gate skipped the decode entirely
        # whenever `failed`, so a timing-failed session's row stored zeros
        # and NULLs for every one of these six columns, indistinguishable
        # from a genuinely uncorroborated one. Parent spec section 4.7's
        # re-derivability was lost exactly for the quarantined sessions a
        # human is most likely to actually go look at. `syncbox_fitted`
        # alone is the real precondition -- it is what proves a file exists
        # to read, which `failed` says nothing about -- and the existing
        # `try/except (FileNotFoundError, ValueError)` already covers the
        # remaining failure modes. `failed` still forces the FINAL tier to D
        # on its own, unconditionally, below; only the evidence-gathering
        # gate changed.
        #
        # **Only where the sync box is the clock** (amendment 61). Under the
        # NI's clock the box is fitted too, by the NI's barcodes
        # (`SystemTimebase.make`, amendment 56), but its codes are not the
        # session's: `clock_for(...).codes()` there is the NI's own, which
        # this block would read as the Pi's and compare with themselves. So
        # nothing below reads the NI's codes as the Pi's; the box's enter
        # under the NI only through amendment 59's cross-check.
        syncbox_fitted = bool(clocks) and clocks[0]["source"] == "syncbox" and any(
            fit["system"] == "syncbox" and fit["fit_status"] == "fitted" for fit in fits
        )
        # The box's own words, every placed clock's with no fill, the
        # stretches the NI filled, and how many words the session's codes
        # hold, fills included (design spec
        # `2026-12-01-syncbox-bridges-design.md` section 5.6).
        syncbox_pairs: list[tuple[float, int]] = []
        syncbox_events = []
        fills = []
        n_session_words = 0
        decode_errors = 0
        n_full_code_records = 0
        event_code_agreement = None
        n_strobe_witnesses = 0
        # True only once the try block below actually completes -- an empty
        # `syncbox_pairs` from a GENUINE decode (a real log with zero code
        # words) must still count as one full-code record, so this can never
        # be conflated with `syncbox_pairs` itself being falsy.
        syncbox_available = False

        if syncbox_fitted:
            try:
                # The clock's decode, the stream the events stage reads: a run
                # of placed clocks joined by filled downtimes is one stream,
                # and the runs' events are merged by session time (ruling
                # R9). The words held against the NI's are the box's own
                # (ruling R10): a filled word is the NI's, and checking it
                # against the NI would prove nothing. The strobe witness
                # counts the session's codes, fills included. A session with
                # one clock has no fill, and its own words are its codes.
                clock = clock_for(session_key, session_dir)
                syncbox_events = clock.decoded()
                n_session_words = len(clock.codes())
                box = bridges.bridged_session(session_dir)
                syncbox_pairs = box.own_codes()
                fills = [fill for fill in box.fills if fill.filled]
                syncbox_available = True
            except (FileNotFoundError, ValueError):
                syncbox_available = False

        # Tier N's evidence: the NI is the clock, so its first file's codes
        # are the one full-code record (amendment 50), decoded as rule 2
        # decodes them and held against the rig's record again, since the
        # choice that made the NI the clock was made before the session was
        # processed. Its codes, not its barcodes: `clock.barcode_reference()`
        # under the NI is the NI's barcodes (amendment 54), which place the
        # systems carrying the box's and hold no code word, and nothing here
        # reads these codes as the sync box's.
        ni_holds_every_run = False
        covered_span = None
        if under_the_ni:
            from wl_xpreproc.timebase.clock import NoClock, nidq_codes, nidq_files
            from wl_xpreproc.timebase.holding import unheld

            try:
                ni_pairs = nidq_codes(nidq_files(session_dir)[0])
                decoded = decode_stream(ni_pairs)
                rig_runs, rig_trials = _rig_record(session_dir, key["subject"])
            except (FileNotFoundError, ValueError, IndexError, NoClock):
                pass  # the codes cannot be read: not held, so not tier N
            else:
                decode_errors = sum(1 for event in decoded if isinstance(event, DecodeError))
                n_full_code_records = 1
                ni_holds_every_run = unheld(decoded, rig_runs, rig_trials) is None
                # The cross-check (amendment 59, as the plan's decision 3
                # reads it): where the box was placed by the NI's barcodes,
                # its words over what it recorded must all be found, in
                # order, in the NI's stream over the same span. Containment,
                # not agreement: the box's words are a part of the NI's, and
                # the NI's words from where the box lost them are no
                # disagreement. Both streams are cut (fix round 1, review
                # I1): against the NI's whole session the matcher's last
                # segment runs on into everything the NI recorded after the
                # box's part, where a wrong last word finds its match. Its
                # own decode errors do not count; the tier's `decode_errors`
                # stays the NI's. With no box placed, or none of its words in
                # what the NI covers, the NI stands alone, as in 3b-1.
                if any(fit["system"] == "syncbox" and fit["fit_status"] == "fitted" for fit in fits):
                    cross_check = _box_cross_check(
                        session_dir, clock_for(session_key, session_dir).barcode_reference())
                    if cross_check is not None:
                        part, (ni_low_s, ni_high_s) = cross_check
                        whole = [code for time_s, code in ni_pairs if ni_low_s <= time_s <= ni_high_s]
                        event_code_agreement = agreement.code_containment(part, whole)
                        n_full_code_records = 2
            # What the NI's barcodes cover, stored for the record and the NWB
            # file's notes (amendment 55; the plan's decision 1). None where
            # it decoded none.
            try:
                covered_span = clock_for(session_key, session_dir).covered_span()
            except (FileNotFoundError, ValueError, NoClock):
                covered_span = None

        if syncbox_available:
            decode_errors = sum(1 for event in syncbox_events if isinstance(event, DecodeError))
            n_full_code_records = 1

            # -- The NI's independent full-code record, where `spikeglx` is
            # present AND its own barcode fit succeeded (no rate to convert
            # native time with otherwise). A recording whose sidecar declares
            # fewer than two digital words -- barcode only, no code lines --
            # is caught by `extract_nidq_words` itself and treated as absent,
            # not a crash: the same "specified and unavailable, not silently
            # wrong" rule `timebase/extract.py::extract_bcam` already applies
            # to a sidecar missing its own optional fields.
            nidq_pairs: list[tuple[float, int]] | None = None
            if "spikeglx" in system_names:
                spikeglx_fit = next(
                    (
                        fit
                        for fit in fits
                        if fit["system"] == "spikeglx" and fit["fit_status"] == "fitted"
                    ),
                    None,
                )
                if spikeglx_fit is not None:
                    rate = segments.rate_fit_from_row(spikeglx_fit)
                    # The sync box's reference: only its clock reaches here
                    # (`syncbox_fitted`, amendment 61).
                    reference = clock_for(session_key, session_dir).barcode_reference()
                    pairs: list[tuple[float, int]] = []
                    for scan in segments.scan_system("spikeglx", session_dir / "spikeglx"):
                        try:
                            word_stream = extract_nidq_words(scan.path)
                        except ValueError:
                            continue
                        # A run sharing no barcode with the reference, every placed
                        # clock's (design spec `2026-12-01-syncbox-bridges-design.md`
                        # section 5.1), began after a restart no bridge placed, or
                        # never recorded the box's line: `Segment.make` rejects it,
                        # and its codes are placed nowhere.
                        if not any(barcode.value in reference for barcode in scan.barcodes):
                            continue
                        offset = fit_offset(scan.barcodes, reference, rate)
                        pairs.extend(
                            (native / word_stream.fs_hz / rate.scale + offset.offset_s, code)
                            for native, code in word_stream.words
                        )
                    pairs.sort(key=lambda pair: pair[0])
                    if pairs:
                        nidq_pairs = pairs

            if nidq_pairs is not None:
                n_full_code_records = 2
                nidq_events = decode_stream(nidq_pairs)
                decode_errors += sum(
                    1 for event in nidq_events if isinstance(event, DecodeError)
                )
                # Content-matched (`agreement.code_agreement`), not compared
                # by sequence POSITION -- fix round 2 correction. A `zip`-
                # based position comparison reintroduces design spec section
                # 4.2 requirement 1's own hazard one level up: one code
                # dropped at the head of either stream misaligns everything
                # after it, driving agreement toward zero and a genuinely
                # tier-A session to D. Time never enters this comparison
                # either way: the strobe latches whatever value the shared
                # bus carries at that instant, independent of either system's
                # own clock rate, so the codes agree exactly regardless of
                # drift.
                # The box's own words against the NI's outside every filled
                # stretch (ruling R10): the filled words are these very NI
                # words. A downtime left unfilled is left in, as a gap is.
                codes_pi = [code for _, code in syncbox_pairs]
                codes_ni = [code for time_s, code in nidq_pairs if not any(fill.holds(time_s) for fill in fills)]
                event_code_agreement = agreement.code_agreement(codes_pi, codes_ni)

            # -- The RHS strobe witness, where present. Design spec section 7's
            # own warning: "The strobe witness must assert a count, not merely
            # that edges exist" -- so an edge count that does not match the
            # Pi's own word count does not count as a witness, rather than
            # being trusted on the strength of existing at all. Against the
            # session's whole code stream, fills included (`Clock.codes`):
            # Intan strobes every word, through the box's downtime too, and
            # is independent of the box and the NI alike, so the stream it
            # witnesses is the one the session decodes. A downtime left
            # unfilled leaves the box's count short, and no witness.
            if "rhs" in system_names:
                try:
                    witness = extract_rhs_witness(session_dir / "rhs")
                except FileNotFoundError:
                    witness = None
                if witness is not None and witness.n_edges == n_session_words:
                    n_strobe_witnesses = 1

        # -- trial_count_agreement: codes (the already-populated canonical
        # trial list) versus the task file. `None` when there is no task file
        # to read at all, or the one present is not this reader's format --
        # both are "nothing corroborated this session", never a pass.
        trial_count_agreement = None
        task_file = session_dir / "syncbox" / "task.json"
        if task_file.is_file() and not under_the_ni:
            try:
                task_trials = SyntheticTaskFileReader().trials(task_file)
            except UnsupportedTaskFile:
                trial_count_agreement = None
            else:
                n_trials_from_codes = len(pipeline.trial.Trial & session_key)
                trial_count_agreement = len(task_trials) == n_trials_from_codes

        # -- camera_trigger_count: the bcam sidecar versus frames actually
        # received. `None` with no bcam system at all -- nothing measured, not
        # a zero.
        camera_trigger_count = None
        if "bcam" in system_names:
            bcam_dir = session_dir / "bcam"
            sidecar_paths = sorted(bcam_dir.glob("*.yaml")) if bcam_dir.is_dir() else []
            if sidecar_paths:
                sidecar = read_sidecar(sidecar_paths[0])
                camera_trigger_count = sidecar.frame_count - len(sidecar.dropped_frame_ids)

        inputs = agreement.TierInputs(
            event_code_agreement=event_code_agreement,
            trial_count_agreement=trial_count_agreement,
            camera_trigger_count=camera_trigger_count,
            n_full_code_records=n_full_code_records,
            n_strobe_witnesses=n_strobe_witnesses,
            decode_errors=decode_errors,
        )
        if under_lab:
            # Tier L (amendment 24): the log decodes, lost nothing, every
            # process is joined, and no sync box recorded a part, whose
            # cross-check is part 4b; any of these failing is D.
            from wl_xpreproc.contracts.events import DecodeError
            from wl_xpreproc.timebase.extract import find_recordings
            from wl_xpreproc.timebase.labtime import read_lab_timeline

            timeline = read_lab_timeline(session_dir)
            decode_errors = 0 if timeline is None else sum(
                isinstance(event, DecodeError) for event in clock_for(session_key, session_dir).decoded())
            from wl_xpreproc.timebase.clock import unplaced_devices

            partial_box = bool(find_recordings("syncbox", session_dir / "syncbox"))
            # A device lab time cannot place holds the session at D until part
            # 4c (the requester's ruling of 2026-12-06; amendment 51's rule).
            tier = "L" if (timeline is not None and not timeline.losses and not timeline.unjoined
                           and decode_errors == 0 and not partial_box and not unplaced_devices(session_dir)
                           and not failed) else "D"
        elif under_the_ni:
            box_agrees = event_code_agreement is None or event_code_agreement >= agreement.AGREEMENT_THRESHOLD
            tier = "N" if ni_holds_every_run and not failed and decode_errors == 0 and box_agrees else "D"
        else:
            tier = "D" if failed else agreement.resolve_tier(inputs)

        self.insert1(
            {
                **key,
                "tier": tier,
                "n_barcodes_emitted": None if under_the_ni or under_lab else emitted,
                "n_systems_aligned": len(aligned),
                "n_segments": len(segment_rows),
                "n_rejected_segments": len(rejected),
                # Over the FITTED systems only: the unfitted ones carry NULL,
                # and `max()` over a set containing None raises rather than
                # skipping it.
                "worst_residual_us": max(
                    (fit["residual_us_max"] for fit in aligned), default=0.0
                ),
                # Signed as measured, but selected by magnitude: the worst
                # clock is the one furthest from the reference in either
                # direction, and taking a plain max would report the best
                # fast clock as the worst of a set of slow ones.
                "worst_drift_ppm": max(
                    (fit["drift_ppm"] for fit in aligned),
                    key=abs,
                    default=0.0,
                ),
                # Always empty now: the wait it used to name is over. What
                # it held before 1c-5 is recorded on the column itself.
                "pending_inputs": "",
                "event_code_agreement": event_code_agreement,
                "trial_count_agreement": trial_count_agreement,
                "camera_trigger_count": camera_trigger_count,
                "n_full_code_records": n_full_code_records,
                "n_strobe_witnesses": n_strobe_witnesses,
                "decode_errors": decode_errors,
                "covered_start_s": None if covered_span is None else covered_span[0],
                "covered_end_s": None if covered_span is None else covered_span[1],
            }
        )
        if bridged is not None:
            self.Bridge.insert(_bridge_rows(key, bridged))


def _bridge_rows(key: dict, session: SyncBoxSession) -> list[dict]:
    """`TimingProvenance.Bridge`'s rows for `session`, the bridged sync box
    (`timebase/bridges.py::bridged_session`): one per clock other than
    session time's, numbered at most `bridges.MAX_CLOCK` (ruling R21), with
    its placement, or why there is none, its downtime where it is placed
    (ruling R6), and the NI's words filled into it. None for a session with
    one clock, or with none placed in session time: it holds no placement
    (design spec `2026-12-01-syncbox-bridges-design.md` section 4)."""
    from wl_xpreproc.timebase.bridges import MAX_CLOCK

    downtimes = {downtime.clock: downtime for downtime in session.downtimes()}
    fills = {fill.clock: fill for fill in session.fills}
    rows = []
    for placement in session.placements:
        if placement.clock > MAX_CLOCK:
            continue
        downtime, fill = downtimes.get(placement.clock), fills.get(placement.clock)
        rows.append({
            **key, "box_clock": placement.clock,
            "first_segment": session.logs[session.clocks.index(placement.clock)].segment_index,
            "bridge": placement.bridge, "bridge_through": placement.through,
            "bridge_pairs": placement.n_pairs if placement.placed else None,
            "bridge_residual_ms_rms": placement.residual_ms_rms if placement.placed else None,
            "bridge_residual_ms_max": placement.residual_ms_max if placement.placed else None,
            "downtime_start_s": None if downtime is None else downtime.start_s,
            "downtime_stop_s": None if downtime is None else downtime.stop_s,
            "filled_words": len(fill.words) if fill is not None and fill.filled else None,
        })
    return rows


#: How far past the box's span, in NI seconds, the NI's stream is kept for the
#: cross-check (fix round 1, ruling R8). The box's words are cut in its own
#: time and the NI's in the NI's, so the NI's cut must hold every word a box
#: word could be placed at: on one rate, within the fit's residual,
#: microseconds. Half a barcode interval holds that many times over and still
#: stops the NI's stream well short of the next barcode's stretch, so a wrong
#: word at the box's edge has half an interval of the NI's words, not the rest
#: of the session, to be matched against. On a split clock the box's code
#: words drift from its barcodes, so `_box_cross_check` widens it by that
#: drift (`segments.SPLIT_CLOCK_PPM`).
CROSS_CHECK_MARGIN_S = 0.5


def _box_cross_check(session_dir: Path, reference: dict[int, float]
                     ) -> tuple[list[int], tuple[float, float]] | None:
    """The cross-check's two cuts (amendment 59; the plan's decision 3; fix
    round 1): the sync box's code words over what it recorded of an NI-timed
    session, and the NI-seconds span the NI's stream is cut to.

    The box's words are cut wholly in its own session time, so no box-to-NI
    fit enters:

    - from the box's time of the smallest NI-reference value it also holds
      to that of the largest, both included: what the NI's barcodes cover;
    - less every window of a loss of its code words (`SyncBoxSession.losses`
      on path W: its `W` `L` records and its gaps; ruling R9), a window open
      at both ends, since its ends are records the box captured
      (`segments.timing_check_fails`), an end None running to infinity. A
      lost edge (path E) loses no code word, and cuts nothing.

    The NI's span is those two values' NI times, `reference`'s own, widened
    by `CROSS_CHECK_MARGIN_S`, and on a box whose session-time segments name
    a timebase outside `segments.ONE_RATE_TIMEBASES` also by
    `segments.SPLIT_CLOCK_PPM` times its last code word's tick, the time
    since its capture began.

    A loss of a segment outside session time's clock is placed nowhere, and
    its words are not in `codes()`, so it cuts nothing. None where the box
    holds no NI-reference value, holds no word over it, or its log cannot be
    read."""
    from wl_xpreproc.timebase import segments

    try:
        # Part 1's view, on purpose: this runs under the NI's clock alone,
        # where the NI's codes are the session's record and the box's a
        # cross-check of what it recorded (amendment 60), and the bridges
        # change nothing there: they place the box's later clocks in the sync
        # box's session time, not in the NI's (design spec
        # `2026-12-01-syncbox-bridges-design.md` section 5.1).
        box = segments.read_syncbox_session(session_dir)
        own = box.reference()
        codes = box.codes()
        losses = box.losses()
    except (FileNotFoundError, ValueError):
        return None
    shared = own.keys() & reference.keys()
    if not shared:
        return None
    low, high = own[min(shared)], own[max(shared)]
    windows = [(-math.inf if loss.start_s is None else loss.start_s,
                math.inf if loss.stop_s is None else loss.stop_s)
               for loss in losses if loss.path == "W" and box.in_session_time(loss.index)]
    part = [word for time_s, word in codes
            if low <= time_s <= high and not any(start < time_s < stop for start, stop in windows)]
    if not part:
        return None
    timed = [log for index, log in enumerate(box.logs) if box.in_session_time(index)]
    margin_s = CROSS_CHECK_MARGIN_S
    if any(log.timebase not in segments.ONE_RATE_TIMEBASES for log in timed):
        last_tick_us = max((tick_us for log in timed for tick_us, _word in log.codes), default=0)
        margin_s += segments.SPLIT_CLOCK_PPM * 1e-6 * last_tick_us / 1e6
    return part, (reference[min(shared)] - margin_s, reference[max(shared)] + margin_s)


def _box_words_recorded(session_dir: Path, reference: dict[int, float]) -> list[int]:
    """The box's part of the cross-check alone (`_box_cross_check`): empty
    where there is none."""
    cross_check = _box_cross_check(session_dir, reference)
    return [] if cross_check is None else cross_check[0]


# Why a session timed before its clock was recorded is given the sync box's
# (amendment 48): until 3b-1 no other clock was built, so the sync box timed
# every session timed before it.
BACKFILL_REASON = "it was timed by the sync box before its clock was recorded (back-filled at part 3b-1's deploy)"


def backfill_session_clocks() -> int:
    """Amendment 48's one-time back-fill, run at 3b-1's deploy (`wlxpp clocks
    backfill`): every session with a timing record and no clock is given the
    sync box's, which timed it. Returns how many were given it. From then on
    such a session is refused (`timebase/clock.py::choose_landed`). Once
    only: run after sessions are timed by the NI, it would give the sync box
    to one whose clock row was since deleted, the case the refusal catches."""
    sessions = (TimingProvenance.proj() - SessionClock.proj()).keys()
    SessionClock.insert([{**key, "source": "syncbox", "reason": BACKFILL_REASON} for key in sessions],
                        allow_direct_insert=True, skip_duplicates=True)
    return len(sessions)


def activate(prefix: str = DEFAULT_PREFIX) -> None:
    """Bind these tables to `{prefix}timebase`. Idempotent. `ingest` too:
    `SessionClock`'s choice reads which sessions landed and what a person
    landed them without (`ingest.LandedWithout`; design spec
    `2026-10-18-training-records-and-backup-clock-design.md` amendment 33)."""
    from wl_xpreproc.schema import ingest

    core.activate(prefix=prefix)
    ingest.activate(prefix=prefix)
    if not schema.is_activated():
        schema.activate(f"{prefix}timebase", create_tables=True)
