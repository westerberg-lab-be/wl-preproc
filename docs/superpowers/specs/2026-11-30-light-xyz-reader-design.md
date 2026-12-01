# The light reader (`light_xyz_cd_m2`, wl-xcon's XC-562): design

**Status:** approved by the requester 2026-11-30. Short design, on the console-settings pattern.

## Intent

The rig now writes the light it drew each look with. Since 2026-11-29, wl-xcon writes `light_xyz_cd_m2` beside
`light_xy` on every `stimuli[]` and `objects[]` entry that writes `light_xy`, an eye's own objects included. It is
the CIE 1931 XYZ in cd/m² of the light the rig drew that look with, and it is null exactly where `light_xy` is null.
The source is wl-xcon main `d05b736e`, which merged `6ecfdff7`. The requester accepted this shape on 2026-11-28.

Today wl-preproc drops the key. Its colour texts tell a reader to compute the light as the colour's `xyz` times its
fraction, which is true only at saturation 1. Publishing the light itself makes the computation unnecessary and
the texts true.

## Goals

1. **Read `light_xyz_cd_m2`** wherever `light_xy` is read: on an entry and on each object, a per-eye array's
   included. It is three finite numbers or null. Anything else is none, reported once by its path, as `light_xy` is.
2. **Publish it** as a `light_xyz_cd_m2` column of the `stimuli` and `stimulus_objects` tables, `[NaN, NaN, NaN]`
   where null. **The gate is its own:** the column is written only where some entry or object of the file carries
   the key. A console recording from before XC-562 keeps exactly the columns it has today.
3. **Correct the colour texts.** These are the `light_xy` columns, the trials' `color_realized` and the runs'
   `color_sets`. A look's light as drawn is its `light_xyz_cd_m2`, and its Y is the CIE luminance in cd/m², not the macaque luminance its colour set holds (`macaque_row` times the XYZ; the two agree only at D65's chromaticity; corrected in the final review, 2026-11-30).
   - Each null case says what wl-xcon says: an array's own entry, a look in no colour set's light, a light whose
     fraction could not be read (both keys null since XC-562), and a ring (`Annulus`) drawn in a colour set's
     light.
   - A ring writes neither key until wl-xcon's XC-565 lands. wl-xcon will tell us before that changes.
4. **The synthetic rig writes it** with its console fields, consistent with its `light_xy`, and the end-to-end build
   test reads it.

**Riding along:**
- **The protocol's two slips, found by wl.works on 2026-11-30.** A schema `422` on `PUT /positions` carries the
  field and the `insertion_number` only in `detail[].msg` of `{"error": "invalid request body", "detail": [...]}`.
  And the body's schema check comes before the `404`. That is the code's order, and the *Reopening* section's
  sentence is corrected to it.
- **Two minors deferred by the pop-out review.** The stimuli module's docstring names the revision's columns, and
  `schema/request.py`'s comment on the reopen reason no longer says a person gave it.

## Non-goals

- **No light is computed.** The column is the rig's, as written.
- **No check of `light_xyz_cd_m2` against `light_xy`.** wl-xcon computes both in one place (its version note), so
  they cannot disagree.
- **No change for XC-565 now.** A ring stays at none until wl-xcon says otherwise.

## Anti-goals

- **A recording from before XC-562 gains no column.**

## Approach

There is one sensible way: the console-settings and pop-out-revision readers' pattern. The key is read into
`AsDrawn`, named in `carries`, and gated on its own in `stimulus_rows`, with its column listed in
`OPTIONAL_COLUMNS`.

Folding it into the console gate was rejected. A console recording from before XC-562 would gain an all-NaN column,
which reads as "recorded as none" rather than "not recorded".

## Records

- `HANDOVER-wl-expcontroller.md`: XC-562's reader built, and the XC-565 note.
- `docs/pending-wl-works-amendments.md`: one block. It covers the new columns and the protocol's two corrections. No
  schema file changes.
- The handoff, and notices to wl-xcon and wl.works.
