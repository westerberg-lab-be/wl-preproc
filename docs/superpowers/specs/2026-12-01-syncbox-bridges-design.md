# Part 2: bridging a sync box restart: design

**Status:** approved by the requester 2026-12-01. This builds on
[`2026-10-22-syncbox-records-and-segments-design.md`](2026-10-22-syncbox-records-and-segments-design.md), section 7,
and on [`2026-11-04-syncbox-header-design.md`](2026-11-04-syncbox-header-design.md), whose clocks are processes
(`process_uuid`).

## 0. The requester's decisions

1. **The order of bridges** (2026-10-20, that spec's §0 item 2). A recording device that ran through the restart
   comes first. The task PC's clock comes second, through the codes both sides record. With neither, the session is
   timed up to the restart, as in part 1.
2. **Both bridges are built now** (2026-11-29). The task-PC bridge uses today's coded instants: each run's start and
   end rows, each coded control, and each coded change row. It places a later clock only when at least two coded
   moments fall on it. It gains points, with no change of design, once wl-xcon writes its timed event log (its
   XC-391, build C7).
3. **A bridged session gets its earned tier** (2026-11-29). Each segment's bridge and precision are recorded and
   published in its timing provenance, and the tier is not capped.
4. **The approach is to extend the session's barcode reference** (2026-12-01). It was offered against making the NI
   the clock whenever it ran through the restart, which would cover NI sessions only and would reverse amendment 42.
5. **The box's downtime is filled from a device that recorded the code lines through it** (2026-12-01). It was
   offered against counting the downtime as a loss like a gap, and against not counting it.
   - While the box is down it records nothing, so the codes the task PC strobed then are not in the box's record.
   - Where the NI recorded the code lines through the downtime, its codes in that stretch fill the box's stream, so
     a restart mid-run can still earn its tier.
   - The NI is the only device that records the full code words. An Intan records strobes only.
   - Where no NI covers the downtime, the downtime is a loss of session time's code words, as a gap on one clock is
     today. If it overlaps a run, the session fails the timing check and is tier D: timed whole by its bridges, and
     quarantined (`segments.timing_check_fails`).

## 1. Intent

A sync box that restarts mid-session (a new process, or a roll that contradicts its clock) starts a new clock whose
ticks are not comparable by number to the first's. Part 1 keeps the two apart.
- Session time is the first clock, and every later clock's segments are `after_restart_unbridged`.
- Their code words are left out.
- A device recording that began after the restart is rejected (`no_shared_barcode`).
- The session is tier D, since the codes after the restart are missing.

This loses the rest of a session to a box process that restarted, though the recording devices and the task PC kept
running. This piece places each later clock on session time, so the session is timed whole.

## 2. Goals

1. **The device bridge.** For each later clock, a recording device that decoded barcodes of both session time's clock
   and the later clock places the later clock on session time.
   - Barcode values never repeat, across restarts too (wl-sync's `next_value`). So a barcode of the later clock,
     placed on session time by the device's own line, ties a box tick to a session time.
2. **The task-PC bridge.** If no device places a later clock, the task PC's clock places it.
   - The rig's clock is fitted on session time's clock, as `events/rigtiming.py::fit_rig_clock` fits it today.
   - Each coded moment of the later clock is then a pair: its box tick on that clock, and its rig instant through
     the fit.
3. **Neither.** The later clock stays `after_restart_unbridged`, and the session is timed up to the restart, as in
   part 1, with the reason said.
4. **Downstream is unchanged.** A placed clock's barcodes join the session's barcode reference
   (`segments.session_reference`), and its code words join the session's codes (`SyncBoxSession.codes`). Every
   consumer then works as it does today:
   - each device's fit;
   - a recording begun after the restart, no longer rejected;
   - the events stage;
   - the rig clock's own fit;
   - the clock choice;
   - the tier.
5. **The downtime filled** from the NI where it recorded through it (decision 5, §5.6).
6. **Recorded and published.** Each placed segment records which bridge placed it, through what, its offset and its
   precision. These go in `timebase.SyncBoxSegment`, the session's timing provenance, the daily report and the NWB
   file's timing description.

## 3. Non-goals

- **The NI as the clock across a box restart.** Amendment 42 stands: a box that restarted stays the clock.
- **A restart of the NI itself, or of an Intan.** That is part 3c, and the sessions it covers stay tier D.
- **Re-timing a session already timed.** No lab host has run the pipeline, so no real session is timed. A session
  is bridged when it is first timed.
  - The daemon's existing rule stands: deleting a session's timing rows times it again, and so bridges it.
- **wl-xcon's timed event log (XC-391).** It is not read here, because it is not written yet. Reading it later only
  adds pairs to the task-PC bridge.
- **A bridge across a gap on one clock.** A gap is records written elsewhere, and its clock is unchanged. Part 1
  handles it.

## 4. Anti-goals

- **No guessed placement.** A later clock is placed only by pairs that tie its own ticks to session time, and only
  within the tolerance its bridge already has (§5.3). A clock with too few pairs, or pairs that disagree, stays
  unbridged, and says why.
- **No clock mixed silently.** Every placed segment says so in every record that times anything.
- **A session with no restart changes in nothing**, not even a column's value.

## 5. The design

### 5.1 Where a bridge lives

The bridges are a pure function of the session's files, as the clock choice is (`timebase/clock.py`):
`timebase/bridges.py::place_clocks(session_dir) -> tuple[Placement, ...]`. There is one `Placement` per later clock,
holding:
- `clock`;
- `bridge`: `device`, `task_pc` or `none`;
- `through`: the device's source (`nidq`, `intan`, a camera's name), or `task_pc`, or the reason none could;
- `offset_s`: a tick `t` of that clock is `(t - origin_us) / 1e6 + offset_s` in session seconds;
- `n_pairs`;
- `residual_ms_rms` and `residual_ms_max`.

`SyncBoxSession` gains the placements. `reference()`, `codes()` and `seconds()` include every placed clock's
barcodes and code words, each at its offset, with `codes()` still a stable sort in emission order. `roles()` gives a
placed clock's segments `bridged_by_device` or `bridged_by_task_pc`. An unplaced one stays `after_restart_unbridged`.

### 5.2 The order

For each later clock, in its order, the first of these that places it:
1. **A device, in a fixed order: the NI, then each Intan recording, then each camera** that decodes the box's
   barcodes. The first device to place it places it. *My call: precision first, since the NI and Intan sample the
   barcode line at tens of kHz and a camera at its frame rate. The order is fixed so a session is placed the same
   way on every run.*
2. **The task PC.**

*My call, after the builder check:*
- A clock placed by a device may serve as a reference for the next clock's placement. For example, a device that
  began during clock 1 and recorded through the second restart places clock 2 against clock 1. SpikeGLX restarts for
  bank changes, so such devices are real.
- A clock placed by the task PC places nothing else. Its error is too coarse to chain.

### 5.3 The device bridge

- **The device's line.** For a device whose own barcodes match session time's clock, the device's line is its fit
  against that clock's barcodes alone: the existing `fit_rate_across` and `fit_offset`, unchanged.
- **The pairs.** Each of the device's barcodes whose value is one of the later clock's kept barcodes (`kept`, the
  process's first barcode dropped, as part 1 does) gives a pair: the later clock's tick, and the session time the
  device's line gives that barcode.
- **The offset** is the mean of the pairs' differences, with the rate exactly 1. That is the box's own timeline: the
  later process counts the same oscillator, so only its origin differs (part 1, §4).
  - The residuals are kept.
  - At least two pairs are needed, and the largest residual must be within its device kind's limit. Otherwise this
    device does not place the clock, and the next in order is tried.
  - *My call, after the builder check found that `timebase/fit.py` has no tolerance:*
    - the NI and an Intan use `strobes.RESIDUAL_LIMIT_S` (100 µs);
    - a camera uses one frame period at its own frame rate;
    - a camera bridges only if it decodes the box's barcodes today.
- **After placement,** the device is fitted again by the existing code against the whole reference, both clocks'
  barcodes. Its precision across the session is then that fit's.

### 5.4 The task-PC bridge

- **The rig's clock** is fitted against session time's clock's codes alone, by today's matching (`run_instants`,
  coded controls, coded change rows), unchanged.
- **The pairs.** Each run start or end row, coded control or coded change row whose code falls on the later clock
  gives a pair: the later clock's tick, and the session time the rig's clock gives its rig instant.
  - Matching is by today's rule: the n-th row of a code takes its n-th occurrence. The occurrences are counted
    across the session's clocks in order, session time's first.
  - A count that disagrees leaves that code's rows out, as today.
- **The offset, as in §5.3:** rate 1, at least two pairs, and a largest residual within `RIG_CLOCK_LIMIT_S` (50 ms).
  The precision is the residuals: about 3 ms rms, and at most about 7 ms, on synthetic data with 5 ms of jitter
  (the largest miss measured is 6.8 ms, `RIG_CLOCK_LIMIT_S`'s comment; corrected when the plan was written).
- **After placement,** the rig's clock is fitted again over all its pairs on the whole reference, as today.

### 5.5 What is recorded

- **`timebase.SyncBoxSegment`:**
  - its role enum gains `bridged_by_device` and `bridged_by_task_pc`;
  - it gains `bridge_through=null : varchar(64)`, `bridge_offset_s=null : double`, `bridge_pairs=null : int unsigned`,
    `bridge_residual_ms_rms=null : double` and `bridge_residual_ms_max=null : double`. They are null for session
    time's own clock;
  - an `after_restart_unbridged` segment's `bridge_through` holds why none placed it.
- **The clock's reason** (`SessionClock.reason`) stays `SYNC_BOX_RESTARTED`.
  - *My call, after the builder check:* the choice is made from the box's log and the rig's record alone, inside a
    stage's transaction where amendment 43 forbids decoding the NI. So it cannot know the bridges.
  - The choice reads the part-1 view, with no placement. The bridges are recorded at timing, in `SyncBoxSegment` and
    the provenance.
  - The reason's sentence, "its restart bridged by wl-sync part 2", is reworded to point at the segments' rows.
- **The tier** is earned (decision 3), within the timing check of §5.6. The timing provenance and the NWB file's
  timing description name each placed segment's bridge and precision. A reader sees which stretch is timed by the
  task PC to about 3 ms rms.
- **A device recording placed through a bridged clock** records the box clock its barcodes fall on, in
  `core.Segment`'s new `box_clock=null : tinyint unsigned` (null on session time's own clock). It inherits that
  clock's bridge precision, which its NWB timing description names. Its own residuals are exact between barcodes and
  say nothing of the bridge. *My call, after the builder check.*
- **The daily report's "Sync box restarts" section** says, per later clock, which bridge placed it and to what
  precision, or why none did.

### 5.6 The downtime (decision 5)

- **The downtime** of a later clock is the stretch of session time between session time's clock's last record
  (its last code word, `last_code_tick_us`, or its last record of any path) and the placed later clock's first
  record.
- **The fill.** Where the NI recorded through the downtime (its first file covers both ends of it), every NI code word
  that falls strictly inside the downtime, placed by the NI's line, joins the session's codes. Each such word is
  marked as filled.
  - *My call, a guard:* each end is checked first. The NI's code words within one second either side of the downtime
    must equal the box's own, word for word. Otherwise the fill is refused, because the two records disagree about
    the boundary, and the downtime is a loss. The guard is what lets the stream be decoded as one: a fill that agrees
    at both ends cannot cut an escape's payload in two.
- **The agreement check** (`code_agreement`, at least 0.999, against the NI) is computed over the box's own words
  only. The filled words are the NI's, and checking them against the NI would prove nothing.
- **Recorded:**
  - each filled downtime has its start, its stop, its word count and `source` `nidq`, in a new part table
    `timebase.SyncBoxSegment.Fill`;
  - the timing provenance and the NWB file's timing description name each filled stretch;
  - a downtime that is not filled is a `SyncBoxSegment.Loss` of cause `restart`, path `W`, and the timing check reads
    it as it reads a gap.
- **Decoding.**
  - A session whose every downtime is filled is decoded as one stream, in session time.
  - A session with a downtime left unfilled is decoded one clock at a time, as the NI's files are (`_ni_choice`), and
    the events are then merged by session time. A restart can then never take a later process's words as an earlier
    escape's payload.

### 5.7 Tests

- **The synthetic restart (`SyncBoxRestartSpec`) gains what each bridge needs**, if it lacks it:
  - the NI, an Intan or a camera decoding the barcodes the box emits after its restart;
  - the rig's run rows and coded controls on both sides of it.

  The builder checks what the fixture emits today (`synth/syncbox.py`, `synth/peripherals.py`) and fixes the
  fixture to match the real devices, never the design to match the fixture.
- **Cases:**
  - a device bridge (NI) with the downtime filled from the NI, earning its tier;
  - a restart mid-run with no NI, so the downtime is a loss and the session is tier D, bridged and timed whole;
  - a fill refused at a boundary that disagrees;
  - a device bridge where the NI did not record through the restart but a camera did;
  - a task-PC bridge on run rows alone;
  - neither, with one coded moment after the restart;
  - two restarts, each placed directly;
  - a recording begun after the restart, now placed;
  - a session with no restart, with every value unchanged.
- **The tier** of each case is pinned: the bridged sessions earn theirs, and the unbridged ones stay D.
- **Every reference-gated file** runs with every reference set at the merge.

## 6. Records

- `HANDOVER-wl-sync.md`: the bridges built. Nothing is asked of wl-sync. The non-repeating values and
  `process_uuid` are what this rests on.
- `docs/pending-wl-works-amendments.md`: the listing's timing fields, if any change, and the NWB file's timing
  description.
- The handoff, the CHECKPOINT and `wl.yaml` at the merge.

## 7. Left to the builder

- Which cameras decode barcodes today (§5.3).
- Where `place_clocks` is called and cached, so the files are read once per timing.
- The exact text of the report's lines and of the reworded reason.
