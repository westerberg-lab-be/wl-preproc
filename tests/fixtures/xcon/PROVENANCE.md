# wl-xcon session records, for the graft

Each folder holds one session's `xcon/` folder as wl-xcon wrote it, copied byte for byte. The graft
(`wl_xpreproc/synth/graft.py`, `tools/graft_xcon_session.py`) builds a synthetic sync-box session
around each, and `docs/fixtures/nwb/v1/` freezes the files built from them (design spec
`docs/superpowers/specs/2026-12-08-nwb-reader-design.md` section 7). Never edit them: the record is
what the frozen files mean.

| folder | from |
|---|---|
| `fuzz-blfo8er8`, `fuzz-dmpt52j8`, `fuzz-mqar0dl2` | wl-xeval `origin/build-1` (`970818ca`), `tests/fixtures/sessions/fuzz/c3fuzz<seed>/task/2027-01-14_01/xcon/`: wl-xcon's `tools/fuzz_sessions.py 3 none 0` at `f9be72dd` (branch `paradigms`), animal `A` |
| `reference` | wl-xcon's session, 2026-12-08: `make_reference.py OUT 5 70` at wl-xcon `f9be72dd` and wl-xtasks `31d7beb`, animal `testmonk`, operator `xcon-reference`, session `2026-12-08_01`; 5 trials, clock rows open, pair and close |

wl-xeval's copies were scrubbed there before they were committed, because wl-xeval is public: home
folders at the head of a path became `/placeholder-root/`. Its
`tests/fixtures/sessions/PROVENANCE.md` says exactly what changed; nothing else did. The reference
was written for us under an 8-character animal, since our `subject` is element-animal's
`varchar(8)` and wl-xeval's `REFERENCE` sessions cannot land here; its only paths are under
`/private/tmp/wlr/`, a temporary folder that no longer exists, and it names no person.

Not here yet: a `wlx demo` folder. `wlx demo` opens the test animal `REFERENCE`, which cannot land
here; wl-xcon is changing it to an id of 8 characters or fewer (2026-12-08).

A record whose stream names no fixation target cannot calibrate its eye here (no wl-xcon stream
does yet: its fixation events are wl-xtasks' codes, with no target position), so a grafted file
carries its pupils but no gaze or detections.
