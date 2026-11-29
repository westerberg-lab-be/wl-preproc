# The pop-out revision reader (XC-543): design

**Status:** approved by the requester 2026-11-29. Short design: a small change on an existing pattern.

## Intent

wl-xcon's pop-out revision (its backlog XC-543) adds the following to its records, in the shapes wl-preproc accepted on
2026-11-19 (wl-xcon `docs/pending-wl-preproc-amendments.md`, the section "ANSWERED 2026-11-19 — the pop-out's revision",
read at wl-xcon main `293a66e1`):
- special trials (`trial_kind`);
- whether a trial counted on its staircase (`stepped`);
- the run's declared specials (`specials`);
- how an array's target is found (`found_by`), and the place an odd one would hold when there is none (`odd_place`);
- whether each place was drawn (`objects[].drawn`).

Today wl-preproc drops every one of these without a word (`events/rigtrials.py` and `events/rigruns.py` read fixed
keys). An analysis of the NWB file cannot tell a special trial from a normal one, a catch from a search, or an empty
place from a drawn one. This piece publishes them.

The trials table's `outcome` comes from the event codes (`events/assemble.py`). wl-xcon strobes a held catch
(`correct_reject`) as `TRIAL_CORRECT` and a broken one (`false_alarm`) as `TRIAL_ERROR`, so its own word for the
outcome is lost. **The requester chose (2026-11-29) to publish the rig's own outcome as well.**

## Goals

1. **Trial columns `trial_kind` and `stepped`.**
   - `trial_kind` is text: `normal`, a special kind's name, or empty for null.
   - `stepped` is `1`/`0`/`-1` (true, false, null), as the stimulus `drawn` is written.
   - Both are optional fields of the trial line, and each column is written only when some line of the session carries
     its field.
2. **A trial column `rig_outcome`**: the trial line's required `outcome`, the rig's own word for how the trial ended,
   beside the coded `outcome`.
   - It is written whenever the session has rig trial lines. A recording from before the revision gains this one
     column too.
3. **The start row's `specials`**, read as a mapping and published in the runs table as JSON text when a run carries
   it.
   - Its description says the keys arrive sorted (wl-xcon's `record.run_row` sorts every row), so the order of the
     draw is the task's, not the row's.
4. **Stimulus columns `found_by` and `odd_place`.**
   - `found_by` is text. `odd_place` is an integer, `-1` when null.
   - Both are written only when some entry carries them.
   - The `target` column's description adds that `-1` with `found_by` `none` means the array has no target, and that
     `odd_place` holds the place declared for one.
5. **An object column `drawn`** (`1`/`0`/`-1`), written only when some object carries it, so a place left empty reads
   as not drawn.

## Non-goals

- **Naming codes 4139-4145.** They are wl-xtasks' range (ADR-0007), and wl-preproc names nothing there.
- **A reaction time.** wl-preproc derives none, so nothing moves to `GO_CUE`.
- **The new settings.** `go_delay`, `fix_look`, `fix_act_look`, `fix_color` and `fix_act_color` already pass through
  `params` as settings, and no change is needed.
- **The go itself.** It is a `fix` entry of kind `update` with `changed: ["looks"]`, which the stimulus reader already
  reads.
- **Validating `trial_kind`'s or `found_by`'s values.** They are written as given, as `structure` is. A value of the
  wrong type is read as null and reported once, as every optional field is.

## Anti-goals

- An older recording's files must not change, except for the one `rig_outcome` column. Every other new column is
  absent unless carried. A column always written that an old record lacks would raise `KeyError` (the comment at
  `nwb/rig_record.py:58-60`).
- No person's name in any new column. None of these fields carries one.

## Approach

There is one sensible way: the console-settings reader's pattern (`bd4788f`).
- Fields are read through `rigfields` kinds into the `OPTIONAL` tables.
- `carries` records presence.
- Columns are added only when carried, and are listed in `OPTIONAL_COLUMNS` with a description in `nwb/rig_record.py`
  and `nwb/trial_record.py`.

The alternative is to write every new column always, with empty values on old records. It was rejected because it
changes every older file and falsifies "absent means not recorded".

## Tests and records

- **Tests.** The synthetic record writer (`synth/peripherals.py`) and the inline trial lines of
  `tests/events/test_rigtrials.py` and `tests/events/test_rigruns.py` gain these fields in wl-xcon's exact shapes. That
  keeps the fixtures true to the record (the fix-the-fixture rule). A file without them proves the columns stay absent.
- **Records:**
  - `HANDOVER-wl-expcontroller.md` notes XC-543's reader built.
  - The reopen schemas' wording of `reason` rides on this branch. wl.works generates the reason itself, from the change
    (its montages adoption, answer 11, 2026-11-29). That fix changes descriptions only.
  - wl-xcon and wl.works are told the new NWB columns.

## Left to the builder

The exact column descriptions, where `specials` sits in the runs table's code, and which test file holds each case.
