# Amendments to wl-works

**Twenty-five are outstanding: two opened 2026-08-22, one 2026-09-28, one 2026-09-29, two 2026-09-30, one 2026-10-01, one 2026-10-05, one 2026-10-14, one 2026-10-18, one 2026-11-07, one 2026-11-20, two 2026-11-24, two 2026-11-28, one 2026-11-29, one 2026-11-30, one 2026-12-01, one 2026-12-02, two 2026-12-03, two 2026-12-05, one 2026-12-07.** The earlier two
batches are closed; their records are kept below, because
[`specs/2026-08-12-wl-preproc-design.md`](superpowers/specs/2026-08-12-wl-preproc-design.md)
§14 items 10–11 point at it and a reference that dead-ends teaches nothing.

---

# OPEN — the behaviour job: 18b's requests, a results log, and each result's files

**Added by the behaviour job (2026-12-07).** Opened with
[`specs/2026-12-07-behaviour-job-design.md`](superpowers/specs/2026-12-07-behaviour-job-design.md), which answers
wl.works' three asks for Plan 18's 18b and wl-xeval's P3. **Shipped at that merge**, not before. The protocol document's
`## Behaviour` section ([`ops/lab-host-protocol.md`](ops/lab-host-protocol.md)) is the full text.

- **Ask 1, results:** `GET /behaviour/results?since=<cursor>` lists each finished result once, oldest first
  (`docs/schemas/behaviour_results.json`), and `GET /behaviour/results/<result_id>/<path>` serves each listed file
  unchanged, PNGs as `image/png`. Each file has wl-xeval's own byte bound; one over it is refused whole and listed
  under `refused` with its reason. An error is a result whose `outcome` is `error`, with its reason.
- **Ask 2, no experimenter:** `POST /jobs` with `domain: "behaviour"` is its own model
  (`docs/schemas/behaviour_request.json`) with no `metadata` at all. `job_request.json` is unchanged.
- **Ask 3, one request per (file, task):** a request names the canonical file's activation, the task by its declared
  name, and the runs. The answer is `{"job": <id>, "accepted": true}`. A request for the same file, task and runs
  while a job for them waits or runs joins it; after it finished, a new key re-runs it. A request naming only some of
  the task's runs is analysed apart (`tree: "side"`).
- **Results this host starts itself** (`origin: "auto"`, empty `idempotency_keys`) are in the same log, once the
  requester turns `--auto-analyse` on after P1. Whether 18b's go-live adopts them is wl.works' to decide.
- **Until wl-xeval's ask P1 merges, every real file's result is an `error` naming P1.** Until wl-xtasks declares a
  task's analysis, a result that runs is `not_analysed` with status `no_declaration`.
- **Refused with a `422`:** a file not written on this host, a derivative's, a demo's, run numbers the session lacks,
  a body with `metadata`, and an unknown `domain`.
- **The `behaviour` action** is published only by a responder started with `--behaviour-root`.

---

# OPEN — the demo marking: a demo says it is one, in the listing and in its NWB file

**Added by the demo marking (2026-12-05).** Opened with
[`specs/2026-12-05-demo-marking-design.md`](superpowers/specs/2026-12-05-demo-marking-design.md), which builds wl-xcon's
XC-502 on the requester's ruling of 2026-11-14. **Shipped at that merge**, not before.

- **What a demo is:** someone testing the chain end to end, with a mouse standing in for the eye, on the test monkey
  `REFERENCE`. It is landed, timed and built like any session and never refused, and it is never an animal's data.
- **`SessionEntry` gains `demo`.** It is null for a session that is not a demo; otherwise it is `{gaze, noise_deg,
  stand_in_housings}`, each part null where wl-xcon's record could not be read for it. `session_listing.json` is
  re-exported.
- **A demo's NWB file** ends its session description with a sentence saying it is a wl-xcon demo and what stood in for
  the eye.
- **`GET /nwb`'s description gains `demo`**, the same object or null, added within version 3. It is absent from a
  description written before. `nwb_description.json` is re-exported.
- **We suggest** you show a demo as one wherever you list a session, so none is read as an animal's data.
# OPEN — lab time, part 4a: a session the sync box and the NI could not time is timed by the rig's own clock

**Added by part 4a, lab time (2026-12-05).** Opened with the amendments "made while building part 4a" in
[`specs/2026-10-18-training-records-and-backup-clock-design.md`](superpowers/specs/2026-10-18-training-records-and-backup-clock-design.md).
**Shipped at that merge**, not before. In practice it serves a training rig whose sync box failed and which has no NI.

- **The listing:**
  - `clock` can now be `lab`;
  - `tier` gains **`L`**: lab time kept the time, the rig's log decoding with no loss and every process joined;
  - `t0_source` gains `lab_time` (t = 0 is the rig's open, its computer synchronised then); else `rig_clock`.
  - `session_listing.json` is re-exported.
- **L publishes as A to C do,** labelled with its clock (the design's decision 11).
  - A lab-time session whose sync box recorded a part is `D` until that part's cross-check is built (part 4b).
  - A lab-time session with an eye tracker or a camera is `D` until part 4c can place them (the requester's ruling
    of 2026-12-06). So L is, for now, a session of the rig's records alone.
- **The NWB file:**
  - its `session_start_time` is the rig's open;
  - `GET /nwb`'s `quality.clock` can be `lab` and `quality.reference_source` `lab_time`, added within version 3.
    `nwb_description.json` is re-exported.
- **No other system is placed on lab time.** The eye tracker and the cameras need the camera fallback's host stamps
  (part 4c).

# OPEN — the ethics approval fields: each file states the ECD number and NTS identifier its request sent

**Added by the ethics approval piece (2026-12-03).** Opened with
[`specs/2026-12-03-ethics-approval-design.md`](superpowers/specs/2026-12-03-ethics-approval-design.md), which
answers wl.works' ask of 2026-12-03 and its PI's ruling. **Shipped at that merge**, not before. Your switch can turn
the fields on once that commit is on our `main`.

- **`MetadataBundle` gains `ethics_approval` and `nts_identifier`**, each optional and 1 to 64 characters. An empty
  value, or one of white space alone, is a `422`; leaving either out refuses nothing. `job_request.json` is
  re-exported.
- **The file's `protocol`** reads `ECD <ethics_approval>; NTS <nts_identifier>`, with only the parts sent. With
  neither, the file has no protocol.
- **`GET /nwb`'s `identity`** gains `ethics_approval` and `nts_identifier`, each null where not sent, and
  absent from a description written before 2026-12-03 (read that as null). `nwb_description.json` is
  re-exported, still version 3.
- **A retry under the same key** must resend its first body exactly. Adding either field to a key first sent
  without it is a `409`. **A later request answered with an existing activation** does not change what that
  file states; its values are not kept.
- **Each file states its own request's values,** frozen as sent.
- **Correction is not built.** Correcting a written file on a person's press waits for your 20b-1c. Its wire shape
  is not fixed here.

# OPEN — the paradigms piece: each listed run's paradigm and config, task names, and task codes 1-7 retired

**Added by the paradigms piece (2026-12-03).** Opened with
[`specs/2026-12-03-paradigms-design.md`](superpowers/specs/2026-12-03-paradigms-design.md), which answers wl-xcon's
paradigm design §5.13.1 and wl.works' two asks of 2026-12-03 (its spec `2026-12-03-paradigm-pages-design.md` §3.3
and §11). **Shipped at that merge**, not before.

- **`ListedRun` gains ten optional fields** in `docs/schemas/session_listing.json`, each null by default:
  `task_file`, `paradigm_home`, `paradigm_also_in`, `config`, `config_version`, `config_settings`,
  `config_changed_at_start`, `config_changed_at_end`, `paradigm_versions` and `part_versions`.
- **"Not recorded" and "no config" stay apart, as asked.**
  - **Not recorded:** `task_file` null. The run's start row is from before wl-xcon's paradigm build, and every new
    field is null.
  - **No config:** `task_file` set and `config` null. The run started from its task's own starting values.
  - Neither is ever filled from the other.
- **`config_changed` comes from both ends, kept apart.** `config_changed_at_start` is the start row's and
  `config_changed_at_end` the end row's. Each item is `{name, config, run}`.
  - With a config, the end list is null for a run with no end row (a killed process; `closed` and `stop_kind`
    say so), and where the rig wrote it malformed or left it out, which the session's flags then say.
  - A list the rig wrote malformed is null and reported in the session's flags.
- **A run's `task` is the task's declared name** where `task_file` is set, as wl-xcon now writes it, so `taskForRun`
  can match `task_type.key`.
- **Task codes 1-7 are retired.** A run's `task_code` is what its `RUN_START` strobed: wl-xtasks' (100-255), 0 for
  none, or any other value as its number; a code is never named here.
  A recorded `task_code` that the strobed one contradicts is a flag, and a note in the NWB file, never a refusal.
- **The NWB file's runs table** gains the same fields as columns, only where some run of the file carries them.

# OPEN — the older minors: a known sex is kept, the subject says what was stated, and a protocol column named truly

**Added by the older minors (2026-12-02).** Opened with
[`specs/2026-12-02-older-minors-design.md`](superpowers/specs/2026-12-02-older-minors-design.md).
**Shipped at that merge**, not before. **Nothing is asked of wl-works' schemas;** no schema file changed.

- **A request that does not state `sex` keeps the stored one** (b43). Before, the request's default `U` overwrote a
  known sex, and a file built afterwards was corrected to `U`. A `sex` of `U` stated still replaces it.
- **The subject's description now reads** "Nickname <name>, as wl.works' record gives it. Species, sex and date of
  birth as wl.works' job requests last stated them (design spec section 9); one no request stated is unknown here:
  sex U, no species, no date of birth." (a26). The protocol quotes the new text.
- **The protocol names the column truly** (a22): `timebase.ClockReference`'s `reference_time`, which the NWB file's
  timebase table calls `reference_datetime`.
- **New NWB notes** wl.works may show: a rig line whose trial is in no file of the session (b7), a block the rig
  ended N times (a4), change rows with an empty `kind` (a1). Other texts in the file are corrected; none is a field.

# OPEN — part 2's bridges: a sync box restart no longer makes a session tier D, and the NWB notes name each bridge

**Added by part 2, the bridges (2026-12-01).** Opened with
[`specs/2026-12-01-syncbox-bridges-design.md`](superpowers/specs/2026-12-01-syncbox-bridges-design.md).
**Shipped at that merge**, not before. **Nothing is asked of wl-works' schemas.** `wlxpp schemas export --out
docs/schemas` gives no diff, so no schema file changed.

**The listing's fields are unchanged.** What changes is the value a session can hold. A session whose sync box
restarted could only be tier D before. Now each later clock is placed on session time by a recording device or the
task PC, and the box's downtime is filled from the NI where the NI covers it, so the session earns its tier: A, B or
C. A session whose box was down through a run, with no fill, is still D.

**The NWB file's timing notes gain lines, only where the box restarted.** A file with no restart gains nothing. The
lines are the text the code builds (`wl_xpreproc/nwb/timebase.py::bridge_notes`).
- **One line per later clock,** in clock order. A clock a bridge placed:
  - "the sync box restarted: its clock from `<file>` is placed on session time by `<source>` over `<n>` pairs, to
    `<x>` ms RMS and `<y>` ms at most".
  - `<source>` is "the NI's barcodes", "Intan's barcodes", "the eye tracker's barcodes", "the behaviour camera's
    barcodes" or "the task PC's coded moments".
- **A clock no bridge placed:** "the sync box restarted: its clock from `<file>` is not placed on session time:
  `<reason>`".
- **Each line ends with the downtime:**
  - "; no downtime" where the clock has none.
  - "; its downtime, `<a>` s to `<b>` s, is filled from the NI's `<n>` code words" where it was filled.
  - "; its downtime, `<a>` s to `<b>` s, lost the box's code words" where it was not.
- **One line per file placed through a placed clock:** "`<system>` file `<id>` is placed through the sync box's clock
  from `<file>`, so its times are as good as that clock's bridge, `<y>` ms at most".

**Beyond the file,** the tables behind the notes are new, and the listing does not read them: `SyncBoxSegment`'s
bridge columns, its `Fill` part, `Loss.why`, `TimingProvenance.Bridge` and `core.Segment.box_clock`.

---

# OPEN — the light reader: each look's light as drawn, and `PUT /positions`' refusals as the code gives them

**Added by the light reader (2026-11-30).** Opened with
[`specs/2026-11-30-light-xyz-reader-design.md`](superpowers/specs/2026-11-30-light-xyz-reader-design.md).
**Shipped at that merge**, not before. **No schema file changes.**

**The NWB file gains `light_xyz_cd_m2`** in the `stimuli` and `stimulus_objects` tables. It is the CIE 1931 XYZ, in
cd/m², of the light the rig drew each look with, as wl-xcon writes it since its XC-562, and its Y is the CIE luminance, not the macaque luminance a colour set holds (that is its `macaque_row` times
the XYZ; the two agree only at D65's chromaticity).
- It is written only where the record carries it. Where `light_xy` is `[NaN, NaN]`, it is `[NaN, NaN, NaN]`.
- The colour texts of `color_sets` and `color_realized` now name it as the light as drawn at any saturation.
- A ring drawn in a colour set's light records neither value yet. That is wl-xcon's open XC-565, named in the texts.

**`docs/ops/lab-host-protocol.md`, corrected on wl.works' notes of 2026-11-30.** Both corrections describe what the
code already does, so no behaviour changes.
- A `PUT /positions` body that fails the schema is checked first, before the session is looked up. The refusal is a
  `422`, `{"error": "invalid request body", "detail": [...]}`, and the field and the position's `insertion_number` are
  named in each `detail[].msg`.
- The *Reopening* section's order starts with that check.

---

# OPEN — the pop-out revision reader: special trials, the rig's own outcome, and how each array is found

**Added by the pop-out revision reader (2026-11-29).** Opened with
[`specs/2026-11-29-popout-revision-reader-design.md`](superpowers/specs/2026-11-29-popout-revision-reader-design.md).
This host now reads wl-xcon's pop-out revision (XC-543, accepted 2026-11-19). **Shipped at that merge**, not before.
**No pinned shape changes.** Two schema files are re-exported, **descriptions only**:
`docs/schemas/positions_request.json` and `docs/schemas/session_listing.json`. `PositionsReopen` and `ListedReopen` no
longer say a person wrote the reopen's `reason`. It is wl.works' account of the change, which wl.works writes itself
(its montages adoption, answer 11, 2026-11-29). No field is added or removed, so a pin is optional.

**The NWB file gains** (each column is written only where the record carries it, except `rig_outcome`)
- **The trials' `rig_outcome`**: how the trial ended in the rig's own word (`correct`, `correct_reject`, `false_alarm`
  and the others), beside the coded `outcome`. A held catch is `correct` in `outcome` and `correct_reject` here. It
  is written wherever the session has rig trial lines, **so a file of an older recording gains this one column** (the
  requester's choice of 2026-11-29).
- **The trials' `trial_kind`** (`normal` or a special kind's name; `''` for a task declaring none) **and `stepped`**
  (`1` when its outcome counted on its block's staircase, `0` when it moved nothing, `-1` with no staircase).
- **The `stimuli` table's `found_by`** (`look`, `cue` or `none`) **and `odd_place`**: for an array found by `none`,
  which has no target, `target` is `-1` and `odd_place` holds the place declared for one.
- **The `stimulus_objects` table's `drawn`**: `0` for a place left empty.
- **The runs table's `specials`**: each special trial kind the task declares, with the setting that gives its share
  and the structure it plays, as JSON text. Its keys are sorted, so the order of the draw is the task's.

The new event codes 4139-4145 (the go and the specials) are wl-xtasks' to name, and this host names none of them. No
reaction time is derived here.

---

# OPEN — reopening a session's positions after it fires, and what a request names of the listing it was built from

**Added by the reopening piece (2026-11-28).** Opened with
[`specs/2026-11-28-reopen-positions-design.md`](superpowers/specs/2026-11-28-reopen-positions-design.md) (wl.works'
questions 1 to 4 and its rulings of 2026-11-28 are folded in). A probe position corrected in wl.works after a
session's first accepted request now reaches the montages, through one explicit act. **Shipped at that merge**, not
before. The prose is in `docs/ops/lab-host-protocol.md` (`PUT /positions`, *Reopening a session's positions*,
`GET /sessions`, `POST /jobs`, `GET /nwb`).

**The pins at this merge: four files, three of them changed.**
- **`docs/schemas/positions_request.json`, `docs/schemas/session_listing.json` and `docs/schemas/nwb_listing.json`
  change** and must be taken at or after the merge.
- **`docs/schemas/job_request.json` does NOT change** (D18). `selection` is an untyped object there, so
  `selection.positions_seq` exists in the protocol prose only. Pin the file you hold; nothing in it is new.
- `nwb_description.json` does not change either.

**`PUT /positions`: `docs/schemas/positions_request.json`** (Tasks 1 and 4)
- **`reopen`, new and optional:** `{"reason": "<1 to 1000 characters, not only white space>"}`, with no other key.
  It is how a corrected set is sent after the session fired. A refusal names the field (*reopen.reason: …*).
- **After the first accepted request, a changed set needs `reopen`.** Without it the `409` is what it was, and its
  message now ends *a correction after firing is sent with reopen*. Sent with `reopen`, a changed set at a higher
  seq is stored, the reopen is recorded (seq, reason, time) and the session's `positions_status` is `reopening` at
  once, so requests are refused from the `PUT` and not from the next pass. **The same set with `reopen` is a `409`**
  (*nothing to reopen*); **`reopen` before any request was accepted is a `422`**; a retry at the stored seq with the
  same set is a `200` with `changed` false, with or without `reopen`. The table is in the protocol.
- **A reopen stays pending until a pass places it.** A correction that is itself ambiguous is listed `ambiguous`
  with its flags, keeps the stored montages unlisted and the session open; a further higher seq is stored without
  `reopen` until a pass places it.
- **The pass matches before it retires** (spec 4.2): an unchanged montage or group keeps its id, canonical,
  derivatives and file; every other new one takes an id never used before; the rest are retired. **Ids are never
  reused.** More than 127 montage ids in one session stops that session's pass with an error; nothing is written.

**`GET /sessions`: `docs/schemas/session_listing.json`** (Tasks 1, 2 and 6)
- **`positions_status` gains `reopening`:** montages and groups are null, and the position flags an earlier pass
  stored are not listed (they describe positions that were replaced).
- **`retired_montages` and `retired_groups`** (`[]` when none), listed at every status: `montage_id` or
  `group_id`, the `positions_seq` it was retired at, and `activation_ids`: **every accepted activation the
  retirement superseded, built or not.** An activation that was never built has no `GET /nwb` entry, so it is
  stated here and not inferred. A retired id never comes back.
- **`reopens`** (`[]` when none): `positions_seq`, `reason` and `at`, by seq. Every retirement's seq is one of them.
  wl.works writes the reason itself, from the correction, so no person's name is expected in it; it is listed and
  never reaches an NWB file (D19).
- **`flags` gain `serial`, `insertion_number` and `edge`** (`start` or `end`; each null for other flags), so "Say
  which gap" can name the edge without reading a message. An edge flag names the position and its edge; *ends
  before it starts* names the position and a null edge; *overlap* names the serial and the first insertion's number,
  a null edge; `probe_without_position` names the serial only (D16).
- **The split fix:** a position that covers no measured run splits nothing and is no serial's first, so a failed
  insertion in the middle of a session no longer cuts every probe's montage (the requester's answer 21). A montage
  list can differ from before for a session with such a position, until its next pass.

**`POST /jobs`: `job_request.json` unchanged** (Task 7)
- **`selection.positions_seq`, new in the prose:** the `positions_seq` of the listing the request was built from.
  A session with stored positions sends its listed seq; a session with none sends null or omits it. **It must lie
  between the seq the montages were derived from and the listed `positions_seq`, inclusive** (D10), so a same-set
  `PUT` does not refuse a request built a moment before it. A malformed one (not null or one integer from 0 to
  4294967295) is a `422` naming `selection['positions_seq']`, with no code.
- **A request without `selection.positions_seq` is refused once a session's montages come from positions** (code
  `positions_seq_out_of_range`). Every request wl.works builds for such a session must send it, including one
  frozen before this merge and sent after it.
- **Three `422`s carry a `code`** beside `error`, and wl.works classifies a resent frozen request **by `code`**:
  - `montage_retired`, **final**: it names a montage or group a correction retired. This includes a replacement of
    that montage's canonical, which is never the `409` that tells a person to look, and a derivative or a shared
    request.
  - `positions_seq_out_of_range`, **final**: the request's seq is outside the range above; rebuild it from a fresh
    listing.
  - `positions_reopening`, **passing**: a reopen awaits its pass. It holds at `reopening` and at an `ambiguous`
    left by a correction, for any montage id, and **also when a reopen lands while the request is being checked**
    (refused with this code under the derivation's lock, never with an uncoded message).
  - Every other `422` body is unchanged. The order of the checks is in the protocol (D11).
- **A retry is answered before every check** (D12): the same key with the same content gets its stored answer even
  if its montage is retired, its seq is out of range or a reopen is pending, and **writes nothing** (no subject
  details, no insertion reports, no request row). A key with other content is checked as a new request.

**`GET /nwb`: `docs/schemas/nwb_listing.json`** (Task 8)
- **`superseded_by_positions_seq`, new on each file** (`null` by default): the seq of the reopen that retired the
  file's montage. `superseded_by` stays the same-montage replacement and is null for such a file.
- **A file of a retired montage is kept, readable and marked; nothing is deleted** (the requester's choice, spec 2):
  an invalid one is not discarded when its details arrive. The cursor carries the mark as a `superseded` change,
  also for a file already superseded by a replacement (D13).
- **An activation of a retired montage is never built**, whether or not it had a file; `wlxpp nwb build` refuses
  it. The new montages' canonicals are fired by wl.works, as any canonical is.
- **A canonical's description names no group by id any more** (D14). Where a shared group touches its montage, it
  ends with one fixed sentence: *Electrodes it shares with other montages at one position are also sorted across
  those montages, in shared-group files that name the montages they span.* The montages block below said the
  group's id, probe, montages and electrode count; no real file carries that, since no lab host has run the
  pipeline. No file is corrected in place (no `corrected` change), so `nwb_description.json` does not change.

**The four choices that bind the rest**
- **D6, the retirement seq:** a pass retires at the seq of the latest pending reopen and places every pending
  one, so each `retired_*[].positions_seq` joins a `reopens[]` entry and its reason.
- **D10, the range:** a request is in range between `derived_seq` and the listed `positions_seq`, inclusive; null
  only for montages derived with no positions.
- **D12, the retry:** answered first and writes nothing.
- **D15, a same-set `PUT` while a reopen is pending** records its seq on the stored positions only, so the
  reopen's trigger is not overtaken and wl.works' Confirm gate does not stick; the placing pass then lists it.

**When it ships**
- **Development databases are rebuilt**, never migrated: the new tables `request.PositionReopen`,
  `core.RetiredMontage` and `core.RetiredGroup`, and new columns (`PositionSet.set_seq`,
  `MontageDerivation.derived_seq`, the flag's `probe_serial`, `insertion_number` and `edge`, and the `reopening`
  status). `READ COMMITTED` needs `binlog_format` `ROW` or `MIXED`, as for the montages piece.
- **To tell wl.works at the merge:** the three changed schema files and its pin, with `job_request.json` unchanged;
  `reopen`; the three codes and which is final; `selection.positions_seq` and that a request without it is
  refused for a session whose montages come from positions; the lists of retirements; the flag fields; the split
  fix; and that a canonical's description no longer names a group.

---

# OPEN — the console-settings reader: a form is an act, and the NWB file's stimulus tables carry each look as drawn

**Added by the console-settings reader (2026-11-28).** Opened with
[`specs/2026-11-28-console-settings-reader-design.md`](superpowers/specs/2026-11-28-console-settings-reader-design.md).
This host now reads wl-xcon's console settings and withdrawn changes (XC-513, XC-529). **Shipped at that merge**,
not before. Two schema files are re-exported, **descriptions only** (D6): `docs/schemas/nwb_description.json` and
`docs/schemas/session_listing.json`. No field is added or removed, so a pin is optional.

**`GET /sessions`, and the NWB description: a form counts as one act** (D1)
- **`training_records.parameter_changes` counts a form as one act**, in the listing and in the description: one per
  act among a set, a hand-back, a range edit and a revert, since 2026-11-28 a form too. A clear and a switch are
  not counted, and neither are the new kinds `shaping` and `withdrawn`.
- **The listed count rises by one per form row from deploy;** a file built earlier keeps the count it was built
  with until it is rebuilt, so one session can read differently before and after a rebuild.
- **A withdrawn row's actor is by kind only, and files built before this merge may differ.** Before this merge a
  `withdrawn` row was a kind this reader did not know, and its `detail` was published as written, `staged_by`'s name
  and account included. After it, `detail` replaces any mapping that carries a `name` or an `account` with its
  `kind`, for every kind. **Any NWB file built before this merge from a session with a withdrawn row must be found
  and rebuilt:** the rows are the `core.ParameterChange` rows whose stored `row` has `"kind": "withdrawn"`. No lab
  host has run this pipeline, so no real file is known to carry a name today.

**The NWB file gains** (the stimulus tables' columns are written only where the record carries them: a session
recorded before wl-xcon's console build has exactly the stimulus columns it had)
- **The trials' `shaping`** column (on, frozen or full, as the rig's record says), where some line carries it.
- **`drawn` names `full` and a form's id**, beside the pool and the staircase it already names.
- **`stimuli` and `stimulus_objects` gain `size_deg`, `window_deg` (objects only) and `light_xy`** (a 2-D column,
  the CIE 1931 [x, y] of the light a look was drawn in), only where some entry of the file carries them (D3). A
  missing number is NaN and a missing pair `[NaN, NaN]`. A size or pair wl-xcon wrote unreadably is none.
- **`parameter_changes` gains the kinds `form`, `shaping` and `withdrawn`, and the column `staged_by_kind`**
  (D2). A form's `shape`, and a withdrawal's `cid` and `withdrawn` (what was taken back), are in `detail`. A
  withdrawal's `staged_by` is published by kind only (box, member or system), never by name or account.
- **A block's `ended` may be `shaping`** (the training switch closed the stage the full task's start ends, or ended the
  full task's block as training was switched back on), in the blocks table and in `RunBlock.ended`; and **`varied` may be `by` `scaled`** (a size scaled
  by eccentricity).
- **The colour texts are corrected, and `object_window` may be a multiple** (D7): a trial's `object_window`
  setting may be a multiple of the object's radius, so `window_deg` is the degrees. A look's light is its colour's
  `xyz` times its fraction only at saturation 1; at any saturation its drawn chromaticity is its `light_xy`.
  Each realization's `macaque_row` is its calibration's macaque luminance row.

**A look's light in cd/m² is not published yet.** The requester accepted wl-xcon's shape on 2026-11-28:
`light_xyz_cd_m2`, CIE 1931 XYZ in cd/m², written beside each look's `light_xy` and null wherever `light_xy` is
null. wl-xcon has not built it and will tell us the commit; reading it is a later small piece. This piece publishes
`light_xy` only and computes no light. The earlier ask for `light_luminance_cd_m2` and `light_colorset` is dropped
in favour of this.

---

# OPEN — the montages piece: positions in, montages out, and a role for the electrodes montages share

**Added by the montages piece (2026-11-24).** Opened with
[`specs/2026-11-24-montages-design.md`](superpowers/specs/2026-11-24-montages-design.md) (wl.works' review of it,
2026-11-24, is folded in: `positions_seq` orders the positions and is echoed in the listing, no author is carried,
a refusal names the field and the position, and the gap before run 1 is `0`). This host now derives a session's
montages from wl.works' probe positions and its own census, lists them, and takes requests against them.
**Shipped at that merge**, not before. Three schema files change and wl.works pins them once:
**`docs/schemas/job_request.json`, `docs/schemas/session_listing.json` and the new
`docs/schemas/positions_request.json` must be taken at or after it.** `nwb_description.json` does not change.
The prose is in `docs/ops/lab-host-protocol.md` (`PUT /positions`, `GET /sessions`, `POST /jobs`).

**`PUT /positions`, new: `docs/schemas/positions_request.json`** (Tasks 1 and 5)
- **The body** is the whole set of a session's positions every time: `subject`, `session_datetime`,
  `positions_seq` and `positions`, each with `serial`, `insertion_number` (1 to 255, wl.works', never renumbered),
  `inserted_at`, `ended_at`, `end_kind` (`withdrawn` or `moved`), `inserted_after_run` and `ended_after_run`.
  The answer is `200` `{"positions_seq", "changed"}`.
- **Placement is wl.works' `place()`, kept exactly** (D3): a time is a whole minute (`[t, t + 60 s)`) or a
  second, the window is half-open and widens by 60 s each side when t = 0 came from the manifest, and it is
  placed in the gap it touches. **Two additions to it:** **`0` names the gap before run 1** in `inserted_after_run`
  and `ended_after_run` (D4; otherwise a run number names the gap after that run), and **the seq is recorded
  after a request fires** (D2): once a session's first request is accepted a changed set is a `409`, a higher seq
  with the same set records the seq alone, and the listed `positions_seq` follows it at once, so a gate that
  compares the seq it sent with the listed one does not stick.
- **The statuses:** `422` for a body that fails, each message naming the field and the `insertion_number`; `404`
  for a session this host has not landed (its own message, `no session of subject '<subject>' at <session_datetime>
  has landed here`); `409` with a `positions_seq` for a seq below the stored one, the stored seq with another
  set, or a changed set after the first accepted request. A non-empty set for a session whose request was accepted
  with no positions is a `409` carrying `positions_seq` 0.
- **The montages follow on the daemon's next pass**, not in the answer: send nothing against them until
  `GET /sessions` lists your seq.

**`GET /sessions`: `docs/schemas/session_listing.json`** (Task 7)
- **`positions_status`** (`not_needed`, `waiting`, `placed` or `ambiguous`; `waiting` by default) and
  **`positions_seq`** (the seq the stored derivation was made from, or null).
- **`montages`** (null unless `placed` or `not_needed`): `montage_id`, `start_s`, `end_s`, `run_numbers` and
  `probes` (`serial`, `insertion_number`, `electrode_config_hash`, `sortable_runs`).
- **`shared_groups`** (null likewise; `[]` when nothing is shared): `group_id`, `serial`, `insertion_number`,
  `montage_ids`, `n_electrodes`, `electrodes` and `sortable_runs`.
- **Three flags**, `position_edge_ambiguous`, `position_edge_inside_run` and `probe_without_position`. None blocks
  anything by itself; an `ambiguous` session lists no montage until it is corrected.
- Every listed session is listed once more, since each entry gains these fields.

**`POST /jobs`: `docs/schemas/job_request.json`** (Tasks 8 and 9)
- **`metadata.montage_boundaries` is retired.** The field stays in the schema as `deprecated` with `maxItems` 0 and
  no longer required: an empty list is accepted, a non-empty one is a `422` (`retired_field`). A request names a
  montage this host listed in `selection.montage_id`; **a canonical names a listed montage**, and its runs are
  the montage's window. Montage ids now start at 1, and are this host's, not wl.works'.
- **`role: shared`, new:** `selection.group_id` (a listed group's) in place of `montage_id`, with
  `selection.probe_runs` for its one probe (at least one run, each among the group's `sortable_runs`) and
  `metadata.probes` exactly that probe. Answers and idempotency are a canonical's; the `200` body is
  `{"activation": {"subject", "session_datetime", "group_id", "activation_id": 0}, "accepted": true}`. Stored to
  wait for sorting; `GET /nwb` lists nothing for it. `montage_id`, `run_numbers` and `supersedes_activation_id`
  with it are a `422`.
- **With positions stored, each `metadata.probes` entry names one** (same `serial`, same `insertion_number`), and
  each probe's runs are among its `sortable_runs` in the montage (D14), a derivative's too.
- **New refusals, each a `422` that is safe to send again:**
  - a montage or group not listed, or listed at a `positions_status` other than `placed` or `not_needed`: *no
    montage N is listed for …: positions_status is S; send PUT /positions, or rebuild the request from a fresh GET
    /sessions*;
  - **a request built from an older listing is refused, never applied**: the session's stored positions seq differs
    from the seq its montages were derived from (*its positions changed (seq N) since its montages were derived
    …; send the request again once GET /sessions lists seq N*);
  - a shared request with no `probe_runs` for its group's probe, or an empty list (*group G: a shared request
    names at least one of its sortable runs for probe S in selection.probe_runs*);
  - a request that races a re-derivation (*the montages of … were derived again while this request was checked*).

**`GET /nwb`: no schema change.** A file's probes take the insertion their montage places them at, and its notes
say what it could not place (a probe with two site maps, one with no sortable run in the montage); a canonical's
description names the shared groups its montage belongs to (since the reopening piece, 2026-11-28: no group by id; see its block).

**When it ships**
- **A session lists `waiting` until the daemon has passed it**, and a session with ephys needs its positions sent
  before any request against it can be accepted. **Development databases are rebuilt**, never migrated: new core
  and request tables.
- **To tell wl.works at the merge:** the three schema files and its pin; `PUT /positions`; the retired field; the
  `shared` role; the refusals above; and that a seq it sent is listed only after the daemon's next pass.

---

# OPEN — the wl.works-facing piece: what a request may send, and what both listings now carry

**Added by the wl.works-facing piece (2026-11-24).** Opened with
[`specs/2026-11-24-wl-works-requests-design.md`](superpowers/specs/2026-11-24-wl-works-requests-design.md)
(the requests agreed with wl.works, sessions wl-works-ea and wl-works-78, 2026-11-20 to 2026-11-24, in its Plan 20 §15;
the requester's choices of 2026-11-24 for ordered times, `t0_datetime` and the rig as an actor). It is built for
wl.works' plan 20b-1b, so that it can send every field in its first version and **pin at one merge of ours**.
**Shipped at that merge**, not before. Three schema files change, and a copy vendored before the merge refuses
what is new: **`docs/schemas/job_request.json`, `docs/schemas/session_listing.json` and
`docs/schemas/nwb_description.json` must be taken at or after it.** `nwb_description` stays at version 3; every
field below was added within a version, with a default, so a description or listing written before reads
unchanged.

**`POST /jobs`: `docs/schemas/job_request.json`**
- **`metadata.runs[].marked_bad`** (boolean, default `false`) **and `bad_reason`** (string of at most 1000
  characters, default null). They go together: a mark with no reason (empty or white space) or a reason with no
  mark is a `422` naming the run. **Send null, not `""`, as the reason of an unmarked run.** The request keeps
  them as received. The NWB file's runs table gains `marked_bad` and `bad_reason` columns, and its description
  gains the same two fields on each run, from the file's own request; a later mark reaches a file through a
  replacement, not by correcting it in place. A run the request does not list reads as not marked.
- **`metadata.subject_details.nickname`** (1 to 64 characters, default null; longer or empty is a `422`). It is
  stored as the animal's nickname and written into the file's subject, in `/general/subject/description`, and
  the description's `subject.nickname`. A request without one leaves the stored one as it was. A changed
  nickname does not correct a file already built; a replacement carries it.
- **`metadata.experimenter` is at most 64 characters** (a `422`; it failed at the database before). Empty is
  still accepted.
- **`idempotency_key` is 1 to 64 characters** (a `422`). `wlw-act-` and a 36-character uuid is 44.
- **A retry of a request stored before a field was added is the same request.** The stored payload is read
  again through today's `JobRequest` before the comparison, so the new defaults are not a difference. A field
  **removed** since storing still makes an honest retry a `409`, since today's model cannot read the stored
  payload and the two are compared as stored. No field is removed here.
- **Naming a run that ends before it starts is a `422`**, asserting it in `metadata.runs` or naming it in a
  derivative's `run_numbers`: the message names the run and both its times. The listing leaves such a run out,
  so a copy of the listing never holds one. **A canonical need not assert it**: it is left out of the runs the
  montage's window requires; a window whose every run is of this kind is a `422`, never an empty file.

**`GET /sessions` and `GET /nwb`: paging**
- **`limit` may now be sent**: `?since=<cursor>&limit=<n>`, one positive integer with no upper bound; absent,
  the whole page is returned as before. **Send `limit` only after this merge**: before it, a `limit` is a `422`.
  Any other key, a repeat, or a malformed value is a `422` on both.
- **The cursor** is the latest `change_seq` on the page, or `since` (0 without it) on an empty page. A page of
  fewer than `limit` entries means caught up. Only the sessions or files on the page are built.
- **`GET /nwb`'s order changed**: files are ordered by each file's latest `change_seq`; they were ordered by
  activation key. An unpaged call returns the same files and the same `cursor`. A reader that took the order from the
  key must sort.

**`GET /sessions`: `docs/schemas/session_listing.json`**
- **`ListedRun.task_hash`** (string or null): the content hash (`sha256:` and its digest) of the task file the
  run ran, from the run's start row in wl-xcon's record; null where the rig named none or named a path. wl.works'
  task pages key on it.
- **A run, block or file that ends before it starts is left out of the entry and flagged.** The flag code is
  `ends_before_start`; `ListedFlag` gains `segment_id` (string or null, beside `run_number` and `block_number`),
  which names a file. Its message names the item and both times. **It is the one flag that means something was
  withheld**; every other flag is a hint. Equal start and end is listed. The listed run, block and segment
  models also refuse an end before a start, so a copy that validates takes the same check. The rest of the session is listed.
- **`t0_datetime`** (naive UTC, microseconds, or null) **and `t0_source`** (`barcode`, `rig_clock`, `nidq_meta`
  or `manifest`, or null): the wall-clock time of session t = 0, and where it came from. `manifest` is the
  imprecise case, the manifest's `started_at` (what `session_datetime` is), taken when no other source falls
  within 60 s of it. Both are null until the daemon stores them, and they are fixed then: the NWB file holds
  the same value for every file built since. This is what lets a person's move time of day be placed between
  runs. `wlxpp nwb build` no longer takes `--nidq-timezone`; the re-time route is in `docs/ops/lab-host-protocol.md`.
- **`training_records.system_pauses`** (integer, default 0): the rig's own pauses, sent when its display process
  died. **`training_records.pauses` now counts a person's pauses only** (a pause row with no actor still counts as
  a person's). A copy that summed or compared `pauses` over time sees it fall for a session with a rig pause.
- **`ListedActor.kind` may be `system`** (the rig itself, by its process's name, no account), beside `box` and
  `member`. wl-xcon's build E sends `{"kind": "system", "name": "display"}`, accepted as written (the requester,
  2026-11-24). `kind` is a plain string in the schema, so no copy refuses it; a reader that names each kind
  needs the new one.

**`GET /nwb`: `docs/schemas/nwb_description.json`**
- Each run gains `marked_bad` (boolean, default `false`) and `bad_reason` (string or null). `subject` gains
  `nickname` (string or null).

**When it ships**
- **Every listed session is listed once more.** Each flag now carries `segment_id`, each run `task_hash`, each
  session `t0_datetime`, `t0_source` and `system_pauses`, so each digest changes once.
- **Every NWB file built before this stays as it is.** None is rebuilt for it, and none carries a mark or a
  nickname unless a later request does.
- **To tell wl.works at the merge:** `limit` may be sent; the new fields above; that `GET /nwb`'s order changed;
  that an unmarked run's reason is null; and its plan 20b-1b's pin.

---

# OPEN — the NI keeps time: a segment's key is its path, tier N, clock `nidq`, and two more reference sources

**Opened 2026-11-20** with part 3b-1 of
[`specs/2026-10-18-training-records-and-backup-clock-design.md`](superpowers/specs/2026-10-18-training-records-and-backup-clock-design.md)
(amendments 39-51; the requester's rulings of 2026-10-18, 2026-10-30 and 2026-11-19). The sync box always runs,
with a backup, and a session without it must still get in. When the sync box's log does not reach the session's
last run, SpikeGLX's NI keeps the time. **Shipped at 3b-1's merge**, not before.

- **`GET /sessions`: a segment's key is now `segment_id`, in place of `segment_barcode`.** It is a string, the
  file's path within its system's folder, and it is the same under every clock. A `ListedSegment` carries
  `segment_id`, `start_s`, `end_s` and `probes`; a `ListedRun`'s `segments` are the `segment_id`s of the segments it
  spans, each listed once in the session's `segments`. The key's order is no longer time order: order segments by
  `start_s`. `docs/schemas/session_listing.json` refuses a field it does not know, so **a copy vendored before
  this change refuses every listed segment; pin it at or after this change.**
- **`GET /sessions`: `tier` may be `N`** (`A`, `B`, `C`, `D` and `N`): the NI kept the session's time, its codes
  hold every run, and nothing failed. Under the NI every other device has no way onto the NI's clock, so a session
  with one is `D` (amendment 51).
- **`GET /sessions`: `clock` may be `nidq`.** It was `syncbox`, `nidq` or `lab`, null until chosen, with
  `syncbox` the only one built; `nidq` is built now. `lab` is part 4.
- **`GET /nwb`: the description's `quality.reference_source` gains `rig_clock` and `nidq_meta`**, within version 3
  (`barcode`, `manifest`, `rig_clock`, `nidq_meta`). They name where t = 0's wall-clock time came from under the
  NI: the rig's clock fitted to the recording, or the first NI file's `fileCreateTime`.
- **`GET /nwb`: the description's `quality` gains `clock`** (`syncbox` or `nidq`), within version 3, defaulting
  to `syncbox`, so a description written before reads unchanged. `docs/schemas/nwb_description.json` refuses a
  value it does not know: **a strict version 3 reader refuses an NI session's description until it has these two
  values.** The listing's `clock` and the description's `quality.clock` say the same thing.
- **Added by 3b-2 (2026-11-20): under the NI, a session with Intan can now be tier N.** Intan is placed on the
  NI's clock by its strobes. Nothing in the listing's or the description's shape changes. A session with an
  Intan recording that cannot be anchored, the eye tracker or the cameras stays `D`.
- **Added by 3b-2: the NWB file's `processing/timebase/system_clocks` gains a `time_source` column under the NI
  only** (`clock`, `strobes`, `none`). It is in the file, not in the description, so nothing here needs
  vendoring.
- **Added by 3b-2: `GET /sessions`: a listed rejected segment's `reason` may now be `no_strobe_anchor`**: an
  Intan recording whose strobes could not be matched to the NI's. `docs/schemas/session_listing.json` types a
  `RejectedFile`'s `reason` as a plain string, not a fixed set, so no vendored copy refuses it; a reader that
  names each reason needs the new one.
- **Added by 3b-3 (2026-11-20): under the NI, a session whose sync box recorded only part of it can be tier N.**
  The NI's own barcodes place the sync box, the eye tracker and the cameras over the part the box covered, and
  the box's codes there are checked against the NI's. A session whose eye tracker or cameras the NI's barcodes
  cannot place, because the NI recorded none or a file decoded none, stays `D`. Nothing in the listing's or the
  description's shape changes: the description's `notes` name the covered span and what it left out, and the NWB
  file's `system_clocks.time_source` may read `barcode` under the NI, in the file, not in the description.
- **Added by 3b-3: `GET /sessions`: a listed rejected segment's `reason` may now be `outside_covered_span`**: under
  the NI, a file none of whose barcodes the NI recorded, so it lies outside the part the sync box covered. It is
  left out and named, and does not make the session `D`. `docs/schemas/session_listing.json` types a
  `RejectedFile`'s `reason` as a plain string, not a fixed set, so no vendored copy refuses it; a reader that
  names each reason needs the new one.
- **Added by the eye tracker's analog copy (2026-11-21): under the NI, the eye tracker may be placed by its analog
  copy** on one of the NI's analog inputs, over its whole recording, so a session whose eye file holds no barcode
  can be tier N. **`GET /sessions`: a listed rejected segment's `reason` may now be `no_analog_match`**: an
  eye-tracker file whose copy was found but refused and which no barcode placed, or an eye file that is not the
  one its copy placed. It makes the session `D`. **The NWB file's `system_clocks.time_source` may read
  `analog`.** Both are plain strings: `docs/schemas/session_listing.json` types a `RejectedFile`'s `reason` as a
  plain string, not a fixed set, so no vendored copy refuses it, and `time_source` is in the file, not in the
  description, so nothing needs vendoring. A reader that names each value needs the new ones.
- **Added by the analog copy: reworded texts and a report section.** Under the NI, the NWB file's `system_clocks`
  column texts `worst_residual`, `fitted_rate`, `residual_rms` and `first_sample` each now say what they hold for
  the eye tracker placed by its copy, and `time_source`'s text gains `analog`. The description's `notes` say how
  the eye was placed: the NI channel, the eye signal, the lag, and whether it was measured. The daily report
  (`wlxpp report`) gains the section "Eye placed by its analog copy (24 h)", naming each copy refused, each
  measured lag more than one frame from the rig's previous one, each copy whose measured lag fails its checks
  (out of bounds, or more than a frame from the barcodes), which makes the session D, and each absent copy whose
  channel search the two files' clocks did not aim. Nothing in the listing's or the description's
  shape changes.
- **Every listed session is listed once more** when this ships: each segment's key changes, so each digest does.
- **Every NWB file built before this stays as it is.** Nothing here asks for one to be rebuilt.

---

# OPEN — the rig's record, read whole: new fields in the NWB description, and the live-change count's meaning

**Opened 2026-11-07** with
[`specs/2026-11-07-rig-record-fields-design.md`](superpowers/specs/2026-11-07-rig-record-fields-design.md)
(§7, §8; the requester's decisions of 2026-11-07 in §0), answering wl-xcon's asks C2a, C2b, C3 and XC-399.

- **`GET /nwb`:** each description gains, within version 3 and each defaulted so a description written before
  reads unchanged: each run's `plan` and `end_reason`; each block's `ended`; each condition's `drawn` and
  `live` (its drawn and person-held values, which no longer read as its own `settings` or `varying`) and its
  trial counts' `eased`. `docs/schemas/nwb_description.json` refuses fields it does not know. **wl.works vendors
  no copy yet**, and nothing there reads `GET /nwb` (wl.works, 2026-11-07; its `main` at `7461f4d5` holds
  neither), but its January spec's §11 vendors our schemas at a pinned commit and refuses an unknown key, so
  **the copy its plan 20b-1 vendors must be pinned at or after this change.** *(Corrected 2026-11-07: this said
  a copy must take these first, as if one existed.)*
- **The count of live parameter changes changes meaning**, in the listing's `training_records` and the
  description's: since wl-xcon's engine build C3 the change log also holds hand-backs, range edits, reverts,
  clears and switches; the count is a person's acts on a setting, one per act among a set, a hand-back, a range
  edit and a revert. A session from before C3 counts as before.
- **The file gains** trials-table columns (what each trial paid, its sequence, aids, draws, holds and planned
  place), runs- and blocks-table columns (plan, end reason, stop, counts, each block's end), and `rig_record`
  tables (`stimuli`, `stimulus_objects`, `unopened_blocks`, `shortfalls`, `condition_counts`); none is in the
  description beyond the fields above.
- **`rig_record_problem` flags also say a run row's new field that could not be read**, once per field per
  session ("2 run rows: `seed` is not a whole number or null, so it is read as none"), beside the run rows' other
  problems; the run is kept.
- **A question, closed 2026-11-24:** should the listing's runs carry `plan` and `end_reason`? `ListedRun` refuses
  unknown fields, so nothing is added until wl.works says yes. **wl.works said on 2026-11-21 that it is not
  needed, so nothing is added** (design spec `2026-11-24-wl-works-requests-design.md` §2.7). What follows is
  the answer it gave on 2026-11-07, kept as it was. *wl.works' answer, 2026-11-07, its reading of its own specs and
  not its owner's ruling:* `end_reason` has a consumer (the January canonical-NWB spec's runs-by-probes grid,
  where wl-xcon's stop reason is a hint beside each run), and `plan` has none; its plan 20b-1, which reads the
  listing's runs, confirms or reverses this. Nothing is added until it does. That grid's "wl-xcon's stop reason"
  may already be met by the listing's `stopped_because` and `stop_kind`, which its spec's listing section names
  and the listing sends; its spec predates `end_reason` (2026-09-30 against wl-xcon's 2026-10-22).
- **Every listed session whose change log holds C3 rows is listed once more** when this ships: its count, and so
  its digest, changes.

---

# OPEN — wl-xcon's training records, counted, and the clock that kept each session's time

**Opened 2026-10-18** with part 1 of
[`specs/2026-10-18-training-records-and-backup-clock-design.md`](superpowers/specs/2026-10-18-training-records-and-backup-clock-design.md)
(§3.2, §3.4; amendment 14; the requester's decisions in §0), answering wl-xcon's ask 1 of 2026-10-11
(its XC-321). Every live change the rig applied and every console control it was sent is kept in this
host's database and in the NWB file's `rig_record` module, each timed by the code it strobed or by the
rig's clock fitted to the recording. **wl.works is sent their counts, never the rows.**

- **`GET /sessions`:** each session gains `training_records` (`parameter_changes`, `pauses`,
  `manual_rewards`; null for a session wl-xcon did not run, zeros for one read before this host carried
  them) and `clock` (`syncbox`, `nidq` or `lab`, null until chosen; `syncbox` is the only clock built
  yet). `docs/schemas/session_listing.json` refuses fields it does not know. **wl.works vendors no copy yet**
  (wl.works, 2026-11-07), but its January spec still names `session_listing.json` **at `6a67ae2`** to vendor,
  which refuses these fields: **the copy must be pinned at or after this change.** *(Corrected 2026-11-07: this
  said a copy must take these first, as if one existed.)*
- **`GET /nwb`:** each description gains `training_records` (`parameter_changes`, `controls`) within
  version 3, null for a session wl-xcon did not run; `docs/schemas/nwb_description.json` likewise.
- **Who acted is not sent:** neither the listing nor the file names a person for a change or a
  control (decision 6).
- **A `rig_record_problem` flag may now name `parameter_changes.jsonl` or `controls.jsonl`:** a line it
  could not read, or a count of codes that disagrees, so those rows stay untimed.
- **Every listed session is listed once more** when this ships: each entry changes, so its digest
  does.
- **Later parts add** the timing tiers N and L and further `reference_source` values (the spec's §7);
  each is sent here when built.

---

# OPEN — what wl-xcon's record says the session was, in the listing and the NWB description

**Opened 2026-10-14** with
[`specs/2026-10-14-session-kind-and-warnings-design.md`](superpowers/specs/2026-10-14-session-kind-and-warnings-design.md)
(§4, §5; the requester's decisions in §0), answering wl-xcon's ask 5 of 2026-10-11 (its XC-325).
wl-xcon's engine build B writes every session's kind (training, piloting or recording), the display
calibration it and each run ran against, and each warning it accepted. **Carried, never acted on
here:** whether a training or piloting session gets a canonical NWB is wl.works' to decide.

- **`GET /sessions`:** each session gains `session_kind`, `calibration` (`id`, `standard`,
  `measured_on`) and `accepted_warnings` (each `code`, `detail`, `accepted_in`, `how`, `run_number`,
  `at_local` and `by`); each run gains `calibration`. `docs/schemas/session_listing.json` refuses
  fields it does not know. **wl.works vendors no copy yet** (wl.works, 2026-11-07), but its January
  spec still names `session_listing.json` **at `6a67ae2`** to vendor, which refuses these fields: **the
  copy must be pinned at or after this change.** *(Corrected 2026-11-07: this said a copy must take
  these first, as if one existed.)*
- **Who accepted a warning** is listed by name and wl.works account (`by.kind` is `box` for a name
  typed at the rig, `member` for a wl.works member), never by the token's id or its issuer. The NWB
  file names no one.
- **Every listed session is listed once more** when this ships: each entry changes, so its digest
  does.
- **A `rig_record_problem` flag's message now begins "the rig's record:",** and each problem names
  the file it is about (`runs.jsonl`, `config.json` or `warnings.jsonl`).
- **The NWB description** gains `session_kind`, `calibration`, `accepted_warnings` (each `code` and
  `run_number`) and each run's `calibration`, within `schema_version` 3. Its exported schema refuses
  fields it does not know, as the listing's does, so the copy of `docs/schemas/nwb_description.json`
  you were asked to vendor (above, "measured runs"), none yet (wl.works, 2026-11-07), must be pinned at
  or after this change. Selecting a dataset by kind can use them.
- **The kinds differ from yours.** wl-xcon writes three: `training`, `piloting` and `recording`
  (its `wl_xcon/findings.py::SESSION_KINDS`, read at `b2c2850`). Your session record, as your plan
  `docs/superpowers/plans/2026-10-14-16b-1-the-visit.md` builds it (read on your `main` at
  `3cad5e43`), allows two: `CHECK (kind in ('training', 'recording'))` and
  `SESSION_KINDS = ["training", "recording"]`; `piloting` appears in none of your documents. A
  record taken from the listing would refuse a piloting session. How to map, or whether to add the
  third, is yours and the requester's to decide; this host lists what the rig wrote.
- **A null kind means one of three things:** a session wl-xcon did not run, one whose record predates
  its engine build B, and one this host read before carrying the kind (2026-10-14) all list
  `session_kind`, `calibration` and `accepted_warnings` as null, null and `[]`. Nothing distinguishes
  them in the listing.
- **Problems stored before 2026-10-14 name no file:** a `rig_record_problem` flag read before then says
  "line 5: not JSON", where one read since says "runs.jsonl line 5: not JSON".

---

# OPEN — subject corrections reach every file already built

**Opened 2026-10-05**, answering the open question wl.works' January canonical-NWB spec left for this
repository (`docs/superpowers/specs/2026-09-30-january-canonical-nwb-design.md` §7 and §12, read on
its `main` at `4a994ee3`): *"a metadata-only rebuild of a published file whose subject details were
corrected"*. Spec
[`specs/2026-10-05-subject-corrections-design.md`](superpowers/specs/2026-10-05-subject-corrections-design.md),
the requester's decisions of 2026-10-05.

- **A correction you send is written into every file already built for that animal,** published or
  not, canonical or derivative, current or superseded, in the daemon pass after the request that
  carries it. Nothing is re-sorted, and the lab's annotations in the files are kept.
- **Each corrected file says so.** Its subject's description, and its description's `notes`, gain a
  line such as *"Corrected 2026-11-02: date of birth 2016-03-02 → 2016-03-01."*
- **`GET /nwb` lists each corrected file again** past your cursor, with its new `subject`. Nothing
  in the listing or description contracts changes; the description stays at version 3.
- **A request that leaves the date of birth out does not clear it:** the one on record stays,
  and the request's other details are still corrected.
- **A correction changes four checksums,** those of `/general/subject/species`, `sex`,
  `date_of_birth` and `description`, which the description lists with the file's written-once
  datasets; every other checksum stays as built. A manifest that froze the file's checksums (your
  Plan 24 §3.3) sees a correction there, and only there.
- **What to amend on your side:** §7's *"A file already published keeps the details it was built
  with, and the only fix wl.works can ask wl-xpreproc for today is a full replacement"* is no longer
  true once this merges; the animal's *"N files built with earlier details"* falls to zero within a
  pass of the request that carries the correction. Nothing new is asked of you.

---

# OPEN — measured runs, and what a block is now

**Opened 2026-10-01**, answering ask 2 of wl.works' three asks back (its
`docs/superpowers/specs/2026-09-30-january-canonical-nwb-design.md` §12, read on its `main` at
`c8dc0613`). The requester accepted all three in principle on 2026-09-30. The landed-session list
(ask 1) and per-probe block lists (ask 3) are designed next.

- **Measured runs** come from a new `RUN_START` escape (`0x8006`, carrying the run number and task
  code) and a new `RUN_END` marker (4), not from 4135/4136, and are held in `core.Run`
  ([`specs/2026-10-01-runs-and-trials-design.md`](superpowers/specs/2026-10-01-runs-and-trials-design.md)).
  The intent of ask 2 is met: runs measured on the recording's clock and numbered in session
  order.
- **A block is now a stretch of trials inside a run.** The requester ruled this in wl-xcon's
  session on 2026-10-01, superseding the glossary row *"block = one run of one task"*.
  wl.works' plan to create ELN blocks from measured runs, and to send each block's id as the run
  number, is wl.works' to revise; wl-xcon is telling it the same.
- **Asserted blocks are checked against measured ones.** `timebase.TimingProvenance.block_agreement`
  compares each `core.Block` wl.works asserts with the measured `trial.Block` of the same
  `block_id`, start and stop within a few milliseconds, and a disagreement puts the session at
  tier D. A block asserted from a run would fail it: a block starts several code words after its
  run's `RUN_START`, and block numbers part from run numbers once a run stops before its first
  trial, which uses no block number in wl-xcon's session-levels plan (on its branch
  `session-levels-design`).
  *True when written. Since the run requests (merged `ecd1616`, 2026-10-02) a request asserts
  runs, each checked against `core.Run` as it arrives; `block_agreement` is retired with
  `core.Block`.*
- **Until wl-xcon sends the new codes,** a real recording has no measured runs or blocks.
  wl.works' grid should read that as *waiting*, not as an empty session.

**wl.works' answer, 2026-10-01**: its
`docs/superpowers/specs/2026-10-01-block-run-vocabulary-design.md` §5, approved by the requester
that day, read on its `main` at `3d0f4358`. wl.works renamed its *block* to *run*. Every note,
verdict and study link is written on the run (`animal_session_run`, formerly
`animal_session_block`). Measured blocks are shown read-only, in a new `recording_block` table that
only its landed-session poll writes. Its grid reads a landed session with no measured runs as
*waiting for the rig's run markers*. **Its asks, revised, for the joint design of pieces 2 and 3:**
1. **Ask 1, widened:** the landed-session listing carries, under each run, its blocks: number in
   the session and in its run, the block type's name, start and end on the recording's clock,
   trial count, and whether it closed. *`BLOCK_START`'s payload carries no type name; the rig
   record's `block` field, joined by `trial_number`, does. Whether the listing can carry it is for
   the joint design.*
2. **Ask 2, answered:** wl.works reads `core.Run`, and its run number is wl-xcon's
   `run_in_session`. The premise that wl-xcon sends no `BLOCK_START` is withdrawn.
3. **Ask 3, renamed:** per-probe **run** lists in a canonical request. A run bad on one probe is
   left out of that probe's sort only.
4. **New: a canonical request asserts runs, not blocks.** Each run's number, start and end, and
   wl.works' id for it are checked against `core.Run` as blocks are checked against `trial.Block`,
   at the same tolerance of about 2 ms, which catches a request built from a stale listing.
   wl.works asserts no blocks. The field names are this repository's to choose, and wl.works asks
   that they say *run* (for example `works_run_id`).
5. **Noted:** the NWB-files entry below says the description's per-block entries join
   `animal_session_block` through `works_block_id`. They should join each run to
   `animal_session_run`. A dated note is added there; the code changes with the joint design.

**Designed 2026-10-01** ([`specs/2026-10-01-session-listing-and-run-requests-design.md`](superpowers/specs/2026-10-01-session-listing-and-run-requests-design.md),
approved by the requester), and wl.works told the same day. **Ask 1 is BUILT** (its Plan A):
`GET /sessions?since=<cursor>`, documented in `ops/lab-host-protocol.md` and exported as
`docs/schemas/session_listing.json`. Vendor that schema once this is on `main`.
- **Each session:** its key and rig session name; `tier` and `rejected_segments`; its runs, each
  with wl-xcon's task and stop reason, the barcodes of the SpikeGLX segments it spans *(Corrected 2026-11-20: a
  segment's key is its path, `segment_id`, since part 3b-1; see the first entry above)*, and its
  blocks (number in the session and in the run, block type, times, `closed`, trial count); the
  segments once each, with every probe's serial, site map, `electrodes` (SpikeGLX electrode
  numbers) and `imro_table` (the segment's `~imroTbl`, verbatim, for its montage-plan
  comparison); the serials; and its flags.
- **The block type** comes from the rig record's `block`, joined by `trial_number`, as asked.
- **Two refinements before vendoring** (the listing's deferred minors, 2026-10-01): a segment's
  `probes` is null until the probe census has read it, and a new flag, `rig_record_problem`,
  names what wl-xcon's run record could not supply.
- **Asks 3 and 4, and item 5, are BUILT** (its Plan B, branch `spec/run-requests`). Vendor
  `docs/schemas/job_request.json` and `docs/schemas/nwb_description.json` once it is on `main`:
  - **A canonical request asserts runs**, in `metadata.runs` (`run_number`, `start_s`, `end_s`,
    `works_run_id`), and holds every measured run whose start lies in its montage's window, each
    asserted. A derivative names its runs in `selection.run_numbers`.
  - **Each probe's runs** are `selection.probe_runs`, keyed by serial and stated in full for
    every probe, as your Plan 20 §1.2 rule has it. A run bad on one probe is left out of that
    probe's list only.
  - **The check runs as the request arrives,** start and end within 2 ms of `core.Run`. The old
    block check, `TimingProvenance.block_agreement`, was computed before any request existed, so
    it never ran in your flow; it is retired with `core.Block`.
  - **What the answers mean:** a `422` ending *rebuild the request from a fresh GET /sessions* is
    a stale listing, so stop and show it. A `422` saying the session has no measured run yet
    clears itself: resend once `GET /sessions` lists its runs. A `409` naming a run's
    `works_run_id` means the two records disagree about which run it is: stop.
  - **`metadata.blocks` and `selection.block_ids` are refused** with a `422` naming
    `metadata.runs` and `selection.run_numbers`; an empty `metadata.blocks` is accepted. A
    canonical can no longer name a subset of its montage's runs.
  - **The NWB description is version 3:** `runs` replaces `blocks`. Each run carries
    `works_run_id`, to join `animal_session_run`, with its task, interval, `closed`, trials,
    coverage, conditions and measured blocks; each probe carries `sorted_runs` (in a
    derivative, all of its runs).

---

# OPEN — wl.works fires the canonical NWB, and regenerates it by naming what it replaces

*Acknowledged by wl.works on 2026-09-30, read on its local `main` at `862f3af9`, which was not yet pushed. It is queued in its `docs/superpowers/brainstorm-queue.md` as "wl-xpreproc's three NWB-export asks", its next session's brainstorm, and the requester confirmed the asks as theirs.*
*Its `docs/ops/waiting-on.md` now says that wl.works fires the canonical and wl-xpreproc generates it.*

**Opened 2026-09-30** with the canonical lifecycle
([`specs/2026-09-30-canonical-lifecycle-design.md`](superpowers/specs/2026-09-30-canonical-lifecycle-design.md)),
on the requester's decision that day: **wl.works fires every canonical**. Everything the decision
needs lives in wl.works: which probe insertions define the montages, which blocks are bad, and
the subject's details. This host cannot ask for them, since wl.works opens every connection, and
it must not guess a montage (parent spec §8.3, "no insertion record → no canonical").

**This repository's half is built.**
- **A canonical request may name its block set:** `selection` gains `"role": "canonical"` with
  `block_ids`. Without `role`, a request means what it always meant.
  *True when written. Since the run requests (2026-10-01) a canonical holds every run of its
  montage, and a run bad on one probe is left out of that probe's `selection.probe_runs`;
  `block_ids` is refused. See "measured runs, and what a block is now" above.*
- **A replacement names what it supersedes:** `"role": "canonical"` with
  `"supersedes_activation_id": N`.
  - `N` must be the montage's current canonical.
  - This host creates a new canonical at the next free activation id, with `supersedes = N`,
    and answers with its key.
  - The old file stays exactly where it is, readable, its annotations untouched.
  - A replacement naming anything else is a `409`: wl.works and this host disagree about which
    file is current.
- **A canonical request without `supersedes_activation_id`,** for a montage that already has
  one, returns its current canonical.
- **`GET /nwb` lists a superseded file with `superseded_by`,** carried to a cursor by a
  `superseded` change.
- **An `invalid` file is rebuilt here** once the subject details it lacked arrive in a job
  request. wl.works need do nothing for it.

**Still open on their side:**
1. **Run the 12-hour clock,** and wait until the ELN holds the session's insertions, block
   verdicts and subject details. Then send a canonical job request, and re-fire while the ELN
   is not current: the parent spec's "retryable state with no manual step" (§8.3.1) is now
   wl.works'. A `422` naming a session this host has not ingested yet is the ordinary
   "not yet": retry it.
2. **Leave out bad blocks** by sending `"role": "canonical"` with `block_ids`.
   *Since 2026-10-01: leave a bad run out of each probe's `selection.probe_runs` instead.*
3. **Regenerate with a replacement** naming the current canonical, and treat a `409` as a
   disagreement for a person.
4. **Read `superseded_by`** in `GET /nwb`, alongside wl.works' own `supersedesId` and
   `supersededAt` (Plan 24 §10.4).
5. **Change `docs/ops/waiting-on.md`,** which says "wl-xpreproc generates the canonical session
   NWB automatically some hours after the data lands". wl.works now fires it; wl-xpreproc still
   generates the file.

---

# OPEN — NWB files: find them, select them by what they hold, and say which are active

*Acknowledged by wl.works on 2026-09-30, read on its local `main` at `862f3af9`, which was not yet pushed. It is queued in its `docs/superpowers/brainstorm-queue.md` as "wl-xpreproc's three NWB-export asks", its next session's brainstorm, and the requester confirmed the asks as theirs.*

**Opened 2026-09-29** with NWB publishing
([`specs/2026-09-29-nwb-publishing-design.md`](superpowers/specs/2026-09-29-nwb-publishing-design.md)),
the requester's decisions: every finished NWB file is published to the NAS with a description
of what it holds; a file is on the fast share when it belongs to a dataset someone has marked
active in wl.works; and **wl.works' dataset builder (Plan 24) is what assigns files to datasets**,
by task, by the stimulus settings of the conditions that actually ran, by the experimenter's
notes, and later by areas, probes and processing results.

**This repository's half is built.** None of it needs wl.works to reach this host; wl.works opens
every connection, as always ([`docs/ops/lab-host-protocol.md`](ops/lab-host-protocol.md)):

- **`GET /nwb?since=<cursor>`** lists every file whose record changed: its activation, status,
  where it is now (host, share, path relative to the share, and `fast` or `slow`), and its
  description. The cursor only increases.
- **Each file's description** ([`docs/schemas/nwb_description.json`](schemas/nwb_description.json))
  is also written beside the file as `<identifier>.json`, so wl.works need never open an NWB to
  decide anything (its own Plan 20 §4.5 asks for exactly this). Per block it names the task, the
  conditions that ran with their stimulus settings and trial counts, and per-system coverage;
  per file, the subject, the data types present, the timing tier and the checksums.
  *Since version 3 (2026-10-01) these are per run, each naming its `works_run_id`.*
- **Checksums are `sha256`** of each written-once dataset's decoded contents, as Plan 24 §3.3 and
  its item 1 settle.
- **`PUT /nwb/active`** takes the whole set of activations that belong on the fast share, every
  time ([`docs/schemas/active_set_request.json`](schemas/active_set_request.json)). This host
  moves the files; the next `GET /nwb` shows where they went.

**Still open on their side:**

1. **The dataset builder's predicates reach into the description**: a condition's settings, the
   data types, and later probes, areas and the processing summary. Plan 24's predicates today
   "live on **blocks**" (its §1.1); the description's per-block entries are shaped to join onto
   `animal_session_block` through `works_block_id`.
   *True when written. Since 2026-10-01 wl.works' blocks are runs (`animal_session_run`), and the
   description should join each run to it. See "measured runs, and what a block is now" above.*
2. **"Active" is a record with a person's name on it**, not a status column, per Plan 24 line 60
   ("Status is derived, never stored").
3. **wl.works computes which activations its active datasets match, and sends them** with
   `PUT /nwb/active` whenever that set changes.
4. **wl.works polls `GET /nwb`** to fill `analysis_activation`'s location triple (Plan 23
   §10.1), instead of the owner of that row reading paths out of anywhere else.
5. **The planner's planned experiments stay intent.** The requester's own caution, 2026-09-29:
   planned sessions do not always follow through as planned, so datasets select on what was
   recorded.

---

# OPEN — the activation-request payload gains the subject's details

*Acknowledged by wl.works on 2026-09-30, read on its local `main` at `862f3af9`, which was not yet pushed. It is queued in its `docs/superpowers/brainstorm-queue.md` as "wl-xpreproc's three NWB-export asks", its next session's brainstorm, and the requester confirmed the asks as theirs.*

**Opened 2026-09-28** with the NWB builder
([`specs/2026-09-28-nwb-builder-design.md`](superpowers/specs/2026-09-28-nwb-builder-design.md)
§9), the requester's decision: every NWB file names its subject's species, sex and date of
birth, and **wl.works' `animal` record is the authority for all three.** wl-xpreproc lands only a
stub (`ingest/landing.py`: sex unknown, a 1900-01-01 placeholder birth date), and cannot fetch
the rest, for §11.2's reason: everything it needs from the ELN arrives with the request.

**This repository's half is built.** `contracts/protocol.py`'s `MetadataBundle` gains an optional
`subject_details`, and `docs/schemas/job_request.json` carries it:

```json
{ "species": "Macaca mulatta", "sex": "F", "date_of_birth": "2016-03-02" }
```

`species` is a Latin name, at most 64 characters (element-animal's `Species`); `sex` is `M`, `F`
or `U`; `date_of_birth` is an ISO date. All three are optional, and unknown keys are refused.
`responder/jobs.py::accept` writes them into the subject's own record, replacing the stub; the
latest request wins.

**Why it matters more than metadata usually does.** `nwbinspector` rates a subject with neither
age nor date of birth as CRITICAL (measured 2026-09-28), and a file with a critical finding is
not published. **Until wl.works sends `date_of_birth`, no NWB file is publishable.**

**Still open on their side:** their caller must send the field, and row 18b's fake wl-xpreproc
must accept it.

---

# OPEN — each insertion's aim and latest area assignment, in the request

**Opened 2026-09-30** with probes and areas in the NWB
([`specs/2026-09-30-nwb-probes-design.md`](superpowers/specs/2026-09-30-nwb-probes-design.md)
§4), the requester's decision: every NWB file and its description carry both the insertion's
**aim** and its **latest area assignment**, each labelled for what it is. wl.works holds both:
`item_insertion.targetArea`, `atlas` and `atlasLevel`, and `insertion_area_assignment` (its Plan
19, read on its `main` at `a28ee96`). This host cannot fetch them, for §11.2's reason.

**This repository's half is built.** `contracts/protocol.py`'s `ProbeEntry` gains two optional
keys, and `docs/schemas/job_request.json` carries them:

```json
{ "serial": "19011110001", "insertion_number": 1,
  "target": { "area": "V4d", "atlas": "CHARM", "atlas_level": 6 },
  "area_assignment": { "area": "V4d", "source": "at_rig", "asserted_at": "2027-06-01T10:15:00Z" } }
```

`target` is all three or none. `area_assignment` is the insertion's latest assignment: `source`
is one of Plan 19's six, and `asserted_at` keeps its microseconds. `responder/jobs.py::accept`
records the report, where the latest request wins, and every assignment, append-only. The probes
stage joins the report to the probe the recording names, by serial.

**Read but not confirmed there:** Plan 19's `insertion_area_assignment` row lists no atlas column,
so an assigned area arrives without one. If an assignment does carry an atlas, the contract gains
a key.

**Also flagged:** a probe inserted twice in one session (moved, so a second insertion with the
same serial) cannot be joined. The request does not say which montage each insertion covers, and
this host notes the case in the file rather than guessing. If the case is real, each entry needs
its montage.

**Still open on their side:** their caller must send both keys, and row 18b's fake wl-xpreproc
must accept them.

---

# OPEN — the montage definition widens, and §14 item 10 moves with it

**Opened 2026-08-22** while designing Phase 2a
([`specs/2026-08-22-phase-2a-ephys-schema-design.md`](superpowers/specs/2026-08-22-phase-2a-ephys-schema-design.md)
§3.2.2). **This is the one with a real coupling; the payload item below is the easier half.**

**The finding.** Electrode bank selection changes between blocks, and **Kilosort takes one channel
map**, so across a bank change one map names two different sets of physical sites. Sorting across
it fails exactly as sorting across a probe move does. §8.3's *"a maximal interval during which no
probe moved"* did not cover it, and now reads *"no probe moved **and no electrode bank changed**."*

**Why it reaches wl-works.** §14 item 10's still-open amendment to Plan 24 §10.4 keys the canonical
uniqueness index on the montage — it currently keys on `(animal_session_id) WHERE role =
'canonical'`, which makes the three-penetration case unrepresentable. **If montage now means "no
movement and no bank change", that pending amendment's own definition moves with it.**

**Applying either alone leaves the two repositories disagreeing about what a montage is**, which is
worse than applying neither: the index would enforce a grain wl-xpreproc no longer uses.

**Not applied here, deliberately.** §14 item 10 is wl.works' own open item, authored on their side.
wl-xpreproc has ruled its half; whether wl.works accepts the widening is theirs to answer — the same
narrowing-rather-than-closing that item 9 below settled on, and for the same reason.

---

# OPEN — the §11.2 activation-request payload gains `trajectory_id`

**Opened 2026-08-22.** Phase 2a §5.5. The payload gains **`trajectory_id` per insertion**, alongside
the probe serials and insertions it already carries, so that `ProbeInsertion` can record which
trajectory a penetration ran — closing electrode → trajectory → CT/MR coregistration.

**wl-xpreproc cannot fetch it instead.** §11.2: *"the app binds only to the WireGuard interface and
we are on the lab LAN with no route in. So everything this machine needs from the ELN must arrive
with the request."*

**Two consumers, which is why this is an amendment and not an implementation detail.** §11.2 makes
the protocol document a pre-January frozen interface, and wl.works' **18b contract tests run against
a fake `wl-xpreproc`** — so the payload shape is load-bearing on their side before either machine
exists.

**Depends on** `wl-works` `docs/superpowers/specs/2026-08-22-trajectory-identity-design.md`
(committed there as `38de8d6`), which defines what a `trajectory_id` is.

**2026-08-26 — this repository's half is built, and the shape is now frozen.**
`contracts/protocol.py`'s `MetadataBundle.probes` was `list[dict[str, Any]]`, which recorded
nothing a second implementer could build against; it is now `list[ProbeEntry]`, and
`docs/schemas/job_request.json` carries the field. What wl.works must send, per insertion:

```json
{ "serial": "NP-1234", "insertion_number": 1, "trajectory_id": "T-0042" }
```

`serial` is `varchar(32)` and required; `insertion_number` is `tinyint unsigned` and required;
`trajectory_id` is `varchar(64)`, **optional, and null is legitimate rather than provisional** —
see below. Unknown keys are refused (`extra="forbid"`), so a misspelled `trajectroy_id` is a `422`
rather than an insertion that silently records no trajectory.

**One ruling was needed to write the field, and it corrects something we had already written.**
Asked and answered 2026-08-26: *"there will be instances where a probe is inserted along a
non-planned trajectory."* `schema/ephys.py` had asserted that *"a penetration made before any
post-operative scan legitimately names a `planned` one; null means only 'not recorded'"* — which
assumes a planned trajectory always exists to fall back on. It does not. That comment is corrected
in place, with the reversal recorded.

**This narrows their §9 item 1 rather than closing it.** Their open question is which stance
`item_insertion.trajectoryId` points at, and it warns against *"a null that means three things"*.
That discrimination is still theirs to make; what is settled is only that **wl-xpreproc will never
attempt it** — this host records what arrived and infers nothing from an absence. A missing
`trajectory_id` is explicitly **not** a quarantine condition: §8.3's *"no insertion record → no
canonical"* is about a missing insertion, which hides a probe move; an insertion naming no
trajectory hides nothing.

**Still open on their side**, and unchanged by the above: their caller must actually send the
field, and row 18b's fake wl-xpreproc must carry it.

---

# CLOSED — item 9, the block and montage precondition

**Applied 2026-08-15** on `wl-works` `main` at `156fb6f`, "docs: wl-xpreproc has ruled its half
of the block-authorship question". Committed locally and **not pushed** — that repository's
remote belongs to another worker, who handles its publication.

**Every precondition below was re-run before writing, and one of them mattered.** `main` had
moved from `de4329f` to `d5be699` between deferral and application, exactly the case the
checklist was written for. Both anchors were confirmed still present and unique;
`git log de4329f..main` over both target files came back empty, so the other worker had touched
neither. Both edits are pure appends — 35 insertions, zero deletions — and the item count in
`waiting-on.md` was recounted from the source list at 36 before and 36 after, confirming no
count moved and no recount was owed elsewhere.

**The item was narrowed, not closed, and that was deliberate.** wl-xpreproc ruled its own half;
whether wl.works accepts the split is theirs to answer, and the entry says so with its owner
unchanged. Closing an item on their behalf would have been the same unilateral move that made
this amendment necessary in the first place.

---

## The original deferral

**Opened 2026-08-15 while designing Phase 1c-2.** Full context in the design spec's §14.1.

## Why it is deferred rather than applied

The `wl-works` working tree was on `row-30b-chat-ingest-impl` with `src/lib/zulip/api.ts` and
`tests/integration/user-management.test.ts` modified. That repository's remote belongs to
another worker. Writing into a dirty feature-branch tree is what
[`memory: wl-works-concurrent-sessions`] exists to prevent.

## The finding

Two documents describe one gap from opposite ends, and neither owns closing it.

- **wl-xpreproc §8.3.1** (2026-08-13) ruled that this pipeline never writes block rows, decodes
  boundaries, cross-validates against `animal_session_block`, and **quarantines when rows are
  absent**. §13 recorded item 9 as *Closed*.
- **wl-works Plan 11 §3.2** still reads *"neither taken… Owner: whoever plans 11a"*, and warns
  from its own side: *"If nobody has created the block rows by then, it has nothing to select
  over."*

Because wl-xpreproc will not author these rows and **cannot open a connection to wl.works to
fetch them** (Plan 18 §4.1, Plan 20 §4.1, Plan 10 §11 — pull-only, confirmed from both sides),
they became a blocking precondition for every automatic activation. Nothing commits wl.works
to producing them, or says by when.

**The same applies to montage boundaries.** §8.3 refused to guess them for the same reason, so
`item_insertion` carries an identical precondition. wl-xpreproc's `Activation` table has a hard
foreign key to `Montage`, so with no montage row `submit()` cannot be called at all.

## The proposed resolution, which wl-works' own text already points at

Plan 11 §3.2 names three options and refuses only one. §8.3.1 refused the same one — a machine
writing into `animal_session_block` — and did not consider the third, which Plan 11 §3.2 states
plainly and leaves open:

> **The second is not obviously refused, and that is worth saying rather than assuming.** A
> block boundary decoded from a strobe is a **measurement**, not an authorship claim — closer
> to row 27's transcription of `log_cmd.txt` and row 29's transcription of a `.spectrashop`
> header than to a person writing a notebook entry. **Whether it lands in this table or in one
> wl-xpreproc owns is the actual question**, and it belongs to whoever plans 11a or 20b.

**wl-xpreproc already owns that table.** `wl_xpreproc/schema/core.py` declares `Block` with
`works_block_id=null : varchar(64)` — a nullable pointer at the authored record — and `Montage`
alongside it. So the resolution needs no new structure on either side:

| Concern | Owner | Table |
|---|---|---|
| The **measurement** — boundaries decoded from the event stream | wl-xpreproc | `core.Block`, `core.Montage` |
| The **authored record** — `label`, `position`, `createdBy`, task and template links | wl.works | `animal_session_block`, `item_insertion` |
| The **link**, asserted when a human authors the row | wl.works asserts, wl-xpreproc records | `core.Block.works_block_id` |

This satisfies Plan 14 §3.3 exactly as rows 27 and 29 already do — an actor-less job writes its
own table and never an authored record — and it removes the precondition, because the canonical
activation selects over wl-xpreproc's measured blocks rather than waiting on a human. Absence of
the wl.works row stops being a quarantine and becomes an unlinked block, reported and harmless.

## The amendments to make

Against the entries that already exist. Both are appends in the `Overtaken YYYY-MM-DD by …`
form; nothing is rewritten.

1. **Plan 11 §3.2** (anchor: the block ending *"**Owner: whoever plans 11a**, since these rows
   are 11a's and the canonical trigger cannot be built until it is answered."*) — append a dated
   block recording that wl-xpreproc has ruled its own half, that it owns `core.Block` and
   `core.Montage` as measurement tables with `works_block_id` as the link, and that the third
   option this section itself left open is the one taken. The canonical trigger is therefore no
   longer gated on 11a.

2. **`docs/ops/waiting-on.md`** (anchor: the item beginning *"Who creates `animal_session_block`
   rows, and when — and it gates the automatic canonical NWB rather than merely inconveniencing
   it."*) — the same narrowing. If the resolution above is accepted the item **closes**; state
   the closure and its date rather than leaving it under "Waiting on a prior decision".

3. **Montage travels with it.** Say so explicitly in both, so `item_insertion` is not discovered
   later as a second instance of one problem.

## Preconditions to re-verify before applying

`main` moves under this repository — it did between the 2026-08-12 deferral and its application.
Do not trust the anchors; re-read them.

- [ ] `git -C ../wl-works branch --show-current` is `main`, and `git status --porcelain` is empty
- [ ] both anchor strings above are still present and **unique**
- [ ] `git -C ../wl-works log <last-known-main>..main -- docs/superpowers/specs/2026-08-03-plan-11-eln-design.md docs/ops/waiting-on.md` — if non-empty, re-read both sections rather than applying blind
- [ ] **before any merge, print `git log main..<branch>` and read it.** A branch cut from a
      feature branch rather than `main` fast-forwarded twenty unrelated commits onto `main` on
      2026-08-12. The listing was printed and not read.

## Ledger

Closing item 9 in `waiting-on.md` **moves a count** — that file's "Waiting on a prior decision"
group loses an entry. Per the corpus convention, recount that group from the source list rather
than decrementing the prior number, and state the derivation in the commit message. Check
`AGENTS.md`'s status paragraph and `CHECKPOINT.md` for any total that includes it.

---

# CLOSED — the 2026-08-12 batch

**Closed 2026-08-13.** Both amendments landed on `wl-works` `main` at commit `3b49ced`,
"docs: the canonical index must key on the recording montage, not the session".

## What was deferred, and why

Written 2026-08-12 when another session held the `wl-works` working tree — HEAD was on
`row-30a-chat-sso` with four files modified, including `docs/ops/waiting-on.md`, which
these amendments also touch. Writing into that tree would have collided with work in
progress, so the edits were held here with verbatim anchors instead.

**Nine other amendments had already landed** on `main` at `5e219ee`. These two were the
remainder.

## What landed

1. **Plan 24 §10.4** — the partial unique index keyed on `animal_session_id` alone, which
   permits one live canonical activation per session. Plan 19 §6.1 records that three
   penetrations in one rig day are three insertions and **one session**, so a
   three-penetration day needs three canonicals and the index forbade the second. It is
   correct for every session without a probe move, which is why the error was invisible.
   `analysis_activation` gains `montageId` and the index keys on the pair.

2. **Glossary §1** — `recording montage` added to the lab-word map: a maximal interval
   during which no probe moved, the grain at which unit identity holds.

## The re-verification that mattered

`main` had moved between deferral and application — the other session merged row 30a, so
the tip went from `5e219ee` to `6622592`. This file's own preconditions said to re-read
both target sections in that case rather than trust the anchors, and that check ran:

- `5e219ee` confirmed still an ancestor, so the nine earlier amendments were intact
- both anchors confirmed unique
- `git log 5e219ee..main -- <both target files>` confirmed empty, so the other session had
  touched neither

**Then, before merging, `git log main..<branch>` was confirmed to contain exactly one
commit.** That check is here because its absence caused a real incident on 2026-08-12: a
branch cut from `row-30a-chat-sso` rather than `main` fast-forwarded twenty unrelated
commits of an unmerged feature onto `main`. The listing was printed and not read. Run it
and read it.

## Ledger

Neither amendment moved a count — no table added, no spec added, no roadmap cell status
changed — so `AGENTS.md` and `CHECKPOINT.md` needed no recount, and the commit message
says so explicitly rather than leaving it silent. `docs/ops/waiting-on.md` gained no entry:
both items are corrections to specs, not deferrals gated on hardware, KU Leuven, real data,
or a prior decision. Checked against all four labels; none fits, and the correct response
to that is not to propose a fifth.
