# The NWB reader and its frozen files: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** wl-xeval can read our canonical NWB files through a published reader. Every layout ever written stays
readable, and wl-xeval gets frozen layout-1 files to test against (its asks P1 and P2).

**Architecture:**
- The writer stamps each file with a layout number and its own identity record, and gives task events their code,
  their trial and their stream position.
- A DB-free, pynwb-free reader dispatches on that number to a frozen branch per layout.
- A declaration (`docs/fixtures/nwb/layout-1.json`) and four guard tests keep the writer, the reader and the frozen
  files in step.
- The frozen files are built through the real ingest and daemon from wl-xcon's own session folders, grafted into
  synthetic sync-box recordings, and from one synthetic two-montage session.

**Tech Stack:** Python 3.11 and 3.13, h5py, NumPy, pynwb (writer only), DataJoint 2.3 on MySQL testcontainers
(build tests), `wl_xpreproc.synth`.

**Spec:** `docs/superpowers/specs/2026-12-08-nwb-reader-design.md` (approved 2026-12-08). Section numbers below (§)
are the spec's.

## Global Constraints

- The reader module and its branches import only the standard library, `numpy` and `h5py`. Never DataJoint,
  spikeinterface, numba, pynwb, hdmf or pandas, and nothing from `wl_xpreproc` that imports them (§3).
- No new dependency (§9).
- A layout number describes the whole file as the builder writes it. Any change to what the builder writes,
  including a change of meaning (unit, clock, frame, missing value), is a new number (§4, §6).
- The layout-1 branch is frozen once `docs/fixtures/nwb/v1/` is committed. A later layout adds `v2.py`, never edits
  `v1.py` (§5.2).
- The frozen files are never edited once published (§7). `docs/fixtures/nwb/v1/` is under about 25 MB in plain git.
- The graft never changes a byte of wl-xcon's record (§7).
- Floats from the files are compared to a tolerance, never as text (`docs/learnings.md`).
- Tests: `WT=/Users/jakewesterberg/.cache/wl-preproc-scratch/wt-reader; cd $WT && PYTHONPATH=$WT TC_MAX_TRIES=600
  /Users/jakewesterberg/GitHub/wl-xpreproc/.venv/bin/python -m pytest <files> -q`. Targeted tests per task. The full
  suite runs once, at the end, on both interpreters with every reference set (memory: full suite once per branch).
- Every task's covering tests include `tests/schema/test_guardrails.py` and `tests/test_cli_guardrails.py`.
- Each commit message ends with the session's two attribution lines.

## Review Focus

1. **A 12-hour session.** `read_session` must read no sample of a pupil or gaze series, so opening costs tables
   only. Pinned by Task 4's `test_read_session_reads_no_samples`.
2. **A file with no eye data or no rig record** (an ephys-only session, or one wl-xcon did not run). The reader
   returns `None` for those parts, never raises. Pinned by Task 4's `test_a_file_without_eye_or_rig_record`.
3. **An empty detection table.** Its `label` column is stored as float64 when empty (`columns.py:31-32`). The
   reader returns an empty `str` array. Pinned by Task 4's `test_an_empty_detection_table_reads_as_text`.
4. **A file built before layout 1.** Refused with `LayoutUnknown`, naming the file's `/identifier`, not a KeyError.
   Pinned by Task 4's `test_an_unstamped_file_is_refused_by_name`.
5. **A burst of words at one instant at a trial's edge.** `in_trial` follows the stream, never time. Pinned by Task
   2's `test_in_trial_follows_the_stream_through_a_burst`.

---

### Task 1: The layout number and the file's identity record

**Files:**
- Create: `wl_xpreproc/nwb/layout.py`, `wl_xpreproc/nwb/identity.py`
- Modify: `wl_xpreproc/nwb/build.py` (`build`), `wl_xpreproc/nwb/describe.py` (use the passed `built_at`, as now)
- Test: `tests/nwb/test_identity.py` (DB-free), `tests/schema/test_nwb_identity.py` (one end-to-end build)

**Interfaces:**
- Produces:
  - `layout.LAYOUT: int = 1`. Imports nothing.
  - `layout.IDENTITY_PATH = "/processing/wl_xpreproc/file_identity"`.
  - `identity.identity_row(data: Gathered, built_at: datetime.datetime, commit: str | None) -> dict`, with keys in
    this order: `layout, identifier, subject, session_id, session_datetime, rig, montage_id, role, activation_id,
    supersedes_activation_id, demo, built_at, pipeline_commit`. `session_datetime` and `built_at` are ISO strings,
    UTC. `supersedes_activation_id` is -1 for none. `demo` is the description's `demo` as compact JSON
    (`sort_keys=True`), `''` for none. `pipeline_commit` is `''` for none.
  - `identity.add_file_identity(nwb: NWBFile, row: dict) -> None`, which writes a one-row `DynamicTable`
    `file_identity` into processing module `wl_xpreproc`, columns in the row's key order, through
    `columns.column`.

- [ ] **Step 1: Write the failing tests.**
  - `tests/nwb/test_identity.py::test_identity_row_carries_every_field` builds a `Gathered` stand-in with
    `supersedes_activation_id=None`, `demo=None`, `rig=None` and asserts
    `row["supersedes_activation_id"] == -1`, `row["demo"] == ""`, `row["rig"] == ""`, `row["layout"] == 1`, and
    `list(row) == [...the order above...]`. A second case with
    `demo={"gaze": "simulated", "noise_deg": 0.5, "stand_in_housings": []}` asserts that
    `json.loads(row["demo"])` equals it.
  - `tests/schema/test_nwb_identity.py::test_a_built_file_carries_its_identity` builds a session the way
    `tests/schema/test_nwb_trials.py` does (`_session`, `run_once`, `_position_each_probe`, `_canonical`), then
    opens the file with h5py. It asserts:
    - `/processing/wl_xpreproc/file_identity/layout[0] == 1`;
    - `activation_id` and `montage_id` equal the activation key's;
    - `session_datetime` parses to the key's `session_datetime` as UTC;
    - `result.status == "written"`;
    - `built_at` equals `result.description["built_at"]` as an ISO string.
- [ ] **Step 2: Run them.** Expected: both FAIL, on the import of `wl_xpreproc.nwb.identity` and on the missing
  path.
- [ ] **Step 3: Implement.**
  - In `build()`, `built_at` is taken before `write_atomically` and used both in the record and in `describe`.
  - The identity record is added after `add_task_events`.
  - The commit is `describe._commit()`.
  - The sources: `data.session` (`identifier`, `session_id`, `rig`, `montage_id`, `activation_id`, `role`,
    `supersedes_activation_id`, `session_datetime`), the subject id, and the `demo` value `describe` writes.
    `identity_row` reads them the way `describe()` reads them (`describe.py:96-179`).
- [ ] **Step 4: Run them.** Expected: PASS. Also run `tests/nwb/test_describe.py`, `tests/schema/test_nwb_trials.py`
  and both guardrail files. Expected: PASS (`nwbinspector` finds nothing critical in the new table).
- [ ] **Step 5: Commit.** `feat(nwb): layout 1 stamps the file with its number and its identity`

### Task 2: Task events carry their code, their trial and their place in the stream

**Files:**
- Create: `wl_xpreproc/nwb/event_rows.py` (DB-free)
- Modify: `wl_xpreproc/nwb/gather.py` (`_events`, its call at `:1073`), `wl_xpreproc/nwb/intervals.py`
  (`add_task_events`)
- Test: `tests/nwb/test_event_rows.py`, plus one assertion in `tests/schema/test_nwb_identity.py`

**Interfaces:**
- Consumes: the decoded stream, `session_clock.decoded()` (`gather.py:1042`), the same stream `schema/events.py`
  populates `Event` from.
- Produces: `event_rows.stream_rows(decoded: list[DecodedEvent], bounds: list[tuple[float, float]]) -> list[dict]`.
  Each row has `time_s, event_type, code, trial_id, block_id, condition, in_trial, stream_index`.
  - `event_type`: exactly as `schema/events.py` names it (a `Marker` name, else `CODE_{n}`; an escape's name for a
    payload).
  - `code`: the `SimpleEvent`'s code, or the payload's `escape.value`.
  - `trial_id`, `block_id`, `condition`: as `schema/events.py` reads them from the payload words (`_u32` for
    `TRIAL_NUMBER` and `CONDITION`), else None.
  - `in_trial`: see the algorithm below.
  - `stream_index`: the position among the stream's non-error events, counted from 0 over the whole session.
  - Rows outside every bound are dropped after numbering.

**The algorithm for `in_trial`**, which the tests determine but which is written here so no one guesses. Walk the
stream in order, holding the open trial's span:
1. A `TRIAL_START` opens a span.
2. The first `TRIAL_NUMBER` inside the span names it.
3. The span's `TRIAL_END` closes it. The `TRIAL_END` and the `TRIAL_START` are both in the trial.
4. A `TRIAL_START` arriving while a span is open closes the old span first, as `assemble` does.
5. Every event in a named span gets that number. Events in an unnamed span, and events outside every span, get -1.
6. `in_trial` is assigned when the span closes, since the number arrives after `TRIAL_START`.

- [ ] **Step 1: Write the failing tests** in `tests/nwb/test_event_rows.py`. Build the decoded lists from
  `contracts.events` types, and assert:
  - `test_payload_rows_carry_their_escapes_code`: a `TRIAL_NUMBER` row's `code == Escape.TRIAL_NUMBER.value`, and
    its `trial_id` is the payload's number.
  - `test_task_event_codes_keep_their_name_and_gain_their_number`: code 257 gives `event_type == "CODE_257"` and
    `code == 257`.
  - `test_in_trial_follows_the_stream_through_a_burst`: TRIAL_END(7), TRIAL_START, TRIAL_NUMBER(8) and a marker
    all at one instant, then TRIAL_END. The first TRIAL_END gives 7. The rest give 8.
  - `test_an_unnamed_trial_and_the_gaps_are_minus_one`: a span with no `TRIAL_NUMBER`, and an event between spans,
    give -1.
  - `test_stream_index_counts_the_session_not_the_file`: with bounds keeping only the second run, the first kept
    row's `stream_index` equals the number of events before it in the whole stream. A `DecodeError` in the stream
    is not counted.
- [ ] **Step 2: Run them.** Expected: FAIL on the missing module.
- [ ] **Step 3: Implement `stream_rows`.** Then make `gather._events(run_rows, session_key)` become
  `_events(run_rows, session_clock)`, returning `stream_rows(session_clock.decoded(), bounds)`.
  - Rows now come from the decoded stream, not from `Event`. `Event`'s key, (type, time), merged identical pairs,
    and its times are stored, not full doubles.
  - Write a comment saying so, citing the spec's §4.
  - `add_task_events` sorts by `(time_s, stream_index)` and adds `code`, `in_trial` and `stream_index`, with
    descriptions saying what §4 says.
  - The `trial_id` description is unchanged.
- [ ] **Step 4: Run.** Add to `test_a_built_file_carries_its_identity`: the file's `task_events` has `code`,
  `in_trial` and `stream_index`; `stream_index` is strictly increasing within each equal `start_time`; and every
  `TRIAL_NUMBER` row's `in_trial == trial_id`. Run that test, `tests/nwb/test_event_rows.py`,
  `tests/nwb/test_gather.py`, `tests/schema/test_nwb_trials.py`, every `tests/schema/test_nwb_*.py` that reads
  `task_events` (`grep -l task_events tests`), and the guardrail files. Expected: PASS.
- [ ] **Step 5: Commit.** `feat(nwb): task events carry their code, their trial and their place in the stream`

### Task 3: The layout-1 declaration, and the writer held to it (guard test 1)

**Files:**
- Create: `docs/fixtures/nwb/layout-1.json`, `wl_xpreproc/nwb/read_layouts/__init__.py` (empty docstring),
  `wl_xpreproc/nwb/read_layouts/declared.py`
- Test: `tests/nwb/test_declared.py` (DB-free, on small h5py files the test writes), `tests/schema/test_nwb_layout.py`
  (built files)

**Interfaces:**
- Produces:
  - `declared.load(layout: int) -> dict`, which reads `docs/fixtures/nwb/layout-{n}.json` relative to the
    repository root.
  - `declared.findings(path: Path, declaration: dict) -> list[str]`, imports h5py and the standard library only.
    It returns one line per departure, each naming the path, and `[]` for a conforming file.

**The declaration's shape.** Top-level keys:
- `layout`;
- `objects`, mapping each HDF5 path or path pattern to:
  - `kind`: `table` or `series`;
  - `covered`: bool;
  - `when`: an English sentence for an object written only sometimes (for example "only when the session has blocks";
    "only when the eye is calibrated"). Absent means always.
  - `required` and `optional`: maps from a column name or name pattern to `{"kind": K, "means": "<unit, clock or
    frame, missing value>"}`. K is one of `float`, `int`, `str`, `json`, `bool`, `number`, `float[2]`, `float[3]`.
  - For a series: `shape`, `dtype`, `unit`, `means`.

Patterns use `{detector}`, `{trace}`, `{eye}`, `{key}`, `{system}`, `{serial}` and `{n}`. Written from `nwb/*.py`
(each writer's `column(...)` calls and object names) for everything the builder writes. NWB's own required
objects (`/general/...`, `/specifications`, `/file_create_date`) are listed with `covered: false` and kind `nwb`,
checked for presence only.

`findings` checks:
- every object the file holds is declared;
- each declared table's required columns are present;
- no column is undeclared;
- each column's kind matches. `number` admits int or float. An empty column admits float64 for any kind, per
  `columns.py:31-32`.

- [ ] **Step 1: Write the failing tests.**
  - `tests/nwb/test_declared.py`, with a tiny declaration and files written with h5py:
    - `test_a_conforming_file_has_no_findings`;
    - `test_an_undeclared_column_is_named`: `"/intervals/x: column 'extra' is not declared"`;
    - `test_a_missing_required_column_is_named`;
    - `test_a_wrong_kind_is_named`: a str column declared int;
    - `test_an_undeclared_object_is_named`;
    - `test_an_empty_column_may_be_float64`.
  - `tests/schema/test_nwb_layout.py::test_every_built_file_matches_layout_1`, parametrized over three built
    sessions: one with sync box, probes and two montages (both files); one with eye data (`EYE_RECIPE`); and one with
    a full rig record. For the rig record use `test_nwb_rig_fields.py`'s richest recipe. It asserts
    `findings(path, load(1)) == []`.
- [ ] **Step 2: Run them.** Expected: FAIL on the missing module.
- [ ] **Step 3: Implement** `declared.py`, then write `layout-1.json` until the built files have no findings.
  - A finding that shows the declaration wrong is fixed in the declaration.
  - A finding that shows the writer writing something §4 does not describe stops the task. Record a ruling in the
    ledger, since it may change layout 1.
- [ ] **Step 4: Run** both files and the guardrail files. Expected: PASS. Then make one mutation by hand: rename a
  column in `intervals.add_blocks`. `test_every_built_file_matches_layout_1` fails, naming it. Restore it. (Memory:
  plan mutation anchors per task tree; a restored same-length mutation needs its `.pyc` cleared.)
- [ ] **Step 5: Commit.** `feat(nwb): layout 1 declared, and every built file held to it`

### Task 4: The reader, layout 1's branch, and the reader held to the declaration (guard test 3)

**Files:**
- Create: `wl_xpreproc/nwb/read.py`, `wl_xpreproc/nwb/read_layouts/v1.py`
- Test: `tests/nwb/test_read.py` (DB-free except one module fixture of built files), `tests/nwb/test_read_import.py`

**Interfaces:**
- Consumes: `layout.LAYOUT`, `layout.IDENTITY_PATH`, `declared.load`.
- Produces, in `read.py`:
  - **Exceptions**, each message naming the file's `/identifier` (or its path when there is none) and the part:
    `class ReadRefused(Exception)`; `class LayoutUnknown(ReadRefused)`; `class PartMissing(ReadRefused)`;
    `class ColumnUnknown(ReadRefused)`; `class KindWrong(ReadRefused)`.
  - `@dataclass(frozen=True) FileIdentity`, whose fields are the identity row's keys:
    - `session_datetime` and `built_at` as `datetime` (UTC);
    - `supersedes_activation_id: int | None`, with -1 read as None;
    - `demo: dict | None`;
    - `rig: str | None`;
    - plus `session_start_time: datetime` and `subject_details: dict[str, str]` (`/general/subject`'s datasets).
  - `@dataclass(frozen=True) NwbSession`. Its fields:
    - `layout: int`, `identity: FileIdentity`;
    - `runs`, `trials`, `task_events: Table`;
    - `blocks`, `conditions`, `controls`, `parameter_changes`, `stimuli`, `stimulus_objects: Table | None`;
    - `detections: dict[tuple[str, str], Table]`, `sources: dict[str, Table]`, `agreement: Table | None`;
    - `validity: dict[str, Table]`;
    - `series: dict[str, SeriesInfo]`.

    `Table = dict[str, numpy.ndarray]`, in file column order, with text columns as `str` (`numpy.dtypes.StrDType`).
    Columns declared `number` come back float64.
  - `@dataclass(frozen=True) SeriesInfo`: `name: str`, `columns: tuple[str, ...]`, `units: tuple[str, ...]`,
    `n_samples: int`.
  - `@dataclass(frozen=True) Series`: `name`, `times: ndarray`, `values: ndarray`, `columns`, `units`.
    `pupil_{eye}`'s `units` are `("pixels",) * 4 + ("degrees",)`.
  - `layout_of(path: Path) -> int`
  - `read_identity(path: Path) -> FileIdentity`
  - `read_session(path: Path) -> NwbSession`
  - `read_series(path: Path, name: str, start_s: float | None = None, stop_s: float | None = None) -> Series`
- `v1.py` holds layout 1's column lists for the covered tables, as module constants. `read.py` dispatches
  `{1: v1}`.

- [ ] **Step 1: Write the failing tests.**
  - `tests/nwb/test_read_import.py::test_the_reader_imports_nothing_heavy`: a subprocess runs
    `import wl_xpreproc.nwb.read, sys; print(sorted(m for m in sys.modules if m.split('.')[0] in {...}))` with the
    set `{datajoint, pynwb, hdmf, pandas, spikeinterface, numba, torch}`. It asserts the output is `[]`.
  - `tests/nwb/test_read.py`. Its module fixture builds, once:
    - an `EYE_RECIPE` session with rig fields (eye, detections, rig record);
    - an ephys-only session with no `xcon/` record;
    - the two-montage session.

    Each file is copied to `tmp_path_factory`. Tests:
    - `test_read_identity_matches_the_description`: every field equals the build's `result.description["identity"]`
      and `["demo"]`.
    - `test_read_session_returns_every_covered_table`: for each covered object in `load(1)`, the result holds it with
      the file's row count.
    - `test_the_tables_hold_what_the_file_holds`: `trials["trial_id"]` equals h5py's `/intervals/trials/trial_id[:]`,
      and likewise for one column of each covered table.
    - `test_detections_are_keyed_by_detector_and_trace`: `("engbert_kliegl", "conjunction")` is present, and no key
      ends in `source`.
    - `test_read_session_reads_no_samples` (Review Focus 1): patch `h5py.Dataset.__getitem__` to record every path
      read, and assert none is under `PupilTracking` or `EyeTracking`.
    - `test_read_series_returns_times_values_and_units`, and the same between `start_s` and `stop_s` (every time
      inside them).
    - `test_a_file_without_eye_or_rig_record` (Review Focus 2): `detections == {}`, `controls is None`,
      `series == {}`.
    - `test_an_empty_detection_table_reads_as_text` (Review Focus 3): write an empty detection table into a copy
      with h5py, then read it. `label.dtype.kind == "U"`, length 0.
    - `test_an_unstamped_file_is_refused_by_name` (Review Focus 4): delete `/processing/wl_xpreproc` from a copy.
      `LayoutUnknown`, whose message holds the copy's `/identifier`.
    - `test_an_unknown_layout_is_refused`: `layout` set to 99.
    - `test_a_missing_covered_table_is_refused`: delete `/intervals/trials`. `PartMissing` naming it.
    - `test_an_unknown_column_is_refused`: add one to `/intervals/runs`. `ColumnUnknown` naming it.
    - `test_a_wrong_kind_is_refused`: rewrite `run_number` as text. `KindWrong`.
    - `test_v1_reads_what_its_declaration_covers` (guard test 3): for each covered table, the union of `v1`'s
      required and optional columns equals the declaration's.
- [ ] **Step 2: Run them.** Expected: FAIL on the missing module.
- [ ] **Step 3: Implement.**
  - `read.py` opens with `h5py.File(path, "r")`, and holds no handle after return.
  - Text is decoded from bytes or object arrays to `str`.
  - `v1.py` reads explicit paths.
  - Detection tables are found by listing `/processing/eye_events`. A name ending `_source` is a source. The
    remaining names are `rsplit("_", 1)`; a trace not in `left`, `right` or `conjunction` raises `PartMissing`
    naming the entry.
- [ ] **Step 4: Run** both test files, `tests/nwb/test_declared.py` and the guardrail files. Expected: PASS.
- [ ] **Step 5: Commit.** `feat(nwb): a reader for every layout, layout 1's branch first`

### Task 5: The graft

**Files:**
- Create: `tools/graft_xcon_session.py`, `wl_xpreproc/synth/graft.py`
- Test: `tests/synth/test_graft.py` (DB-free), `tests/schema/test_nwb_graft.py` (one landing and build)

**Interfaces:**
- Consumes: wl-xcon session folders as wl-xcon wrote them. The inputs are wl-xeval's copies at
  `git -C ~/GitHub/wl-xeval show origin/build-1:tests/fixtures/sessions/...` (`fuzz/*`, `popout-standard`,
  `reference-mac`; their `PROVENANCE.md` names wl-xcon's commit), and the demo folder asked of wl-xcon (Xcon,
  2026-12-08).
- Produces:
  - `graft.words_of(xcon_dir: Path) -> list[tuple[float, int]]`: `xcon/words.jsonl`'s words in file order, as
    session seconds from the first word. Words sharing an instant, or running backwards, are spread in order
    `STROBE_SPACING_S` apart.
  - `STROBE_SPACING_S = 2 * rhs.STROBE_WIDTH_S`, so pulses never touch.
  - `graft.graft(xcon_dir: Path, root: Path, recipe: SessionRecipe) -> GroundTruth`: `generate_session` with
    `truth.code_words` replaced by `words_of(xcon_dir)` (`dataclasses.replace` before the writers run). The
    recipe's `duration_s` is set to cover the last word plus 2 s. Its stand-in `xcon/` is then replaced by a
    byte-for-byte copy of `xcon_dir`, and the synthetic `syncbox/task.json` is removed, as
    `test_nwb_trials._no_task_file` does.
  - `GRAFT_RECIPE`: `EYE_RECIPE`'s systems and probe, `rig_record=None` (the real record replaces it), and its own
    seed.
  - `tools/graft_xcon_session.py XCON_DIR OUT_ROOT [--seed N]`, a thin CLI over `graft`.

- [ ] **Step 1: Write the failing tests.**
  - `tests/synth/test_graft.py`:
    - `test_words_keep_their_order_and_spread_a_burst`: three words at one `at` come out `STROBE_SPACING_S`
      apart, in file order.
    - `test_the_record_is_copied_unchanged`: after `graft`, every file under the session's `xcon/` has the same
      bytes as the source's (`filecmp.cmpfiles(..., shallow=False)`), and no file was added.
    - `test_every_word_is_on_the_sync_box`: the sync box log's code words equal `words_of(...)`'s words in order.
  - `tests/schema/test_nwb_graft.py::test_a_grafted_session_builds_with_its_eye_and_its_record`: graft
    `reference-mac`, land it, run the daemon, then `_position_each_probe` and `_canonical`. It asserts:
    - `result.status == "written"`;
    - `findings(result.path, load(1)) == []`;
    - `read_session` has `stimuli` rows, a non-empty `detections`, and `trials` row count `== 5` (wl-xeval's
      `test_the_reference_session_s_numbers` reads 5 from the same record).
- [ ] **Step 2: Run them.** Expected: FAIL on the missing module.
- [ ] **Step 3: Implement.**
  - **Stop condition.** If landing or building refuses the grafted session over the record's own dates or
    identity, for example its `config.json` `session_id` or a 2027 date, do not alter the record. Record a ruling
    that names the check. Then either ask Xcon for a folder that passes, or bring it to the lab owner, since §7
    forbids altering the record.
- [ ] **Step 4: Run** both files and the guardrail files. Expected: PASS.
- [ ] **Step 5: Commit.** `feat(synth): graft a wl-xcon session folder into a synthetic sync-box recording`

### Task 6: The frozen files (P2), and guard tests 2 and 4

**Files:**
- Create: `tools/freeze_nwb_fixtures.py`, `docs/fixtures/nwb/v1/<case>/{<identifier>.nwb, expected.json,
  inputs.json, inputs/}`, `docs/fixtures/nwb/README.md`, `wl_xpreproc/nwb/read_layouts/expected.py`
- Test: `tests/nwb/test_frozen_files.py` (DB-free, guard test 2), `tests/schema/test_nwb_frozen_rebuild.py` (guard
  test 4)

**Interfaces:**
- Consumes: `graft.graft`, `read.read_session`, `read.read_identity`, the build helpers of Task 1's test.
- Produces:
  - `expected.summary(session: NwbSession) -> dict`, with keys:
    - `identity`: the `FileIdentity` as JSON, datetimes in ISO form;
    - `rows`: per covered table, its row count;
    - `digests`: per covered table, the sha256 of its canonical JSON. Columns are in order. Floats are rounded to
      9 significant digits, NaN is written `"nan"`, and text is as read.
  - `expected.compare(a: dict, b: dict, tables: set[str]) -> list[str]`: one line per table whose digest or row
    count differs.

**The cases** (§7). The case folder names are fixed here:

| folder | source | built as |
|---|---|---|
| `fuzz-blfo8er8`, `fuzz-dmpt52j8`, `fuzz-mqar0dl2` | wl-xeval's `fuzz/c3fuzz*` | canonical, montage 1 |
| `popout-standard` | wl-xeval's `popout-standard` | canonical |
| `reference` | wl-xeval's `reference-mac` | canonical, activation 1 |
| `reference-replaced` | the same session | a second canonical with `supersedes_activation_id` = `reference`'s, as `test_nwb_reopen.py::replaced_then_reopened` asks it |
| `demo` | Xcon's `wlx demo` folder | canonical. Its identity's `demo` is set. |
| `two-montages-m1`, `two-montages-m2` | `synth` with sync box, two probes and a bank change between runs (the recipe of `test_nwb_probes.py:395-410`) | canonical over montage 1, then over montage 2 |

- [ ] **Step 1: Write the failing tests.**
  - `tests/nwb/test_frozen_files.py`, parametrized over every folder in `docs/fixtures/nwb/v1/` (guard test 2):
    - `test_each_frozen_file_reads_as_expected`: `compare(summary(read_session(nwb)), expected, all tables)` is
      `[]`, and `layout_of(nwb) == 1`.
    - `test_each_frozen_file_matches_its_layout`: `findings(nwb, load(1)) == []`.
    - `test_the_set_covers_p2`: across the set, some identity has `demo` set; some has `supersedes_activation_id`
      equal to another file's `activation_id`, with the same `subject` and `session_datetime`; and two files share
      `(subject, session_datetime)` with different `montage_id`.
    - `test_the_set_is_small`: the total bytes under `v1/` are below 25 MB.
  - `tests/schema/test_nwb_frozen_rebuild.py::test_the_writer_still_means_what_layout_1_meant` (guard test 4): for
    each case, rebuild from its `inputs/` and `inputs.json` the way the tool does. Compare with
    `compare(summary(new), expected, RECORD_TABLES)`, where
    `RECORD_TABLES = {runs, blocks, trials, conditions, task_events, controls, parameter_changes, stimuli,
    stimulus_objects}`, ignoring `identity.built_at` and `identity.pipeline_commit`. The detections, sources,
    agreement and validity tables are checked with `findings` only. A failure message says: "the writer changed what
    layout 1 means for <table>: a new layout is needed (spec §6)".
- [ ] **Step 2: Run them.** Expected: FAIL. There are no cases yet, so the parametrization is empty and
  `test_the_set_covers_p2` fails.
- [ ] **Step 3: Implement `expected.py` and `tools/freeze_nwb_fixtures.py OUT` (default `docs/fixtures/nwb/v1`).**
  - It builds each case on a test database, then copies the `.nwb` and writes the three companions.
  - `inputs/` holds the source `xcon/` folder for grafted cases. Synthetic cases have none; their recipe and seed are
    in `inputs.json`.
  - It refuses to write into an `OUT` that holds files, since the frozen set is never edited.
  - Run it, check the size, and commit the set.
  - **Size:** if `v1/` exceeds 25 MB, shorten the synthetic eye recording (the recipe's eye sampling or duration),
    never the record. Record the ruling.
- [ ] **Step 4: Run** both test files and the guardrail files. Expected: PASS. Then make one mutation: in
  `add_trials`, write `outcome` upper-cased. Guard test 4 fails naming `trials`. Restore it.
- [ ] **Step 5: Commit.** `test(nwb): layout 1's frozen files for wl-xeval (P2), and the writer held to their
  meaning`

**Dependency:** the `demo` case waits on Xcon's folder. If it has not arrived when Tasks 1-5 and the other cases are
done, stop and report. Do not commit a `v1/` without it: the set is frozen, so a demo added later would be an edit.

### Task 7: Our behaviour job records a refused file in the reader's own words

wl-xeval's answer (Xcon, 2026-12-08, filed as their XE-018): once `open_nwb` calls our reader, `wlxe run` exits
**5** on a `ReadRefused`. It prints one stderr line, `wlxe run: the reader refused <file>: <the error's message>`, and
retires exit 3. *Ruling: done here rather than in the spec's §8 follow-up, since the contract is now known. Exit 3
keeps `P1_REASON` until wl-xeval's switch is on its `main`; a jobs' wlxe fetched at an older commit still gives 3.*

**Files:**
- Modify: `wl_xpreproc/behaviour/run.py` (`:380-383`), `tests/behaviour/stand_in_wlxe.py` (a mode `refused`)
- Test: `tests/behaviour/test_run.py`

**Interfaces:**
- Produces: `run.REFUSED_EXIT = 5`. An exit 5 records the reason `"wl-xeval's reader refused this file: " +
  <stderr's last line that starts "wlxe run: the reader refused ">`, with that prefix and the file path cut off up
  to `": "`. With no such line, the reason is `"wlxe exited 5 (the reader refused the file)\n" + stderr`.

- [ ] **Step 1: Write the failing tests.**
  - `test_a_refused_file_is_recorded_in_the_readers_words`: the stand-in's `refused` mode prints
    `wlxe run: the reader refused /x/y.nwb: LayoutUnknown: /x/y.nwb carries layout 99` and exits 5. The job's
    error is `"wl-xeval's reader refused this file: LayoutUnknown: /x/y.nwb carries layout 99"`.
  - `test_exit_5_without_its_line_keeps_stderr`.
- [ ] **Step 2: Run them.** Expected: FAIL. Today the reason starts `wlxe exited 5`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `tests/behaviour/` and the guardrail files. Expected: PASS.
- [ ] **Step 5: Commit.** `feat(behaviour): a file our reader refuses is recorded in its own words`

### Task 8: Publishing, and telling wl-xeval

**Files:**
- Modify: `wl.yaml`; `docs/CHECKPOINT.md` (at merge, as usual); `docs/learnings.md` (only for a lesson paid on this
  branch); `docs/handoffs/2026-12-08-nwb-reader.md` (create: the branch's tasks, rulings, review and suite)
- Test: `wl-check` (`/tmp/claude-501/wlm-venv/bin/wl-check`), and `tests/test_wl_yaml.py` if present

- [ ] **Step 1: Edit `wl.yaml`'s `publishes`, as §8 says.**
  - `nwb-reader`: `kind: python-model`, `at: wl_xpreproc/nwb/read.py`, `stability: provisional`, with a `what`
    that names `read_identity`, `read_session` and `read_series`, says it reads every layout ever written, and says
    it refuses unstamped files.
  - `nwb-session` moves to `provisional`. Its `what` names `docs/fixtures/nwb/layout-1.json`, says the covered
    parts are P1's, and says units are still planned.
  - `nwb-test-files`: `kind: test-fixture`, `at: docs/fixtures/nwb`, `stability: stable`, with a `what` ending
    "Versioned, and never edited once published."
- [ ] **Step 2: Run `wl-check`.** Expected: `wl.yaml: no findings`.
- [ ] **Step 3: Commit.** `docs(wl.yaml): publish the NWB reader, the layout and the frozen files`
- [ ] **Step 4: Tell wl-xeval, through the Xcon session, after the merge and green CI (not before).** Send the
  entry points, the dataclasses' fields, and the frozen set's path and cases. Say that our behaviour job reads their
  exit 5 (Task 7), so their XE-018 can be built.
