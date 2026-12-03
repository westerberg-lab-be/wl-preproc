# Ethics Approval Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Carry wl.works' `ethics_approval` and `nts_identifier` from the request into `NWBFile.protocol` and
`GET /nwb`'s description.

**Architecture:**
- The request contract gains two optional fields.
- The builder reads them from the activation's stored request payload.
- `nwb/session.py::new_file` sets `protocol`, and `describe` echoes both.

**Tech Stack:** pydantic, pynwb, DataJoint, pytest. **Spec:** `docs/superpowers/specs/2026-12-03-ethics-approval-design.md`.

## Global Constraints

- **Field bounds:** each field is 1 to 64 characters. White space alone is a `422`.
- **When neither is sent:** the file has no `protocol` and nothing is refused.
- **The protocol string:** exactly `ECD <a>; NTS <b>`, with only the parts sent.
- **Tests:** guardrails last in every covering run; 3.11, then 3.13. No person's name in any text.

## Review Focus

1. **A derivative built from a request without the fields, beside a canonical with them.** Each file takes its own
   request's values. Task 2 pins this.
2. **A request stored before these fields existed.** It has no key, and reads as none. Task 2 pins this through the
   payload reader.
3. **Only one of the two sent.** The protocol names only that one. Task 1 pins this.

---

### Task 1: The contract, the protocol string and the description

**Files:**
- Modify: `wl_preproc/contracts/protocol.py` (`MetadataBundle`), `wl_preproc/contracts/nwb_description.py`
  (`Identity`), `wl_preproc/nwb/session.py` (`new_file`), `wl_preproc/nwb/describe.py`, and `docs/schemas` (re-export).
- Test: `tests/contracts/test_protocol.py`, `tests/nwb/test_describe.py`, `tests/nwb/test_writers.py` (or wherever
  `new_file` is tested), and `tests/cli/test_schemas_export.py`.

**Interfaces:**
- **Produces:** `nwb.session.protocol_text(ethics_approval: str | None, nts_identifier: str | None) -> str | None`.
- **Consumes:** `new_file`'s `session` dict gains `ethics_approval` and `nts_identifier`, and `Identity` gains both,
  each `str | None = None`.

- [ ] **Write the failing tests.**
  - `test_a_bundle_takes_an_ethics_approval_and_an_nts_identifier`: both accepted; `""`, `"  "` and 65 characters are
    each refused.
  - `test_protocol_text`:
    - `("ECD-1", "NTS-BE-2")` gives `"ECD ECD-1; NTS NTS-BE-2"`;
    - `("ECD-1", None)` gives `"ECD ECD-1"`;
    - `(None, "NTS-BE-2")` gives `"NTS NTS-BE-2"`;
    - `(None, None)` gives `None`.
  - **A `new_file` test:** the file's `protocol` is the text, and is `None` without either field.
  - **A `describe` test:** `identity` echoes both.
  - **The export test:** `job_request.json` and `nwb_description.json` name both, and the committed copies match.
- [ ] **See them fail, implement, see them pass.** Run on 3.11, then 3.13: tests/contracts, tests/nwb,
  tests/cli/test_schemas_export.py, and guardrails. Commit: `feat(nwb): a request's ethics approval and NTS
  identifier, the file's protocol`.

### Task 2: The builder reads them from the activation's request, end to end

**Files:**
- Modify: `wl_preproc/nwb/gather.py` (by `requested_by`, :1058).
- Modify: `tests/schema/test_nwb_probes.py::_canonical`, which gains `metadata_extra: dict | None = None`.
- Create: `tests/schema/test_nwb_ethics.py`.

- [ ] **Write the failing tests.**
  - **The module fixture:** one session; a canonical whose request sends both fields; a derivative over run 1 whose
    request sends neither.
  - `test_the_canonical_file_states_its_ethics_approval`: the protocol and the description's identity carry both.
  - `test_a_file_built_from_a_request_without_them_states_none`: the derivative's protocol is `None`, and both
    identity fields are `None`.
- [ ] **See them fail, implement, see them pass.**
  - **Implementation:** read `payload["metadata"].get("ethics_approval")` and `.get("nts_identifier")`, so a payload
    stored before the fields existed reads as none.
  - **Run, on 3.11 then 3.13:** tests/schema/test_nwb_ethics.py, tests/schema/test_nwb_build.py and guardrails.
  - **Commit:** `feat(nwb): each file states its own request's ethics approval`.

### Task 3: The records

- [ ] **The protocol document:** name both fields beside `experimenter`, and record that a written file is not yet
  corrected.
- [ ] **The amendments block:** "the ethics approval fields" in `docs/pending-wl-works-amendments.md`.
- [ ] **The handoff:** `docs/handoffs/2026-12-03-ethics-approval.md`, with placeholders.
- [ ] **Commit.**
