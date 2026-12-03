# The ethics approval and NTS identifier in each NWB file

wl.works' PI ruled that each NWB file states the ethics approval (ECD) the animal was under on the session's day,
and the EU Commission's public summary identifier (NTS). The requester accepted both on 2026-12-03.

- **Spec:** `docs/superpowers/specs/2026-12-03-ethics-approval-design.md`.
- **Plan:** `docs/superpowers/plans/2026-12-03-ethics-approval.md`, three tasks, native.
- **Branch:** `feat/ethics-approval`, from main at `7051ea2`.

## What changed

| Task | What | Commit |
|---|---|---|
| 1 | `MetadataBundle` gains `ethics_approval` and `nts_identifier`. `protocol_text` writes the file's `protocol`, and `GET /nwb`'s identity echoes both. Two schema files are re-exported. | `2c573f6` |
| 2 | The builder reads both from the activation's own stored request. Covered by an end-to-end canonical and derivative. | `8dc4c4f` |
| 3 | The protocol document, the amendments block and this handoff. | — |

## Rulings

None beyond the design's.

## The whole-branch review

FINAL_REVIEW

## Deferred minors

MINORS

## The suite

SUITE_RESULTS

## Deploy

**No table changed.** `job_request.json` and `nwb_description.json` changed. Nothing is installed.

## Still open

- **Correcting a written file on a person's press:** this waits for wl.works' 20b-1c design.

## Told to

- **wl.works (wl-works-a3 and wl-works-da):** at the merge, with the commit.
