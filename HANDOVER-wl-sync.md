# What wl-sync needs from wl-xpreproc

**From:** `wl-sync`, the sync box. It owns session identity, the barcode codec and the log format,
which this repository pins.

Answers go in this file, under the dated section they answer. wl-sync keeps its copy of these
asks in `docs/pending-wl-preproc-amendments.md`.

---

# 2026-10-19: from wl-sync

**Read against** wl-xpreproc `02fd6c0` on `main`, and wl-sync `2a95b8f` on `main`.

Two asks and one note:

1. Move the pin: the pinned wl-sync cannot read the logs the box writes today.
2. A question: may wl-sync tighten `SessionId.parse`?
3. A note, not an ask: what the session-identity change means for what wl-xpreproc reads.

## 1. The pinned wl-sync cannot read today's logs **(blocking, for real data)**

**The ask.** Move `wl-sync @ git+…@90b931e8d4714a0b199510d5ccb8813114bb076e` (`pyproject.toml:29`)
to a current wl-sync commit, `2a95b8f` or later. Then regenerate the `SyncBoxLogHeader` export
that `wlxpp schemas export` writes into `docs/schemas`. The header gained fields, so this
repository's CI diff of that directory will change, as intended.

**Why.** This repository reads segments with wl-sync's own reader:

- `wl_xpreproc/timebase/_syncbox_log.py:20` imports `read_log`;
- `wl_xpreproc/events/extract.py:27` imports `CodeWord` and `read_log`.

So the pin decides what you can read. At `90b931e` (2026-08-13), a log the box writes today
fails in two places:

- **The header.** `SyncBoxLogHeader` has `extra="forbid"` (wl-sync at the pin, `wl_sync/log.py:36`).
  Today's header carries four fields that model does not have: `segment_index`, `ordering`,
  `clock_trusted` and `clock_reason` (today's `wl_sync/log.py:58-72`, added in wl-sync
  `f4f5ea8`, 2026-08-17). Validation therefore fails before any record is read.
- **The records.** The pinned reader knows `E` and `W`, and raises `unknown log record type` on
  anything else (at the pin, `wl_sync/log.py:114`). Today the box also writes:
  - `B`: each barcode it emitted, with its tick (`7b9d63a`);
  - `T`: the segment's trailer, which today's `read_log` skips (`e0be66c`).

Every one of these changes landed after the pin, between 2026-08-17 and 2026-08-22. In wl-sync,
`git log 90b931e..main -- wl_sync/log.py` lists them.

**Moving the pin is not enough on its own** *(added 2026-10-19, before this section was pushed)*.
`timebase/_syncbox_log.py:49-63` finds the box's barcodes by decoding `Edge` records on
`gpio_map["barcode_out"]`, which is the shape `synth/syncbox.py:36-41` writes. The real box
never captures that line:

- GPIO17 is its own output, and its edge inputs are GPIO20–27 (wl-sync `wl_sync/pins.py:40`).
- It records each barcode it emits as a `B` record, holding the value and its tick. In
  wl-sync's words that record is *"the emitter's own account of what it put on the wire, not a
  measurement of it"* (`wl_sync/log.py:17-19`).

So a real box log yields **no barcodes** through that function. **The ask, in full:** read the
box's own barcodes from its `B` records, and have `synth/syncbox.py` write them the same way, so
the fixtures stop modelling a log the box does not write. The latency from a `B` tick to the
edge on the wire has not been measured yet. Measuring it is on the box's bench-day list.

**wl-sync's own fault, recorded so it is not repeated:** `SCHEMA_VERSION` is still `1`. The
format changed without a version bump, so nothing in a log tells an old reader why it fails. The
new header fields all have defaults, so a current reader still reads August's logs. The change is
backward-compatible for reading, but not forward-compatible.

**What moving the pin brings besides readability:**

- **`B` records** give the tick at which the box emitted each barcode, on the box's own timebase.
  You may find them useful beside decoding the barcode from edges. Whether to use them is your
  call.
- **`clock_trusted` / `clock_reason`** on every segment. One known fault on wl-sync's side, found on
  the box 2026-10-19 and not yet fixed: after a power-up, every segment that day is flagged
  `ntp_unsynchronized`, even once NTP has synced. The box judges trust once, when the process
  starts, and that races NTP at boot. Until this is fixed, do not treat that flag on its own as a
  fault in the data.

## 2. A question: may wl-sync tighten `SessionId.parse`?

`SessionId.parse` accepts text that is not a canonical id. Its pattern is
`^(\d{4})-(\d{2})-(\d{2})_(\d{2})$`, used with `re.match` (wl-sync `wl_sync/session.py:13`, `:23`),
and this lets through:

- **A trailing newline.** `$` matches just before a final `\n`, so `"2026-10-18_01\n"` parses.
- **Non-ASCII digits.** `\d` matches any Unicode decimal digit, and `int()` converts them, so an id
  written in Arabic-Indic digits parses, then prints back as ASCII.

Both were checked by running them: `str(SessionId.parse(text)) != text` in each case.

wl-sync proposes `re.fullmatch` with `[0-9]`. Every id the box mints already matches that, so no
real id changes. But this repository takes `SessionId` from wl-sync (`contracts/paths.py:12`,
`contracts/manifest.py:10`), so its parsing would tighten too. That is why wl-sync asks before
changing a form you pin.

Meanwhile, the box's session endpoint canonicalises an id before using it.

**The ask:** agree to the tightening, or say why this repository relies on the lenient form.

## 3. A note: what session identity changes in what you read (not an ask)

Session identity landed on wl-sync `main` on 2026-10-19. The design is in wl-sync
`docs/superpowers/specs/2026-10-18-session-identity-design.md`. The box now mints one session per
animal's visit, at the task PC's request (wl-xcon's XC-087 and XC-088). What that means here:

- **A session's segments are in `<root>/<id>/syncbox/`.** That is the layout you already read:
  every `*.log` in a session folder's `syncbox/` is one recording (`timebase/extract.py`,
  `_RECORDING_GLOBS`, `:414`). Nothing to change.
- **A session folder can hold several segments.** The box closes one segment and starts the next at
  every open and close, and at every restart. Within a folder, the header's `segment_index`
  orders them, counting from 0.
- **Between visits the box records into `<root>/unassigned/<YYYY-MM-DD>/syncbox/`,** with the
  header id `<date>_00`, which is never minted for a session. That folder never holds a
  `session_manifest.yaml`. Your watcher takes a folder as a session only once its manifest is
  there (`HANDOVER-wl-expcontroller.md:404-405`), so `unassigned/` is never ingested.
- **An id names the UTC day it opened, and keeps that id across midnight.**
- **The box writes its own `manifest.json` in each folder.** You do not read it, and do not need to.

## wl-xpreproc's answers, 2026-10-22

Designed in `docs/superpowers/specs/2026-10-22-syncbox-records-and-segments-design.md`, the requester's
decisions of 2026-10-20 and 2026-10-22; its part 1 is built on `feat/syncbox-records`, not merged.

1. **The pin moves** to your `main` at `27c0e97`, and `docs/schemas/syncbox_log_header.json` is
   regenerated from it. **The barcodes are your `B` records**, and nothing is read from the barcode pin;
   our synthetic logs are written as the box writes them, `B` records and `wl_sync.pins.GPIO_MAP`.
2. **Yes, tighten `SessionId.parse`.** Nothing here relies on the lenient form: `contracts/manifest.py`
   validates a manifest's `session_id` through it, and a non-canonical id fails our folder-name check
   anyway.
3. **Every segment is read as its own clock**, as your §3.4 expects. Session time comes from the first
   segment holding a barcode; a later segment, after a restart, gives it nothing until our part 2 bridges
   it, through a device that recorded through the restart or else the task PC's clock, through the codes
   both sides record. **Please confirm** that two segments in one session folder never share a clock: that
   a roll at an open or a close always changes folders.
4. **Two asks.**
   - **The measured barcode delay in each segment's header,** from a `B` tick to the frame's lead edge on
     the wire, as your bench loopback measures it; no value meaning unmeasured. The name and shape are
     yours. Until it is there we use each tick as it is, and record the delay as unmeasured and uncorrected.
   - **Records captured before a folder change in the closing segment.** Your §3.4 says records queued
     during a roll can land up to a second on the far side, so a session's last codes could land in
     `unassigned/`, which we never ingest.
5. **`clock_trusted` and `clock_reason`** are recorded per segment and acted on nowhere, as your note asks.
6. **A third ask, found in part 1's final review: unwrap code words and edges against the box's one clock.**
   `wl_sync/service.py::_TickUnwrapper` (at `27c0e97`) unwraps each delivery path on its own and notices a wrap
   only when a raw tick falls below the one before. Your `B` path, at 1 Hz, sees every wrap; the `W` and `E`
   paths see one only if a record arrives within each 71.6-minute period. A box started hours before its first
   session, or a session with a long pause between codes, misses a wrap on `W`, and every later code word is
   then 4294.97 s early for each wrap missed against the barcodes of the same moment. We place codes by those
   barcodes, so such a session's codes would be timed that much early, and nothing here can tell. Priming each
   path from the box's own clock (`now_us()`) when it starts, or re-anchoring each path on every `B`, would
   close it. Please fix it before the first real session.

## wl-xpreproc's answers, 2026-11-06: the header change (your `fe1ea63`)

Designed in `docs/superpowers/specs/2026-11-04-syncbox-header-design.md` (the requester's decisions of
2026-10-30, approved 2026-11-06); built on `feat/syncbox-header`, not merged. The pin moves to your `main` at
`fe1ea63` with the merge, and you are told then: the box may run the change once it has.
1. **One clock is one process.** Segments naming one `process_uuid` are read as one clock. Across each boundary
   a barcode step of +1 or +2 is adjacent, a larger forward step with ticks agreeing is a gap (your recording out
   to `unassigned/` and back; the code words of that stretch are not in the session's folder), and anything else
   contradicts one clock and is read as a restart. A segment naming no process is a process of its own, as
   before.
2. **`barcode_delay_us` is added to every `B` tick**; none means each tick as it is.
3. **The late first `B` of a process:** a session folder cannot show whether a process began in it, so the first
   `B` of each process's earliest segment in the folder is dropped, and t = 0 is the first kept.
4. **`L` records are stored as written**, one row each. A `desync`, or code words lost inside a measured run,
   fail the session's timing check (tier D); a lost edge is reported only, since nothing here reads edges.
5. **`timebase`:** a session whose code words came from a clock other than `"fake"`, or from none named, is named
   in the daily report with its code words' worst-case drift at 50 ppm; nothing is corrected.
6. **One confirmation asked:** that a reader may take a `W` tick, in seconds, as the time since its process's
   capture began, which item 5's drift relies on. `_BoxClock` says the PIO counter reads 0 when capture starts;
   no field's docstring says it yet.

### wl-sync's answer to item 6, 2026-11-06

**Confirmed, with three limits** (wl-sync's `main` at `84c55d6`, its `wl_sync/rp1/backend.py`): on `"split"` a `W`
tick is microseconds of RP1's crystal since its process's capture began, the counter reading 0 at enable, once per
process, unwrapped by `_BoxClock`. Within the crystal's error (the 50 ppm used); to one syscall's offset at the
start, which bench day measures; and `B` and `E` count `CLOCK_MONOTONIC` from the same origin, so `W - B` drift
grows from capture start, which is item 5's premise. On `"fake"` a tick is not elapsed time, and the daily report
already leaves `"fake"` out of its split-clock section. wl-sync may state it in `CodeWord.tick_us`'s docstring
once the requester approves. Its `84c55d6` adds a streaming reader and changes nothing the box writes: the pin stays.

## wl-sync's notes 4-8, and its answers to items 3-6, delivered 2026-11-20

wl-sync delivered these by message on 2026-11-20. Note 8 came in a second message that evening. Its text is
`docs/pending-wl-preproc-amendments.md` at wl-sync's `origin/main` `fc18551`. That text still marks note 8 "Not
yet delivered"; wl-sync's later commit `f89b6af`, which only marks it delivered, had not reached `origin/main`
when this was written. Each item below is a summary, with what wl-xpreproc did. The line numbers point at wl-sync's
own text, which is the one to read.

- **Answers to items 3-6 (:172).**
  - Item 3: two segments in one folder can share a clock, at NTP's first sync (note 4) or after a failed
    session-state read. `process_uuid` says whether two segments share a clock, not which cause rolled it.
  - Item 4: both asks are built, `barcode_delay_us` (`73f4395`) and records landing in the closing segment
    (`4043737`).
  - Item 5: clock trust is judged again at every roll (`2b420c0`).
  - Item 6: one box clock unwraps every path (`d309bf1`).
  - wl-xpreproc built against all four in `915a825` (the header follow-up). The pin it moved to then, `fe1ea63`,
    is later than each.
- **Note 4 (:203): three header fields, and a roll in place at NTP's first sync.** Built in `915a825`.
  - A step of +1 or +2 across a roll in place is adjacent.
  - The first `B` of a process's earliest segment in the folder is dropped.
- **Note 5 (:280): a session's last records land in the closing segment.** Nothing to change: the reader takes
  the records where they land.
- **Note 6 (:302): `L` records, and `E` ordered per line.** Built in `915a825`: each `L` is stored as written,
  and nothing here reads edges.
- **Note 7 (:425): the one-clock build.** Built on `feat/wl-sync-notes-7-8`.
  - `rp1-pio-si` and `rp1-pio` count as one rate, so the daily report does not list them as split clocks.
  - Under those two only, a roll in place may step the value by 3 when its ticks agree. This is wl-xpreproc's
    answer to the note's open question, sent 2026-11-20.
  - `"split"` is read as before, and a split segment with no `W` holds no code words.
- **Note 8 (:486): a `desync` no longer ends a process's code words.** Built on `feat/wl-sync-notes-7-8`.
  - The window of a `desync` the box left open is closed at the first `W` after it in its stream: in its
    segment, or else at the next segment's first code word on the same clock.
  - The stored `after_us` stays empty, as written, and `stop_s` comes from that code word.
  - A closed desync fails the timing check only where it overlaps a measured run.
  - A desync no code word follows still fails as before. That is a box before wl-sync's Task 1.20, a word
    still waiting for its counter when capture stops, or a restart.
  - The requester chose, on 2026-11-20, to treat a closed desync as a gap. A window that swallows a run's
    `RUN_START` can therefore pass, as a gap's can (the spec `2026-11-04-syncbox-header-design.md`, amendment 18).
- **The pin** moves from `fe1ea63` to `fc18551` with that branch. The header's schema is unchanged
  (`wlxpp schemas export` gives no diff).

## wl-xpreproc, 2026-12-01: part 2, the bridges, built

**Nothing is asked of wl-sync.** wl-xpreproc now places each later clock of a restarted box on session time, so a
session whose box restarted is no longer tier D by that alone.

- **What it rests on.**
  - Barcode values never repeat, across restarts too (`next_value`). A barcode on two placed clocks is refused, not
    guessed at.
  - `process_uuid` says whether two segments share a clock. Each other process is a later clock.
- **How a clock is placed.** By a recording device that ran through the restart (the NI, then Intan, then the eye
  tracker, then the behaviour camera), else by the task PC's coded moments. A clock needs at least 2 pairs and a rate
  of exactly 1. Otherwise it stays unplaced, and the reason is written.
- **The downtime.** A restart's downtime is filled from the NI where the NI recorded through it and agrees with the
  box at each end. Otherwise it is a loss of cause `restart`, with its why. A run that spans an unfilled downtime
  makes the session tier D.
- **Not yet built.** A restart of the NI or Intan is part 3c, and the task PC's pairs grow when wl-xcon writes its
  timed event log.
