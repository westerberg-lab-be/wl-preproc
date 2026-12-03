# Paradigms Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Retire task codes 1-7. Read each run's paradigm, config and changed settings from wl-xcon's run record, and
store, list and publish them.

**Architecture:** Follow the existing patterns:
- the run reader reads optional start-row and end-row fields;
- a new Manual table, `core.RunConfig`, stores them for the listing;
- `ListedRun` gains optional fields;
- the NWB runs table gains columns gated on what a run carries.

**Tech Stack:** Python 3.11/3.13, DataJoint/MySQL, pydantic, pynwb, pytest.

**Spec:** `docs/superpowers/specs/2026-12-03-paradigms-design.md`. Its §2a holds the settled edge cases. wl-xcon's
source is its §5.9: `git -C ~/GitHub/wl-xcon show ec4315fc:docs/superpowers/specs/2026-12-02-paradigms-design.md`.

## Global Constraints

- **A recording without `task_file` in a run's start row** gains no column, no `core.RunConfig` row and no non-null
  listing field.
- **`task_file` and `config` are never filled from each other.** In the listing, `task_file` null means "not
  recorded". `task_file` set with `config` null means "no config".
- **Disagreements between record and stream are notes** in `core.RunRecordProblem`, never refusals.
- **JSON text** is `json.dumps(value, sort_keys=True)`.
- **Tests:**
  - every task's covering tests end with `tests/schema/test_guardrails.py`;
  - run 3.11, then 3.13, never in parallel;
  - write test paths out literally;
  - floats through trig are compared to a tolerance.
- **No person's name in any text.** Run `wl-check` if `wl.yaml` or `pyproject.toml` changes.

## Review Focus

1. **A run whose start row has a config but which has no end row** (a killed process). The start list is kept, the
   end list is null, and nothing is invented. Task 2 pins this.
2. **`task_file` present but `5` or `""`.** The run is the new form, `task_file` is `""`, and it is reported. Task 2
   pins this.
3. **A file mixing a new-form run and an old-form run.** The columns appear; the old-form run's cells are `''`; its
   listing fields are null. Tasks 3 and 4 pin this.
4. **A `BLOCK_START` carrying 7** (the old calibration code) is not a calibration block. Task 1 pins this.
5. **A `config_changed` item without `run`, or one that is not an object.** The whole list is none and reported once.
   Task 2 pins this.

---

### Task 1: Task codes retired, the calibration rule moved, the synthetic tasks their own

**Files:**
- Modify:
  - `wl_preproc/contracts/events.py`: `TaskTypeCode` at :86-113, the `TaskEvent` and `TargetRole` docstrings that
    cite 1-7;
  - `wl_preproc/schema/eye.py` (:44-46, :523-536);
  - `wl_preproc/nwb/describe.py::task_name`;
  - `wl_preproc/synth/recipe.py`, `synth/truth.py`, `synth/timeline.py`, `synth/peripherals.py`;
  - the eye validity column texts that describe `n_from_calibration_block`.
- Test:
  - `tests/contracts/test_target_position.py` and `tests/contracts/test_events_codec.py`;
  - `tests/schema/test_eye_populate.py` (:1610-1720);
  - `tests/nwb/test_describe.py`;
  - every test file `grep -rln TaskTypeCode tests` lists.

**Interfaces:**
- Produces:
  - `contracts.events.TaskTypeCode(IntEnum)`, with no members;
  - `contracts.events.NO_TASK_CODE = 0`;
  - `contracts.events.TASK_CODES = range(100, 256)`;
  - `contracts.events.GAZE_CALIBRATION_TASK_CODE: int | None = None`;
  - `synth.recipe.SyntheticTask(IntEnum)` with `RF_MAP = 200` and `RESTING_DARK = 201`.
  - `BlockSpec.task_type` and `truth`'s `task_type` become `SyntheticTask`.
  - The synthetic run record's `task` stays `spec.task_type.name.lower()`.

- [ ] **Step 1: Write the failing tests.**
  - `test_task_codes_one_to_seven_are_retired`:
    - `list(TaskTypeCode) == []`;
    - `GAZE_CALIBRATION_TASK_CODE is None`;
    - `TASK_CODES == range(100, 256)` and `NO_TASK_CODE == 0`.
    - Replace the 1-7 assertions in both contract test files.
  - `test_a_block_carrying_seven_is_not_a_calibration_block` (test_eye_populate): the existing calibration-block
    fixture's block strobes 7. It now counts in `n_from_task_fixation`, and `n_from_calibration_block == 0`.
  - `test_a_block_carrying_the_gaze_calibration_code_is_one`: `monkeypatch.setattr(events,
    "GAZE_CALIBRATION_TASK_CODE", 150)`, a block strobing 150, gives the existing test's calibration counts.
  - `test_describe`: `task_name(2) == "2"`, `task_name(0) == "0"`, `task_name(150, "rf_map") == "rf_map"`.
- [ ] **Step 2: See them fail.** Run `.venv/bin/python -m pytest -q -p no:cacheprovider
  tests/contracts/test_target_position.py tests/contracts/test_events_codec.py tests/nwb/test_describe.py`. Expected:
  FAIL.
- [ ] **Step 3: Implement.**
  - **The calibration check:** `schema/eye.py` reads `events.GAZE_CALIBRATION_TASK_CODE` at call time, through the
    module, never a from-import of the value. Its check is `code is not None and current_task_type == code`.
  - **`task_name`:** returns the rig's name, else `str(code)`.
  - **The `TaskTypeCode` docstring records the retirement:** "1-7 retired 2026-12-03 by the PI's ruling (wl-xcon
    paradigm design §3.2, answer 5b); wl-xcon never strobed them".
  - **The synthetic modules** import `SyntheticTask`.
  - **Migrate the tests,** keeping each one's meaning:
    - a code `2` expected becomes `200`;
    - a name `rf_map` stays where the run record gives it.
- [ ] **Step 4: See them pass.** Run, on 3.11 then 3.13 with every reference set:
  - tests/contracts, tests/synth, tests/nwb, tests/events and tests/timebase;
  - every `tests/schema` file `grep -rln "TaskTypeCode\|task_type" tests/schema` lists;
  - `tests/schema/test_guardrails.py` last.

  Expected: PASS.
- [ ] **Step 5: Commit.** `feat(codes): task codes 1-7 retired, a calibration block by the gaze-calibration task's
  code, synthetic tasks their own`

### Task 2: Read the new run fields

**Files:**
- Modify: `wl_preproc/events/rigruns.py`, in `RigRun` (:160-205) and `read_rig_runs` (:249-330).
- Test: `tests/events/test_rigruns.py`.

**Interfaces:**
- Produces new `RigRun` fields, all defaulting to `None`:
  - `task_file: str | None` (`""` where the key holds no non-empty text);
  - `task_code: int | None`;
  - `paradigm_home: str | None`;
  - `paradigm_also_in: tuple[str, ...] | None`;
  - `config: str | None`;
  - `config_settings: dict | None`;
  - `config_changed_at_start: list[dict] | None`;
  - `config_changed_at_end: list[dict] | None`;
  - `config_version: str | None`;
  - `paradigm_versions: dict | None`;
  - `part_versions: dict | None`.
- **`carries`:** each name joins `carries` when the run is the new form.
- **`new_form`:** `RigRun.new_form: bool` is true when the start row has the `task_file` key.

- [ ] **Step 1: Write the failing tests** in `tests/events/test_rigruns.py`. Each test writes `runs.jsonl` lines
  shaped as wl-xcon §5.9 gives them.
  - `test_a_new_form_run_says_its_paradigm_and_config`: every field reads as written. `task` is the declared name,
    and `config_changed_at_start == [{"name": "reward_ml", "config": 0.2, "run": 0.25}]`.
  - `test_a_run_with_no_config_says_so`:
    - `config`, `config_settings` and both lists are `None`, and `config_version is None`;
    - `task_file` is set and `new_form` is true.
  - `test_an_old_form_run_carries_none_of_them`:
    - with no `task_file` key, every new field is `None` and `new_form` is false;
    - a stray `config` key is reported once and not read.
  - `test_a_killed_run_keeps_its_start_list_and_has_no_end_list`: no end row, so `config_changed_at_end is None` and
    the start list is kept.
  - `test_a_task_file_that_is_not_text_is_still_the_new_form`: `5` and `""` give `task_file == ""` and
    `new_form is True`, and each is reported once.
  - `test_a_malformed_changed_list_is_none_and_said`: an item without `run`, and an item that is `3`, each give `None`
    for that end, with one problem naming `runs.jsonl`, the run and the end.
  - `test_a_new_form_row_that_omits_a_field_reads_it_as_null_and_says_so`: no `paradigm_also_in` gives `None` and one
    problem.
- [ ] **Step 2: See them fail.** Run `.venv/bin/python -m pytest -q -p no:cacheprovider
  tests/events/test_rigruns.py`. Expected: FAIL.
- [ ] **Step 3: Implement**, with the existing `Fields`/`optional.read` kinds (`TEXT`, `TEXTS`, `MAPPING`, `WHOLE`,
  `ANY`). The `config_changed` check is §2a item 4's rule.
- [ ] **Step 4: See them pass.** Run tests/events and `tests/schema/test_guardrails.py`, on 3.11 then 3.13. Expected:
  PASS.
- [ ] **Step 5: Commit.** `feat(rig): each run's paradigm, config and changed settings read from its record`

### Task 3: Store, cross-check and list them

**Files:**
- Modify: `wl_preproc/schema/core.py` (a new `RunConfig` after `RunRecord`), `wl_preproc/schema/events.py` (by
  `record_rows`, :636-646), `wl_preproc/listing/entry.py` (:160-185, :373, :411), `wl_preproc/contracts/protocol.py`
  (`ListedRun`, :734), `docs/schemas/session_listing.json` (re-exported with `wlpp schemas export --out docs/schemas`).
- Test: `tests/listing/test_entry.py`, `tests/contracts/test_protocol.py`, `tests/cli/test_schemas_export.py`,
  `tests/schema/test_session_listing.py`, `tests/events/test_rigruns.py`.

**Interfaces:**
- Consumes: Task 2's `RigRun` fields.
- Produces:
  - **`core.RunConfig(dj.Manual)`, `-> Run`:**
    - `task_file : varchar(1024)`;
    - `paradigm_home = null : varchar(255)`;
    - `config = null : varchar(255)`;
    - `config_version = null : varchar(255)`;
    - `paradigm_also_in`, `config_settings`, `config_changed_at_start`, `config_changed_at_end`,
      `paradigm_versions` and `part_versions`, each `= null : mediumtext`, as JSON text.
    - A row exists only for a measured run with `new_form`.
  - **`events.rigruns.task_code_notes(rig_runs: RigRuns, strobed: dict[int, int]) -> list[str]`:** one note per run
    whose recorded `task_code` is present and differs from its strobed `RUN_START` code. It reads "run N: the rig's
    record says task code A, the stream strobed B".
  - **`ListedRun`** gains these, each `= None`:
    - `task_file: str | None`, `paradigm_home: str | None`, `paradigm_also_in: list[str] | None`;
    - `config: str | None`, `config_version: str | None`, `config_settings: dict | None`;
    - `config_changed_at_start: list[dict] | None`, `config_changed_at_end: list[dict] | None`;
    - `paradigm_versions: dict | None`, `part_versions: dict | None`.

- [ ] **Step 1: Write the failing tests.**
  - `test_task_code_notes`: records `{1: 150, 2: 0}` against strobed `{1: 150, 2: 151}` give exactly the run-2 note.
    A run with no recorded code gives none.
  - `test_entry`, `test_a_listed_run_carries_its_paradigm_and_config`: facts carrying a RunConfig row list its
    fields parsed from JSON. A run without one lists every new field as `None`.
  - `test_protocol`: `ListedRun` accepts the new fields and refuses an unknown one.
  - `test_schemas_export`: the exported `session_listing.json` matches `docs/schemas`, and fails until re-exported.
  - The landed-session listing test is Task 5's (`test_nwb_paradigms.py`), on the synthetic rig's new form.
- [ ] **Step 2: See them fail.** Run `.venv/bin/python -m pytest -q -p no:cacheprovider tests/listing
  tests/contracts/test_protocol.py tests/events/test_rigruns.py`. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - **The event stage** inserts `core.RunConfig` beside `core.RunRecord`, with each value clipped as `_clip` does
    there.
  - **The `task_code_notes` problems** join the run record's problems before the cap of 20.
  - **`build_entry`** reads `RunConfig` as it reads `RunRecord`.
  - **Re-export the schemas.**
- [ ] **Step 4: See them pass.** Run, on 3.11 then 3.13:
  - tests/listing, tests/contracts and tests/cli/test_schemas_export.py;
  - tests/schema/test_session_listing.py, tests/schema/test_events.py and tests/events;
  - `tests/schema/test_guardrails.py` last.

  Expected: PASS.
- [ ] **Step 5: Commit.** `feat(listing): each listed run says its paradigm, config and changed settings, and a
  recorded task code the stream contradicts is said`

### Task 4: Publish them in the NWB file

**Files:**
- Modify: `wl_preproc/nwb/run_record.py` (`RUN_COLUMNS`, :22-68, and `_run_value`, :94-103).
- Test: `tests/nwb/test_run_record.py`.

**Interfaces:**
- Consumes: Task 2's `RigRun` fields and `carries`.
- Produces: runs-table columns of the same names as the listing fields. The structured ones (`paradigm_also_in`,
  `config_settings`, both `config_changed_*`, `paradigm_versions`, `part_versions`) are JSON text.

- [ ] **Step 1: Write the failing tests** in `tests/nwb/test_run_record.py`.
  - `test_a_new_form_run_publishes_its_paradigm_and_config`: each column holds the run's value. The lists are JSON
    text equal to `json.dumps(value, sort_keys=True)`.
  - `test_a_file_of_old_form_runs_gains_no_column`: none of the ten columns appears.
  - `test_a_mixed_file_says_no_config_and_not_recorded_apart`:
    - the new-form run with no config has `task_file != ""` and `config == ""`;
    - the old-form run has `task_file == ""` and `config == ""`.
  - `test_the_descriptions_say_how_no_config_and_not_recorded_differ`: the `config` description contains "no config"
    and "not recorded" and names `task_file`.
- [ ] **Step 2: See them fail.** Run `.venv/bin/python -m pytest -q -p no:cacheprovider
  tests/nwb/test_run_record.py`. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - **Columns:** each is keyed by its `carries` name, as the existing columns are.
  - **Descriptions:**
    - `task_file`: the task file the rig was given; `''` for a run recorded before tasks declared names.
    - `config`: `''` for no config where `task_file` is set, and for not recorded where it is `''`.
    - Each list states its item shape `{name, config, run}`.
- [ ] **Step 4: See them pass.** Run tests/nwb and `tests/schema/test_guardrails.py`, on 3.11 then 3.13. Expected:
  PASS.
- [ ] **Step 5: Commit.** `feat(nwb): each run's paradigm, config and changed settings in the runs table, where
  recorded`

### Task 5: The synthetic rig writes them, and the build reads them

**Files:**
- Modify: `wl_preproc/synth/recipe.py` (`RigRecordSpec`, :307-316, gains `paradigms: bool = False`) and
  `wl_preproc/synth/peripherals.py` (`write_rig_runs`, `_start_fields` and `_end_fields`).
- Create: `tests/schema/test_nwb_paradigms.py`.
- Test: `tests/synth/test_peripherals.py`.

**Interfaces:**
- Consumes: Tasks 1-4.
- Produces: with `paradigms=True`, the synthetic start rows write `task_file` (`"tasks/<name>.py"`), `task_code` (the
  block's `SyntheticTask` value), `paradigm_home` (`"synthetic"`), `paradigm_also_in` (`[]`), and `versions` with
  `config`, `paradigms` and `parts`.
  - **Run 1:** config `"standard"`, its `config_settings`, and one change at each end.
  - **Every other run:** no config.

- [ ] **Step 1: Write the failing tests.**
  - `tests/synth/test_peripherals.py`: a `paradigms=True` recipe's `runs.jsonl` reads back through
    `read_rig_runs` with run 1's config and run 2's `config is None`. A recipe without it writes no `task_file`.
  - `tests/schema/test_nwb_paradigms.py`: a module fixture lands a two-run `paradigms=True` session, builds its
    canonical, and lists it.
    - **`test_the_listing_carries_each_runs_config_and_no_config`:** as Task 3 states it.
    - **`test_the_file_holds_each_runs_paradigm_and_config`:** the rig runs table's `config` reads
      `["standard", ""]`, and `config_changed_at_end` is JSON text for run 1.
    - **`test_the_file_names_each_run_by_its_declared_task`:** the description's runs name `rf_map`.
    - **`test_no_note_says_the_task_codes_disagree`:** no run-record problem names a task code.
- [ ] **Step 2: See them fail.** Run `.venv/bin/python -m pytest -q -p no:cacheprovider
  tests/synth/test_peripherals.py tests/schema/test_nwb_paradigms.py`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: See them pass.** Run, on 3.11 then 3.13:
  - tests/synth;
  - tests/schema/test_nwb_paradigms.py, tests/schema/test_nwb_rig_record.py and tests/schema/test_session_listing.py;
  - `tests/schema/test_guardrails.py` last.

  Expected: PASS.
- [ ] **Step 5: Commit.** `feat(synth): the synthetic rig writes each run's paradigm and config, and the build and
  listing read them`

### Task 6: The records

- [ ] **Amendments block.** Write "the paradigms piece" in `docs/pending-wl-works-amendments.md`. It covers:
  - the listing's fields, the "no config" and "not recorded" rule, and `session_listing.json`'s change;
  - task names, and codes 1-7 retired.
- [ ] **wl-xcon's handover.** Add a section to `HANDOVER-wl-expcontroller.md`:
  - the four asks built;
  - the `task_code` cross-check;
  - the gaze-calibration code awaited.
- [ ] **The handoff.** Write `docs/handoffs/2026-12-03-paradigms.md` in the older minors' layout, with
  `FINAL_REVIEW`, `MINORS` and `SUITE_RESULTS` as placeholders.
- [ ] **Commit.** `docs: the paradigms piece's records`
