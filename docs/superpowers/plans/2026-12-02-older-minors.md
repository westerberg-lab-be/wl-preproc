# The older minors Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix the 35 re-checked deferred minors and wl-xcon's XC-565 wording, as the spec's table says, test-first
wherever there is behaviour.

**Architecture:** Five tasks, each a group of rows by the modules they touch, then a records task. Each row's "fix" column
is its requirement. A row whose premise is false when the code is read is reported, not fixed.

**Tech Stack:** Python 3.11 and 3.13, DataJoint/MySQL, pynwb, pytest.

**Spec:** `docs/superpowers/specs/2026-12-02-older-minors-design.md`. Its appendix table holds every row: id, where, what,
fix and size.

## Global Constraints

- Every row is fixed exactly as its "fix" column says, and nothing more.
- A text row changes text only. A behaviour row gets a test that fails first.
- Each task's covering tests include `tests/schema/test_guardrails.py`, run last. Run 3.11, then 3.13, never in
  parallel. Write test paths out literally.
- Any change to `pyproject.toml` or `wl.yaml` runs `wl-check`. Dependencies are floors, not ceilings. A pin needs a `why`.
- No person's name in any text.

## Review Focus

1. **b43, a subject's sex.** A known sex must never be overwritten by 'U'. A session with no sex stated keeps writing 'U'.
2. **b14, `segment_id` collation.** Two ids that differ only in case must stay distinct, or be refused loudly. Neither
   may merge silently.
3. **b7, a rig line that joins no stream trial.** It must leave a note. Its `color_realized` must not vanish silently.
4. **b1, `fill_lost`.** A lost or NaN position is never kept as a fill value.
5. **XC-565.** The ring and bar wording holds for recordings before 2026-12-01, and a fixed colour still writes null.

---

### Task 1: The rig record's texts and joins (a1, a2, a3, a4, a5, a6 with the bar, b7, b8)

Files: events/rigrecords.py, events/rigtiming.py, nwb/rig_record.py, nwb/run_record.py, nwb/conditions.py,
events/rigsession.py, and their tests under tests/events and tests/nwb.

- [ ] For each row, fix it as the spec's table says. Write a test first for b7 and b8, and for a1, a2, a4 and a5,
  whose notes are behaviour.
- [ ] a6: the four light texts and the comments at rig_record.py:58-62 and rigtrials.py:169 say: "and, before wl-xcon's
  XC-565 (2026-12-01), a ring or a bar drawn in a color set's light". Pin it in tests/nwb/test_stimuli.py.
- [ ] b8: read wl-xcon's XC-502 demo key (`git -C ~/GitHub/wl-xcon show origin/main:<path>`, never its working tree)
  before writing anything. If its shape is not what the row says, report the row as false.
- [ ] Run tests/events, tests/nwb and test_nwb_console_settings, with guardrails last, on both interpreters. Commit.

### Task 2: The NWB file's descriptions and the subject (a7, a10, a12, a26, a27, a28, b43)

Files: nwb/eye.py, nwb/gather.py, schema/core.py (comment only), nwb/session.py, nwb/probes.py, and their tests.

- [ ] Texts as the table says. b43 is test-first, per Review Focus 1.
- [ ] Run tests/nwb, the reference-gated NWB files with every reference set, and guardrails last, on both. Commit.

### Task 3: Timebase and eye (a11, a13, b1, b12, b13, b15, b21, b26, b29)

Files: timebase/analog_copy.py, schema/timebase.py, eye/detect/validity.py, timebase/clock.py, timebase/intan.py,
timebase/bridges.py, and their tests.

- [ ] Texts as the table says. Behaviour rows are test-first; b1 follows Review Focus 4.
- [ ] Run tests/timebase, tests/eye, and the reference-gated eye and timebase files with every reference set, then
  guardrails last, on both. Commit.

### Task 4: CLI, montages, responder, synthetic and contracts (b9, b10, b11, b20, b34, b36, b42)

Files: cli/main.py, montage/edges.py, responder/jobs.py, synth/recipe.py, contracts/sidecar.py, and their tests.

- [ ] Each test-first.
- [ ] Run tests/cli, tests/montage, tests/responder, tests/synth and tests/contracts, with guardrails last, on both.
  Commit.

### Task 5: The schema's collation, the protocol and the manifest (b14, a22, a25, b44)

Files: schema/core.py, docs/ops/lab-host-protocol.md, wl.yaml, pyproject.toml, and their tests.

- [ ] b14 is test-first, per Review Focus 2. Development databases are rebuilt, never migrated.
- [ ] a25 and b44: declare `h5py` and `hdmf` as floors, and state the NWB version pynwb writes. Run `wl-check`.
- [ ] Run tests/schema and tests/responder/test_protocol_document.py, with guardrails last, on both. Commit.

### Task 6: The records

- [ ] Write docs/handoffs/2026-12-02-older-minors.md, listing each row's fate: fixed with its commit, or left with why.
  FINAL_REVIEW and SUITE_RESULTS stay as placeholders.
- [ ] Add a block to docs/pending-wl-works-amendments.md if a text wl.works reads changed. Add a section to
  HANDOVER-wl-expcontroller.md for the XC-565 wording and b8.
- [ ] Commit.
