# Demo Marking Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A session whose `config.json` carries wl-xcon's `demo` says it is a demo, naming what stood in for the eye.
It says so in the listing, the NWB file's session description and `GET /nwb`.

**Architecture:** The session kind's path, end to end: `events/rigsession.py` reads it, a new `core.SessionDemo` stores
it, `listing/entry.py` lists it, and `nwb/gather.py` and `nwb/describe.py` describe it.

**Tech Stack:** pydantic, DataJoint, pynwb, pytest. **Spec:** `docs/superpowers/specs/2026-12-05-demo-marking-design.md`.

## Global Constraints

- **A demo is never refused,** and is landed and built like any session.
- **The key's presence marks a demo.** An unreadable part is null and reported, never a reason it is not a demo.
- **Tests:** guardrails last in every covering run; 3.11, then 3.13. No person's name in any text.

## Review Focus

1. **A `demo` that is not an object.** The session is a demo, every part is null, and it is reported (Task 1).
2. **A session with no `demo`** gains no row, a null `demo`, and no sentence (Tasks 1 and 2).
3. **A `config.json` of another animal carrying `demo`.** Nothing of it is kept, as today (Task 1).

---

### Task 1: Read, store and list it

**Files:**
- Modify: `wl_preproc/events/rigsession.py`, `wl_preproc/schema/core.py` (`SessionDemo` after `SessionRecord`) and
  `wl_preproc/schema/events.py` (by the `SessionRecord` insert).
- Modify: `wl_preproc/listing/entry.py`, `wl_preproc/contracts/protocol.py` (`ListedDemo`, `SessionEntry.demo`) and
  `docs/schemas` (re-export).
- Test: `tests/events/test_rigsession.py`, `tests/listing/test_entry.py`, `tests/contracts/test_protocol.py` and
  `tests/cli/test_schemas_export.py`.

**Interfaces:**
- `RigDemo(gaze: str | None, noise_deg: float | None, stand_in_housings: bool | None)`, and
  `RigSession.demo: RigDemo | None = None`.
- `SessionFacts.demo: dict | None = None` (the `core.SessionDemo` row), and `ListedDemo`, its three fields.

- [ ] **Tests first.** Read a demo; a non-object demo; a wrong-typed part; no demo; another animal's. The listing
  lists the demo or null. `SessionEntry` accepts `demo`. The export holds `demo`, and the committed copy matches.
- [ ] **Implement, then run on 3.11 and then 3.13:** tests/events, tests/listing, tests/contracts,
  tests/cli/test_schemas_export.py and guardrails. Commit.

### Task 2: Describe it in the NWB file, and end to end

**Files:**
- Modify: `wl_preproc/nwb/gather.py`, `wl_preproc/nwb/describe.py` (`demo_sentence`, the description's `demo`),
  `wl_preproc/contracts/nwb_description.py` (`DemoInfo`, `NwbDescription.demo`), `wl_preproc/synth/recipe.py` and
  `wl_preproc/synth/peripherals.py` (`RigRecordSpec.demo`).
- Test: `tests/nwb/test_describe.py`, `tests/synth/test_peripherals.py`, and a new `tests/schema/test_nwb_demo.py`.

**Interfaces:**
- `demo_sentence(demo: dict) -> str`.

- [ ] **Tests first.**
  - The sentence, in full and with each part unrecorded.
  - The description's `demo`.
  - The synthetic rig writes the key.
  - **End to end:** a demo lands, its listing says `demo`, and its file's session description ends with the
    sentence. A session that is not a demo has `demo` null.
- [ ] **Implement.** Run on 3.11, then 3.13: tests/nwb, tests/synth, tests/schema/test_nwb_demo.py,
  tests/schema/test_session_listing.py and guardrails. Commit.

### Task 3: The records

- [ ] The protocol document (`GET /sessions` and `GET /nwb`, within version 3), the amendments block, and the
  handoff with placeholders. Commit.
