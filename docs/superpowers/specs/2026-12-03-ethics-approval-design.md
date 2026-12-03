# The ethics approval and NTS identifier in each NWB file

**Status:** approved by the requester 2026-12-03 ("Accept both, build it"). A short design.

## Intent

wl.works' PI wants each NWB file to state two things:
- the ethics approval (ECD) the animal was under on the session's day;
- the EU Commission's public summary identifier (NTS).

wl.works will hold a register of approvals and send the numbers frozen in the request, as it sends the
experimenter. The ask came from its session wl-works-a3 on 2026-12-03, with its PI's ruling. The requester accepted
both fields and this design.

## Goals

1. **`MetadataBundle` gains two optional fields:** `ethics_approval` and `nts_identifier`.
   - Each is 1 to 64 characters, `None` by default.
   - One that is only white space is a `422`, as `nickname` is.
   - Leaving them out writes no protocol and refuses nothing.
   - Canonical and derivative requests alike.
2. **The file's `protocol`** is `ECD <ethics_approval>; NTS <nts_identifier>`, with only the parts sent. With
   neither, the file has no `protocol`. pynwb's own field is "Experimental protocol, if applicable. E.g., include
   IACUC protocol number".
3. **`GET /nwb`'s description** echoes both in `identity`, as `ethics_approval` and `nts_identifier`, each null where
   not sent.
4. **Each file reads its own activation's request.** That request is stored exactly as received
   (`request.Request.payload`), so no table changes. The values are frozen as sent: a later request changes only the
   files built from it.

## Non-goals

- **Correcting a written file.** wl.works' PI ruled it happens only on a person's press in wl.works. wl.works designs
  that press in its 20b-1c and asked that its wire shape not be fixed before then.
- **Any check of the number's shape.** wl.works' register owns it.

## The cost the PI accepted

A file published on DANDI shows the NTS identifier beside the experimenter's name.

## Records

- `docs/schemas/job_request.json` and `nwb_description.json` are re-exported.
- The protocol document names both fields.
- An amendments block goes to wl.works, with a notice and the commit.

## Approaches

- **Chosen:** read from the stored request, which needs no schema change.
- **Rejected:** new columns on `request.Request`, which would mean an `ALTER` on every deployed host for two values
  the stored payload already holds.
