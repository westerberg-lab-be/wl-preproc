# Bridging a sync box restart (part 2) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Place each later clock of a restarted sync box on session time, by a device that recorded through the restart
or else by the task PC, fill the box's downtime from the NI where it can, and record and publish how each stretch
was timed.

**Architecture:**
- A pure module, `timebase/bridges.py`, places the clocks: device pairs, task-PC pairs, the order, the fill.
- `SyncBoxSession` gains its placements and fills. Its `reference()`, `codes()`, `decoded()`, `roles()` and
  `losses()` read them.
- Placements are computed once per set of input files and cached. A session with one clock is returned as today
  without reading a device file.
- Every consumer reads the placed view through the doors it uses today: `session_reference`, `syncbox_codes` and
  the new `Clock.decoded()`. The clock choice keeps reading the part-1 view.

**Tech Stack:** Python 3.11/3.13, DataJoint 2.3 on MySQL, pynwb, pytest; wl-sync's `wl_sync.barcode` and `wl_sync.log`.

**Spec:** `docs/superpowers/specs/2026-12-01-syncbox-bridges-design.md`, approved 2026-12-01. Its §0, its "My call" lines
and §5 are binding. Read with it `2026-10-22-syncbox-records-and-segments-design.md` §4 and §7, and
`2026-11-04-syncbox-header-design.md` §4-§6.

## Global Constraints

- **The spec is binding.** §0's decisions, every "My call" line and §5 are fixed. The rulings below decide only what
  they leave open (section "Rulings").
- **A session with one clock changes in nothing.** Every function returns what it returns today, every new column is
  null, no new part row is written, and no device file is read to find that out (spec §4).
- **No guessed placement.** A clock is placed only by at least `MIN_BRIDGE_PAIRS` = 2 pairs, with rate exactly 1, and
  only if its largest residual is within its bridge's limit:
  - the NI and Intan: `strobes.RESIDUAL_LIMIT_S`, 100 µs;
  - a camera: one frame period, `1 / stream.fs_hz`;
  - the task PC: `rigtiming.RIG_CLOCK_LIMIT_S`, 50 ms.
  Otherwise the clock stays `after_restart_unbridged`, and the reason is said.
- **The choice reads the part-1 view.** `clock._sync_box_choice` keeps calling `segments.read_syncbox_session`, which
  never places anything (spec §5.5, amendment 43). `read_syncbox_session` keeps its meaning.
- **`bridge_through` is `varchar(64)`.** Every reason stored there is one of the fixed phrases in Task 1, each at
  most 64 characters. The detail goes to the module's logger as a WARNING, as `timebase/intan.py` logs a refusal.
- **Databases are rebuilt, never migrated.** New columns, parts and enum values need no `ALTER`. No refusal of the
  `_lacks_header_columns` kind is added.
- **Guardrails.** Every task's covering tests include `tests/schema/test_guardrails.py`.
  - Every table and part definition starts with a `#` comment that holds a `Key: (...)` line.
  - No bare `longblob` and no bare `.delete()`.
  - The deletion map in `cli/deleting.py` covers only the tables of `core`, `coverage` and `request` that descend
    from `Montage` or `SharedGroup`. This plan adds `core.Segment.box_clock` (a column) and two `timebase` parts,
    so the map gains no entry. The guardrail's parent test confirms this.
- **Two interpreters, in turn.** Run `.venv/bin/python -m pytest -q -p no:cacheprovider <paths>`, then
  `~/.cache/wl-preproc-venv313/bin/python -m pytest -q -p no:cacheprovider <paths>`. Never run them in parallel, since
  they share the test database. Write test paths out literally, since zsh does not split an unquoted `$VAR`.
- **Floats to a tolerance.** Every offset, residual and session time is compared with `pytest.approx` or a bound.
  None is compared as text, since floats differ across machines.
- **Callers migrate with the change.** A task that changes a shared door, a stage or a fixture helper lists every
  caller and migrates each in that task, the reference-gated NWB files included.
- **Fix the fixture, never the design.** When a synthetic fixture contradicts what a real device does, the fixture
  is corrected.
- **No person's name** appears in any report line, NWB text or record this plan writes.
- **At the merge**, every reference-gated file runs with every reference set (spec §5.7). The full suite runs once on
  each interpreter there. During tasks, only the targeted tests run.

## Rulings (what the spec leaves open)

- **R1. The offset's origin.** In §5.1's `(t - origin_us) / 1e6 + offset_s`, `origin_us` is `SyncBoxSession.origin_us`,
  session time's t = 0 tick. A clock's ticks in those units are its *clock seconds*. Session time's clock has
  offset 0.
- **R2. A device is a system.** The order is `nidq`, `intan` (`rhs`), `ohdpi`, `bcam`.
  - Within one system the recordings pool one rate, each with its own intercept, as `SystemTimebase` fits them today
    (`fit_rate_across`, then `fit_offset` per recording).
  - The spec's "each Intan recording" is read as Intan's recordings, pooled.
- **R3. The cameras** are the eye tracker (`ohdpi`) and the behaviour camera (`bcam`), each only where its extractor
  decodes barcodes today. A `bcam` sidecar without `digital_line` or `frame_rate_hz` is refused by `extract_bcam`, and
  that device is skipped.
- **R4. The rig's clock is fitted on every device-placed clock** as well as session time's. This is §5.2's chaining,
  applied to the task PC's reference. A clock the task PC placed is never part of a reference.
- **R5. Occurrences are counted across every clock in clock order.** That is segment order, so session time's clock
  comes first whenever it is the first clock. A first segment with no barcode is a clock before it, and its codes
  were emitted earlier.
- **R6. A downtime lies between two placed clocks that are consecutive in clock order.** It runs from the earlier
  clock's last record, of any path, to the later clock's first record, and it belongs to the later clock's first
  segment.
- **R7. "The NI's first file covers both ends":** `nidq_files(session_dir)[0]` holds a barcode, placed by its line, at
  or before `start_s - FILL_GUARD_S`, and one at or after `stop_s + FILL_GUARD_S`. An NI file records continuously
  between its barcodes.
- **R8. The fill and its guard.**
  - The fill is the NI's words strictly inside `(start_s + FILL_EDGE_S, stop_s - FILL_EDGE_S)`, where `FILL_EDGE_S`
    is half a code-word slot, 0.5 ms.
  - The guard counts words, not windows:
    - **Before:** the box's own words in `[start_s - 1 s, start_s]` must equal, in order, the same number of the
      NI's words ending at `start_s + FILL_EDGE_S`.
    - **After:** the box's own words in `[stop_s, stop_s + 1 s]` must equal, in order, the same number of the NI's
      words beginning at `stop_s - FILL_EDGE_S`.
  - A time window would cut a burst at its outer edge. A count cannot. And an end word copied past the edge fails
    the guard, so it is never filled twice.
- **R9. Decoding in groups.** A group is a run of placed clocks joined by filled downtimes. Each group is decoded as
  one stream, and the groups' events are merged by session time (a stable sort).
  - Every downtime filled: one stream, as §5.6 says.
  - None filled: one clock at a time, as §5.6 says.
- **R10. The agreement check compares the box's own words** (`own_codes()`) against the NI's words outside every
  filled stretch (`Fill.holds`). An unfilled downtime is left as a gap is today.
- **R11. No overlap.** A candidate placement that would put its clock's first record before the previous placed
  clock's last record is refused, and the next bridge in order is tried.
- **R12. The provenance is a part table.** `TimingProvenance.Bridge` holds one row per clock other than session
  time's, keyed by `box_clock`.
- **R13. `SyncBoxSegment` gains `box_clock` and `Loss.why`.** `box_clock` lets a `core.Segment` row join to its clock.
  `Loss` gains `why=null : varchar(255)`, which says why a restart's downtime was not filled.
- **R14. `place_clocks(session_dir)` keeps the spec's signature.** It reads the subject that `read_rig_runs` needs
  from the session's manifest (`SessionManifest.subject`). A manifest it cannot read leaves the task PC with no
  rig record.
- **R15. Caching.** The bridged session is cached per `(session_dir, placement_inputs(session_dir))`, a stat digest of
  every file it reads, so the files are read once per timing. A session with one clock returns before any device is
  statted.
- **R16. `CHOICE_RULES` becomes `"bridges"`,** because the restart reason's text changes (the comment at
  `clock.py:227` asks for this).
- **R17. The NWB file's timing description is its notes.** The bridge lines join `span_notes`, so a file without a
  restart gains nothing, not even an empty column.
- **R18. The report keeps one line per segment.** The downtime clause goes only on a clock's first segment.
- **R19. `core.Segment.box_clock`:**
  - null when every barcode the reference matched is session time's;
  - otherwise the lowest-numbered later clock among them.
- **R20.** A later clock that logged neither a barcode nor a code word is `none`, with `NO_RECORDS`.
- **R21. Clocks above `MAX_CLOCK` = 255 are not placed** (`TOO_MANY_CLOCKS`), so `tinyint unsigned` never overflows,
  and their `SyncBoxSegment.box_clock` is null.
- **R22. The fixture's second restart** is `SessionRecipe.syncbox_later_restarts`. It is empty by default, so every
  profile is byte-identical.

## Review Focus

1. **A bridge that overlaps the clock before it.** Its clock's first record would land before the previous clock's
   last record. That bridge is refused, the next is tried, and it is never placed (R11). Task 1 pins it.
2. **A `RUN_START` swallowed by the downtime.** The next `RUN_END` then joins the run before it, so that pair misses
   by seconds. The task PC's bridge is refused as `NO_DEVICE_MISSES` and is never placed seconds off. Task 2 pins
   it.
3. **A device whose files cannot be read.** Examples: a `bcam` sidecar without `digital_line`, or an NI file that
   fails to decode. That recording is left out with a WARNING, the next device is tried, and no stage errors. Task 5
   pins it.
4. **A payload cut by an unfilled downtime.** The escape fails on its own clock, as a `DecodeError`, and never takes
   the later clock's words as its payload. Task 3 pins it.
5. **A box that crash-looped past 255 processes.** Clocks above 255 stay unbridged, and nothing writes a clock number
   above 255. Tasks 1 and 8 pin it.

---

### Task 1: The pure placement core

**Files:**
- Create: `wl_preproc/timebase/bridges.py`
- Test: `tests/timebase/test_bridges.py`

**Interfaces:**
- Consumes: `timebase/fit.py::fit_rate_across`, `fit_offset`, `RateFit`, `OffsetFit`;
  `timebase/strobes.py::RESIDUAL_LIMIT_S`; `events/rigtiming.py::RIG_CLOCK_LIMIT_S`;
  `events/agreement.py::MIN_CODE_WORD_SLOT_S`; `wl_sync.barcode.Barcode`.
- Produces:
  - **Bridge words:** `BRIDGE_DEVICE = "device"`, `BRIDGE_TASK_PC = "task_pc"`, `BRIDGE_NONE = "none"`.
  - **Through words:** `THROUGH_NIDQ = "nidq"`, `THROUGH_INTAN = "intan"`, `THROUGH_OHDPI = "ohdpi"`,
    `THROUGH_BCAM = "bcam"`, `THROUGH_TASK_PC = "task_pc"`.
  - **Numbers:** `MIN_BRIDGE_PAIRS = 2`, `MAX_CLOCK = 255`, `FILL_GUARD_S = 1.0`,
    `FILL_EDGE_S = MIN_CODE_WORD_SLOT_S / 2`.
  - **The offset fit's two refusals:** `TOO_FEW_PAIRS = "fewer than 2 pairs"` and
    `PAIRS_DISAGREE = "its pairs miss their mean past the limit"`.
  - **The unplaced reasons, each at most 64 characters:**
    - `NO_RECORDS = "it logged no barcode and no code word"`
    - `TOO_MANY_CLOCKS = "the box restarted more than 255 times in the session"`
    - `NO_DEVICE_NO_RIG = "no device placed it, and the session has no rig record"`
    - `NO_DEVICE_RIG_UNFITTED = "no device placed it, and the rig's clock did not fit"`
    - `NO_DEVICE_TOO_FEW = "no device placed it, and under 2 coded moments fell on it"`
    - `NO_DEVICE_MISSES = "no device placed it, and its coded moments miss by over 50 ms"`
    - `NO_DEVICE_OVERLAPS = "no device placed it, and the task PC's overlaps the clock before"`
  - **The fill's refusals, for `Loss.why`:**
    - `FILL_NO_NI = "no readable NI recording"`
    - `FILL_NO_LINE = "the NI's first file has no line on session time"`
    - `FILL_NOT_COVERED = "the NI's first file does not cover it"`
    - `FILL_DISAGREES = "the NI's code words disagree with the box's within 1 s of it"`
  - `@dataclass(frozen=True, slots=True) class Placement`:
    - fields `clock: int`, `bridge: str`, `through: str`, `offset_s: float | None`, `n_pairs: int`,
      `residual_ms_rms: float | None`, `residual_ms_max: float | None`;
    - property `placed -> bool`, which is `bridge != BRIDGE_NONE`.
  - `@dataclass(frozen=True, slots=True) class ClockOffset`: `offset_s: float`, `n_pairs: int`,
    `residual_ms_rms: float`, `residual_ms_max: float`.
  - `@dataclass(frozen=True, slots=True) class Device`: `through: str`, `recordings: tuple[tuple[Barcode, ...], ...]`
    (each recording's gap-clear barcodes, `start_us` native), `nominal_rate_hz: float`, `limit_s: float`.
  - `@dataclass(frozen=True, slots=True) class Fill`:
    - fields `clock: int`, `start_s: float`, `stop_s: float`, `words: tuple[tuple[float, int], ...] | None`,
      `why: str | None`, `source: str = "nidq"`;
    - property `filled -> bool`, which is `words is not None`;
    - `holds(time_s: float) -> bool`, which is `start_s + FILL_EDGE_S < time_s < stop_s - FILL_EDGE_S`.
  - `fit_clock_offset(pairs: Sequence[tuple[float, float]], limit_s: float) -> ClockOffset | str`.
    - Each pair is `(clock_s, session_s)`, and the rate is exactly 1.
    - The offset is the mean of `session_s - clock_s`, and each residual is a difference's distance from that mean.
    - It returns `TOO_FEW_PAIRS` below 2 pairs and `PAIRS_DISAGREE` when the largest residual is past `limit_s`.
  - `device_line(device: Device, reference: Mapping[int, float]) -> tuple[RateFit, tuple[OffsetFit | None, ...]] | None`.
    - The rate is `fit_rate_across(device.recordings, reference, device.nominal_rate_hz)`.
    - Each recording gets `fit_offset` where it shares a barcode with `reference`, and None where it shares none.
    - The result is None where the rate cannot be fitted (`ValueError`).
  - `device_pairs(device: Device, reference: Mapping[int, float], later: Mapping[int, float]) -> list[tuple[float, float]]`.
    - `later` maps each of the later clock's kept barcodes, by value, to its clock seconds.
    - For each recording with an offset, each barcode whose value is in `later` gives
      `(later[value], start_us / 1e6 / scale + offset_s)`.
  - `place_in_order(clocks: Sequence[int], timed: int, reference: Mapping[int, float], later: Mapping[int, Mapping[int, float]], extents: Mapping[int, tuple[float, float]], devices: Sequence[Device], task_pc: Callable[[int, Mapping[int, float]], Sequence[tuple[float, float]] | str]) -> tuple[Placement, ...]`.
    It returns one placement per clock in `clocks` (every clock but `timed`, ascending). Its inputs:
    - `extents[c]` is `(first, last)` record of clock `c`, in clock seconds;
    - `task_pc(c, offsets)` is given the offset of `timed` (0.0) and of every device-placed clock so far.

Algorithm for `place_in_order`, since the signature does not determine it:

```text
reference = dict(reference); offsets = {timed: 0.0}; previous_end = extents[timed][1] if timed in extents else -inf
for c in clocks:
    if c > MAX_CLOCK: none(TOO_MANY_CLOCKS); continue
    if c not in extents: none(NO_RECORDS); continue
    for d in devices:
        fit = fit_clock_offset(device_pairs(d, reference, later.get(c, {})), d.limit_s)
        if ClockOffset and extents[c][0] + fit.offset_s >= previous_end: place(device, d.through); break
        else log WARNING naming d.through, c and why
    else:
        pairs_or_reason = task_pc(c, offsets)          # reason: one of NO_DEVICE_*
        fit = fit_clock_offset(pairs, RIG_CLOCK_LIMIT_S) if not a reason
        TOO_FEW_PAIRS -> NO_DEVICE_TOO_FEW; PAIRS_DISAGREE -> NO_DEVICE_MISSES; overlap -> NO_DEVICE_OVERLAPS
    on a device placement: offsets[c] = offset; reference |= {v: s + offset for v, s in later[c].items()}
    on any placement: previous_end = extents[c][1] + offset
```

- [ ] **Step 1: Write the failing tests** in `tests/timebase/test_bridges.py`. Build devices from
  `Barcode(value=..., start_us=...)`. Use the reference `{100 + i: float(i) for i in range(10)}`, and a device whose
  values 100-109 are at device seconds `2.0 + i` and 200-204 at `42.0 + i`. Call that device `A`.
  - `test_an_offset_is_the_mean_difference_at_rate_one`: `fit_clock_offset([(0.0, 30.0), (1.0, 31.0)], 1e-4)` has
    offset 30.0, residuals 0 and 2 pairs.
  - `test_too_few_pairs_or_pairs_that_disagree_place_nothing`: one pair gives `TOO_FEW_PAIRS`.
    `[(0.0, 30.0), (1.0, 31.001)]` with a 100 µs limit gives `PAIRS_DISAGREE`.
  - `test_a_device_places_a_later_clock_by_its_barcodes_on_both`: with
    `later = {200 + i: 10.0 + i for i in range(5)}`, `device_pairs(A, ...)` is `[(10.0 + i, 40.0 + i)]`, to 1e-9.
  - `test_a_recording_sharing_no_barcode_with_session_time_gives_no_pairs`: a device holding only 200-204 gives `[]`.
  - `test_the_first_device_in_order_places_it`:
    - devices `[NI, camera]`, where the NI holds no clock-1 barcodes and the camera is `A`;
    - the result is `Placement(clock=1, bridge="device", through="bcam", offset_s≈30.0, n_pairs=5, ...)`, and
      `task_pc` is never called.
  - `test_a_device_placed_clock_is_a_reference_for_the_next`: device `B` holds only clock-1 and clock-2 barcodes,
    and places clock 2 once `A` has placed clock 1.
  - `test_a_task_pc_placed_clock_is_no_reference`:
    - clock 1 is placed by a stub `task_pc` that records its arguments; `B` then places nothing;
    - the stub's second call receives `{0: 0.0}`, without clock 1.
  - `test_a_bridge_that_overlaps_the_clock_before_is_refused` (Review Focus 1): with `extents[1] = (-25.0, 10.0)`,
    `A`'s offset 30.0 puts its first record at 5.0, before `extents[0][1] = 9.0`.
    - It falls to the task PC.
    - A task PC that also overlaps gives `NO_DEVICE_OVERLAPS`.
  - `test_clocks_past_255_and_clocks_with_no_records_are_not_placed` (Review Focus 5): clock 256 gives
    `TOO_MANY_CLOCKS`, and a clock missing from `extents` gives `NO_RECORDS`. Neither consults a device.
  - `test_every_unplaced_reason_fits_its_column`: every `NO_*` and `TOO_MANY_CLOCKS` constant has `len(...) <= 64`.
  - `test_a_fill_holds_only_what_lies_strictly_inside_its_edges`: `Fill(1, 10.0, 12.0, (), None).holds(t)` is true at
    11.0 and false at 10.0004 and 11.9996.
- [ ] **Step 2: Run them and see them fail.** Run `.venv/bin/python -m pytest -q -p no:cacheprovider tests/timebase/test_bridges.py`.
  Expected: FAIL, `ModuleNotFoundError: wl_preproc.timebase.bridges`.
- [ ] **Step 3: Implement** `wl_preproc/timebase/bridges.py` to the interfaces.
  - The module docstring states the spec, R1, R2 and R11.
  - Pure, as `timebase/fit.py` is: no DataJoint and no file I/O in this task.
- [ ] **Step 4: Run them and see them pass.** Run the Step 2 command plus `tests/timebase/test_fit.py` and
  `tests/schema/test_guardrails.py`, on 3.11 then 3.13. Expected: PASS.
- [ ] **Step 5: Commit.** Message: `feat(timebase): place a later sync box clock by a device's barcodes, in a fixed order`.

### Task 2: The task-PC bridge's pairs

**Files:**
- Modify: `wl_preproc/events/rigtiming.py`. Rename `_join` to `join_codes`, with its two calls in `time_records`.
- Modify: `wl_preproc/timebase/bridges.py`
- Test: `tests/timebase/test_bridges.py` and `tests/events/test_rigtiming.py`

**Interfaces:**
- Consumes:
  - from `rigtiming`: `run_instants`, `fit_rig_clock`, `RigClock`, `code_times`, `CHANGES_NAME`, `CONTROLS_NAME`;
  - `events/assemble.py::assemble`; `events/rigruns.py::RigRun`; `events/rigrecords.py::RigRecords`;
  - `contracts/events.py::DecodedEvent`.
- Produces:
  - `rigtiming.join_codes(rows: Sequence, codes: Mapping[int, list], name: str) -> tuple[list, list[str]]`. This is
    `_join` unchanged and generic in what an occurrence is. No other caller exists (`grep -rn "_join(" wl_preproc tests`).
  - `bridges.task_pc_pairs(records: RigRecords, runs: Sequence[RigRun], streams: Sequence[tuple[int, Sequence[DecodedEvent]]], offsets: Mapping[int, float], clock: int) -> list[tuple[float, float]] | str`.
    - `streams` holds every clock's decoded words, in clock seconds and clock order.
    - The clocks in `offsets` form the reference.
    - It returns `(clock_s, session_s)` for each coded moment on `clock`, or `NO_DEVICE_RIG_UNFITTED`.

Algorithm, since the signature does not determine it (the spec's §5.4 rules, counted across clocks by R5):

```text
combined, where = [], []                       # each event re-timed to its position, so assemble keeps order
for c, events in streams: for e in events: where.append((c, e.time_s)); combined.append(replace(e, time_s=float(len(combined))))
runs_at = first per run_number of assemble(combined).runs -> (start position, end position or None)
moments = run_instants(runs, runs_at)                                  # (rig instant, position)
        + controls and changes matched by join_codes(rows, code_times(combined), name)  -> (row.at, position)
on the reference (where[pos][0] in offsets):  (at, where[pos][1] + offsets[c])   -> fit_rig_clock,
        with time_records' fallback: refit without change rows when they make it fail
on `clock`:  (where[pos][1], rig.session_time(at))
```

- [ ] **Step 1: Write the failing tests.**
  - Build the streams with `decode_stream` over `encode_payload(Escape.RUN_START, [n, 1])` and `Marker.RUN_END`
    words, 1 ms apart. The rig instants are `ZERO + session_s` exactly, where `ZERO` is
    `tests/events/test_rigtiming.py`'s.
  - The shape: clock 0 holds run 1 (0.0 to 10.0) and run 2's start (10.0). Clock 1, whose true offset is 35.0, holds
    run 2's end at clock second 5.0 and run 3 at 5.0 to 15.0.
  - `test_the_task_pc_places_a_clock_by_run_rows_alone`: the pairs are `[(5.0, 40.0), (5.0, 40.0), (15.0, 50.0)]`, to
    1e-6, and `fit_clock_offset` of them has offset 35.0.
  - `test_a_coded_control_on_the_later_clock_is_a_pair`: a control whose `event_code` occurs once on each clock
    pairs its second row with clock 1. A code whose row count disagrees with its occurrences across both clocks
    gives no pair.
  - `test_without_two_moments_on_the_reference_the_rig_clock_does_not_fit`: only run 1's start on clock 0 gives
    `NO_DEVICE_RIG_UNFITTED`.
  - `test_a_run_start_lost_in_the_downtime_is_refused_not_misplaced` (Review Focus 2):
    - clock 1 lacks run 2's `RUN_START`, so its first `RUN_END` joins run 1;
    - `place_in_order` with no device gives `NO_DEVICE_MISSES`, never a placement.
  - `tests/events/test_rigtiming.py` keeps passing unchanged, since the rename is behaviour-neutral.
- [ ] **Step 2: Run them and see them fail.** Run `.venv/bin/python -m pytest -q -p no:cacheprovider tests/timebase/test_bridges.py tests/events/test_rigtiming.py`.
  Expected: the new tests FAIL with `AttributeError: task_pc_pairs`.
- [ ] **Step 3: Implement** `join_codes` and `task_pc_pairs`.
- [ ] **Step 4: Run them and see them pass.** Run the Step 2 command plus `tests/schema/test_guardrails.py`, on 3.11
  then 3.13. Expected: PASS.
- [ ] **Step 5: Commit.** Message: `feat(timebase): the task PC's coded moments place a later clock through the rig's clock fit`.

### Task 3: `SyncBoxSession`'s placed view

**Files:**
- Modify: `wl_preproc/timebase/segments.py` (`SyncBoxSession`, `SegmentLoss`, the role constants)
- Test: `tests/timebase/test_syncbox_segments.py`

**Interfaces:**
- Consumes: Task 1's `Placement` and `Fill`, imported under `TYPE_CHECKING` only. `segments` never imports `bridges` at
  module level.
- Produces, on `SyncBoxSession`:
  - **New fields:** `placements: tuple[Placement, ...] = ()` and `fills: tuple[Fill, ...] = ()`.
  - `with_bridges(placements, fills) -> SyncBoxSession`, by `dataclasses.replace`.
  - `placement(clock: int) -> Placement | None`.
  - `placed(index: int) -> bool`: session time's clock, or a clock whose placement is placed.
  - `clock_offset_s(clock: int) -> float`: 0.0 for `timed`; raises `ValueError` for an unplaced clock.
  - `seconds(tick_us: int, clock: int | None = None) -> float`: `clock` None is `timed`, as today.
  - `clock_codes(clock: int) -> list[tuple[float, int]]`: the clock's words in clock seconds, in emission order.
  - `clock_extents() -> dict[int, tuple[float, float]]`: each clock that holds a record, its first and last, in
    clock seconds (`_ticks`).
  - `later_barcodes() -> dict[int, dict[int, float]]`: every clock but `timed`, its kept barcodes, value to clock
    seconds.
  - `barcode_clocks() -> dict[int, int]`: every placed clock's kept barcodes, value to clock.
  - `reference()`: every placed segment's kept barcodes, each at its clock's offset.
  - `codes()`: every placed segment's words, plus every filled `Fill`'s words, in a stable sort by time.
  - `own_codes()`: the same without the fills.
  - `decoded() -> list[DecodedEvent]`, decoded by groups (R9).
  - `downtimes() -> list[Downtime]`, by R6.
  - `roles()`: a placed clock's segments are `bridged_by_device` or `bridged_by_task_pc`.
  - `gaps()`, `losses()` and `fails_the_timing_check()`: over placed segments, where today they read session time's.
  - `losses()` also gives, first in its segment, one restart loss per downtime without a filled fill:
    - `cause=RESTART`, `path="W"`, `tick_us=stop_us`, `before_us=start_us`, `after_us=stop_us`;
    - `start_s` and `stop_s` placed;
    - `why` set from the fill, or None where none was computed.
- Produces, in `segments` beside them:
  - `@dataclass(frozen=True, slots=True) class Downtime`: `index` (the later clock's first segment), `clock`,
    `start_us` (on the earlier clock), `stop_us` (on its own), `start_s`, `stop_s`.
  - `SegmentLoss.why: str | None = None`.
  - `RESTART = "restart"`.
  - `SEGMENT_BRIDGED_DEVICE = "bridged_by_device"` and `SEGMENT_BRIDGED_TASK_PC = "bridged_by_task_pc"`, appended
    to `SEGMENT_ROLES`.
- With no placements, every method returns exactly what it does today, and `read_syncbox_session` is unchanged.

- [ ] **Step 1: Write the failing tests.**
  - Use `_rolled(tmp_path, *_barcodes((0.4, 200), (1.4, 201), (2.4, 202)), *_codes((2.0, 0x8002)), process=LATER_PROCESS)`,
    with `Placement(1, "device", "nidq", 30.0, 2, 0.01, 0.02)`. The origin is 2.0 s.
  - `test_a_placed_clock_joins_the_reference_and_the_codes`:
    - `reference()` is approximately `{101: 0.0, 102: 1.0, 201: 29.4, 202: 30.4}`;
    - `codes()` is approximately `[(0.5, 0x8001), (30.0, 0x8002)]`;
    - `roles()` is `["session_time", "bridged_by_device"]`.
  - `test_with_no_placement_the_view_is_part_ones`: `with_bridges((), ())` equals the session, and every method
    returns what it returned before.
  - `test_the_downtime_runs_from_the_last_record_to_the_first`: the downtime is
    `Downtime(index=1, clock=1, start_us=3_000_000, stop_us=400_000, start_s≈1.0, stop_s≈28.4)`.
  - `test_an_unfilled_downtime_is_a_loss_the_timing_check_reads`:
    - `losses()[0]` is a restart loss on path `W` from 1.0 to 28.4;
    - it fails against `[(0.0, 40.0)]` and passes against `[(0.0, 0.9), (29.0, 31.0)]`;
    - with a filled `Fill(1, 1.0, 28.4, ((10.0, 7),), None)` there is no restart loss, `codes()` holds `(10.0, 7)`,
      and `own_codes()` does not.
  - `test_a_payload_cut_by_an_unfilled_downtime_fails_on_its_own_clock` (Review Focus 4):
    - clock 0 ends on a `TRIAL_NUMBER` escape and one payload word, and clock 1 begins with `Marker.TRIAL_START`;
    - `decoded()` holds one `DecodeError` before 1.0 s and a `SimpleEvent(TRIAL_START)` at its placed time;
    - with that downtime filled, the two clocks decode as one stream.
  - `test_an_unplaced_clock_stays_waiting_and_its_records_stay_out`: a `Placement(1, "none", ...)` keeps
    `after_restart_unbridged`, and part 1's reference and codes.
- [ ] **Step 2: Run them and see them fail.** Run `.venv/bin/python -m pytest -q -p no:cacheprovider tests/timebase/test_syncbox_segments.py`.
  Expected: the new tests FAIL with `TypeError: unexpected keyword` or `AttributeError`.
- [ ] **Step 3: Implement** to the interfaces. `in_session_time` keeps its meaning, session time's clock only.
- [ ] **Step 4: Run them and see them pass.** Run the Step 2 command plus `tests/timebase/test_segments.py` and
  `tests/schema/test_guardrails.py`, on 3.11 then 3.13. Expected: PASS, with every existing test unchanged.
- [ ] **Step 5: Commit.** Message: `feat(timebase): a sync box session reads its placed clocks, its downtimes and their fills`.

### Task 4: The downtime fill

**Files:**
- Modify: `wl_preproc/timebase/bridges.py`
- Test: `tests/timebase/test_bridges.py`

**Interfaces:**
- Consumes: Task 3's `segments.Downtime`; Task 1's `Fill`, `FILL_GUARD_S`, `FILL_EDGE_S`, `FILL_NOT_COVERED` and
  `FILL_DISAGREES`.
- Produces: `fill_downtime(downtime: Downtime, box_codes: Sequence[tuple[float, int]], ni_codes: Sequence[tuple[float, int]], ni_barcodes_s: Sequence[float]) -> Fill`.
  - Every input is in session seconds: the box's own words, the NI first file's words by its line, and that file's
    barcodes by its line.
  - It checks coverage (R7) first, then the guard (R8). It returns the fill's words, or `words=None` with the
    reason.

- [ ] **Step 1: Write the failing tests.**
  - The downtime is 10.0 to 12.0. The box's words are `(9.5, 1)`, `(10.0, 2)`, `(12.0, 3)` and `(12.4, 4)`. The NI's
    barcodes run every second from 8.0 to 14.0.
  - `test_a_downtime_the_ni_covers_is_filled_with_its_words_strictly_inside`: with NI words `(9.5, 1)`,
    `(10.00002, 2)`, `(10.5, 7)`, `(11.0, 8)`, `(11.99998, 3)` and `(12.4, 4)`, `words == ((10.5, 7), (11.0, 8))` and
    `why is None`.
  - `test_the_guard_counts_words_so_a_burst_at_its_outer_edge_is_not_cut`: a box word at exactly 9.0, with the
    NI's copy at 8.99996, still fills.
  - `test_a_fill_is_refused_where_the_records_disagree_at_a_boundary`: NI words lacking `(10.00002, 2)` give
    `why == FILL_DISAGREES`, `words is None`.
  - `test_an_end_word_copied_past_the_edge_is_refused_not_filled_twice`: the NI's copy of word 2 at 10.0006 is
    refused.
  - `test_a_downtime_the_ni_does_not_cover_is_not_filled`: with the NI's last barcode at 12.5, `why == FILL_NOT_COVERED`.
- [ ] **Step 2: Run them and see them fail.** Run `.venv/bin/python -m pytest -q -p no:cacheprovider tests/timebase/test_bridges.py`.
  Expected: FAIL with `AttributeError: fill_downtime`.
- [ ] **Step 3: Implement `fill_downtime`.**
- [ ] **Step 4: Run them and see them pass.** Run the Step 2 command plus `tests/schema/test_guardrails.py`, on 3.11
  then 3.13. Expected: PASS.
- [ ] **Step 5: Commit.** Message: `feat(timebase): fill a restart's downtime from the NI where both records agree at its ends`.

### Task 5: Reading a session's bridges

**Files:**
- Modify: `wl_preproc/timebase/bridges.py`
- Test: `tests/timebase/test_bridge_sessions.py` (new; files only, no database)

**Interfaces:**
- Consumes:
  - from `clock`: `nidq_files`, `_ni_barcodes` (the NI's per-file cache, ruling R16), `nidq_codes`;
  - `_nidq_meta.read_nidq_meta`;
  - from `segments`: `read_syncbox_session`, `scan_recording`;
  - `extract.find_recordings`;
  - `read_rig_runs`, `read_rig_records`, `SessionManifest`, `MANIFEST_FILENAME` and `decode_stream`;
  - Tasks 1 to 4.
- Produces:
  - `device_recordings(session_dir: Path) -> tuple[Device, ...]`, in R2's order.
    - The NI reads each file through `_ni_barcodes`, its nominal rate from the `.meta`. The others read through
      `scan_recording(system, path)`.
    - The limits are `RESIDUAL_LIMIT_S` for `nidq` and `intan`, and `1 / scan.stream.fs_hz` for `ohdpi` and `bcam`.
    - A recording that raises `ValueError` or `OSError` is left out, with a WARNING. A device with no recording
      left is omitted.
  - `placement_inputs(session_dir: Path) -> str`: a sha256 over `(path within the session, size, mtime_ns)` of each
    of these, in the manner of `clock.choice_inputs`:
    - every sync box log;
    - every NI file and its `.meta`;
    - every Intan recording's `digitalin.dat` and `info.rhs`;
    - every eye-tracker file and every camera sidecar;
    - the manifest;
    - `xcon/` `runs.jsonl`, `config.json`, `parameter_changes.jsonl` and `controls.jsonl`.
  - `bridged_session(session_dir: Path) -> SyncBoxSession`:
    - `read_syncbox_session(session_dir)` as it is where `timed` is None or there is one clock;
    - otherwise `_bridged(str(session_dir), placement_inputs(session_dir))`, which is `functools.lru_cache(maxsize=64)`.
  - `place_clocks(session_dir: Path) -> tuple[Placement, ...]`: `bridged_session(session_dir).placements`, the
    spec's §5.1 signature.
- `_bridged` does the work in this order:
  - **Place.** `place_in_order` over the part-1 session's `later_barcodes()` and `clock_extents()`, with
    `device_recordings` and a task-PC callable.
  - **The task PC.**
    - It reads the subject from the manifest (R14). An unreadable manifest, or no `runs.jsonl`, gives
      `NO_DEVICE_NO_RIG`.
    - It decodes each clock's `clock_codes` on its own, then calls `task_pc_pairs`.
  - **Fill each downtime.**
    - `FILL_NO_NI` where there is no NI device.
    - `FILL_NO_LINE` where `device_line(NI, reference of timed and device-placed clocks)` gives the first file no
      offset.
    - Else `fill_downtime` over `own_codes()`, the first file's `nidq_codes`, and its barcodes, each placed by that
      line.
  - **Return** `with_bridges(placements, fills)`.

- [ ] **Step 1: Write the failing tests**, each from `generate_session(tmp_path, recipe)`. `RESTART` is
  `test_syncbox_segments.py`'s, `CI_RECIPE` with `SyncBoxRestartSpec(at_s=7.5, gap_s=1.2)`.
  - `test_a_restart_the_ni_recorded_through_is_placed_by_the_ni`:
    - over `RESTART`, `place_clocks` is one placement, `(1, "device", "nidq")`, with `n_pairs == 5` and
      `residual_ms_max < 0.1`;
    - `bridged_session(...).reference()` matches `truth.barcodes` less 999_999 and 1_000_009, to `abs=1e-4`.
  - `test_the_ni_fills_a_downtime_that_held_code_words`:
    - `CI_RECIPE` with `runs=True` and a restart at 8.5 for 1.2 s;
    - the fill's words are `[w for t, w in truth.code_words if 8.5 <= t < 9.7]` (17 words);
    - `codes()`' words equal every truth word, and their times match to 1e-4.
  - `test_with_no_ni_a_camera_places_it_and_the_downtime_is_not_filled`:
    - systems `("syncbox", "bcam")`, restart at 8.5;
    - the result is `through == "bcam"`, with `residual_ms_max <= 2.0` and `fills[0].why == FILL_NO_NI`.
  - `test_with_no_device_the_task_pc_places_it`:
    - systems `("syncbox",)`, `runs=True`, four blocks of one 3 s `RF_MAP` trial, `montages=(MontageSpec(0.0, 12.0),)`,
      and a restart at 4.0 for 1.2 s;
    - the result is `("task_pc", "task_pc")`, with `n_pairs == 5` and `residual_ms_max < RIG_CLOCK_LIMIT_S * 1e3`.
  - `test_with_one_coded_moment_after_the_restart_nothing_places_it`:
    - systems `("syncbox",)`, `runs=True`, a restart at 10.0;
    - the result is `bridge == "none"`, `through == NO_DEVICE_TOO_FEW`, and `session_reference` is part 1's.
  - `test_a_session_with_no_restart_reads_no_device` (spec §4):
    - over plain `CI_RECIPE`, monkeypatch `segments.scan_recording`, `clock._ni_barcodes` and `placement_inputs` to
      raise;
    - `bridged_session` returns the part-1 session, which is equal and holds no placements.
  - `test_an_unreadable_device_is_skipped_and_the_next_places_it` (Review Focus 3):
    - over `RESTART`, make `_ni_barcodes` raise `ValueError` for the NI file;
    - `bcam` places the clock, and a WARNING names the file.
  - `test_another_subjects_rig_record_gives_the_task_pc_nothing`: with `config.json`'s `subject` rewritten, the
    task-PC session gives `NO_DEVICE_RIG_UNFITTED`.
  - `test_the_files_are_read_once_per_timing`:
    - a second `bridged_session` call does not call `scan_recording` again;
    - after `os.utime` on a sync box log, it does.
- [ ] **Step 2: Run them and see them fail.** Run `.venv/bin/python -m pytest -q -p no:cacheprovider tests/timebase/test_bridge_sessions.py`.
  Expected: FAIL with `AttributeError: place_clocks`.
- [ ] **Step 3: Implement** to the interfaces. This task wires nothing: no consumer calls `bridged_session` yet.
- [ ] **Step 4: Run them and see them pass.** Run the Step 2 command plus `tests/timebase/test_bridges.py`,
  `tests/timebase/test_syncbox_segments.py` and `tests/schema/test_guardrails.py`, on 3.11 then 3.13. Expected: PASS.
- [ ] **Step 5: Commit.** Message: `feat(timebase): read a session's bridges from its devices and the rig's record, once per timing`.

### Task 6: The synthetic box restarts twice, and the fixture check

**Files:**
- Modify: `wl_preproc/synth/recipe.py` (`SessionRecipe`)
- Modify: `wl_preproc/synth/timeline.py` (`build_timeline`'s `down`)
- Modify: `wl_preproc/synth/syncbox.py` (`write_syncbox_segments`)
- Test: `tests/synth/test_syncbox.py` and `tests/timebase/test_bridge_sessions.py`

**Interfaces:**
- Produces:
  - `SessionRecipe.syncbox_later_restarts: tuple[SyncBoxRestartSpec, ...] = ()`. These are further restarts, each
    after the one before it has resumed.
  - `SessionRecipe.syncbox_restarts -> tuple[SyncBoxRestartSpec, ...]`, a property: `syncbox_restart` followed by the
    later restarts, or `()`.
  - `_coherent` refuses:
    - later restarts without `syncbox_restart`;
    - a restart that is not after the one before it has resumed;
    - one that resumes at or after the session's end;
    - the roll and stop conflicts `syncbox_restart` already has.
  - The box is down in every restart's window. Each process writes one segment, from its resume to the next
    restart, with `process_uuid(recipe, k)` and `SYNCBOX_RESTART_PRE_ROLL_S`.
- §5.7's fixture check, as read on 2026-12-01:
  - The NI (`synth/spikeglx.py`), Intan (`synth/rhs.py`), the eye tracker (`synth/ohdpi.py::_digital_line`) and the
    camera (`synth/peripherals.py::_barcode_digital_line`) each render every barcode in `truth.barcodes`, the ones
    after a restart included.
  - The NI and Intan record every word in `truth.code_words`, while the box's log leaves out its downtime
    (`_write_segment`'s `kept`).
  - The rig's run rows are stamped for every block (`write_rig_runs`).
  - So only the second restart is missing. The two tests below pin what the bridges rest on.

- [ ] **Step 1: Write the failing tests.**
  - In `tests/synth/test_syncbox.py`:
    - `test_a_box_that_restarted_twice_writes_three_segments_of_three_processes`: restarts at 4.0 and at 10.0, each
      for 1.2 s, give `seg-000` to `seg-002`, three `process_uuid`s, and no barcode in either window.
    - `test_later_restarts_need_a_first_and_must_follow_it`: overlapping or unordered restarts raise `ValueError`.
  - In `tests/timebase/test_bridge_sessions.py`:
    - `test_every_device_records_the_barcodes_the_box_emits_after_its_restart`: for `nidq`, `rhs`, `ohdpi` and
      `bcam`, `scan_recording` holds 1_000_010.
    - `test_the_ni_records_the_code_words_the_box_missed_while_down`: at 8.5, `nidq_codes` holds the 17 words and the
      box's log does not.
    - `test_two_restarts_are_each_placed_directly`: with `CI_RECIPE`, `runs=True`, and restarts at 4.0 and at 10.0,
      `place_clocks` gives two `("device", "nidq")` placements, and the reference matches the truth to 1e-4.
- [ ] **Step 2: Run them and see them fail.** Run `.venv/bin/python -m pytest -q -p no:cacheprovider tests/synth/test_syncbox.py tests/timebase/test_bridge_sessions.py`.
  Expected: FAIL with `extra_forbidden: syncbox_later_restarts`.
- [ ] **Step 3: Implement.** The default `()` leaves every profile byte-identical.
- [ ] **Step 4: Run them and see them pass.** Run the Step 2 command plus `tests/synth/test_syncbox_stop.py`,
  `tests/timebase/test_syncbox_segments.py` and `tests/schema/test_guardrails.py`, on 3.11 then 3.13. Expected: PASS.
- [ ] **Step 5: Commit.** Message: `test(synth): a sync box that restarts more than once, and what each device records through it`.

### Task 7: The switch: every consumer reads the bridged session

**Files:**
- Modify: `wl_preproc/timebase/segments.py`. `session_reference` returns `bridges.bridged_session(session_dir).reference()`.
  `syncbox_scans` keeps a segment when `kept or not session.placed(index)`, over the bridged session.
- Modify: `wl_preproc/timebase/clock.py`:
  - `syncbox_codes` returns the bridged `codes()`;
  - `Clock.decoded()` is added;
  - `SYNC_BOX_RESTARTED` is reworded;
  - `CHOICE_RULES = "bridges"` (R16).
- Modify: `wl_preproc/schema/events.py:418-419` and `wl_preproc/schema/eye.py:476`, which now decode through
  `Clock.decoded()`.
- Test: `tests/timebase/test_clock.py`, `tests/timebase/test_syncbox_segments.py`, `tests/timebase/test_holding.py`
  and `tests/schema/test_syncbox_restart.py`

**Interfaces:**
- Consumes: Task 5's `bridged_session`.
- Produces:
  - `Clock.decoded() -> list[DecodedEvent]`: under the NI it is `decode_stream(self.codes())`; under the sync box it
    is `bridges.bridged_session(self.session_dir).decoded()`, raising as `syncbox_codes` does where `timed` is None.
  - `SYNC_BOX_RESTARTED = "the sync box restarted within the session; it stays the clock, and timebase.SyncBoxSegment records how each later clock was placed"`.
- **Callers migrated in this task.** `grep -rn "session_reference\|syncbox_codes\|\.codes()" wl_preproc`
  must show no other caller.
  - **`Clock.barcode_reference` and `Clock.codes`.** Unchanged in body; they now carry the bridges.
  - **`SystemTimebase.make` and `core.Segment.make`.** Unchanged; they place the later segment and every
    recording begun after the restart.
  - **`TimingProvenance.make`.** Unchanged here; Task 9 changes it.
  - **`events.populate_session` and `eye`'s stage.** These go through `decoded()`.
  - **Unchanged on purpose:** `_sync_box_choice`, which stays on the part-1 view, and `_box_cross_check`, which runs
    under the NI only.
  - **Pure tests.**
    - `test_syncbox_segments.py::test_session_time_comes_from_the_first_segment_alone` pins `read_syncbox_session(...).reference()`,
      part 1's. A sibling, `test_session_reference_holds_the_bridged_clock_too`, pins `session_reference`.
    - `::test_the_boxs_codes_after_a_restart_are_left_out_not_mixed_in` reads `read_syncbox_session(...).codes()`.
      A sibling pins that `syncbox_codes` holds every truth word, to 1e-4.
    - `test_clock.py::test_a_sync_box_that_restarted_stays_the_clock` takes the new reason.
    - `test_holding.py::test_the_rules_are_3b_3` becomes `test_the_rules_are_bridges`.
  - **Database tests.** In `tests/schema/test_syncbox_restart.py`:
    - `test_the_boxs_segment_after_a_restart_is_rejected_with_its_reason` becomes
      `test_the_boxs_segment_after_a_restart_is_placed`: no `RejectedSegment`, and a `Segment` for `seg-001.log`.
    - `test_a_session_whose_box_restarted_is_tier_d` becomes `..._earns_tier_a`. No word falls in 7.5-8.7 s, the NI
      recorded every word, and the trial count agrees.
    - `test_a_device_recording_begun_after_the_restart_is_rejected_and_the_session_tiered`, the "both" session,
      becomes `..._is_placed`: no rejections and tier A. The camera places the clock, and the NI holds every word.
    - `test_a_device_whose_only_recording_began_after_the_restart_names_why`, the "alone" session, becomes
      `..._is_placed_and_the_session_tiered`: no rejections and tier D. The NI's words begin at 9.7 s, so agreement
      falls below 0.999.
    - The report and role tests stand until Task 8, since `SyncBoxSegment` still writes part 1's roles.
  - **Reference-gated NWB files** build no restarted session. Their sessions have one clock, so `decoded()` equals
    `decode_stream(codes())`, and they stay unchanged.

- [ ] **Step 1: Write the failing tests.** Migrate the tests above, and add
  `test_clock.py::test_decoded_is_the_codes_decoded_for_a_session_with_one_clock`.
- [ ] **Step 2: Run them and see them fail.** Run `.venv/bin/python -m pytest -q -p no:cacheprovider tests/timebase/test_clock.py tests/timebase/test_syncbox_segments.py tests/timebase/test_holding.py tests/schema/test_syncbox_restart.py`.
  Expected: FAIL.
- [ ] **Step 3: Implement** the switch.
- [ ] **Step 4: Run them and see them pass.** Run the Step 2 command plus `tests/schema/test_events.py`,
  `tests/schema/test_eye_populate.py`, `tests/schema/test_session_clock.py`, `tests/schema/test_syncbox_losses.py` and
  `tests/schema/test_guardrails.py`, on 3.11 then 3.13. Expected: PASS.
- [ ] **Step 5: Commit.** Message: `feat(timebase): session time, its codes and its decode carry every bridged clock`.

### Task 8: The records: `SyncBoxSegment`, its parts, and `Segment.box_clock`

**Files:**
- Modify: `wl_preproc/schema/timebase.py` (`_SEGMENT_ROLE_ENUM`, `SyncBoxSegment`, `SyncBoxSegment.Loss`, the new
  `SyncBoxSegment.Fill`, `SyncBoxSegment.make`)
- Modify: `wl_preproc/schema/core.py` (`Segment.definition`, `Segment.make`'s barcode branch)
- Modify: `wl_preproc/cli/report.py`. `_syncbox_restarts` selects the two bridged roles too.
  `_syncbox_losses`' `fails`, `_loss_line`'s `when` and `_split_clocks` read every placed role (`session_time` and
  both bridged), where they read `session_time`.
- Test: `tests/schema/test_syncbox_restart.py`, `tests/schema/test_syncbox_losses.py` and `tests/schema/test_bridge_records.py`
  (new)

**Interfaces:**
- Consumes: Task 7's bridged session, through `bridges.bridged_session` in `SyncBoxSegment.make`, and
  `barcode_clocks()` in `Segment.make`.
- Produces, as declarations:
  - `_SEGMENT_ROLE_ENUM = "enum('session_time','no_barcode','after_restart_unbridged','bridged_by_device','bridged_by_task_pc')"`.
  - **`SyncBoxSegment` gains, after `last_code_tick_us`:**
    - `box_clock=null : tinyint unsigned`: its clock, where it is not session time's and is at most 255 (R13, R21);
    - `bridge_through=null : varchar(64)`: the device, `task_pc`, or why none placed it;
    - `bridge_offset_s=null : double`: placed, a tick `t` is `(t - origin_us) / 1e6 + bridge_offset_s`;
    - `bridge_pairs=null : int unsigned`, `bridge_residual_ms_rms=null : double` and `bridge_residual_ms_max=null : double`.

    Every one is null on session time's clock. An unplaced clock's segments carry only `box_clock` and
    `bridge_through`.
  - **`Loss`** gains `why=null : varchar(255)`: why a restart's downtime was not filled, null for every other loss.
    `cause` holds `restart` too.
  - **`Fill` part**, at the later clock's first segment:

    ```
    # A restart's downtime filled from the NI's code words (design spec
    # `2026-12-01-syncbox-bridges-design.md` section 5.6), at the first segment of the clock after it.
    # Key: (subject, session_datetime, segment_index).
    -> master
    ---
    start_s : double  # the clock before's last record, session time
    stop_s  : double  # this clock's first record, session time
    n_words : int unsigned  # the NI's words strictly inside it
    source  : enum('nidq')
    ```

  - **`core.Segment`** gains `box_clock=null : tinyint unsigned`: the sync box clock its barcodes fall on, where not
    session time's own (R19). It is null for every file placed under the NI, by strobes, or by a copy.
- `_segment_rows(key: dict, session_dir: Path, session: SyncBoxSession) -> tuple[list[dict], list[dict], list[dict]]`,
  module-level in `schema/timebase.py`: the segment, `Loss` and `Fill` rows `SyncBoxSegment.make` inserts.
- `SyncBoxSegment.make` reads `bridges.bridged_session(session_dir)` instead of `read_syncbox_session`. That is a
  stage decoding the NI inside its own transaction, which amendment 43 allows: it forbids that for the clock choice
  only.

- [ ] **Step 1: Write the failing tests.**
  - Migrate, in `tests/schema/test_syncbox_restart.py`:
    - `test_each_segment_of_the_box_is_recorded_with_its_role`: the rows become `(0, ..., "session_time")` and
      `(1, ..., "bridged_by_device")`, with seg 1's `box_clock == 1`, `bridge_through == "nidq"`, `bridge_pairs == 5`
      and `bridge_residual_ms_max < 0.1`.
    - `test_the_tables_role_values_are_the_segments_roles` stands as it is.
    - `test_the_report_names_a_session_whose_box_restarted` asserts only that seg 1 is listed. Task 10 pins the
      words.
    - The crash-loop and contradiction report tests stand. Their later segments' rows gain
      `bridge_through == NO_DEVICE_NO_RIG`, since `ci` without runs has no rig record.
  - Add, in `tests/schema/test_bridge_records.py`, over a module fixture that lands `RESTART` and plain `ci` as
    `test_syncbox_restart.py::restarted` does:
    - `test_a_filled_downtime_is_recorded_at_the_clock_after_it`: one `Fill` row on segment 1, with
      `n_words == 0`, `start_s ≈ 7.0`, `stop_s ≈ 8.998` (to 1e-3) and `source == "nidq"`, and no restart `Loss`.
    - `test_a_recording_placed_through_a_bridged_clock_names_it`: in the `later_runs`-style "alone" session,
      SpikeGLX `_g1_`'s `Segment.box_clock == 1`, and `seg-000.log`'s is null.
    - `test_a_session_with_no_restart_writes_nothing_new`: for plain `ci`, every new column of every
      `SyncBoxSegment` and `Segment` row is null, and there is no `Fill` row.
    - `test_a_clock_past_255_is_recorded_without_a_number` (Review Focus 5): the row is built from a `SyncBoxSession`
      stub with clock 256, through the make's row builder, so no database insert is needed. It gives a null
      `box_clock` and `TOO_MANY_CLOCKS`.
- [ ] **Step 2: Run them and see them fail.** Run `.venv/bin/python -m pytest -q -p no:cacheprovider tests/schema/test_syncbox_restart.py tests/schema/test_bridge_records.py`.
  Expected: FAIL.
- [ ] **Step 3: Implement.** Write a `Key:` line on the new part, and build the rows in `_segment_rows`.
- [ ] **Step 4: Run them and see them pass.** Run the Step 2 command plus `tests/schema/test_syncbox_losses.py`,
  `tests/schema/test_partial_sync_box.py` and `tests/schema/test_guardrails.py`, on 3.11 then 3.13. Expected: PASS.
- [ ] **Step 5: Commit.** Message: `feat(schema): each sync box segment records its clock's bridge, and each filled downtime its fill`.

### Task 9: The timing stage, and every case's tier

**Files:**
- Modify: `wl_preproc/schema/timebase.py` (`TimingProvenance.definition`, the new `TimingProvenance.Bridge`, `make`)
- Test: `tests/schema/test_syncbox_bridges.py` (new)

**Interfaces:**
- Consumes: Task 7's `bridged_session`, `own_codes()`, `fills`, `decoded()`, `downtimes()` and `placements`.
- Produces:
  - **`TimingProvenance.make`**, under the sync box's clock:
    - The timing check is `bridges.bridged_session(session_dir).fails_the_timing_check(runs)`, so an unfilled
      downtime inside a run fails it.
    - `decode_errors` counts the bridged `decoded()`.
    - `codes_pi` is `own_codes()`'s words.
    - `codes_ni` leaves out every NI pair `t` where `any(f.filled and f.holds(t) for f in session.fills)` (R10).
    - `n_strobe_witnesses` compares against `len(clock.codes())`, as today.
    - Nothing changes under the NI.
  - **`TimingProvenance.Bridge` part:**

    ```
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
    ```

    It holds no row for a clock above 255, and none for a session with one clock.

- [ ] **Step 1: Write the failing tests** in `tests/schema/test_syncbox_bridges.py`.
  - Use one module fixture that lands each session, by name, as `test_syncbox_losses.py::landed` does, then runs
    one daemon pass, and deletes them afterwards. Each tier below is the earned one, with its reason:
    - `ni_fill`: `ci`, `runs=True`, a restart at 8.5 for 1.2 s. Tier **A**: the downtime is filled with 17 words,
      and two full-code records agree.
    - `no_ni`: systems `("syncbox", "bcam")`, `runs=True`, a restart at 8.5. Tier **D**: the camera places it, the
      downtime is unfilled (`FILL_NO_NI`) and overlaps runs 1 and 2.
    - `camera`: `ci`, a restart at 7.5 for 1.2 s, and `spikeglx_restart=RestartSpec(at_s=7.0, gap_s=1.9)`.
      - The camera places it, since the NI's first file ends before the restart and its second holds no session
        time barcode.
      - The downtime is unfilled (`FILL_NOT_COVERED`), and the session has no runs.
      - Tier **A**: no word falls in 7.0-8.9 s, so both records hold every word.
    - `task_pc`: systems `("syncbox",)`, `runs=True`, the four-run recipe of Task 5, a restart at 4.0. Tier **D**:
      the task PC places it, and the downtime, 3.014-5.998 s, overlaps run 2.
    - `neither`: systems `("syncbox",)`, `runs=True`, a restart at 10.0. Tier **D**: `NO_DEVICE_TOO_FEW`, and
      `seg-001.log` is rejected `no_shared_barcode` as in part 1.
    - `twice`: `ci`, `runs=True`, restarts at 4.0 and at 10.0. Tier **A**: the NI places both clocks and fills both
      downtimes.
  - `test_each_case_earns_its_tier`: the six tiers above, and no daemon error naming any of them.
  - `test_the_provenance_names_each_clocks_bridge_and_its_downtime`: the `Bridge` rows' `(box_clock, bridge,
    bridge_through, filled_words is None)` for each case. For `ni_fill`, `filled_words == 17` and the downtime is
    8.0-10.0 to 1e-3. For `task_pc`, `bridge_residual_ms_max < 50`.
  - `test_the_agreement_counts_the_boxs_own_words_only`: `ni_fill`'s `event_code_agreement == 1.0`, and its
    `own_codes()` holds 17 fewer words than `codes()`.
  - `test_every_segment_of_a_bridged_session_is_placed`: for `no_ni`, `camera`, `task_pc` and `twice`, no
    `RejectedSegment`.
  - `test_a_session_with_no_restart_has_no_bridge_row`: plain `ci` gives no `Bridge` row, and the same tier as
    before this branch (A).
- [ ] **Step 2: Run them and see them fail.** Run `.venv/bin/python -m pytest -q -p no:cacheprovider tests/schema/test_syncbox_bridges.py`.
  Expected: FAIL. `no_ni` and `task_pc` read A rather than D, and there is no `Bridge` part.
- [ ] **Step 3: Implement.** If a case's generated words contradict its stated reason, move the case's restart so
  that the reason holds. Never change the expected tier to match the fixture.
- [ ] **Step 4: Run them and see them pass.** Run the Step 2 command plus `tests/schema/test_syncbox_restart.py`,
  `tests/schema/test_syncbox_losses.py`, `tests/schema/test_partial_sync_box.py`, `tests/schema/test_timebase.py` and `tests/schema/test_guardrails.py`, on 3.11
  then 3.13.
  Expected: PASS.
- [ ] **Step 5: Commit.** Message: `feat(timebase): a bridged session earns its tier, and its provenance names each bridge`.

### Task 10: The daily report's restart and loss lines

**Files:**
- Modify: `wl_preproc/cli/report.py` (`_syncbox_restarts`, the "Sync box restarts" lines in `build_report`, `_loss_line`)
- Test: `tests/schema/test_syncbox_restart.py` and `tests/schema/test_syncbox_bridges.py`

**Interfaces:**
- Consumes: the Task 8 columns, `SyncBoxSegment.Fill`, and `Loss` rows of cause `restart`.
- Produces the copy below, fixed here since §7 leaves it to the builder. The head of each line is today's, up to and
  including "on a clock of its own".
  - **Bridged by a device:** `, placed on session time by {source} over {n} pairs, to {rms:.3f} ms RMS and
    {max:.3f} ms at most`. `{source}` is "the NI's barcodes" (`nidq`), "Intan's barcodes" (`intan`), "the eye
    tracker's barcodes" (`ohdpi`) or "the behaviour camera's barcodes" (`bcam`).
  - **Bridged by the task PC:** `, placed on session time by the task PC's coded moments over {n} pairs, to
    {rms:.3f} ms RMS and {max:.3f} ms at most`.
  - **Unbridged:** `, and no bridge placed it: {bridge_through}`. This replaces "and its records wait for a bridge".
  - **On the clock's first segment, with a `Fill` row:** `; its downtime, {start:.3f} s to {stop:.3f} s, filled from
    the NI with {n} code words`.
  - **On the clock's first segment, with a restart `Loss`:** `; its downtime, {start:.3f} s to {stop:.3f} s, lost its
    code words: {why}`. Where `why` is null, the line ends at "words".
  - **`_loss_line`, cause `restart`:** `what = "the box was down, and its code words of that stretch are lost"`,
    then `f" ({why})"` where `why` is set.

- [ ] **Step 1: Write the failing tests.**
  - `test_syncbox_restart.py::test_the_report_names_a_session_whose_box_restarted`: the line holds "placed on session
    time by the NI's barcodes over 5 pairs" and "its downtime, 7.000 s to 8.998 s, filled from the NI with 0 code
    words".
  - `test_syncbox_bridges.py::test_the_report_says_how_each_clock_was_placed`:
    - `task_pc` names "the task PC's coded moments";
    - `neither` ends "no bridge placed it: no device placed it, and under 2 coded moments fell on it";
    - `no_ni` holds "lost its code words: no readable NI recording";
    - `_declared_count` equals the line count.
  - `test_syncbox_bridges.py::test_a_lost_downtime_is_a_loss_line_that_fails_the_session`: in "Sync box losses (24
    h)", `no_ni`'s line holds "the box was down" and "fails the session's timing check (tier D)".
- [ ] **Step 2: Run them and see them fail.** Run `.venv/bin/python -m pytest -q -p no:cacheprovider tests/schema/test_syncbox_restart.py tests/schema/test_syncbox_bridges.py`.
  Expected: FAIL.
- [ ] **Step 3: Implement** the copy.
- [ ] **Step 4: Run them and see them pass.** Run the Step 2 command plus `tests/schema/test_syncbox_losses.py` and
  `tests/schema/test_guardrails.py`, on 3.11 then 3.13. Expected: PASS.
- [ ] **Step 5: Commit.** Message: `feat(report): each later sync box clock, which bridge placed it and how well, or why none did`.

### Task 11: The NWB file's timing notes

**Files:**
- Modify: `wl_preproc/nwb/timebase.py`. Add `bridge_notes`.
- Modify: `wl_preproc/nwb/gather.py`. Add `_bridge_notes(session_key)`, and append it to `span_notes` at
  `gather.py:1092`.
- Test: `tests/nwb/test_bridge_notes.py` (new; pure) and `tests/schema/test_syncbox_bridges.py`

**Interfaces:**
- Consumes: the `TimingProvenance.Bridge` rows, each joined to its `SyncBoxSegment.file_path` at
  `first_segment == segment_index`, and `core.Segment` rows with `box_clock` not null.
- Produces: `bridge_notes(bridges: list[dict], segments: list[dict]) -> list[str]`, in `box_clock` order. A tier D
  session builds no file (`gather.py:994`), so only placed clocks reach it. The copy, fixed here:
  - **Per placed clock:** `the sync box restarted: its clock from {file_path} is placed on session time by
    {source} over {n} pairs, to {rms:.3f} ms RMS and {max:.3f} ms at most`. `{source}` is Task 10's, or "the task
    PC's coded moments".
  - **Then, filled:** `; its downtime, {start:.3f} s to {stop:.3f} s, is filled from the NI's {n} code words`.
  - **Or, not filled:** `; its downtime, {start:.3f} s to {stop:.3f} s, lost the box's code words`.
  - **Per segment with a `box_clock`:** `{system} file {segment_id} is placed through the sync box's clock from
    {file_path}, so its times are as good as that clock's bridge, {max:.3f} ms at most`.
  - `_bridge_notes(session_key) -> list[str]` reads the rows and calls `bridge_notes`. It returns `[]` for a session
    with no `Bridge` row.

- [ ] **Step 1: Write the failing tests.**
  - `tests/nwb/test_bridge_notes.py::test_a_device_bridge_and_its_fill_are_named`: the exact strings for one `nidq`
    row with `filled_words=17`.
  - `tests/nwb/test_bridge_notes.py::test_a_task_pc_bridge_and_a_lost_downtime_are_named`: the exact strings for the
    task-PC case.
  - `tests/nwb/test_bridge_notes.py::test_a_segment_placed_through_a_bridged_clock_is_named`: the segment's string.
  - `tests/nwb/test_bridge_notes.py::test_no_bridge_no_note`: `bridge_notes([], []) == []`.
  - `tests/schema/test_syncbox_bridges.py::test_the_nwb_notes_name_ni_fills_bridge`: `_bridge_notes(ni_fill key)`
    holds the clock's line, and plain `ci`'s is `[]`.
- [ ] **Step 2: Run them and see them fail.** Run `.venv/bin/python -m pytest -q -p no:cacheprovider tests/nwb/test_bridge_notes.py tests/schema/test_syncbox_bridges.py`.
  Expected: FAIL with `ImportError: bridge_notes`.
- [ ] **Step 3: Implement.** No table column changes, so a file without a restart is unchanged (R17).
- [ ] **Step 4: Run them and see them pass.** Run the Step 2 command plus `tests/nwb/test_describe.py`,
  `tests/nwb/test_gather.py`, `tests/schema/test_nwb_build.py` and `tests/schema/test_guardrails.py`, on 3.11 then
  3.13, with the reference sets present. Expected: PASS.
- [ ] **Step 5: Commit.** Message: `feat(nwb): the file's notes name each bridged clock, its precision and its downtime`.

### Task 12: The records

**Files:**
- Create: `docs/handoffs/2026-12-01-syncbox-bridges.md`
- Modify: `docs/pending-wl-works-amendments.md`. Add one `# OPEN` block at the top, after the file's intro.
- Modify: `HANDOVER-wl-sync.md`. Add one section at the end.

**Interfaces:**
- Consumes: the copy of Tasks 10 and 11, and this plan's rulings.
- Produces three records.
  - **The handoff,** in the shape of `docs/handoffs/2026-11-30-light-xyz-reader.md`. Its sections:
    - what was built, by task and commit;
    - every ruling here, R1 to R22;
    - the requester's choices (§0, 2026-11-29 and 2026-12-01);
    - `## The whole-branch review` with the line `FINAL_REVIEW`;
    - `## Suite` with the line `SUITE_RESULTS`;
    - still open: XC-391's timed event log adds task-PC pairs, a restart of the NI or Intan is part 3c, and a fill
      from an NI file other than the first;
    - that `wl.yaml` needs no line here, since no dependency or deployment changes. Its `status`, and the
      CHECKPOINT, move at the merge (spec §6).
  - **The pending block,** titled `# OPEN — part 2's bridges: a sync box restart no longer makes a session tier D,
    and the NWB notes name each bridge`. It says:
    - the listing's fields are unchanged, but a session whose box restarted can now be tier A, B or C;
    - the NWB notes gain Task 11's lines, quoted;
    - nothing is asked of wl-works' schemas.
  - **The `HANDOVER-wl-sync.md` section,** titled `## wl-preproc, 2026-12-01: part 2, the bridges, built`. It says:
    - nothing is asked of wl-sync;
    - the bridges rest on barcode values never repeating (`next_value`) and on `process_uuid`;
    - a restart's downtime is filled from the NI where the NI recorded through it, and is otherwise a loss of cause
      `restart`.

- [ ] **Step 1: Write the three records.** No person's name appears in any of them.
- [ ] **Step 2: Check them.** Run `.venv/bin/python -m pytest -q -p no:cacheprovider tests/schema/test_guardrails.py`.
  Expected: PASS. No test reads these documents, so also run
  `grep -n "FINAL_REVIEW\|SUITE_RESULTS" docs/handoffs/2026-12-01-syncbox-bridges.md`, which must show both
  placeholders.
- [ ] **Step 3: Commit.** Message: `docs: part 2's bridges: the handoff, wl-works' pending block and wl-sync's handover`.
