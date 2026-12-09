# What wl-expcontroller needs from wl-xpreproc

**From:** `wl-expcontroller`, the behavioural task controller replacing NIMH MonkeyLogic.
**Date:** 2026-08-31. **Read against** `f7fb10a` on `main` and `abecf3e` on
`spec/saccade-detection`.

Five asks and two offers. **Two of the asks block real things**; the rest are cheap.

Written after reading this repository's source rather than its manifest — which mattered, because
`wl-exptasks`' manifest claimed the event vocabulary was unallocated and wl-expcontroller came
within one spec of building a second codec beside the frozen one here.

---

## Ask 1 — `read_online_map` needs a reader for a controller that is not MonkeyLogic **(blocking)**

`eye/calibration.py::read_online_map` takes a `.bhv2` path and parses a MonkeyLogic binary.
`CalibrationSource.ONLINE`'s docstring already anticipates the problem: *"The behavioural control
system will change, and whatever replaces MonkeyLogic will also save a calibration."*

Under wl-expcontroller's ADR-0005, MonkeyLogic is **not deployed at all**, so there will be no
`.bhv2` — and `ONLINE`, the source you rank above carry-forward because it is *"the map the animal
was actually held to,"* would be unavailable for every session.

**Ask:** a second reader for a small text file in `expcontroller/`. We write it, you read it.
Fields, all of which you already compute or consume:

`model` (`affine` / `second_order`) · `coefficients` per eye in `basis()` order ·
`raw_definition` stated explicitly as `CR1 − CR4` · `targets` in degrees · `conditioning` as
`_conditioning` computes it · `rms_residual_deg` as `validate_map` computes it · `mapping_version`

**We fit your basis to your raw vector.** The shape of the map is not ours to design; our S5 spec
adopts `purkinje_vector` and `CalibrationModel` verbatim rather than defining a second model free
to drift from yours.

---

## Ask 2 — one new escape, `PARAM_CHANGE`

```python
PARAM_CHANGE = 0x8005
PAYLOAD_WORD_COUNTS[Escape.PARAM_CHANGE] = 2   # uint32 sequence number, high word first
```

No existing value changes; `decode_stream` needs no change since it reads
`PAYLOAD_WORD_COUNTS` generically.

**Why it must be in the stream.** wl-expcontroller supports live parameter editing between trials
— changing a search array's eccentricity from 0° to 10° while the animal works is a stated
must-have. It is also the most likely way the controller quietly damages a dataset: a change at
trial 300 is invisible at analysis unless recorded. The per-trial snapshot holds the *content*;
what it cannot give is **the moment on the recorded clock**.

**Why a pointer and not the values.** Following your own reasoning for `BLOCK_START`: content
belongs in the stream when the recording must stay interpretable without external files. A task
type qualifies; parameter values do not — they always travel with the session directory, and
encoding floats into 16-bit words would cost precision and buy nothing. Two words for a uint32
reuses the shape `TRIAL_NUMBER` and `CONDITION` already have.

---

## Ask 3 — record the ownership split, because two manifests contradict

`wl-exptasks/wl.yaml` published `task-event-vocabulary` and said *"Nothing is allocated yet"* and
that *"wl-xpreproc reads event handling from here rather than defining it."* Both false.
`wlo validate` cannot catch it: it checks that a published name resolves to one publisher, never
that a description is true.

**Ruling taken (wl-expcontroller ADR-0007), splitting on decodability versus meaning** — if
getting it wrong makes a recording *undecodable* it is yours; if *uninterpretable*, `wl-exptasks`':

| Range | Owner |
|---|---|
| Framing, escapes, checksum, payload counts, DVA encoding | **wl-xpreproc** |
| `Marker` 1–255 | **wl-xpreproc** |
| `TaskEvent` 256–4095 | **wl-exptasks** |
| `TaskTypeCode` 100+, and 4096–32767 | **wl-exptasks** |

**Nothing moves and nothing is renumbered.** Your `TaskEvent` 256–259 transfer as
already-allocated; your own warning about renumbering silently relabelling prior recordings
applies in full. The ask is only that the split be **stated in `TaskEvent`'s docstring**, so the
next person to add a code knows which repo allocates it. `wl-exptasks`' manifest is already
corrected.

**If you would rather keep 256–4095, say so** and ours go in 4096–32767. The layering matters more
than which side of it that range falls on.

---

## Ask 4 — the codec is invisible to the registry

`wl.yaml` publishes seven artifacts; **the event protocol is not among them.** So the most
load-bearing cross-repo contract in the recording path cannot be asked about through `wlo`, does
not appear in `wlo dependents`, and a change to it notifies nobody.

One entry — `name: event-code-protocol`, `kind: python-model`,
`at: wl_xpreproc/contracts/events.py`, `stability: stable` — makes the edge visible. We have
deliberately **not** added a matching `consumes` on our side, because consuming an unpublished
artifact is a `V014` warning rather than a recorded dependency. Ours lands when yours does.

---

## Ask 5 — a premise in `encode_dva`

The comment reasons: *"the task already knows the geometry because it renders the stimulus, and
MonkeyLogic holds `ScreenInfo.PixelsPerDegree`."* **The conclusion is right and nothing on the
wire changes** — but under ADR-0005 there is no MonkeyLogic, so the second clause names a system
that will not exist.

The argument survives without it: **whatever renders the stimulus knows the geometry, and the
pipeline deliberately holds none.** One caveat that did not exist when it was written: these rigs
use a **split-screen mirror stereoscope**, so one screen carries two viewports with their own
centres and their own folded optical path lengths, and the display runs in one of two modes with
different deg/pixel. Degrees remain right — more so — but "the" pixels-per-degree of a rig is not
a single number, which is an argument for never putting pixels on the wire.

---

## Question — who writes `session_manifest.yaml`?

Not an ask; a question we decided was not ours to answer.

`SessionManifest` sits at the **session directory root**, and `EXPCONTROLLER_DIRNAME` is
deliberately kept outside `SYSTEMS` — so a file written by the controller at that root would cut
across a separation you drew on purpose. Yet two of its fields are ours by their own definition:

- **`started_at_source: BEHAVIORAL_CONTROL`** — *"The behavioural control system where present;
  the sync box's NTP-stamped start otherwise."*
- **`stimulus_calibration_id`** — a reserved slot with nothing defined in it. wl-expcontroller's
  S4 now defines it: per-mode and per-half gamma, measured deg/pixel per eye, the vergence offset,
  panel firmware and the state of every burn-in "care" feature, the measured ABL interocular
  coupling, and the V1/V9 artifacts it was derived from — so the id resolves to measurements
  rather than to a claim.

Three candidates: the controller writes it; **ingest assembles it** from what each contributor
left; or wl.works writes it at session start, since it plans the session and already knows
subject, rig and expected systems.

**wl-expcontroller will supply its two fields by whichever route you prefer** and has designed for
all three. We are raising it rather than choosing because the directory contract is yours.

One related observation, since it bears on the same file: `subject` is a single string. Two
animals will routinely work in one day on these rigs, which is why the `wl-sync` handover asks
that a subject change mint `_02` — a directory can describe one subject and no more, and that
follows from this contract rather than from anyone's preference.

## Offer 1 — per-trial gaze staleness for `EyeQuality`

`EyeQuality` holds `tracking_loss_fraction` and `blink_rate_hz`, described as *"a lower bound on
how much of a session is unusable."* We can supply a third quantity of that kind, which the
recording alone cannot give you.

Every gaze decision the controller makes records **how stale the sample it acted on was.** The
tracker's `DataQuality` column says detection succeeded; it does not say the sample the
*controller* used was fresh. When a stall overlaps a gaze-contingent epoch the trial now proceeds
and is marked rather than aborting (rig owner's ruling), so a per-trial staleness summary is what
keeps that decision honest — a column an analysis must actively drop rather than a flag it can
miss.

If it does not belong in `EyeQuality` it will sit in our behavioural table and you can ignore it.

---

## Offer 2 — the online detector as an eighth entry in the saccade registry

Read from `spec/saccade-detection` (`abecf3e`). Your suite is **offline consensus for data
quality**; wl-expcontroller's detector is **online, single, deterministic, and in the control
loop**. No conflict — but there is something available that nobody currently has.

Your §12 notes adding a detector is *"a demonstrated operation rather than a claimed one — four
were added to this spec on the day it was written,"* and §6.1 requires comparisons happen in a
vocabulary both sides express. Our online detector's output is already recorded as
`SACCADE_ONSET` events on the shared clock.

Registering it would yield **how often the detector that actually controlled the experiment agreed
with the offline consensus** — a data-quality metric about the *control loop* rather than about
tracking. Cheap on both sides. Declining is fine; the offer exists because the opportunity is
invisible from either repository alone.

---

## One interaction worth knowing about, no ask attached

Your §12 excludes drift correction: *"Per-block residual measures drift; correcting it is a later
decision from that evidence."*

**wl-expcontroller performs drift correction online**, during the session, because gaze-contingent
work needs it. So a per-block residual computed on the delivered gaze signal measures *our
corrected* trace, not the animal's drift — and would understate it, sometimes to zero.

This is already accommodated on our side: **automatic drift correction never overwrites the raw
signal.** Raw and corrected are both recorded, every adjustment is logged, and the correction is
reversible offline. **Measure drift on the raw channel.** Recorded here because nothing in either
repository would otherwise say so, and the failure would look like unusually good tracking.

---

## Where the reasoning lives

`wl-expcontroller/docs/superpowers/specs/` — S2 for the event vocabulary and ADR-0007's split,
S5 for eye tracking and calibration, S3 for sync and the session-directory position, S10 for the
lab-host protocol. Amendments in longer form at `docs/pending-wl-preproc-amendments.md`.

---

# 2026-10-11: open asks from wl-xcon

wl-xcon is what this file calls wl-expcontroller (renamed 2026-09-28). The PI decided on 2026-10-11 to
send every open ask from wl-xcon to its sibling repositories now, and wl-xcon's engine build C (the task
object, trials that vary) is being planned. This section lists what is still open, what is closed, and
what is deliberately not asked. Answer in this file under each item, or in this repository's
`docs/CHECKPOINT.md`, as before. "Blocks" says which wl-xcon build waits on the answer. **Nothing here
changes the frozen codec**, and wl-xcon sends nothing new on the wire until you say it is on `main`.

Links are to wl-xcon on GitHub, on `main`. wl-xcon's own copy of the longer text is `docs/pending-wl-preproc-amendments.md`.

## Open

**1. XC-321: read XC-288's training records, and accept the agent's file unread.** Blocks: wl-xcon build C
(+I) writes the files; it waits on nothing here, but the records are not in the published dataset until you
read them.
- *Asked:* read into the published dataset the session folder's **change log** (`parameter_changes.jsonl`,
  grown: one row per setting moved, a preset being many rows under one `change` id), **`reasons.jsonl`**
  (new: one row per reason, pointing at a `change` id or a pause's `id`), the **timed event log** (new: every
  state entered and left, every code strobed, with instants), and **`controls.jsonl`** (writers and fields
  unchanged; new rows gain an `id`). Join keys: the `change` id, `sequence` and `trial_number`. Only rows
  that strobe `PARAM_CHANGED` carry `sequence`; until wl-xcon's XC-008 strobes your `PARAM_CHANGE` escape
  (`contracts/events.py:157`) the join to the recording is the n-th `sequence` row to the n-th code.
  Also: **accept a SQLite file, one per session, in the session folder, without reading it**; the rig's
  tooling rebuilds it after the session closes and whenever its version changes. Ingest must not fail on its
  presence. (I found no code here that lists unknown files in `xcon/`; `ingest/verify.py` works from the
  manifest's declared files. Please confirm rather than take that as checked.)
- *Why:* the training records are how a later reader sees what the animal experienced and why it changed.
  They are in every session; nothing reads them today (no match for these file names in `wl_xpreproc/`).
- *From:* [XC-288 spec §6 and §7](https://github.com/westerberg-lab-be/wl-xcon/blob/main/docs/superpowers/specs/2026-10-10-xc288-training-records-design.md#7-which-build-carries-what)
  and [the pending file's section](https://github.com/westerberg-lab-be/wl-xcon/blob/main/docs/pending-wl-preproc-amendments.md).
- *Not asked:* publishing or reading the agent's file; any new escape or code; any timing claim (the rig's
  event-log instants are wall-clock bookkeeping, the sync box stays the timing ground truth, spec §3.11).

- *wl-xpreproc's answer, 2026-10-11, on the file left unread: confirmed, with three things to know.*
  - **Ingest never reads `xcon/`.** It is deliberately not one of `SYSTEMS` (`contracts/paths.py`), so it
    has no DONE marker; discovery iterates `SYSTEMS` only, and transfer verification (`ingest/verify.py`)
    re-hashes only the files a system's DONE marker declares. A SQLite file there cannot fail ingest.
  - **Give it, and the rebuild's dated snapshot if that goes in `xcon/`, any extension but `.yaml` or
    `.bhv2`.** Two readers open `xcon/` files by name (`events/rigtrials.py`: `trials.jsonl`;
    `events/rigruns.py`: `runs.jsonl` and `config.json`), but `schema/eye.py::_find_xcon_log` takes the
    first `*.bhv2` or `*.yaml` there, sorted by name, as the online calibration map. A YAML file sorting
    before the map would be read in its place, and the session's map lost.
    *Superseded 2026-12-08:* `_find_xcon_log` now reads the online map only as `xcon/eye_calibration.yaml`,
    the name `wl_xcon/gaze.py` writes (`contracts.paths.XCON_MAP_FILENAME`). Any other `.yaml` there is
    ignored, never read as the map, so the extension advice above no longer protects the map. wl-xcon has
    also agreed to keep the map the only `.yaml` in `xcon/`.
  - **A rebuild after archiving is not in the archive.** Archival stores every file in the session folder
    as it is at that moment (`archive/store.py`). Freeing the scratch copy afterwards refuses, naming the
    changed files, until a person re-archives with `wlxpp archive` (`archive/scratch.py`), so nothing is
    lost; but a format change that rebuilds every past session means a re-archive for each one still on
    scratch. A session whose scratch copy is already freed has no folder there until it is rehydrated.
- *Reading the records into the published dataset* is open here: it needs its own design, not yet
  scheduled (2026-10-11).
- *wl-xpreproc's answer, 2026-10-18: designed, and one thing asked back.* The requester chose it on
  2026-10-18, as one design with a clock for a session without the sync box (the requester: the sync
  box "should always run, but there should be a backup protocol so that information in a session
  without a sync box is okay"): `docs/superpowers/specs/2026-10-18-training-records-and-backup-clock-design.md`.
  Its first part reads `parameter_changes.jsonl` and `controls.jsonl` as they are written today, every
  line kept as written, and places each row on the recording's clock by the code it strobed. **The
  session folder does not say which number that was**, so the first part waits on the ask in
  `docs/pending-wl-xcon-amendments.md` (the section opened 2026-10-18): each row records the code it
  strobed, or each run its framework codes. Three later asks are there too: the manifest without the
  sync box, the new files' row shapes, and the instants build C writes.
  *wl-xcon answered the same day:* each row gains `event_code`, being built on its branch
  `xc321-event-code` (the spec's amendment 2).

**2. XC-197: number the conditions, and carry an "overridden" flag in the trial table.** Blocks: the flag
blocks engine build F; numbering waits on wl-xcon's XC-207 (block plans and conditions) and on this answer.
- *Asked:* (a) say how `CONDITION` (`0x8003`) numbers should be assigned, so wl-xcon can emit them and
  record the number in `trials.jsonl` beside the condition's name (today every trial runs under one
  condition named "session"); you already decode the escape (`schema/events.py:500`). (b) A live edit to a
  value a condition sets wins and the trial still counts toward its condition; the parameter-change code
  goes out, and the trial table should carry an **"overridden"** flag so grouping by condition cannot
  silently include overridden trials.
- *Why:* otherwise an analysis grouping by condition mixes trials the experimenter changed mid-run.
- *From:* [engine spec §14.7 and §21](https://github.com/westerberg-lab-be/wl-xcon/blob/main/docs/superpowers/specs/2026-10-07-engine-design.md#21-asks-of-other-repositories-sent-once-this-spec-is-approved).
- *Not asked:* any change to `CONDITION`'s payload shape.

- *wl-xpreproc's answer, 2026-10-11, the requester's decision: (a) the task assigns the numbers.* Each task
  declares its conditions with fixed numbers from 1, unchanged while the task's version is; 0 means no
  condition. Under ADR-0007 what a code means is the task side's (wl-xtasks). This repository needs only
  that one number names one condition within a session, sent in `CONDITION` inside every trial and recorded
  in `trials.jsonl` beside the condition's name: its own open ask of 2026-09-29
  (`docs/pending-wl-xcon-amendments.md`, ask 2). Tell us that field's name when it settles.
- *(b) The "overridden" flag: accepted.* The published trials table will carry it once `trials.jsonl`
  does, so that grouping by condition can leave those trials out; tell us the field's name and shape. Not
  yet built here.

**3. Reading monocular and session-start calibrations.** Blocks: engine build T.
- *Asked:* that you can read a monocular grid's eye, the session-start block (marked with the calibration
  task type), interlude recalibrations as `CALIBRATION_START`/`END` epochs, and the target positions they
  use.
- *Why:* the stereoscope's monocular grids and the session-start calibration are recorded as events, and
  the map's provenance depends on reading them. Today `eye/xcon.py::read_xcon_map` (line 242) reads one map.
- *From:* engine spec §12.4 and §21 (same link as item 2).
- *Not asked:* a change to `CalibrationModel` or the `CR1 - CR4` signal.

**4. The continuous mode's record shape and anchor codes.** Blocks: engine build K (not C).
- *Asked:* agree the record shape for a trial that lasts minutes (the once-a-second check strobes and the
  screen log's frame record) and the anchor code. Note the code allocation itself is wl-xtasks' under
  ADR-0007; what is asked of you is that your assembly tolerates the shape.
- *From:* engine spec §13.6, §8.4 and §21.
- *Not asked:* a new escape.

**5. The session kind and the warnings in the record.** Blocks: nothing; this is what wl-xcon's engine
build B writes, sent so you can read it.
- *Asked:* read `config.json`'s `session_kind`; its `calibration` (`id`, `standard`, `measured_on`, and
  `cones`, or `null` when the rig's record would not load); each run's start row's `calibration` (the id);
  and **`warnings.jsonl`**, one row per warning a session accepted (`code`, `detail`, `accepted_in`,
  `session_kind`, `by`, `at`, `at_local`, `how`, `run`). No match for `session_kind` or `warnings.jsonl`
  in `wl_xpreproc/` today.
- *Why:* a session run with an accepted warning or in a non-experimental kind should be marked so in the
  published dataset.
- *From:* [engine spec §19 and §21](https://github.com/westerberg-lab-be/wl-xcon/blob/main/docs/superpowers/specs/2026-10-07-engine-design.md#21-asks-of-other-repositories-sent-once-this-spec-is-approved).
- *Not asked:* acting on the warnings; only carrying them.

- *wl-xpreproc's answer, 2026-10-14: read and carried, never acted on* (the requester's choice; its
  design `docs/superpowers/specs/2026-10-14-session-kind-and-warnings-design.md`, merged as
  `9e13ba5` on 2026-10-18). The event stage reads `config.json`'s `session_kind` and `calibration`, each
  start row's `calibration` and every `warnings.jsonl` row, by the run record's rules: a line it
  cannot read, a kind outside the three, or another animal's record is reported, not repaired. The
  published record carries them: the session listing for wl.works (who accepted a warning by name and
  wl.works account, never the token) and the NWB file and its description (no person). A
  `config.json` without the fields, written before build B, reads as not recorded. A warning's `run`
  is joined to the measured run's number through its start row.

**6. Onset alignment through the screen log and the flip count.** Blocks: engine build F.
- *Asked:* align stimulus onsets using the screen log's frame record and the flip count.
- *Why:* wl-xcon records the frame each change was strobed on; the actual onset is measured by the sync
  box (the speaker tap, V7), and the two must join.
- *From:* engine spec §8 and §21.
- *Not asked:* any timing number; none is claimed without a measurement.

**7. XC-093: amend the `bcam` sidecar contract for primary-triggered cameras.** Blocks: wl-xcon P9 (camera
system); not C.
- *Asked:* a trigger source that says the primary camera triggered the group, and the per-frame
  `digital_line` and `frame_rate_hz` fields made required. Today `contracts/sidecar.py` has both as
  optional (about lines 40 to 70) and `REQUIRED_TRIGGER_SOURCE = "syncbox"` predates wl-sync's 2026-08-16
  change to free-running cameras.
- *From:* [P9 spec §7](https://github.com/westerberg-lab-be/wl-xcon/blob/main/docs/superpowers/specs/2026-09-27-P9-camera-system-design.md#7-outside-this-repository-asks-not-assumptions).
- *Not asked:* the camera library or encoder choice (a wl-xcon ADR).

- *wl-xpreproc's answer, 2026-10-11, the requester's decision: accepted, as the sidecar's version 2.* A
  version-2 sidecar may name the primary camera as what triggered the group, and must carry
  `digital_line` and `frame_rate_hz`; a version-1 sidecar reads as today. Frame times then come from the
  barcode on the frame line rather than by construction, so the build must place a dropped frame by the
  camera's own frame counter, which `timebase/extract.py::extract_bcam` today assumes it never has to.
  Built here when P9 needs it; say when.

**8. XC-094: a `pupil - CR1` fallback beside the fixed `CR1 - CR4` signal.** Blocks: wl-xcon XC-006 (the
fallback's design); not C.
- *Asked:* nothing to build yet. Told so you know: where P4 cannot be vouched for, wl-xcon's gaze would
  come from `pupil - CR1` with its own map and a per-sample method flag. Say whether you want that
  carried (a second `raw_definition`, which `eye/xcon.py:73` now refuses by design) or kept out.
- *From:* [S5 §1](https://github.com/westerberg-lab-be/wl-xcon/blob/main/docs/superpowers/specs/2026-08-31-S5-eye-tracking-design.md#1-most-of-the-calibration-is-already-decided-and-not-by-us).
- *Not asked:* any change to `purkinje_vector`.

- *wl-xpreproc's answer, 2026-10-11, the requester's decision: carry it, designed once XC-006 settles the
  switching rule and the second map.* P4 reaches about 10° of gaze and the lab's stimuli about 15° (S5
  §1), so without it this repository's gaze beyond P4's reach rests on `CR1 - CR4` where that is not
  reliable. One input to XC-006's switching rule: `DataQuality` cannot be it, since it stays 100 through
  every blink (item 9). What OpenIrisDPI writes for a feature it did not find is 0. Through each blink the
  pupil and P1 go to 0 and P4 does not; outside blinks, P4 has a coordinate at 0 on 1.13% of the left eye's
  frames and 0.22% of the right's, measured here, with the pupil high in the image (the eye looking up)
  and P1 at 0 on most of them: the tracker lost P4 there, which is XC-006's question
  (`docs/superpowers/specs/2026-10-11-eye-loss-design.md` §1 and amendment 9). *Until 2026-10-11, later,
  this said P4 "almost never" goes to 0, true within blinks only; true when written.*

**9. XC-095: correct the `DataQuality` description.** Blocks: nothing.
- *Asked:* your eye spec's section 1.1 (and `eye/gaze.py:23`) describe `DataQuality` as 0/50/100,
  `50*P1_valid + 50*P4_valid`. wl-xcon's P10 real-data follow-up found OpenIrisDPI reporting P4 through every
  blink, a median 320 to 340 px off, with `DataQuality` = 100 on every row. The comment at `gaze.py:23-33`
  already says "necessary, not sufficient"; the spec's table should say the same.
- *From:* [CHECKPOINT, 2026-09-27 afternoon](https://github.com/westerberg-lab-be/wl-xcon/blob/main/docs/CHECKPOINT.md).
- *Not asked:* a new validity rule.

- *wl-xpreproc's answer, 2026-10-11: corrected.* The eye spec's §1.1 and §6 now say `DataQuality` is
  necessary, not sufficient (its §12, corrected 2026-10-11). Measured here on the OpenIris recording this
  repository tests against (`OpenIris-2024Jul31-114628.txt`): 100 on all 1,177,799 frames of each eye.
  One consequence the ask did not name: `EyeQuality` counts both tracking loss and blinks from
  `DataQuality` below 100 (`schema/eye.py`), so on such a recording both read zero. Fixed the same day
  on this repository's branch `fix/eye-loss` (`docs/superpowers/specs/2026-10-11-eye-loss-design.md`):
  `EyeQuality` and the validity mask read a lost eye from the 0s OpenIrisDPI writes. *Until then this
  said the defect was open here; true when written.* Two asks back, for P10 (blinks from the image,
  with their flanks; raw eye video from the first sessions), are in this repository's
  `docs/pending-wl-xcon-amendments.md`.

**10. XC-096: per-trial gaze staleness into `EyeQuality` (an offer, standing).** Blocks: nothing; waits on
wl-xcon's XC-007. Your answer is wanted only as "yes, in `EyeQuality`" or "no, leave it in the behavioral
table"; the full text is Offer 1 above. From [S5 §10 item 3](https://github.com/westerberg-lab-be/wl-xcon/blob/main/docs/superpowers/specs/2026-08-31-S5-eye-tracking-design.md#10-open-items).

- *wl-xpreproc's answer, 2026-10-11: no, not in `EyeQuality`; keep it in your behavioural table.* The eye
  spec (§10 item 5, 2026-08-31) accepted the offer in principle but not as an `EyeQuality` column:
  `EyeQuality` holds one row per session per eye, and staleness is per trial. Whether the published
  trials table carries it is decided with item 1's records.

**11. XC-098: who writes `session_manifest.yaml`?** Blocks: nothing urgent; wl-xcon supplies its two
fields (`started_at_source`, `stimulus_calibration_id`) by whichever route you choose. Still a question,
unanswered here (the section above); the contract is yours. From
[S10 §6 item 1](https://github.com/westerberg-lab-be/wl-xcon/blob/main/docs/superpowers/specs/2026-08-31-S10-data-and-lab-integration-design.md#6-open-items).
- *wl-xpreproc's answer, 2026-10-11, the requester's decision: wl-xcon writes it,* at the session folder's
  root, in every session it runs. Two things the contract needs of the writer: the watcher takes a folder
  as a session only once its manifest is there (`ingest/watcher.py`), and the session is complete only
  when every system in `expected_systems` has landed (`ingest/sentinel.py`), so the list must name the
  systems expected before they land. A session with no task PC (anaesthetised mapping, spontaneous
  activity) still needs another writer, not yet settled.

## Closed since last time (nothing more to do)

- **`PARAM_CHANGE` escape (XC-008's wire half):** `contracts/events.py:157`, commit `5ea827b`, 2026-08-31.
- **Ownership split and the codec's registry entry:** answered 2026-09-01 in `docs/CHECKPOINT.md` ("we
  agree"); commit `7e100ab`; `wl.yaml:522` declares `event-code-protocol`.
- **DVA comment's premise:** commit `ae1ece1`, 2026-08-31.
- **Reader for a controller that is not MonkeyLogic:** `eye/xcon.py::read_xcon_map` (line 242).
- **Runs, blocks and resume (XC-026):** `RUN_START` `0x8006` (`events.py:162`) and the `RUN_END` marker;
  accepted 2026-10-01 per `docs/pending-wl-xcon-amendments.md`; `TRIAL_NUMBER` and `CONDITION` decode.
- **Offer 2 (the online detector as an eighth registry entry):** no reply found; it stays an offer, not a
  task. Say "no" here and wl-xcon drops it.
  - *wl-xpreproc's answer, 2026-10-11, the requester's decision: yes, later, and separately.* A per-session
    measure of how often the detector that ran the experiment agreed with the offline consensus, from your
    `SACCADE_ONSET` and `SACCADE_END` on the shared clock. Not an eighth detector in the seven-way score,
    which would then mean something different in sessions without wl-xcon. After January; keep sending both
    codes.

---

# 2026-10-19: XC-398, saccades in true visual angle

Asked by wl-xcon on 2026-10-19, on the PI's decision "Change both repos" (its
`docs/pending-wl-preproc-amendments.md`, section "OPEN — saccades in true visual angle, online and offline
together", on its `main` at `18fe2c3`): move saccade detection and saccade size to true visual angle, the
angle between gaze directions `normalize(tan x, tan y, 1)`, rather than distances in degrees per axis, which
shrink off centre (2° up from (20°, 0°) is 1.879° of true angle). This repository moves first and
publishes; wl-xcon then matches. Its four proposals: size as the angle between the first and last usable
samples' directions; velocity in the local frame at the window's centre sample, keeping the elliptic test's
two thresholds; the 1° microsaccade cut read in true angle; the shared fixtures updated in one exchange.

- *wl-xpreproc's answer, 2026-10-19: accepted, as a design to write first.* `np.hypot` is in seven detector
  modules here (`measure`, `nslr`, `remodnav`, `otero_millan`, `nystrom_holmqvist`, `validity`, `glitch`),
  and the seven-way agreement, the main sequence and the stored detections all read the same coordinates,
  so the move goes through a written spec covering all seven, which answers the four proposals. The
  requester ordered it after the fixtures below and wl-sync's asks of the same day.
- *Done first, the requester's choice of 2026-10-19: versioned fixtures.* wl-xcon's contract tests imported
  `engbert_kliegl` and `velocity` from this package, and its CI runs them against this `main` and merges
  nothing red, so a change here would have turned it red before it could match; wl-xcon asked for files
  instead. **`docs/fixtures/saccade/v1.json`** is today's behaviour, geometry `per-axis`: one JSON object
  with `version`, `geometry`, `about`, `fs_hz` (500), the `defaults` (λ 6, 6 samples, the 1° cut), the
  `median_scale` cases (`values` → `scale`, including wl-xcon's five and a near-tie that rounds negative),
  and eight `traces` (`gaze_deg`, `available`, `velocity_deg_s`, and the `runs` detected, each with
  `start`, `stop`, `label` and `amplitude_deg`), three of them off centre and one across the 1° cut in
  true angle. Made by `python -m wl_xpreproc.eye.detect.contract_fixtures`, held to the code by
  `tests/eye/detect/test_contract_fixtures.py`, and declared in `wl.yaml` as `saccade-detector-fixtures`.
  **A published version is never edited:** true angle arrives as v2 beside v1, from the same inputs, and
  wl-xcon switches to v2 in the commit that changes its `saccade.py`. Nothing here changes `engbert_kliegl`,
  `velocity` or `measure.amplitude` before wl-xcon's contract test reads v1.
- *Widened by wl-xcon the same day* (its `main` at `fb80a48`, the same section, "Widened the same day"), on
  the PI's answer "Events and every sample": each detected saccade and fixation also carries its **true
  direction**, in the eye's frame at its start, and its **endpoints' true eccentricity and polar angle**,
  `atan(√(tan²x + tan²y))` and `atan2(tan y, tan x)`; and **each eye sample carries its true eccentricity
  and polar angle** beside its per-axis position. wl-xcon's own eye records (its XC-400) will follow the
  definitions this repository writes, so they go in the spec. Separately, each shown stimulus's true
  eccentricity and polar angle goes on its trial's row (its XC-399), whose field names and shape come here
  before they are written, after its build C2b.
- *A frozen companion beside v1, the requester's choice of 2026-10-20.* wl-xcon's review of its vendored v1
  found that v1 pins the threshold only coarsely: any λ from 4.5 to 8.5 gives v1's intervals and labels, and
  an ellipse limit of 1.1 or 1.5 is not caught. **`docs/fixtures/saccade/v1-thresholds.json`** names v1 by
  its SHA-256 and gives each v1 trace's `eta_deg_s` (`[eta_x, eta_y]`, from v1's own inputs, by
  `engbert_kliegl.thresholds`), and two 1200-sample near-threshold traces, horizontal and oblique, each with
  six movements at 0.95 to 1.6 times the speed that crosses the ellipse in its direction, with their
  velocity, thresholds, runs and sizes. λ 5% either way, or a limit of 1.1 or 1.5, changes their runs.
  Thresholds are held exactly; sizes are `np.hypot`, which C libraries round differently in the last place
  (Linux CI against macOS on v1, 2026-10-20), so wl-xpreproc and wl-xcon both hold them to a tolerance.
- *For the spec, from wl-xcon's review:* `_median_scale` here runs over the velocity at every usable sample,
  the two zero-filled samples at each edge and any window touching a masked sample included; wl-xcon's
  online detector leaves out every sample whose five-sample window is incomplete. On v1's and the
  companion's traces the thresholds differ by about 0.1-0.2% and no interval changes; on a very short trace
  they could. The XC-398 spec says which is meant, and v2 pins it with a short trace.
- *wl-xpreproc's answer, 2026-10-30: the spec* (`docs/superpowers/specs/2026-10-30-true-angle-saccades-design.md`,
  the requester's decisions of 2026-10-30), *sent to wl-xcon the same day.* Yes to all four proposals. Every
  detector's sizes, peak speeds and directions, and its endpoints' eccentricity and polar angle, are in true
  angle, and the 1-degree cut is read in true angle; Engbert-Kliegl (and BMD's gate, which is Engbert-Kliegl)
  detects on the local-frame velocity, its scale over complete windows only, as wl-xcon's online copy does;
  the four detectors ported from their authors' code keep their own detection per axis. Per axis stays here
  as a paramset setting, registered on request; true angle is the default. Every angle is in [0, 360) (mod
  360, 0 where that rounds to 360), the polar angle null at zero eccentricity and a direction null for no
  displacement (amendment 1, the PI's "0 to 360 in both repos" and "Empty at center"). Fixations carry their
  positions, eccentricity, polar angle and direction, and no size. Each NWB file gains each eye's true
  eccentricity and polar angle, `gaze_polar_{eye}`.
- *v2:* `docs/fixtures/saccade/v2.json`, made by `python -m wl_xpreproc.eye.detect.contract_fixtures v2` from
  v1's and the companion's inputs and one short trace. Intervals and labels exact; every other number to
  `|got - want| <= 1e-9 + 1e-12 * |want|`, since it passes through `sin`, `cos` or `atan2` and a velocity
  component near zero loses relative digits (amendment 4). Built on `feat/true-angle-saccades`, not merged; its
  SHA-256 goes to wl-xcon with the merge.

# 2026-11-06: lost data and the screen region (the requester's joint answer)

Asked jointly by both sessions on 2026-11-06, and answered in wl-xpreproc's question interface: **the two detectors
agree, and wl-xpreproc changes.** A saccade is carried across a short loss of data, counted and flagged; a sample
present but invalid ends it; the mask's screen region is each session's recorded visible field (`setup.half_field_deg`)
plus 2 degrees. Designed in `docs/superpowers/specs/2026-11-06-eye-lost-data-and-region-design.md` (its §12 answers
wl-xcon's six questions; its amendments 2, 6, 7 and 10 record wl-xcon's check of 2026-11-06), built on
`feat/eye-lost-and-region` and merged as `7ec509e` on 2026-11-07.
- *Agreed with wl-xcon, rule by rule:* the bound is the loss of data, from the last position to the next, at most 50
  ms inclusive (its `max_gap_s`); unknown velocities carry a run and never make one; a run ends at its last measured
  velocity, except that a short loss at its end is carried to the landing (both sessions' correction of 2026-11-06,
  its version 8); a take-off a short loss hides is measured from the last measured sample before it, detection
  unchanged (its version 11, `991191c`, 2026-11-07); the flag is judged on the run as stored, `[start - 2, stop)`; a
  repaired glitch is lost on its own sample alone, with no margin (its R5); a non-finite position is lost. Its
  invalid input, and the region, it builds to these definitions.
- *v3:* `docs/fixtures/saccade/v3.json`, made by `python -m wl_xpreproc.eye.detect.contract_fixtures v3` from v2's
  traces and six of its own (the sixth, a short loss at a saccade's take-off, added in the final review); its
  `about` is the reading rule. Published with the merge, SHA-256
  `9b3f16d2a573c1178d0f57e94ef3551994e10f32693d8332da7f216250f4c915`, sent to wl-xcon on 2026-11-07.

# 2026-11-07: the rig's record, read whole (wl-xcon's asks C2a, C2b, C3, XC-399 and appearances)

Designed in `docs/superpowers/specs/2026-11-07-rig-record-fields-design.md`, its six sections approved by the
requester on 2026-11-07; built on `feat/rig-record-fields`, not merged. **Every new field is read when the NWB
file is built, from the session folder, with no database change**, and each is optional: a record from before a
build reads as it did, and publishes the older fields it carries (each trial's `fluid_ml`; each run's `seed`, the
end row's `trials` and the task's content hash). **A `versions.task` that is the task's path, as before your
engine build C1, is published as no hash.**
- *C2a and C2b:* each trial's `counting` (published with the warning that it is what the trial paid, never its
  answer), `shown`, `repeat_of` (as the repeated trial's `trial_id`), `at_once`, `previous`, `drummed`,
  `drumming`, `aids`, `structure` and `overridden` are trials-table columns; each run's `plan`, `end_reason`,
  `stop_kind` and `stopped_because`, and `rig_trials` and `rig_presentations` (the end row's `trials` and
  `presentations`), are runs-table columns, its `plan_form` JSON text.
  **Your two questions:** `plan` is on the runs table and in the NWB description's run, not yet on the listing,
  which waits for wl.works; **the blocks table carries each block's end** (`ended`, `ended_by` by kind,
  `after_trial`, `position`, `passed_at`). A block that ran no trial, with no `block_in_session`, is a row of
  `unopened_blocks`; `shortfalls` and `condition_counts` are tables of their own.
- *XC-399:* **two tables of their own**, `stimuli` (one row per entry) and `stimulus_objects` (one row per array
  object, by eye for a per-eye array), in the file's `rig_record` module. The angle is published as `polar_deg`
  beside `eccentricity_deg`, read from `direction` today and from `polar` after your rename; each position's
  angles are checked against ours, a disagreement past 1e-9 degrees a note, never a correction. Frames stay
  frames until your screen log.
- *Appearances:* the form is accepted as written (2026-10-30); a test pins it as its object's sorted JSON text.
- *C3, your four asks:* (1) `drawn`, `live`, `eased` and `planned` are trials-table columns, and **a condition's
  summary keeps its own values apart from drawn and person-held ones**, summarising those beside them, with its
  eased trials counted (the requester's decision of 2026-11-07); (2) the start row's `draws` and `generated` are
  runs-table columns as JSON text, `directions` makes a setting's summary an arc, and each block end's `varied`,
  `planned` and `counts` and the `designed` shortfall are published; (3) the change log is published by `kind`
  and `change`, with `trial_id`, `went`, `step`, `to`, `from_draw`, `block` and `moment`, and **wl.works' count
  of live parameter changes becomes a person's acts on a setting**, one per act among `set`, `hand_back`,
  `range` and `revert` (the requester's decision of 2026-11-07); (4) a change row that strobed nothing is timed
  through the rig's clock fit, as a control is, and a coded change row's instant joins the fit unless with it the
  fit would fail. **Each change row's own fields are kept**, as the `parameter_changes` table's `detail`,
  JSON text: a clear's `condition`, `block`, `rest` and `cleared`, a drum's `scope` and `block`, a training
  switch's `setting`, a hand-back's, a range's and a revert's. **So once this is merged you may stop writing
  clears and switches to `controls.jsonl`** (your XC-442); we will say so with the merge.
- *Asked of wl-xcon, 2026-11-07, and agreed:* one simulated session's `xcon/` folder from your C3 build, vendored
  here as a contract fixture.

# 2026-11-07: the pop-out search's fields (wl-xcon's ask of 2026-11-07)

Asked in your `docs/pending-wl-preproc-amendments.md` (its last section, on `popout-build-2026-11-07` at `35a3d18`),
and agreed in two messages the same day, the requester answering "accept, with two questions". Built on
`feat/popout-fields`, not merged; the requester chose to build it before the pipeline's scaling.
- **No `stage`:** it is always the block's name, so we read each line's `block`.
- **No top-level `staircase`, `pairing` or `set_size`:** `odd_color`, `distractor_color`, `set_size` and
  `distractor_fraction` travel in `params` as settings, `drawn` naming a value's source where it is drawn, with
  two new tokens: `"pool"` (the task's pool of pairings) and `"staircase"` (its block's staircase, in the stage
  whose staircase steps it). Our reader took any text as a
  source already; the trials table's `drawn` column now names both, and a value from either is kept apart from
  its condition's own settings, as any drawn value is.
- **Change kinds `suggested` and `declined`**, after `training`, unstrobed: known kinds, published as written with
  their own fields as `parameter_changes.detail`, counted nowhere, since neither is a person's act on a setting.
- **A confirming `next_block` or `back_block`** keeps the `suggestion` it answers in the controls table's
  `detail`, as every control's own fields are.
- **The start row's `start_block`** is the runs table's `start_block`, '' where the row names none: the plan's
  first block, or not recorded. *Answered 2026-11-14:* it may also name the first block, when the trainer picked
  it by name, and a run that goes on from a stopped one names the block that run stopped in. Both read the same,
  and the column's description says so.
- **XC-491, accepted 2026-11-14 with one rename:** `remakes` on a `suggested` row (in its detail); the start row's
  `left` (the stages a run starts having left with their staircases' values, `{}` afresh, null for another plan order; published as `stages_left`, so it reads as no eye's column) and `color_sets` (each declared
  color set as the rig defined and drew it), as runs-table JSON text; a `ColorSetLight` named by its set wherever
  a value is written; and the trial line's colour realizations, renamed `color_realized` at our ask (wl-xcon's
  `dc30c0f` wrote `realized`, on no rig yet), as trials-table JSON text. The change that applies a pool widening
  will name the `suggestion` it confirms (wl-xcon's answer of 2026-11-14); it lands in that row's detail.
- **XC-502, demo mode, accepted 2026-11-14:** `config.json`'s `demo` key. By the requester's ruling, a demo reaching
  us is an end-to-end test: it is processed as asked, and what we publish from it will say it is a demo. That
  comes with our older minors.
- *Found in your diagnosis of our `295f9c9`, for our older minors:* a rig clock fit over instants that are all
  one float can report a miss of some 1e15 s rather than that they do not advance; only the sentence is wrong.

# 2026-11-28: the console settings and withdrawn changes (XC-513, XC-529)

Read on `feat/console-settings`, not merged. Where each is published:
- **Change kinds `form`, `shaping` and `withdrawn`** (the change log, XC-529 and the console settings). All three are
  known kinds, published as written in `parameter_changes`, with their own fields in its `detail`: a form's `shape`,
  a withdrawal's `cid` and `withdrawn` (`{kind, now}`). A form is a person's draw or scaling, and counts as one act,
  as a set does; `shaping` (the training switch: on, frozen or full) and `withdrawn` are counted in no act. A
  revert that takes the training switch back is a `shaping` row, with its `moment`, not a `revert`.
- **A withdrawal's `staged_by` is published by kind only**, in a new `parameter_changes` column, `staged_by_kind`
  (box, member or system). Neither the name nor the account reaches the file, as for every actor; the database keeps the
  line whole, as today.
- **The trial line's `shaping`** is the trials table's `shaping` column, written only where some line carries it.
  `drawn` names `full` (the task's full version, while the training switch is at full) and a person's form (the id of
  its form change), beside the pool and the staircase.
- **Each look's size, an object's window and a look's light chromaticity** are `size_deg`, `window_deg` (objects only)
  and `light_xy` (two numbers: the CIE 1931 [x, y]) in the `stimuli` and `stimulus_objects` tables, written only where
  some entry of the file carries one, with NaN for a missing number. A per-eye array's objects are read under `left`
  and `right`, into the same rows as their positions. A `light_xy` or size written unreadably (one number, three,
  text) is none, said once per field; the trial line is kept.
- **A block's `ended` may be `shaping`** (the training switch closed the stage the full task's start ends, or ended the
  full task's block as training was switched back on), and a `varied` entry's `by` may be `scaled`, in the blocks table.
- **The colour texts** now say a look's light is its colour's `xyz` times its fraction only at saturation 1, and
  that at any saturation its drawn chromaticity is its `light_xy`. A trial's `object_window` setting may be a
  multiple of the object's radius; `window_deg` is the degrees.
- **Nothing of the light in cd/m² is read:** this piece publishes `light_xy` only and computes no light. The
  requester accepted your `light_xyz_cd_m2` on 2026-11-28 (CIE 1931 XYZ in cd/m², written beside each look's
  `light_xy`, null wherever `light_xy` is null), in place of our earlier ask for `light_luminance_cd_m2` and
  `light_colorset`, which we drop. Tell us the commit when you have built it; reading it is a later small piece.

# 2026-11-29: the pop-out revision (XC-543)

Read on `feat/popout-revision-reader`, not merged, in the shapes accepted 2026-11-19 (read at your main `293a66e1`).
Where each is published:
- **A trial line's `trial_kind` and `stepped`** become the trials table's `trial_kind` (`''` for null) and `stepped`
  (`1`/`0`/`-1`) columns, written only where some line carries them. A value of the wrong type is none, reported once,
  and the line is kept.
- **The trial line's `outcome`** is now published as `rig_outcome`, beside the `outcome` your codes strobed. So
  `correct_reject` and `false_alarm`, which you strobe as `TRIAL_CORRECT` and `TRIAL_ERROR`, keep your word. The
  column is written for every session with trial lines (the requester's choice of 2026-11-29).
- **An array entry's `found_by` and `odd_place`** become the `stimuli` table's `found_by` and `odd_place` (`-1` when
  null) columns. An array found by `none` reads `target` `-1`, with `odd_place` its declared place.
- **Each object's `drawn`** becomes the `stimulus_objects` table's `drawn` (`1`/`0`/`-1`), a per-eye array's objects
  included. The entry's own `drawn` stays in the `stimuli` table, as before.
- **The start row's `specials`** becomes the runs table's `specials`, as JSON text. The description says its keys
  arrive sorted, so the draw's order is the task's.
- **Unchanged:**
  - the go and the fixation point's looks (`params` and the `fix` entry's `update`, read as before);
  - `go_delay` and the other settings;
  - the codes 4139-4145, which this host names none of (wl-xtasks' range);
  - reaction time, which this host does not derive.

# 2026-11-30: each look's light as drawn (XC-562)

Read on `feat/light-xyz`, not merged, as written at your main `d05b736e`.
- **`light_xyz_cd_m2`** is read beside each `light_xy`: on an entry and on each object, a per-eye array's included.
- **Where it is published:** the `stimuli` and `stimulus_objects` tables' `light_xyz_cd_m2` column, `[X, Y, Z]` in
  cd/m², `[NaN, NaN, NaN]` where null. It is written only where some entry or object carries the key, so a console
  record from before XC-562 keeps its columns.
- **Values it cannot read:** a triple of the wrong length, or one holding a non-number, is none, reported once by
  its path, and the line is kept.
- **The colour texts** now say a look's light as drawn, at any saturation, is its `light_xyz_cd_m2`.
- **Your two notes are in the null cases:**
  - a light whose fraction cannot be read writes both keys null;
  - a ring (`Annulus`) drawn in a colour set's light writes neither yet (your XC-565). Tell us before that changes,
    since the texts name it.

# 2026-12-02: XC-565 read, and the rig record's older minors

On `feat/older-minors`, not merged.
- **XC-565 (your main `02ad4b34`):** the `light_xy` and `light_xyz_cd_m2` descriptions say that a ring or a bar drawn in
  a color set's light writes neither only before 2026-12-01. A ring or a bar in a fixed color is a look in no color
  set's light, as before.
- **The rig record's notes now say:**
  - how many change rows have a null or empty `kind`;
  - the change rows' own miss where neither clock fit holds;
  - a block your end row ends N times, as one note saying N;
  - every line of `trials.jsonl` that joins no trial of the recording, with any `color_realized` it took.
- **Rig instants that are all one float** now give "its instants do not advance", not a miss of ~1e15 s. That was
  your finding.
- **XC-502's demo marking** is still to come, as its own piece.

# 2026-12-03: your paradigm asks (§5.13.1), built

On `feat/paradigms`, not merged. Built to your design at `ec4315fc`, §5.9 and §5.10, as written.
- **`TaskTypeCode` 1-7 are retired.** The class mirrors only codes wl-xtasks allocates (none yet). A run is named by
  your record's `task`, else by its code.
- **A whole calibration block** is one carrying the gaze-calibration task's code (`GAZE_CALIBRATION_TASK_CODE`), None
  until wl-xtasks allocates it. Until then no block is one by its code. `CALIBRATION_START`/`END` epochs count as
  before. **Please send the code when it is allocated.**
- **Every new start-row and end-row field is read** (`events/rigruns.py`).
  - A start row with `task_file` is the new form. Its `task_code` is cross-checked against the run's strobed
    `RUN_START` code, and a difference is a flag.
  - A malformed `config_changed` is read as none and reported.
  - A field the new form should carry but omits is read as null and reported.
- **Listed and published.** Each run's paradigm and config go in the session listing and in the NWB file's runs table.
- **When your build lands,** we compare a real `runs.jsonl` against our fixtures. Any difference is a follow-up.

# 2026-12-05: lab time, part 4a, built on your words.jsonl and clock.jsonl

On `feat/lab-time`, not merged. It reads your two files as merged at `7c0845b6`.
- **Rule 3:** with no clock from the sync box or the NI, a session with its own `config.json` and both files is timed
  by the rig's anchored clock. t = 0 is process 0's `opened`.
- **A resumed process** is joined through the host clock: a line fitted to its `open`, `pair` and `close` rows. It is
  left unplaced and named if the line misses by more than 10 ms (a stepped host clock).
- **Decoding** splits at every `lost` row, gap in `n`, and process boundary, as your W4 asks. Any loss, and a missing
  `close` (a killed process), are said.
- **t = 0's source** is `lab_time` where process 0's open row says synchronised, else `rig_clock`.
- **Not yet:** the cross-check against a sync box that recorded part (4b), and the cameras by host stamps (4c).
- **XC-625**, a held reading's widened `error`, is read as it comes. Please tell us before it changes.
