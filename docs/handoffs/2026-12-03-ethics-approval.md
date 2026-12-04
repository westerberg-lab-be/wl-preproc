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

- **Final:** the reviewer's set-asides stand. Cost if wrong: each is a later minor.
  - A shared request accepts both fields and builds no file.
  - Correction waits for the PI's later press.
  - There is no format check.
  - Inner white space is kept, as `nickname` keeps it.

## The whole-branch review

An Opus whole-branch review over `7051ea2..26da00c`: **with fixes**. No Critical finding, two Important, and six
Minor.
- **I1, fixed (`e7c52af`):** the case of a request stored before the fields existed was untested.
  `request_ethics` now reads a stored payload, and is tested with no metadata, with no keys, and with both.
- **I2, fixed:** the `GET /nwb` section now names `identity`'s two fields within version 3. A description written
  before them lacks both keys.
- **Fixed in the same pass:** M1 to M6, each a text or a placement: the later-request wording, the `409` on a retry,
  the DANDI sentence, the docstring and the amendments count, the reader, and where the validator sits.

## Deferred minors

None.

## The suite

At `e7c52af`, with every reference set: 3967 passed on 3.11 and 3967 passed on 3.13. No test failed on either.

## Deploy

**No table changed.** `job_request.json` and `nwb_description.json` changed. Nothing is installed.

## Still open

- **Correcting a written file on a person's press:** this waits for wl.works' 20b-1c design.

## Told to

- **wl.works (wl-works-a3 and wl-works-da):** at the merge, with the commit.
