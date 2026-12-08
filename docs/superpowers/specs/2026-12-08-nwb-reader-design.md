# The NWB reader and its frozen files (wl-xeval's asks P1 and P2)

**Status:** draft, 2026-12-08. **Asks:** wl-xeval's `docs/pending-wl-preproc-amendments.md` on its `build-1`
(`970818c`), P1 ("A published NWB reader") and P2 ("Test files"). **Read against:** this repository's `main` at
`2040c0a`.

## 1. Why

wl-xeval runs each task's base analyses on our canonical NWB files. It reads through our published readers and never
guesses the layout. We publish no reader, and our `nwb-session` artifact is `stability: planned` ("nothing should be
built against its structure yet"). So `wl_xeval.preproc.open_nwb` raises `ReaderUnpublished`, and every real behaviour
job the daemon runs (merged `5fb6ecc`) ends in wlxe's exit 3. P1 removes that. P2 gives wl-xeval real canonical files
to test against, so the reader's contract is tested where it is used. wl-xeval's own tests otherwise run on stand-ins
(rig-record sessions and synthetic detections).

We never rebuild a written file. A file built today must therefore stay readable for good.

## 2. Decisions made with the lab owner (2026-12-08)

1. **The reader reads every layout.** The writer may change what the file holds. Each change to a part the reader
   covers gets a new layout number. The reader keeps a frozen reading branch for every layout ever written, chosen by
   the number the file carries. (Rejected: additive-only changes; rebuilding old files, which needs raw data that
   reclamation may have freed.)
2. **Only files stamped with a layout number.** Layout 1 is the first. A file without a number (any built before
   this work) is refused with an error naming its identifier. None of those is a real recording, and any that matters
   is rebuilt once.
3. **P2 is built with P1, as one project.** Layout 1's frozen files are P2's files.
4. **h5py, with a branch per layout.** No pynwb when reading. Nothing outside our code changes how an old file
   reads, and the reader needs only h5py and NumPy. (Rejected: reading through pynwb. It is less code, but how an old
   file reads would follow whichever pynwb is installed, and opening is slower.)
5. **P2's files come from both sources.** Some are grafted from wl-xcon's own session folders, so the record is what
   wl-xcon actually writes. Some are built from our synthetic sessions, which carry a sync box and probes.
6. **`--auto-analyse` is not part of this project.** It ends with the reader, the files and our side ready. The lab
   owner turns auto-analyse on on serv later, after one hand-requested job on a real file has worked.

## 3. Goals, non-goals, anti-goals

**Goals**
- A module, `wl_xpreproc/nwb/read.py`, that opens a canonical file and returns plain data for everything P1 lists.
  It imports without DataJoint, spikeinterface, numba, pynwb or hdmf, and imports nothing else from `wl_xpreproc`
  that pulls those in.
- The layout number in the file, and in the file the identity P1 asks for: montage, activation, the activation it
  supersedes, and demo.
- A guard that fails the suite when the writer changes a covered part without a new layout number.
- Frozen layout-1 files covering P2's cases, published as a versioned `test-fixture`.
- `wl.yaml`:
  - the reader published as a `python-model`, `provisional`;
  - `nwb-session` moved to `provisional` for what the reader covers;
  - the files published as a `test-fixture`.

**Non-goals**
- Units, templates, channel quality and receptive fields (P4). They wait on the compute machine.
- Gaze position series, the timebase tables and the probe tables. P1 does not ask for them. Covering them later
  changes the reader, not the file, so it needs no new layout.
- Reading files built before layout 1, or rebuilding them. None is a real recording (decision 2), and nothing here
  rebuilds a `written` file.
- Changing what any other consumer reads. wl.works reads the published description, not the file.

**Anti-goals** (each would make this a failure even if it works)
- A file that reads differently next year because a library changed.
- A layout change that slips through without a number, leaving old files read by new rules.
- A reader that silently returns fewer columns or rows than the file holds. Anything it cannot read raises, naming
  the file and the part.
- Opening a 12-hour session pulling gigabytes into memory when wl-xeval wants only the tables.

## 4. Layout 1: what the writer adds

**A layout number describes the whole file as the builder writes it, not only the parts the reader covers.** Any
change to what the builder writes moves it, so parts the reader does not cover yet (the gaze series, the timebase and
probe tables, `rig_record`'s other tables, `eye_calibration`, `eye_glitch_repairs_*`) can be covered later without
guessing which variant a layout-1 file holds. *(My call, on the builder check's question 3: a layout number that
covered only P1's parts would leave every other part free to change under one number, and then need a second
versioning scheme the day it is covered.)*

Everything below only adds to the file. No dataset the file holds today changes, so wl.works, the published
description and `correct.py` are untouched.

- **The file's own identity record.** A one-row table, `/processing/wl_xpreproc/file_identity` (a `DynamicTable` in
  a processing module, the convention every other table here follows; no NWB extension), with:
  - `layout` int (1);
  - `identifier`, `subject`, `session_id`, `rig`, `montage_id`, `role` str;
  - `session_datetime` str (ISO, the database key's instant): `activation_id` is scoped to
    `(subject, session_datetime, montage_id)`, and two rigs can number a day's sessions alike (`build.py`'s C1), so
    a replacement is paired with the file it supersedes on these, not on `session_id`;
  - `activation_id` int;
  - `supersedes_activation_id` int (-1 for none);
  - `demo` JSON str (the description's `demo` object, `''` for none).

  The values come from `gather.Gathered`, the same values `describe()` puts in `identity` and `demo`. **Amendment 1
  (2026-12-08, building Task 1):** not `built_at` or the pipeline's commit. A rebuilt file's datasets must match the
  published file's checksums to take over the lab's annotated copy (`publish.py`; `test_nwb_build.py`'s rebuild
  tests), and both differ on every build. The description carries them. *(My call: every field of the description's identity that a rebuild reproduces goes in now, since adding one
  later costs a layout; wl-xeval's report manifest carries `rig`.)* The full
  description cannot go in the file: its checksums and validation findings are computed from the written file.
- **Events: their codes, their trial and their order.** `/intervals/task_events` gains three int columns:
  - `code`: the code word as transmitted, a marker's value or, on a payload row (`TRIAL_NUMBER`, `BLOCK_START`,
    `RUN_START`, …), its escape's own value;
  - `in_trial`: the trial the event sits in by the stream, from its trial's `TRIAL_START` to its `TRIAL_END`, -1
    outside every trial. This is how wl-xeval's own reader assigns events ("by the stream, never by time"), since a
    burst of words can share one instant at a trial's edge;
  - `stream_index`: the event's position in the decoded stream, counted from 0, so the stream's order survives the
    table's sort by time.

  `event_type` keeps its present names, including `CODE_256` to `CODE_259` for `TaskEvent`'s codes, and `trial_id`
  keeps its present meaning (the number a `TRIAL_NUMBER` row carried), so no present reader of either changes.
  *(My call, on the builder check's question 2: wl-xeval slices events by trial on every row, and adding this later
  would cost layout 2.)*

*Builder's call:* the module and table names above, provided the file still passes `nwbinspector` with no critical
finding (`validate.py`).

## 5. The reader

### 5.1 Entry points (`wl_xpreproc/nwb/read.py`)

- `layout_of(path) -> int`. Reads only the identity record. Raises `LayoutUnknown` when there is no record or the
  number is one this reader has no branch for. Its message names the file's `/identifier` and the number found.
- `read_identity(path) -> FileIdentity`. The identity record, `session_start_time` (UTC) and `/general/subject`.
  It is cheap: one open and a few small reads. This answers wl-xeval's XE-005, which today opens each file twice to
  learn its date.
- `read_session(path) -> NwbSession`. Every table P1 lists, as plain data:
  - identity;
  - `runs`, `blocks` (`None` when the file has none), `trials`, `conditions`, `task_events`;
  - `controls`, `parameter_changes`, `stimuli`, `stimulus_objects` (each `None` without a rig record);
  - `detections`, a mapping from `(detector, trace)` to a table, with the agreement table and the per-detector
    sources;
  - `validity` per eye;
  - the pupil series' names and units, but not their samples.
- `read_series(path, name, start_s=None, stop_s=None) -> Series`. One sample series (`pupil_left`,
  `pupil_right`), as times, values, and one unit per column (`PupilX`…`PupilHeight` in pixels, `PupilAngle` in
  degrees), optionally only between two session times. Samples are read here and only here, so opening a session
  costs tables only.

A table is returned as a `dict[str, numpy.ndarray]` in file column order, with time columns in session seconds. Text
is `str`. Missing values are written as the file writes them: NaN, -1 or `''`. A column the writer types int or float
by content (`n_lost`, `flagged`) is returned as float64 in every file.

Results are frozen dataclasses (`FileIdentity`, `NwbSession`, `Series`) carrying the layout they were read from.

*Builder's call:* field names inside those dataclasses. P1's names should be followed where P1 gives them, since
wl-xeval keeps them.

### 5.2 One branch per layout

`read.py` dispatches on `layout_of`. Each layout's reading code lives in its own module, `nwb/read_layouts/v1.py`,
frozen once a file of that layout is published. A later layout gets `v2.py`. It may import helpers shared with v1,
but never changes how v1 reads.

The branch reads by explicit HDF5 paths and column names. Detection tables are found by listing
`/processing/eye_events` and splitting each name's trace off the right (`rsplit("_", 1)`), since detector names hold
underscores. `{detector}_source` and `detector_agreement` are recognized by name. An entry it cannot account for
raises, naming the entry.

### 5.3 What the reader refuses

Each refusal is its own exception class under `ReadRefused`, with a message naming the file and the part:
- no identity record, or an unknown layout (`LayoutUnknown`);
- a covered table missing where the layout requires it;
- a covered table holding a column its layout does not list (an unknown column means the writer changed without a
  new number);
- a column of the wrong kind.

Optional columns (those the writer adds only when some row carries the field, §6) are returned when present and
absent otherwise, never invented.

Columns appended after the build are refused like any unknown column. Today the lab appends only to `/units`, which
is neither written nor covered. If an append ever reaches a covered table, that is a new layout declaring it. *(My
call, on the builder check's question 7.)*

## 6. The layout guard

`docs/fixtures/nwb/layout-1.json` declares layout 1:
- every covered path;
- for each table, its required columns and its optional columns, each with its kind (`float`, `int`, `str`,
  `json`, `bool`, `number`, or a fixed 2-D shape);
- each name pattern (`eye_events/{detector}_{trace}`, `eye_validity_{eye}`, `setting_{key}`,
  `coverage_{system}`, `covered_s_{system}`);
- for each column, what it means: its unit, the clock or frame its times or positions are on, and its missing
  value.

It declares everything the builder writes (§4), and marks the parts the reader covers.

**A change of meaning is a layout change**, just as a change of shape is: a column whose unit, clock, frame or
missing value changes gets a new number, even though no name or kind moves. The lab has been bitten once by a stored
value's meaning changing under a consumer no task touched. *(My call, on the builder check's question 5.)*

Four tests hold it:

1. **The writer matches its declared layout.** Files built by the current writer conform to the newest declaration:
   our existing end-to-end builds, the frozen files' recipes, and a session with every optional rig field. A writer
   change to a covered part fails here until the layout number goes up, a new declaration and branch are written,
   and new frozen files are added.
2. **Every frozen file reads through its own branch**, and the result matches the expected values stored beside it
   (§7).
3. **The reader agrees with the declaration.** The columns each branch reads are exactly those its declaration
   lists for the covered parts, so the declaration cannot drift from the code.
4. **The writer still means the same.** Each frozen file's inputs (§7, `inputs/`) are rebuilt with the current
   writer. For the tables made from the record (runs, blocks, trials, conditions, task events, the rig record), the
   reader's output must match `expected.json`, floats to a tolerance. A change there that is not a new layout fails,
   naming the table and column. The eye tables are checked for shape only, since a detector's fix rightly changes
   its values. A change in what a detector column means is caught in review against the declaration's meanings;
   no test can see it.

## 7. The frozen files (P2)

They go under `docs/fixtures/nwb/v1/`, one folder per file:
- the `.nwb`;
- `expected.json`: row counts, the identity, and a digest of each covered table as the reader returns it;
- `inputs.json`: where the session came from (wl-xcon commit and session folder, or synthetic recipe and seed),
  this repository's commit, and the database's activation;
- `inputs/`: what §6's test 4 rebuilds from. That is the wl-xcon folder as wl-xcon wrote it (small JSONL files) for
  a grafted file, and nothing for a synthetic file, whose recipe and seed are in `inputs.json`.

They are never edited once published. A writer change adds `v2/` beside them.

| Case | Source | Why it is there |
|---|---|---|
| fuzzed sessions (2 or 3) | grafted from wl-xcon's `tools/fuzz_sessions.py` output | the record as wl-xcon writes it: drawn settings, live changes, controls, pauses, stops |
| the demo | grafted from wl-xcon's `REFERENCE` demo session (`wlx demo`) | `demo` set; wl-xeval must leave it out of history |
| a replacement | a grafted session built twice, the second activation superseding the first | `supersedes_activation_id` set; counted once in history |
| two montages | a synthetic session (`wl_xpreproc/synth`) with sync box, two probes and a bank change between runs | two files from one session, kept apart; also freezes a sync-box-timed file |

**The graft** (`tools/graft_xcon_session.py`) takes a wl-xcon session folder as wl-xcon wrote it and builds a
synthetic session around it with `synth`:
- the session's code words, read from its `xcon/words.jsonl` in the file's order, are played onto a synthetic sync
  box log and NI recording. Words sharing one instant (a fuzzed session stamps many alike) are spread in order, one
  strobe apart, as a real rig's strobes are;
- a synthetic eye-tracker recording (`synth/ohdpi.py`) on the same clock, so the detectors run;
- the session manifest and done markers our landing expects;
- wl-xcon's own `xcon/` folder in place of `synth`'s stand-in record.

The record is not altered. The session is timed by the sync box, as a production session is (the lab owner's ruling
of 2026-10-18: the sync box always runs). It is not timed by lab time: a lab-time session leaves its eye tracker out
as `not_on_lab_time` until part 4c places it (`tests/schema/test_lab_time.py`), so it would have no eye data. It is
landed and built through the real ingest and daemon on a test database, as our end-to-end tests are. *(My call, on
the builder check's question 1. Building part 4c first was the other way, a detour of its own size.)*

**Later layouts carry a small set.** A layout's branch is proven on one grafted file and the synthetic two-montage
pair, under about 10 MB. wl-xeval's P2 cases stay in `v1/`, which the reader reads for good. Every file is in plain
git; no LFS and no release assets. *(My call, on the builder check's question 7. Under decision 1 every change to
what the builder writes is a new layout with its own branch and frozen set, and in November the covered tables
changed about weekly, so a full set each time would not be small.)*

*Builder's calls:*
- session lengths, kept short enough that the whole `v1/` stays under about 25 MB in git (`docs/fixtures` is 1.9 MB
  today);
- which fuzz seeds, chosen for variety, and recorded in `inputs.json`;
- whether a script regenerates the set (useful, for writing `v2/` later). Regenerated files never replace `v1/`.

## 8. Publishing

`wl.yaml`:
- **`nwb-reader`**: `kind: python-model`, `at: wl_xpreproc/nwb/read.py`, `stability: provisional`. Its `what` says
  it reads every layout ever written and refuses unstamped files.
- **`nwb-session`**: moves to `provisional`. Its `what` names the covered parts and `layout-1.json`, and says that
  units and the parts in §3's non-goals are still planned.
- **`nwb-test-files`**: `kind: test-fixture`, `at: docs/fixtures/nwb`, `stability: stable`, "Versioned, and never
  edited once published", as `saccade-detector-fixtures`.

Then `wl-check`.

**Our behaviour job.** `behaviour/run.py` reads wlxe's exit 3 as P1 unanswered (`P1_REASON`). Once wl-xeval's
`open_nwb` calls our reader, exit 3 no longer means that. When wl-xeval's switch is on `main`, a follow-up on our
side retires `P1_REASON`, and records wlxe's own message for a file our reader refuses. This project asks wl-xeval
which exit code and message a `ReadRefused` gets. `--auto-analyse` stays off (decision 6).

wl-xeval's switch is theirs to make: `open_nwb` calls `read_session` and `read_series`. We tell them
(the Xcon session works on wl-xeval) when the reader and files are on `main` and CI is green, and record P1 and P2 as
answered in their asks file through them.

## 9. Constraints

- Python 3.11 and 3.13 both, as CI runs.
- No new dependency. h5py and NumPy are already declared.
- The files' floats are compared to a tolerance, never as text (`docs/learnings.md`: Linux rounds trigonometry
  otherwise). `expected.json`'s digests are over the reader's integers and text, and over floats rounded to a stated
  precision.
- The full suite runs once per branch, on both interpreters, with every reference set.

## 10. Left to the builder

- Names inside the dataclasses (§5.1) and of the identity record's module and table (§4).
- The graft's details: how the eye recording is timed to a lab-time session's words, which done markers it needs.
  The record itself is never changed.
- Fuzz seeds and session lengths (§7).
- How `layout-1.json` spells kinds, provided §6's three tests can be written from it.
