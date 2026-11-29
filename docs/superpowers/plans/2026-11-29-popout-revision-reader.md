# The pop-out revision reader (XC-543) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Publish wl-xcon's pop-out revision fields in the NWB file:
- each trial's `trial_kind` and `stepped`, and the rig's own `rig_outcome`;
- a run's `specials`;
- an array's `found_by` and `odd_place`;
- each object's `drawn`.

**Architecture:** This follows the console-settings reader (`bd4788f`) field for field.
- The readers in `events/` read each key through a `rigfields` kind and name it in `carries`.
- The writers in `nwb/` add a column only when some row carries its key. The one exception is `rig_outcome`, written
  whenever trial lines exist.

**Tech Stack:** Python 3.11/3.13, pynwb, DataJoint/MySQL (the end-to-end build test), pytest.

**Spec:** `docs/superpowers/specs/2026-11-29-popout-revision-reader-design.md`. wl-xcon's shapes are in its
`docs/pending-wl-preproc-amendments.md`, the section "ANSWERED 2026-11-19 — the pop-out's revision" (wl-xcon main
`293a66e1`; read with `git -C ~/GitHub/wl-xcon show main:<path>`, never its working tree).

## Global Constraints

- **Absent unless carried.** An older recording's files gain only `rig_outcome`. Every other new column is written
  only when some row carries its key. A column written always that an old record lacks raises `KeyError`
  (`nwb/rig_record.py:58-60`).
- **Null values.** `-1` for a null integer or flag, and `''` for null text, as every rig column already writes them.
- **Wrong types.** A value of the wrong type is read as None and reported once by its path, through `rigfields`.
  Values are never validated against a vocabulary.
- **No names.** No person's name reaches any new column.
- **Codes.** Codes 4139-4145 stay unnamed. They are wl-xtasks' range (ADR-0007, `contracts/events.py:25`).
- **Tests.** Every task's covering tests include `tests/schema/test_guardrails.py`. Run 3.11 then 3.13, never in
  parallel. `.venv/bin/python` is 3.11 and `~/.cache/wl-preproc-venv313/bin/python` is 3.13. Use
  `-q -rs -p no:cacheprovider`.
- **Shell.** zsh does not split an unquoted `$VAR`, so write test paths out literally.

## Review Focus

1. **A session mixing lines from before and after the revision.** Columns still appear, with `''`/`-1` on the old
   lines. Task 1 and Task 2 each pin this.
2. **A per-eye array's objects carrying `drawn`.** The `drawn` column covers both eyes' rings, not only a cyclopean
   array. Task 2 pins this.
3. **`found_by` `none` with `target` null.** `target` is `-1` and `odd_place` holds the declared index. On a `look`
   array, `odd_place` is `-1`. Task 2 pins this.
4. **The stimulus entry's own `drawn`** (a Blank) must stay distinct from an object's new `drawn`. Neither may
   overwrite the other, and the `stimuli` table keeps its required `drawn`. Task 2 pins this.
5. **`specials` null on a start row that carries the key.** The column is written, and that run's value is `''`.
   Task 3 pins this.

---

### Task 1: The trial line's kind, whether it stepped, and the rig's outcome

**Files:**
- Modify: `wl_preproc/events/rigtrials.py` (`OPTIONAL` :228, `RigTrial` :244)
- Modify: `wl_preproc/nwb/trial_record.py` (`COLUMNS` :28, `_value` :79, `record_columns` :115)
- Test: `tests/events/test_rigtrials.py`, `tests/nwb/test_writers.py` (or wherever `record_columns` is unit-tested; grep
  `record_columns` under `tests/`)

**Interfaces:**
- Produces: `RigTrial.trial_kind: str | None = None` and `RigTrial.stepped: bool | None = None`. They are read through
  `OPTIONAL` as `"trial_kind": TEXT` and `"stepped": BOOLEAN`, so `carries` names them when present.
- Produces: trial columns `trial_kind`, `stepped` and `rig_outcome` in `COLUMNS`, with these descriptions:
  - `trial_kind`: "The kind of trial it was, as the rig's record says: normal or a special kind's name (target_absent,
    odd_place_empty, distractor_alone, odd_one_alone; '' for a task that declares no special trials, or if not
    recorded)."
  - `stepped`: "1 when its outcome counted on its block's staircase, 0 when it moved nothing on it (a special trial, a
    value a person held, or an outcome that is neither success nor failure); -1 where its block has no staircase, the
    trial has no line, or its line does not say."
  - `rig_outcome`: "How the trial ended in the rig's own word, as its record says (correct, correct_reject,
    false_alarm and the others): outcome is the one its codes strobed, so a held catch is correct there and
    correct_reject here ('' where the trial has no line)."
- `rig_outcome` is not optional on the line. `record_columns` writes it whenever some trial has a matched line.

- [ ] **Step 1: Write the failing tests.** Three in `tests/events/test_rigtrials.py`, with lines from `_line_c3`:

```python
def test_a_line_since_the_pop_out_revision_says_its_kind_and_whether_it_stepped(tmp_path):
    rows = [_line_c3(1, 0, trial_kind="target_absent", stepped=False, outcome="correct_reject"),
            _line_c3(2, 1, trial_kind="normal", stepped=True), _line_c3(3, 2, trial_kind=None, stepped=None)]
    record = read_rig_trials(_record(tmp_path, rows), "pico")
    a, b, c = record.trials
    assert (a.trial_kind, a.stepped, a.outcome) == ("target_absent", False, "correct_reject")
    assert (b.trial_kind, b.stepped) == ("normal", True) and (c.trial_kind, c.stepped) == (None, None)
    assert {"trial_kind", "stepped"} <= a.carries and record.problems == ()

def test_a_line_before_the_revision_carries_neither(tmp_path):
    trial = read_rig_trials(_record(tmp_path, [_line_c3(1, 0)]), "pico").trials[0]
    assert trial.trial_kind is None and trial.stepped is None
    assert not {"trial_kind", "stepped"} & trial.carries

def test_a_kind_or_step_it_cannot_read_is_none_and_said(tmp_path):
    record = read_rig_trials(_record(tmp_path, [_line_c3(1, 0, trial_kind=3, stepped="yes")]), "pico")
    assert record.trials[0].trial_kind is None and record.trials[0].stepped is None
    assert any("trial_kind" in p for p in record.problems) and any("stepped" in p for p in record.problems)
```

One test where `record_columns` is tested, for two matched trials and one unmatched trial, with one revision line and
one older line:

```python
def test_kind_stepped_and_the_rigs_outcome_are_columns(...):
    # trial 1 matched to a revision line (target_absent, stepped False, outcome correct_reject),
    # trial 2 matched to a pre-revision line (outcome correct), trial 3 unmatched
    assert columns["trial_kind"] == ["target_absent", "", ""]
    assert columns["stepped"] == [0, -1, -1]
    assert columns["rig_outcome"] == ["correct_reject", "correct", ""]

def test_only_the_rigs_outcome_is_new_on_an_older_record(...):
    # every matched line pre-revision
    assert "rig_outcome" in columns and "trial_kind" not in columns and "stepped" not in columns
```

- [ ] **Step 2: Run them and see them fail.** Run
  `.venv/bin/python -m pytest -q -p no:cacheprovider tests/events/test_rigtrials.py <the record_columns test file>`.
  Expected: the new tests FAIL with `AttributeError` or `KeyError` (`trial_kind`).
- [ ] **Step 3: Implement.**
  - Add the two `OPTIONAL` entries, under a comment naming XC-543, accepted 2026-11-19, with `kind` renamed
    `trial_kind` at our ask.
  - Add the two `RigTrial` fields.
  - Add the three `COLUMNS` entries with the descriptions above, `rig_outcome` first.
  - In `_value`, treat `stepped` as a flag beside `shown`, so it is `-1` when there is no line, and return
    `rig.outcome` for `rig_outcome`.
  - In `record_columns`, add `rig_outcome` to `carried` when any `rig` is not None.
- [ ] **Step 4: Run the tests.** Run the Step 2 command plus `tests/schema/test_guardrails.py`, on 3.11 then 3.13.
  Expected: PASS.
- [ ] **Step 5: Commit.** `feat(rig): a trial line's kind, whether it stepped, and the rig's own outcome are published`

### Task 2: An array's `found_by` and `odd_place`, and each object's `drawn`

**Files:**
- Modify: `wl_preproc/events/rigtrials.py` (`AsDrawn` :120, `Stimulus` :131, `_as_drawn` :174, `_places` :180,
  `_stimuli` :191)
- Modify: `wl_preproc/nwb/stimuli.py` (`stimulus_rows` :67)
- Modify: `wl_preproc/nwb/rig_record.py` (`OPTIONAL_COLUMNS` :61, `TABLES` `stimuli` and `stimulus_objects`)
- Test: `tests/events/test_rigtrials.py`, `tests/nwb/test_stimuli.py`

**Interfaces:**
- Produces: `Stimulus.found_by: str | None = None` and `Stimulus.odd_place: int | None = None`, read as `TEXT` and
  `WHOLE` with `field="stimuli[].found_by"` and `field="stimuli[].odd_place"`.
- Produces: `AsDrawn.drawn: bool | None = None` for an object, read as `BOOLEAN` in `_as_drawn` with
  `field=f"{field}.drawn"`.
  - An entry's own `as_drawn.drawn` stays None, because the entry's `drawn` is `Stimulus.drawn`. So `_as_drawn` takes
    a keyword `object_drawn: bool`, and only `_places` passes `True`.
- Produces: tokens in `Stimulus.carries`:
  - `"found_by"` and `"odd_place"` when the entry has the key;
  - `"object_drawn"` when any of its objects, either eye's included, has `drawn`.
- Produces: in `stimulus_rows`, each gate is session-wide, as `console` is.
  - `revision = any("found_by" in s.carries or "odd_place" in s.carries ...)` adds `found_by` (`''` if None) and
    `odd_place` (`-1` if None) to every entry row.
  - `object_drawn = any("object_drawn" in s.carries ...)` adds `drawn` (`1`/`0`/`-1`) to every object row.
- Produces: `rig_record.py`.
  - `OPTIONAL_COLUMNS = frozenset((*CONSOLE_KEYS, "found_by", "odd_place", "drawn"))`. `drawn` is optional only in
    `stimulus_objects`. The `stimuli` rows always carry their own required `drawn`, so the rule
    `field not in OPTIONAL_COLUMNS or field in rows[0]` keeps it there. Add a comment saying so.
  - `stimuli` gains, after `target`:
    - `("found_by", "How an array's target is found: look (gaze reaches it), cue, or none (an array with no target, a catch) ('' for one stimulus, or if not recorded).")`
    - `("odd_place", "For an array found by none, the index among its objects of the place an odd one would hold (-1 for any other array, one stimulus, or if not recorded).")`
  - `target`'s text becomes "An array's target, its index among its objects (-1 if none: an array found by none has no
    target, and odd_place holds the place declared for one)."
  - `stimulus_objects` gains `("drawn", "1 when the object was drawn, 0 for a place left empty (-1 if not recorded).")`.

- [ ] **Step 1: Write the failing tests.**
  - In `tests/events/test_rigtrials.py`, `test_an_array_says_how_its_target_is_found_and_which_places_are_drawn`:
    - an array `{"found_by": "none", "target": None, "odd_place": 1, "objects": [{"x": 1.0, "drawn": True}, {"x": 2.0, "drawn": False}]}`
      reads `found_by == "none"`, `target is None`, `odd_place == 1`, and `objects_as_drawn` drawn values
      `(True, False)`;
    - a `look` array reads `odd_place is None`;
    - the entry's own `as_drawn.drawn is None` and `stimulus.drawn` is the entry's;
    - `carries` holds `found_by`, `odd_place` and `object_drawn`.
  - Also there: a per-eye array whose left ring's objects carry `drawn` sets `object_drawn`, and its
    `eye_objects_as_drawn` carry the values.
  - Also there: a wrong-typed `found_by` or object `drawn` is None and said by its path.
  - In `tests/nwb/test_stimuli.py`, `test_found_by_odd_place_and_drawn_are_columns_only_when_carried`. With a revision
    line and an older line in one session:
    - entry rows carry `found_by` (`"none"`, then `""`) and `odd_place` (`1`, then `-1`), and `target` is `-1` on the
      none array;
    - object rows carry `drawn` (`1`, `0`, then `-1` for the older line's objects).
  - Also there: with only older lines, no row has `found_by`, `odd_place` or an object `drawn`, and entry rows keep
    their own `drawn`.
- [ ] **Step 2: Run them and see them fail.** Run
  `.venv/bin/python -m pytest -q -p no:cacheprovider tests/events/test_rigtrials.py tests/nwb/test_stimuli.py`.
  Expected: the new tests FAIL.
- [ ] **Step 3: Implement** to the interfaces above, and update the docstrings of `AsDrawn` and `Stimulus`.
- [ ] **Step 4: Run the tests.** Run the Step 2 command plus `tests/nwb/test_writers.py` and
  `tests/schema/test_guardrails.py`, on 3.11 then 3.13. Expected: PASS.
- [ ] **Step 5: Commit.** `feat(rig): an array says how its target is found and the place an odd one holds, and each object whether it was drawn`

### Task 3: A run's `specials`

**Files:**
- Modify: `wl_preproc/events/rigruns.py` (`RigRun` :163, the start-row read :290-298)
- Modify: `wl_preproc/nwb/run_record.py` (`RUN_COLUMNS` :21, `_run_value` :91)
- Test: `tests/events/test_rigruns.py`, and the `run_record` unit tests (grep `run_record(` under `tests/nwb`)

**Interfaces:**
- Produces: `RigRun.specials: dict | None = None`, read as `optional.read(row, "specials", MAPPING)`. `"specials"` is
  in the start row's `carries` names.
- Produces: `RUN_COLUMNS["specials"] = ("specials", "Each special trial kind its task declares, by name, with the
  setting that gives its share of trials and the structure it plays, as JSON text; the keys are sorted as the rig
  writes every row, so the order of the draw is the task's, not this ('' for a task that declares none, or if not
  recorded).")`. `_run_value` writes it as JSON text with `_text`.

- [ ] **Step 1: Write the failing tests.**
  - `test_a_run_says_its_special_trials`: a start row with
    `"specials": {"target_absent": {"share": "target_absent_percent", "structure": "target_absent"}}` reads to that
    dict and `"specials" in run.carries`. A start row with `"specials": None` reads None and still carries
    `"specials"`. A start row without the key carries nothing.
  - In the run-record tests: the column holds the JSON text, `''` for the null run, and is absent when no run carries
    the key.
- [ ] **Step 2: Run them and see them fail.** Run
  `.venv/bin/python -m pytest -q -p no:cacheprovider tests/events/test_rigruns.py <run_record test file>`.
  Expected: FAIL.
- [ ] **Step 3: Implement** to the interfaces. Add `"specials"` beside `color_sets` in the read, in `carries` and in
  `_run_value`'s JSON list.
- [ ] **Step 4: Run the tests.** Run the Step 2 command plus `tests/schema/test_guardrails.py`, on 3.11 then 3.13.
  Expected: PASS.
- [ ] **Step 5: Commit.** `feat(rig): a run says the special trials its task declares`

### Task 4: The synthetic rig writes the revision, through the builder; and the records

**Files:**
- Modify: `wl_preproc/synth/peripherals.py`. The trial row is at about :270-280 and :315, the arrays at :190-202, and
  the start row at :368 and :416.
- Modify: `tests/synth/test_peripherals.py` and `tests/schema/test_nwb_console_settings.py`
- Modify: `wl_preproc/contracts/protocol.py` (`PositionsReopen` :478, `ListedReopen` :897); re-export `docs/schemas`
- Modify: `HANDOVER-wl-expcontroller.md`, `docs/pending-wl-works-amendments.md`; create
  `docs/handoffs/2026-11-29-popout-revision-reader.md`

**Interfaces:**
- Consumes: Tasks 1-3's columns.
- **The synthetic rig.** wl-xcon wrote the revision in the same console build as its console settings (wl-xcon main
  `293a66e1`, "Merge the console build: ... the revised pop-out"). So the synthetic rig writes the revision's fields
  exactly when it writes the console fields (`recipe.rig_record.console`), in wl-xcon's shapes:
  - every trial line carries `trial_kind` (`"normal"`, except one trial per console session that is
    `"target_absent"`, with outcome `"correct_reject"`) and `stepped` (`false` on the special, otherwise as the
    block's staircase would say; `null` with no staircase);
  - every `search` array carries `found_by` (`"look"`, and `"none"` with `target: null` and `odd_place: 0` on the
    special) and each object's `drawn: true`;
  - the start row carries
    `"specials": {"target_absent": {"share": "target_absent_percent", "structure": "target_absent"}}`.
  - The special trial's event stream is untouched: its coded outcome stays as the synthetic stream strobes it.
- **The reason's wording.**
  - `PositionsReopen`'s docstring becomes: "`reason` is wl.works' account of the change, which it writes itself from
    the correction with no typed text and no names (its montages adoption, answer 11, 2026-11-29): stored and listed
    in `GET /sessions`, never put in an NWB file."
  - `ListedReopen`'s becomes: "One reopen of the session's positions: the seq it opened at, wl.works' account of the
    change, and when."
  - Re-export with `.venv/bin/wlpp schemas export --out docs/schemas` and commit what changed.

- [ ] **Step 1: Write the failing tests.**
  - In `tests/synth/test_peripherals.py`: a console recipe's trials carry `trial_kind` and `stepped`, exactly one is
    `target_absent` with outcome `correct_reject`, and its search array is `found_by` `"none"` with target null and
    `odd_place` 0. The start row carries `specials`. A non-console recipe carries none of these.
  - In `tests/schema/test_nwb_console_settings.py`, `test_special_trials_and_how_each_array_is_found`, on the built
    file:
    - the trials table has `trial_kind`, `stepped` and `rig_outcome`, with exactly one `target_absent` row whose
      `rig_outcome` is `correct_reject`;
    - the `stimuli` table has `found_by` and `odd_place`, and that trial's search entry is `none` with `target` `-1`
      and `odd_place` `0`;
    - `stimulus_objects` has `drawn`, all `1`;
    - the runs table has `specials` as JSON text.
- [ ] **Step 2: Run them and see them fail.** Run
  `.venv/bin/python -m pytest -q -p no:cacheprovider tests/synth/test_peripherals.py tests/schema/test_nwb_console_settings.py`.
  Expected: FAIL.
- [ ] **Step 3: Implement the synthetic rig to the interfaces.** Then grep every test that counts the synthetic
  rig's trial outcomes or rows (`grep -rn "CONSOLE_RIG\|console=True" tests`) and migrate any expectation the special
  trial changes. That migration is part of this task.
- [ ] **Step 4: Run the tests.** Run Step 2's files plus `tests/cli/test_synth_cli.py`, `tests/schema/test_daemon.py`,
  `tests/nwb/test_writers.py`, `tests/events` and `tests/schema/test_guardrails.py`, on 3.11 then 3.13. Expected: PASS.
- [ ] **Step 5: Fix the reason's wording and re-export the schemas.** Then run `tests/cli/test_schemas_export.py`,
  `tests/contracts/test_protocol.py` and `tests/responder/test_protocol_document.py` on both interpreters. Expected:
  PASS.
- [ ] **Step 6: Write the records.**
  - `HANDOVER-wl-expcontroller.md`: XC-543's reader built. List the fields read and where each is published.
  - `docs/pending-wl-works-amendments.md`: one block, "Added by the pop-out revision reader (2026-11-29)". It names the
    new NWB columns (`trial_kind`, `stepped`, `rig_outcome`, `found_by`, `odd_place`, the object `drawn`, `specials`)
    and the reason's corrected wording. It says plainly that no pinned shape changed and that only two schema files'
    descriptions did.
  - The handoff, laid out like `docs/handoffs/2026-11-28-console-settings-reader.md`, with FINAL_REVIEW and
    SUITE_RESULTS left as placeholders.
- [ ] **Step 7: Commit.** `feat(synth): the synthetic rig writes the pop-out revision, and the records`
