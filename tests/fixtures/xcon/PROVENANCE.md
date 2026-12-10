# wl-xcon session records, for the graft

Each folder holds one session's `xcon/` folder as wl-xcon wrote it, copied byte for byte. The graft
(`wl_xpreproc/synth/graft.py`, `tools/graft_xcon_session.py`) builds a synthetic sync-box session
around each, and `docs/fixtures/nwb/v1/` freezes the files built from all but the demo (design spec
`docs/superpowers/specs/2026-12-08-nwb-reader-design.md` section 7). Never edit them: the record is
what the frozen files mean.

| folder | from |
|---|---|
| `fuzz-blfo8er8`, `fuzz-dmpt52j8`, `fuzz-mqar0dl2` | wl-xeval `origin/build-1` (`970818ca`), `tests/fixtures/sessions/fuzz/c3fuzz<seed>/task/2027-01-14_01/xcon/`: wl-xcon's `tools/fuzz_sessions.py 3 none 0` at `f9be72dd` (branch `paradigms`), animal `A` |
| `reference` | wl-xcon's session, 2026-12-08: `make_reference.py OUT 5 70` at wl-xcon `f9be72dd` and wl-xtasks `31d7beb`, animal `testmonk`, operator `xcon-reference`, session `2026-12-08_01`; 5 trials, clock rows open, pair and close |
| `demo-testmonk` | wl-xcon's session, 2026-12-10: a real `wlx demo` on the simulated rig, gaze scripted by mouse, at wl-xcon `test-monkey-id` `dd1c46b5` (XC-639: the test monkey's folder and ID became `testmonk`; approved, not yet on wl-xcon's main); animal `testmonk`, session `demo-20261210-082900`, kind `training`, 5 pop-out trials, all correct; `config.json` carries `demo` |
| `demo-testmonk-eyecodes` | wl-xcon's session, 2026-12-10: a real `wlx demo` at wl-xcon main `a5f1b819` (with its eye codes, from `57c99ec9`), simulated rig, gaze scripted by mouse; animal `testmonk`, session `demo-20261210-201718`, kind `training`, 8 pop-out trials, all correct; each hold strobes `TARGET_POSITION` role 0 at (0, 0), `FIXATION_ACQUIRED` and `FIXATION_END` |

wl-xeval's copies were scrubbed there before they were committed, because wl-xeval is public: home
folders at the head of a path became `/placeholder-root/`. Its
`tests/fixtures/sessions/PROVENANCE.md` says exactly what changed; nothing else did. The reference
was written for us under an 8-character animal, since our `subject` is element-animal's
`varchar(8)` and wl-xeval's `REFERENCE` sessions cannot land here; its only paths are under
`/private/tmp/wlr/`, a temporary folder that no longer exists, and it names no person.

The demo is an end-to-end test of the chain (the requester's ruling of 2026-11-14), landed and built
like any session by `tests/schema/test_nwb_graft.py`, which checks its file says it is a demo. The
eye-code demo's holds all sit at the centre, so calibration pairs them and refuses the fit as coincident
targets; a demo of wl-xcon's 9-point calibration block will test the fit. Both were recorded from copies
under `/tmp`, so their only paths are under `/tmp/wlx-tm/`, `/private/tmp/wlx-tm/` and `/tmp/wlx-demo-*`,
and they name no person (read through before they were committed, 2026-12-10). It is not in the frozen set,
whose cases are permanent in v1; a real demo there would be v2's.

A record whose stream names no fixation target cannot calibrate its eye here, so a file grafted from
any folder above but the eye-code demo carries its pupils but no gaze or detections: they predate
wl-xcon's eye codes (its main from `57c99ec9`, 2026-12-09).
