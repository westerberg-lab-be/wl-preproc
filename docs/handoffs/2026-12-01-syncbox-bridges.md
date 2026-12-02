# Part 2, the bridges: a sync box restart no longer ends a session's timing

A sync box that restarts mid-session starts a new clock. Part 1 kept the two apart and made the session tier D. Part 2
places each later clock on session time and fills the box's downtime from the NI where it can.
- **Placing a clock:** by a recording device that ran through the restart (the NI, then Intan, then the eye tracker,
  then the behaviour camera), else by the task PC's coded moments. With neither, the clock stays
  `after_restart_unbridged`, and the reason is said.
- **The downtime:** filled from the NI's code words where its first file covers both ends and agrees with the box
  there. Otherwise it is a loss of cause `restart`, with a written why.
- **The tier:** a bridged session earns its tier. One whose box was down through a run, with no fill, is D.
- **Where it is written:** `SyncBoxSegment` columns and parts, `TimingProvenance.Bridge`, `core.Segment.box_clock`,
  the daily report's restart lines and the NWB file's timing notes.
- **A session with one clock changes in nothing.** No new column is set, no part row is written, and no device file
  is read to find that out.

- **Spec:** `docs/superpowers/specs/2026-12-01-syncbox-bridges-design.md` (`91ad65d`).
- **Plan:** `docs/superpowers/plans/2026-12-01-syncbox-bridges.md`, twelve tasks, rulings R1 to R22.
- **Branch:** `feat/syncbox-bridges`, cut from `spec/syncbox-bridges` (the spec and plan, ending at `91ad65d`), itself from main at `34d94ed`.
- **The ledger:** `.superpowers/sdd/2026-12-01-syncbox-bridges/progress.md`.

## What was built

By task, each with its commits.
- **Task 1, the placement core** (`3f790d9`, `badb0b6`). `timebase/bridges.py` places a later clock by a device's
  barcodes, in the order `nidq`, `intan`, `ohdpi`, `bcam`. It needs at least 2 pairs, rate exactly 1 and the largest
  residual within the limit (100 µs for the NI and Intan, one frame period for a camera, 50 ms for the task PC).
  Otherwise the reason is one of the module's fixed phrases.
- **Task 2, the task PC** (`b91be6b`, `945e336`). The task PC's coded moments place a clock through the rig's clock
  fit. One rule, `rigtiming.fit_with_changes`, drops the change rows when they break the fit.
- **Task 3, the session read** (`027ca48`, `d5ca94f`). `SyncBoxSession` carries the placed clocks, their downtimes
  and their fills. A barcode value on two placed clocks is refused.
- **Task 4, the fill** (`d59af48`, `69b90e0`). The NI's words strictly inside the downtime, guarded at each end by
  a count of words.
- **Task 5, reading a session's bridges** (`f7924cb`, `26d036c`, `647092d`). `bridged_session` and `place_clocks`
  read the devices, the rig's record and the NI's first file once per timing.
- **Task 6, the synthetic box** (`4628ac2`). `SessionRecipe.syncbox_later_restarts` (empty by default, so every
  profile is byte-identical), and what each device records through a restart.
- **Task 7, the doors** (`fadcbe6`). Session time, its codes and its decode carry every bridged clock.
- **Task 8, the tables** (`84f31e4`). The roles `bridged_by_device` and `bridged_by_task_pc`; the columns
  `box_clock`, `bridge_through`, `bridge_offset_s`, `bridge_pairs`, `bridge_residual_ms_rms` and
  `bridge_residual_ms_max` on `SyncBoxSegment`; its parts `Fill` and, in `Loss`, `why`; and `core.Segment.box_clock`.
- **Task 9, the tier and the provenance** (`876f361`, `4536e5b`, `068b2ec`). The timing check reads the bridged
  session's losses; the decode is the clock's, in groups; `TimingProvenance.Bridge` holds one row per later clock.
- **Task 10, the report** (`8d82454`, `d4b9765`). Each later clock's line says which bridge placed it and how well,
  or why none did, and its downtime on the clock's first segment.
- **Task 11, the NWB notes** (`ff4215f`). The timing notes name each bridged clock, its precision and its downtime.
- **Task 12, the records** (`70b6674`): this handoff, a block in `docs/pending-wl-works-amendments.md` and a
  section in `HANDOVER-wl-sync.md`.

## Rulings and choices

In the order made, each with what it costs if wrong. Copied from the ledger: every line that holds "Ruling", the
pre-flight ones first.

- Pre-flight: Ruling (P1, T3 vs T8): Task 3 widens schema/timebase.py's _SEGMENT_ROLE_ENUM with the two bridged roles alongside SEGMENT_ROLES, so test_the_tables_role_values_are_the_segments_roles stands at every commit — carry to Task 3 (and Task 8 does not repeat it) — cost: none.
- Pre-flight: Ruling (P2): Task 7 migrates test_syncbox_restart.py:66 test_the_sync_box_counts_as_matched_only_the_barcodes_session_time_holds to the bridged count — carry to Task 7 — cost: none.
- Pre-flight: Ruling (P3, R2 vs spec §5.2 "each Intan recording"): R2 stands — a device is a system whose recordings pool one rate, as SystemTimebase fits it today; the spec's phrase was loose — cost if wrong: an Intan system with recordings that disagree places by their pooled line.
- Pre-flight: Ruling (P4, R4 vs spec §5.4 "session time's clock's codes alone"): R4 stands — the rig clock is fitted on session time's and device-placed clocks, §5.2's chaining applied; a task-PC-placed clock never joins — cost if wrong: a device-placed clock's µs error enters a ms fit (negligible).
- Pre-flight: Ruling (P5, R6 vs spec §5.6): R6 stands — a downtime runs from the earlier placed clock's last record to the later clock's first; the spec's "session time's clock's last record" was written for one restart — cost: none.
- Pre-flight: Ruling (P6, T1 algorithm vs R5): a clock numbered before `timed` (a first segment with no barcode) is not placed in this piece: it gets bridge none with a new reason BEFORE_SESSION_TIME and keeps today's role — carry to Task 1 (and Task 9's tests) — cost if wrong: such a session loses its earliest clock's codes, as today.
- Pre-flight: Ruling (P7): Task 5's MontageSpec is built by keyword — carry to Task 5 — cost: none.
- Pre-flight: Ruling (P8): Task 5's "ruling R16" names clock.py's existing per-file NI cache (`_ni_barcodes`), not this plan's R16 (CHOICE_RULES); its "less 999_999 and 1_000_009" is replaced by: the reference equals truth.barcodes less each process's first barcode, as the fixture gives them (computed, not literal) — carry to Task 5 — cost: none.
- Pre-flight: Ruling (P9): Task 5 converts _ni_barcodes' (value, seconds) to Barcode(value, start_us=round(seconds * 1e6)) on the NI file's own clock — carry to Task 5 — cost: none.
- Pre-flight: Ruling (P10): Task 7's "no other caller" grep is wrong; clock.py:175, schema/timebase.py:1092 and :1357 are callers too, each migrated or shown to need the part-1 view (clock.py:175 is the choice, which keeps the part-1 view per the spec's §5.5 call) — carry to Task 7 — cost: none.
- Pre-flight: Ruling (P11): bridged_session is Task 5's (plan :452), wherever Tasks 8 and 9 say Task 7's — carry to Tasks 8, 9 — cost: none.
- Pre-flight: Ruling (P12, T11): bridge_notes writes a line for every TimingProvenance.Bridge row, placed (bridge, through, precision) or not (its reason), and says "no downtime" where the downtime is null — carry to Task 11 — cost: one more sentence shape.
- Pre-flight: Ruling (P13, T2): the lost-RUN_START test must build the case so the misjoined pair misses by more than RIG_CLOCK_LIMIT_S (a run 2 starting seconds after run 1's end) and assert NO_DEVICE_MISSES; listing test_rigtiming.py with no edit is harmless — carry to Task 2 — cost: none.
- Pre-flight: Ruling (P14): Task 6 scans "spikeglx", not "nidq"; Task 12 raises the amendments' outstanding count by one; Task 5 passes RigRuns.runs to task_pc_pairs — carry to Tasks 5, 6, 12 — cost: none.
- Task 1: Ruling: the two guard minors join the fix round (place_in_order raises on a task-PC reason outside the four NO_DEVICE_* constants, and on `timed` in `clocks`) — contract enforced where it is stated — cost: two lines; the Fill edge test stays deferred.
- Task 1: Ruling: the ⚠️ items carry to Task 5's dispatch and review (place_clocks passes devices in NI, Intan, ohdpi, bcam order with limits 100 µs / 100 µs / 1/fs / 1/fs, clocks ascending without timed) — cost: none.
- Task 2: Ruling (re-grade by effect): Minors 1+2 join a fix round — when the change rows break the reference fit (today's fallback drops them), they are also left out of the later clock's pairs, so a session with off change instants is not refused a placement that runs and controls give; via one shared helper rigtiming.fit_with_changes(pairs, changed) -> (RigClock | str, dropped: bool) used by time_records and task_pc_pairs — cost: one small round.
- Task 2: Ruling: the ⚠️ carries to Task 5 (bridged_session passes every clock's decoded stream to task_pc_pairs, clocks before session time and unplaced ones included, so R5's counts hold) — cost: none.
- Task 3: Ruling: R6 is read as consecutive PLACED clocks (as Task 1's R11 previous_end already does); the implementer's reading is reversed — cost: none.
- Task 3: Ruling (re-grade by effect): Minor 1 (a barcode value on two placed clocks raises — a repeat would silently misplace every system) and Minor 2 (codes() and decoded() use one set of fills: a Fill whose clock has no downtime raises) join the fix round, with Minor 3's stale docstring — cost: three small checks.
- Task 3: Ruling: the ⚠️ items carry to Task 5 (Fills only for downtimes' clocks) and Task 8 (the Loss insert names `why`) — cost: none.
- Task 4: Ruling: a side whose box window [start-1 s, start] (or [stop, stop+1 s]) holds no word passes only if the NI also holds no word in that same 1 s window; otherwise the fill is refused as FILL_ENDS_DISAGREE (an existing reason, or the brief's equivalent) — why: both silent leaves nothing to disagree about or cut; box silent and NI not is a disagreement — cost if wrong: a downtime next to an idle second the NI saw a stray word in is a loss rather than filled.
- Task 4: Ruling: the implementer's reading stands — a silent box side checks the NI out to the 0.5 ms edge ([start-1 s, start+0.5 ms], [stop-0.5 ms, stop+1 s]), so no NI word near a silent end is neither filled nor checked — cost: none.
- Task 5: Ruling: the task-PC test's recipe (six runs, restart at 10 s) stands — the briefed one gives session time's clock three instants over 3 s, a +1,352 ppm fit past RIG_CLOCK_DRIFT_LIMIT_PPM on 3 of 8 seeds: refusing it is the design working — cost: none.
- Task 5: Ruling: concern 3 breaks Review Focus 3 (a device whose files cannot be read is left out with a WARNING and no stage errors) — an NI first file whose code words raise is caught like an unreadable one; and concern 2 — an unreadable NI first file is recorded as FILL_NO_NI (no NI record to fill from), keeping FILL_NO_LINE for a readable file that shares no barcode — both fixed before review — cost: one small round.
- Task 5: Ruling (re-grade by effect): Minor 2 (no test of the Intan or eye-tracker paths: their order and Intan's 100 µs limit; a swap to a frame-period limit or a reordered _DEVICE_SYSTEMS passes every test) and Minor 1 (the no-rate WARNING says "shares no barcode") join a fix round — the order and limits bind (spec §5.2-5.3) — cost: two synthetic sessions and a text branch.
- Task 7: Ruling: carry to Task 9 — TimingProvenance decodes via Clock.decoded (groups), its agreement check runs over own_codes excluding Fill.holds (R10), and the timing check reads the placed view's losses — cost: none.
- Task 7: Ruling: the ⚠️ TimingProvenance items carry to Task 9 (agreement over own_codes vs the NI outside fills, R10; decode errors via decoded(), R9; Intan strobe witness count excludes fill words; timing check on the placed view's losses); Minors 1-3 (stale comments: timebase.py:556-559, :1186-1191, :1364-1369 _box_cross_check reason; core.py:755-757; eye.py:548-553; clock.py:411) carry to the task that rewrites each site — core.py:755 to Task 8, the rest to Task 9 — cost: none.
- Task 8: Ruling: a session with no session time (timed None) keeps every bridge column null, its barcode-holding later segments `after_restart_unbridged` with no `bridge_through` — nothing is tried there (bridged_session returns first), and a phrase for it would change a one-clock session — cost if wrong: such a rare session's later segments carry no written why; the handoff says so.
- Task 8: Ruling: Minor 2 (Loss.why insert untested) carries to Task 9's end-to-end unfilled-downtime case (assert its restart Loss's why is a FILL_* phrase); Minor 1 (the restart loss prints "None code words lost") and the "wait for a bridge" line carry to Task 10 — cost: none.
- Task 9: Ruling (concern 1, my addendum withdrawn): the Intan strobe witness compares its edge count with the session's whole code stream, fills included (`len(clock.codes())`, as the brief said) — Intan records through the downtime, and it is independent of the box and the NI alike, so the stream it witnesses is the one decoded; counting the box's own words would demote every filled session with Intan — cost: none. Add a test pinning it (an Intan through a filled downtime is a witness).
- Task 9: Ruling (concerns 2-4): the task-PC case's restart at 7.0 s (3 pairs, 4.85 ms) stands; no_ni is D for two reasons (trial count and the overlap), tested on the generated runs; the agreement's two halves are equivalent under test by construction — cost: none.
- Task 9: Ruling (re-grade by effect): Minors 1 (task_pc at 7.0 s places on 11 of 12 seeds — move it to Task 5's recipe, six 3 s runs, restart at 10.0 s, montage 0-18 s, which placed on all 8 seeds and still overlaps a run, D) and 2 (assert the camera case's reason: own_codes() equals the truth's code words) join a fix round — they pin the very cases that prove the timing check — cost: one small round.
- Task 10: Ruling (re-grade by effect, and the missing RED): a pure _bridge_clause test in tests/cli/test_report.py joins a fix round, asserting exact text for intan, ohdpi, the numbers' format and order, a null-why restart loss and a null bridge_through, plus the twice clock's second line has no "its downtime"; each shown to fail under its mutation — cost: one small round.

Two further points, decided in the build and recorded here.
- **A session with no session time** (Task 8's ruling above): every bridge column is null, and its later segments
  that hold a barcode are `after_restart_unbridged` with no `bridge_through`. Nothing is tried there, since
  `bridged_session` returns first. Those segments carry no written why.
- **Cost for the scaling budget:** every multi-clock session decodes the first NI file's code words once per timing,
  even with no fill. A one-clock session reads nothing. `nidq_codes` is not cached.

- Task 12: Ruling: the handoff's "from main at 91ad65d" is corrected when the handoff is filled (the branch was cut from spec/syncbox-bridges, itself from main at 34d94ed; spec and plan end at 91ad65d) — cost: none.
- Final: Ruling: fix wave = I1 (catch yaml.YAMLError too in _scanned — or Exception with the WARNING — plus a broken-sidecar test beside test_an_unreadable_device_is_skipped_and_the_next_places_it) + M2 (stored phrases made true: FILL_NO_NI "no readable NI recording", FILL_NO_LINE "the NI's first file has no line on session time", their tests and any quoted text in the records) + M3 (report.py:1856: a placed segment with no barcode gets its role's bridge clause, not "nothing in it is timed") + M4 (Loss comments: a restart loss's before_us is the earlier clock's tick, tick_us/after_us the later's; header and loss_number name restart losses) + M5 (assert no Bridge row above 255) + Task 11's _BRIDGE_SOURCES shared as one constant — why: I1 is the plan's own Review Focus; M2 and M3 are published text; the rest are cheap — cost if wrong: one wave.
- Final: Ruling: the reviewer's declined-to-judge items stand (device precision excludes extrapolation per spec §5.3; header-less logs per part 1; a refused-then-refitted spanning recording; CHOICE_RULES digest change by R16; fill from the NI's first file only, in the handoff's Still open; SyncBoxSegment.make decodes the NI in its transaction, spec §5.5; a repeated barcode raises per Task 3's ruling; handoff header fixed at fill) — cost: none new.
- Final: Ruling: _ni_recordings is widened in the same wave (it catches only ValueError/OSError; an NI reader's other exceptions would escape every stage — the same class as I1, Review Focus 3) — cost: one line and a test.
- Final: Ruling: the handoff's deferred line on the duplicated _BRIDGE_SOURCES stays as the ledger's verbatim copy, and the handoff's final-review section says it was fixed in daac267 — cost: none.
- Final: Ruling: the identities guard (tests/test_identities.py) caught add1c61's pure report test writing the reserved subject zz000001 by hand; fixed by the subject "pico" — test-only — test_identities + test_report 38 each — cost: none.
- Final: Ruling: the two 3.13-only failures (tests/ingest/test_land_without.py, STALLED expected, INCOMPLETE got) are a pre-existing flaw — LATER = now + 3 h is fixed at import, and the 3.13 run took 3:53, so by the time the test ran "later" was past; the file passes 13/13 on both interpreters run alone; untouched by this branch — cost if wrong: none to this branch; filed as a minor.

### The requester's choices

- **2026-11-29, both bridges are built now:** the device first, the task PC second, today's coded instants only.
- **2026-11-29, the tier:** a bridged session gets its earned tier, uncapped.
- **2026-12-01, the approach:** extend the session's barcode reference, not make the NI the clock.
- **2026-12-01, the downtime:** filled from a device that recorded the code lines through it, the NI. Otherwise it is
  a loss like a gap.
- **2026-12-01, execution:** subagent-driven.

## The whole-branch review

Opus, over `34d94ed..70b6674`: ready with fixes, 0 Critical, 1 Important, 4 Minor.
- **What it found sound:**
  - the design is carried through across the tasks;
  - a session with no restart is value-identical;
  - every consumer reads the view the spec assigns it;
  - the tier inputs match the rulings;
  - a device recording placed through a later clock says its precision;
  - every ruling holds.
- **Important:** a malformed camera sidecar raised yaml's `ScannerError` through `_scanned`, out of `bridged_session` and
  `session_reference`. One bad camera file would then have stopped every stage of a restart session, against the
  plan's Review Focus 3.
- **The fix wave** (`70b6674..8fe4bab`, re-reviewed clean):
  - `_scanned` and `_ni_recordings` catch any reader's failure, leave that file out, and say so in a WARNING;
  - `FILL_NO_NI` reads "no readable NI recording" and `FILL_NO_LINE` reads "the NI's first file has no line on
    session time", so each is true of every case it covers;
  - a placed segment that logged no barcode gets its bridge clause in the report;
  - the `Loss` comments name restart losses and say which clock each tick is on;
  - no `Bridge` row is written above 255;
  - one shared `BRIDGE_SOURCES` words both the report and the NWB notes. This fixes Task 11's deferred duplicate.
- **The full suite then found one more** (below), fixed in `08cab63`.

## Deferred minors

- Task 1: minor (deferred): Fill.holds not tested at its edge (a < to <= mutation would survive).
- Task 2: minor (deferred): test_bridges imports private _control/_change from test_rigtiming; module docstring stale; 14 function-level imports could move up; positions-as-floats comment.
- Task 4: minor (deferred): a silent side's outer 1 s bound can refuse a burst straddling it (refusal only, never a wrong fill); an empty Fill is built to borrow holds (indirect); O(N) scans of ni_codes per downtime (bisect would do); an NI word earlier in the window than the box's first is unchecked (R8 as written; R10's agreement over the box's own words catches it).
- Task 5: minor (deferred): every multi-clock session decodes the first NI file's whole word stream once per timing even with no fill (uncached nidq_codes; note for the scaling budget); _task_pc reads rig records eagerly even when devices place every clock; the report's "so file positions hold" sentence is stale (code correct via first_codes).
- Task 6: minor (deferred): no case runs syncbox_stop_s or syncbox_roll with later restarts present (refused only through the first-restart rule); ohdpi/bcam tests do not assert the down window's barcodes are absent; the refusal text "second segment" became "next segment".
- Task 7: minor (deferred): two pure tests log the manifest WARNING (a one-line manifest would silence it); pynwb's pre-existing "missing NWB version" warning in tests/nwb/test_helpers.py.
- Task 8: minor (deferred): test_guardrails.py run ahead of tests/schema/test_daemon.py and test_ephys.py makes two of their tests fail (state leaks out of the guardrail scan); pre-existing, unseen in alphabetical order — check at the full suite.
- Task 8: minor (deferred): rows of different shapes (only barcode-branch Segment rows carry box_clock; safe while each system's scans use one branch; DataJoint refuses a mix loudly); Loss.path comment still "W for a gap".
- Task 9: minor (deferred): _bridge_rows' skip above MAX_CLOCK untested for Bridge; make calls bridged_session twice (cached); no_ni's stored D does not isolate the timing check (task_pc covers it).
- Task 9: minor (deferred): the task_pc overlap assert `[4]` holds at the fixture's seed only (seeds 3, 6, 11 also touch run 5).
- Task 10: minor (deferred): no fixture has a placed clock with more than one segment, so "no downtime clause on a non-first segment" is pinned only by the segment_index key and the data (Fill/Loss rows on first segments).
- Task 11: minor (deferred): _BRIDGE_SOURCES duplicated in nwb/timebase.py and cli/report.py (notes and report could drift; share one constant); gather.py:150 indexes files[...] directly (bare KeyError if a first_segment had no row; same transaction writes both).

- Final: minor (deferred): Task 5's eager decode of the whole first NI file in every multi-clock session, inside SyncBoxSegment.make's transaction (make it lazy when the scaling budget is next touched).
- Final: minor (deferred): the two catch-all WARNINGs (bridges.py:567, :594) print str(error) only — add the exception's type or exc_info for a production log; _manifest_subject still catches a named tuple (OSError, ValueError, YAMLError), unverified against every manifest parser error.
- Final: minor (deferred): tests/ingest/test_land_without.py's LATER is computed at import (now + 3 h), so a suite run past 3 h fails two of its tests; compute it per test.

## Suite

At `8fe4bab`, with every reference set (NSLR, BMD and Boost, Andersson, the OpenIris recording), run one interpreter
after the other:
- **Python 3.11:** 1 failed, 3906 passed, 2 skipped, 1 deselected, 1 xfailed, in 1:37:35.
- **Python 3.13:** 3 failed, 3904 passed, 3 skipped, 1 xfailed, in 3:53:55.

The failures:
- **On both, `tests/test_identities.py::test_no_test_writes_a_reserved_identity_by_hand`.** The fix wave's pure report
  test wrote the reserved subject `zz000001` by hand. Fixed in `08cab63`, test-only: `test_identities` and
  `test_report` gave 38 passed on each interpreter.
- **On 3.13 only, two tests of `tests/ingest/test_land_without.py`, which this branch does not touch.** Their `LATER`
  is fixed at import as now plus 3 h, and this 3.13 run took almost four hours, so "later" had passed by the time they
  ran. The file passes 13 of 13 on both interpreters run alone. It is filed as a deferred minor.

The skips:
- **3.11:** U'n'Eye (numba cannot load OpenMP here) and the `.bhv2` sample (`WLPP_BHV2_SAMPLE` unset).
- **3.13:** two Kilosort tests (not installed in the 3.13 venv) and the `.bhv2` sample.

## Deploy

- **No schema file changes.** `wlpp schemas export --out docs/schemas` gives no diff.
- **The database is rebuilt, never migrated.** The new columns, parts and enum values need no `ALTER`.
- **A file built before this merge** keeps its old timing notes. Rebuilding a session whose box restarted adds the
  bridge lines.
- **`wl.yaml`:** no line changes here, since no dependency or deployment changes. Its `status`, and
  `docs/CHECKPOINT.md`, move at the merge.

## Still open

- XC-391's timed event log adds task-PC pairs when wl-xcon writes it (build C7).
- A restart of the NI or Intan is part 3c.
- A fill from an NI file other than the first.

## Told to

At the merge:
- **wl-sync:** the section "wl-preproc, 2026-12-01: part 2, the bridges, built" of `HANDOVER-wl-sync.md`. Nothing is
  asked.
- **wl.works:** the block "part 2's bridges" of `docs/pending-wl-works-amendments.md`. Nothing is asked of its schemas.
