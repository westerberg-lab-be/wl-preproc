# wl-xpreproc's NWB layouts and their frozen files

Design spec: `docs/superpowers/specs/2026-12-08-nwb-reader-design.md`.

- `layout-<n>.json` declares everything the builder writes in layout n, with a meaning for each
  column. `covered` marks what the reader (`wl_xpreproc/nwb/read.py`) reads.
- `v<n>/` holds layout n's frozen files, one folder per case:
  - the `.nwb`;
  - `expected.json`, what the reader returned when it was frozen (identity, row counts, a digest
    of each table: `wl_xpreproc/nwb/read_layouts/expected.py`);
  - `inputs.json`, how it was built (the case's spec in `tests/schema/frozen_cases.py`, its
    identity and the commit);
  - `inputs/xcon/` for a case grafted from a wl-xcon session (`wl_xpreproc/synth/graft.py`).

**A frozen set is never edited.** A change to what the builder writes, in shape or in meaning, is
a new layout number, with its own declaration, its own branch of the reader and its own `v<n+1>/`,
frozen by `tools/freeze_nwb_fixtures.py docs/fixtures/nwb/v<n+1>`.

Three tests hold them:
- `tests/schema/test_nwb_layout.py`: every file the builder writes today matches the newest
  declaration;
- `tests/nwb/test_frozen_files.py`: every frozen file still reads as `expected.json` says;
- `tests/schema/test_nwb_frozen_rebuild.py`: each file, rebuilt from its inputs, still means what it
  meant.

## v1's cases

| case | what it is |
|---|---|
| `fuzz-blfo8er8`, `fuzz-dmpt52j8`, `fuzz-mqar0dl2` | wl-xcon's fuzzed sessions (drawn settings, live changes, controls, pauses, stops), grafted |
| `reference` | a closed wl-xcon pop-out session, 5 trials, grafted |
| `reference-replaced` | the same session again, a canonical superseding `reference`'s |
| `eye` | a synthetic eye session, every detector run |
| `demo` | a synthetic session the rig marked a demo |
| `two-montages-m1`, `two-montages-m2` | one synthetic session with two montages, one file each |

A grafted session's eye is not calibrated: no wl-xcon stream yet names a fixation target, so those
files carry pupils but no gaze or detections. The `eye` case carries them.
