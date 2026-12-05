# The demo marking: a demo says it is one, in everything published from it

**Status:** approved by the requester 2026-12-05 ("Approve, native"). A short design.

**Sources:**
- wl-xcon's XC-502, its demo mode (`docs/superpowers/specs/2026-10-06-demo-mode-design.md` §3.7). On its main at
  `b71281be`, `wl_xcon/taskd.py::Demo.as_record` writes `"demo": {"gaze": "mouse", "noise_deg": <float>,
  "stand_in_housings": <bool>}` into a demo session's `config.json`, and into no other session's.
- The requester's ruling of 2026-11-14: "it should be run if requested, and the preproc should recognize that it is a
  test run. if it reaches preproc, it means that we are testing end-to-end."
- The older minors' row b8, deferred to this piece.

## Intent

A demo is someone testing the chain end to end, with a mouse standing in for an animal's eye. It is landed, timed and
built like any session, and never refused. Everything published from one says it is a demo and names what stood in
for the eye, so no reader takes it for an animal's data.

## Goals

1. **Read `demo` in `events/rigsession.py`.**
   - The key's presence makes the session a demo: `RigSession.demo` is a `RigDemo(gaze, noise_deg,
     stand_in_housings)`.
   - Each part is null when unreadable: `gaze` must be text, `noise_deg` a finite number, `stand_in_housings` a
     boolean. Each unreadable part is reported. A value that is not an object is a demo with every part null, and is
     reported.
   - A `config.json` naming another animal is not this session's, as today.
2. **Store it in a new Manual table, `core.SessionDemo`** (`-> pipeline.Session`). It has `gaze`, `noise_deg` and
   `stand_in_housings`, each nullable. A row exists only for a demo. No existing table is altered.
3. **The listing:** `SessionEntry.demo` is null for a session that is not a demo, otherwise
   `{gaze, noise_deg, stand_in_housings}`.
4. **The NWB file's session description** ends with a sentence that says it is a demo. For example: "This session is
   a wl-xcon demo, not an animal's data: a mouse stood in for the eye, 0.02 deg of noise was added to each of its
   samples, and the light sensors' housings were stand-ins." Each unrecorded part is named as not recorded. False
   housings read "were not stand-ins": wl-xcon writes false for measured housings and for every stereoscope view
   (the final review's I1).
5. **`GET /nwb`'s description** gains `demo`, the same object or null. It is added within version 3, and a
   description written before it lacks the key.
6. **The synthetic rig** gains `RigRecordSpec.demo`, which writes the key. An end-to-end test lands a demo, lists it
   and builds its file.

## Non-goals

- **No refusal, quarantine or tier change** for a demo. The subject `REFERENCE` is not special-cased.
- **No `keywords` entry.** The requester chose not to add one.
- **No change to trial lines.** wl-xcon marks the session, not its trials.

## Approaches

- **Chosen: the session kind's pattern,** read, stored, listed and described, with a new table.
- **Rejected: columns on `core.SessionRecord`.** They need an `ALTER` on every deployed host for a value only demos
  carry.

## Records

- The protocol document names `demo` in `GET /sessions` and `GET /nwb`.
- An amendments block goes to wl.works.
- wl-xcon is told XC-502 is built.
- The handoff.
