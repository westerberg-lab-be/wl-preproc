# Paradigms: task codes retired, each run's paradigm and config read, listed and published

**Status:** approved by the requester 2026-12-03; built natively.

**Sources:**
- **wl-xcon's joint paradigm design**, `docs/superpowers/specs/2026-12-02-paradigms-design.md` at `ec4315fc`, on its
  local branch `paradigms`. Read with `git -C ~/GitHub/wl-xcon show ec4315fc:<path>`.
  - §3.2: codes 100-255 against our codec.
  - §5.9: the run record.
  - §5.10: the run-start code.
  - §5.13.1: its four asks of us.
- **wl.works' half**, relayed by its session on 2026-12-03 (its commit `5e85a874`, local, not pushed; its spec
  `2026-12-03-paradigm-pages-design.md` §3.3 and §11). It asks two things of the listing:
  - `task_file` present beside a null config means "no config", and a run without `task_file` means "not recorded".
    Neither is ever filled from the other.
  - `config_changed` at both ends, kept apart.
- **The requester's choices:**
  - **2026-12-03:** accepted wl-xcon's four asks; build them right after the older minors; the listing names are
    ours.
  - **2026-12-03:** the fields go in the NWB file as well as the listing ("Listing and NWB file").

## 1. Intent

The PI is putting a paradigm layer above tasks:
- **A paradigm** names a scientific question and groups the tasks that ask it.
- **A task** is one program, with a permanent code from 100 to 255 that wl-xtasks allocates.
- **A config** is a named set of a task's starting values, picked at run start.

wl-xcon writes each run's paradigm, config and the settings that differed from the config into its run record. It
strobes the task's code where it strobes 0 today. wl.works will show runs under their paradigm and config.

**This piece makes that real here:**
- the stream's task codes mean what wl-xtasks allocates, and nothing else;
- each run's new fields are read, stored, listed for wl.works, and published in the NWB file. The file then says by
  itself which question a run asked and how it was set up.

**Why now:** wl-xcon's build "waits on wl-preproc accepting the record's fields before it merges" (its §8, item 2).
wl.works' stage 18d-2 waits on the listing fields.

## 2. Goals

1. **Retire `TaskTypeCode` 1-7** (`contracts/events.py:86-113`). The PI ruled them renumbered in place (wl-xcon
   §3.2, answer 5b).
   - **What remains:** the class mirrors only codes wl-xtasks allocates, as `TaskEvent` mirrors its vocabulary. None
     is allocated yet.
   - **What a code means:** 0 means "no task code", as wl-xcon strobes today. 100-255 is wl-xtasks' range. Any other
     value is a code no one allocated, read and listed as its number.
   - **Why no recording breaks:** wl-xcon has never strobed a code but 0 (its §3.2, by `git log -S`). The PI accepted
     that any recording carrying 1-7 is test data.
2. **The calibration-block rule moves to the gaze-calibration task's code** (`schema/eye.py:523-536`).
   - A block is a calibration block when its `BLOCK_START` carries that code. The code lives in `contracts/events.py`
     as `GAZE_CALIBRATION_TASK_CODE`.
   - **Until wl-xtasks allocates it, the code is `None` and no block is a calibration block by its code.**
     `CALIBRATION_START`/`END` epochs (`TaskEvent` 258, 259) still mark calibration points inside any task, as today.
   - Every text that says how `n_from_calibration_block` is counted says this.
3. **A run's task is named by the rig.**
   - `nwb/describe.py::task_name` returns the rig's name. Without one, it returns the code as text, and never a name
     from this repository.
   - Where the start row has `task_file`, `task` is the task's **declared name**. Where it has none (the old form),
     `task` is the path given, as today.
4. **Read the new fields** in `events/rigruns.py`, each optional and read as `plan` and `seed` are. A value of the
   wrong type is none, and is reported once by its path.

   | Row | Field | Read as |
   |---|---|---|
   | start | `task_file` | text; its presence marks the new form |
   | start | `task_code` | a whole number, 0 to 65535 |
   | start | `paradigm_home` | text or null |
   | start | `paradigm_also_in` | a list of texts |
   | start | `config` | text or null |
   | start | `config_settings` | a JSON object or null, kept as written |
   | start | `config_changed` | null, or a list of `{"name": text, "config": any, "run": any}` |
   | start | `versions.config` | text or null |
   | start | `versions.paradigms` | an object of name → text or null |
   | start | `versions.parts` | an object of name → text |
   | end | `config_changed` | as at the start |

   - **The record's own `task_code` is cross-checked against the strobed code** of the run's `RUN_START`. A
     disagreement is a note, never a refusal; the stream stays the measurement.
   - **A `config_changed` item missing `name`,** or one that is not an object, makes the whole list none and is
     reported. A partial list would read as complete.
5. **Store them** for the listing in a new Manual table, **`core.RunConfig`** (`-> core.Run`). This keeps them apart
   from `core.RunRecord`, so no existing table changes and nothing is altered on a deployed host.
   - **A row only for a run whose start row has `task_file`.** No row means the old form: not recorded.
   - **Columns:** text columns for the names, `mediumtext` JSON for the lists and objects, as `core.ParameterChange`
     stores `was` and `now`.
   - It is read once by the event stage, as `core.RunRecord` is, because the raw files are later archived.
6. **List them on `ListedRun`.**
   - **New fields:** `task_file`, `paradigm_home`, `paradigm_also_in`, `config`, `config_version`, `config_settings`,
     `config_changed_at_start`, `config_changed_at_end`, `paradigm_versions`, `part_versions`.
   - **What stays:** `task`, `task_code` and `task_hash`.
   - **The old form:** every new field is null.
   - **The new form with no config:** `task_file` is set; `config`, `config_version`, `config_settings` and both
     `config_changed` lists are null; `paradigm_also_in` is `[]` where the task declares none.
   - **wl.works' rule:** `task_file` absent means "not recorded", and present with `config` null means "no config".
     Neither is ever filled from the other. `docs/schemas/session_listing.json` is re-exported.
7. **Publish them in the NWB file's rig runs table** (`nwb/run_record.py::RUN_COLUMNS`). Each is a column only where
   some run of the file carries the field, as every column there is, so a file of older recordings keeps exactly its
   columns.
   - **Columns:** `task_file`, `paradigm_home`, `paradigm_also_in`, `config`, `config_version`, `config_settings`,
     `config_changed_at_start`, `config_changed_at_end`, `paradigm_versions`, `part_versions`.
   - **Values:** structured ones are JSON text, as `plan_form` and `draws` are. Each column's description says what
     `''` means, including the listing's "no config" and "not recorded" distinction.
   - **Source:** the file reads the raw rig record at build, as `run_record` does today.
   - **The record's `task_code`** is not a column; its disagreement with the stream is a note (goal 4).
8. **The synthetic rig follows.**
   - Its recipes keep their task kinds in a synthetic-only enum (`synth`), each with a code above 100 that is never
     mirrored in `contracts`. A synthetic session is marked simulated, and its run record names its task.
   - A recipe option writes the new start-row and end-row fields in `runs.jsonl`, so the end-to-end build test reads
     them:
     - one run with a config and a changed setting at each end;
     - one run with no config.

## 2a. Edge cases, settled before planning

1. **The new form is marked by the `task_file` key's presence.**
   - A value that is not non-empty text is reported, and the run is still the new form. It is stored and listed
     with `task_file` `""`, so the two forms stay apart.
   - A start row without the key is the old form, whatever else it carries. Its other new fields are not read, and
     each one present is reported once.
2. **A new-form start row that omits a field wl-xcon §5.9 says it always writes** has that field read as null, not
   `[]` or `{}`. The omission is reported once ("run N's start row has no `paradigm_also_in`"). Absent and explicit
   null are not kept apart past that report.
3. **No end row** (a killed process) leaves `config_changed_at_end` null.
   - With a config, the end list is null only when there is no end row. With no config, both lists are null.
   - The listing's `closed` and `stop_kind` already say the run was not ended.
   - `core.RunConfig` is written once by the event stage, which runs after the session has landed whole, as for
     `core.RunRecord`.
4. **A `config_changed` list is kept only when every item is an object** with a text `name` and both keys `config`
   and `run` present, each of any value, null included. Otherwise the whole list is none and is reported once by its
   path (`runs.jsonl` start or end row of run N). A name repeated within one list is kept as written: it is the rig's
   word, and the report names it.
5. **The `task_code` cross-check** makes a note only where the start row's `task_code` and the run's strobed
   `RUN_START` code are both present and differ. A recorded 0 against a strobed nonzero code counts as a difference.
   - **Where it goes:** the run-record problems channel, `core.RunRecordProblem`, as every other reading problem.
     The listing's flags and the NWB file's notes carry it from there, as they carry the others.
6. **JSON text** is `json.dumps(value, sort_keys=True)`, as `run_record._json` writes `plan_form` and `draws`, in both
   `core.RunConfig` and the NWB file.
7. **In a file mixing both forms,** `''` in `config` means "no config" where the run's `task_file` is not `''`, and
   "not recorded" where it is. The descriptions say so; there is no sentinel.
8. **`TaskTypeCode` stays as a class,** emptied of 1-7, and gains members only as wl-xtasks allocates them. Its
   importers are `schema/eye.py`, `nwb/describe.py`, `synth/recipe.py`, `synth/truth.py`, and about 25 test files.
9. **Order:** the build follows §5.9 as written and merges on the requester's choice. When wl-xcon's build lands,
   its real `runs.jsonl` is checked against our fixtures, and any difference is a follow-up. The listing fields
   arriving early break nothing at wl.works.

## 3. Non-goals

- **No reading of wl-xtasks' index** (`tasks/index.json`), and no resolving of a paradigm or config name against it.
  The record carries what ran.
- **No check of `config_settings` against the run's resolved settings.** wl-xcon computes `config_changed` from both.
- **No versioned reading of recordings carrying 1-7.** None exists outside our synthetic data.
- **`GET /nwb`'s description is unchanged.** The paradigm and config are in the file and the listing; the description
  keeps naming a run's task by code and name.
- **No other piece rides along:** not the gaze-calibration code itself (it comes with wl-xtasks' allocation), the
  demo marking (b8), or the ethics approval fields (the next piece).

## 4. Anti-goals

- **A file or listing of an older recording that gains a column or a field value** it did not record.
- **`task_file` or `config` filled from the other,** or "no config" written where the rig did not record one.
- **A block named a calibration block by any code other than the gaze-calibration task's.**
- **A refusal over a disagreement** between the record and the stream.

## 5. Constraints

- **The codec's docstring says values are "frozen and never renumbered".** The retirement is the PI's ruling, and the
  docstring records it with its date and source. `TaskEvent` and `Marker` are untouched.
- **wl-xcon's fields exist only in its design so far;** its build merges after we accept them. The reader, the
  fixtures and the synthetic rig are built to §5.9's shapes as written. When wl-xcon's build lands, its real output is
  compared against them before the notices go out.
- **`docs/schemas/session_listing.json` refuses unknown properties.** wl.works' reader strips unknown fields today, so
  the new fields arriving early break nothing (its session, 2026-12-03).
- **Usual rules:** floats through trig compared to a tolerance; 3.11 then 3.13; every reference set at merge;
  test_guardrails in every task's covering tests; no person's name in any text.

## 6. Approaches

- **Chosen: the existing patterns.**
  - The reader reads each field as an optional field of the start or end row.
  - A new Manual table stores them for the listing, as `core.RunRecord` stores the rest.
  - The NWB runs table gains columns gated on what a run carries, with JSON text for structured values.
- **Rejected: a separate NWB table of changed settings,** one row per setting per end. It is more normalized, but it
  breaks from how every other structured run field (`plan_form`, `left`, `draws`, `generated`) is stored.
- **Rejected: keeping 1-7 reserved.** The PI ruled them retired, and no real recording uses them.
- **Rejected: new columns on `core.RunRecord`.** That needs an `ALTER` on every deployed host for fields that only new
  recordings carry.

## 7. Records and notices

- **`docs/pending-wl-works-amendments.md`:** one block. It covers:
  - the listing's new fields and the "no config" against "not recorded" rule;
  - a run's task named by its declared name;
  - codes 1-7 retired;
  - `session_listing.json`'s changes.
- **`HANDOVER-wl-expcontroller.md`:** a section saying the four asks were built, the cross-check of `task_code`, and
  that the gaze-calibration code is awaited.
- **The handoff,** and notices to wl-xcon (its asks accepted and built) and wl.works (the listing fields, with the
  commit).

## 8. Left to the builder

- `core.RunConfig`'s column widths, following `core.RunRecord`'s.
- The synthetic enum's name and codes, and which recipes write the new fields.
- How a test sets `GAZE_CALIBRATION_TASK_CODE`. It is read at call time, so a test can set it.
- The exact descriptions, held to goal 7's rule.

## 9. Calls this document makes

1. **Build before the gaze-calibration code exists.** No block is a calibration block by its code until wl-xcon sends
   it, and then one constant changes.
2. **Keep wl-xcon's proposed listing names** and add `config_settings`, so the listing, like the file, needs no
   wl-xtasks file to know a config.
3. **Store in a new table, not in new columns** on `core.RunRecord`.
4. **A malformed `config_changed` list is none, not partial.**
5. **The record's `task_code` is a cross-check note,** not a column.
6. **Synthetic task codes above 100 live only in `synth`.**
