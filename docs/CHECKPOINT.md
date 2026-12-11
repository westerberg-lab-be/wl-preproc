# Where this build actually is

**Last updated 2026-12-11**, describing `main` at `c8c88b8`: the merge of `fix/scaling-timer-gc`. The scaling
tests' timer (`tests/scaling/_bounds.py`) times with the garbage collector off, as `timeit` does, after a collection
read the conjunction's ratio 6.02 against 6 on CI's 3.13 (`docs/learnings.md`). CI read off `c8c88b8` is green on
both interpreters (`gh run view 48757456740`). Next: `GAZE_CALIBRATION_TASK_CODE` once wl-xtasks allocates it;
wl-xcon's 9-point calibration-block demo, to test the fit end to end; one parse per file in the detect stage and
EyeQuality.

**Before that, `7dc04bd`**: the merge of `test/xcon-eyecode-demo`. wl-xcon's eye
codes end to end, from a real demo at wl-xcon main `a5f1b819` (`tests/fixtures/xcon/demo-testmonk-eyecodes`): each
eye's calibration pairs the 8 holds and refuses the fit as coincident targets, all at the centre, and the file carries
8 of each code (256 and 257 as `CODE_256`/`CODE_257`, by ADR-0007). CI read off `7dc04bd` is green on both
interpreters after one rerun (`gh run view 48648506378`, attempt 2): attempt 1's 3.13 job read the conjunction's
scaling ratio 6.02 against 6, timing noise that `fix/scaling-timer-gc` removes by timing with the garbage collector
off. Next: that fix; `GAZE_CALIBRATION_TASK_CODE` once wl-xtasks allocates it; wl-xcon's 9-point calibration-block
demo, to test the fit end to end.

**Before that, `ab4f292`**: the merge of `test/xcon-demo`, after `04acc57`
(`fix/subject-case-and-minors`).
- **wl-xcon's subject read as its animal ID:** `config.json` and `trials.jsonl` name the animal's folder (`Ziggy`);
  `contracts/animals.py::same_animal` reads it as the ID (`ziggy`), A to Z lowercased as wl-xcon's `animal_id` does,
  in the run, session and trial readers, the graft and the lab-time clock (`CHOICE_RULES` is `lab-time+animal-id`),
  until wl-xcon's XC-356 puts the ID in the manifest. With it, the calibration review's five minors, one parse of each
  ohDPI file per eye among them (`handoffs/2026-12-08-calibration-valid-frames.md`).
- **A real wl-xcon demo is an end-to-end test:** `tests/fixtures/xcon/demo-testmonk` (wl-xcon XC-639's `testmonk`)
  lands, builds and is marked a demo (`tests/schema/test_nwb_graft.py`).
- CI on `04acc57` and `ab4f292` is green on both interpreters (`gh run view 48495826141`, `48536760341`).
- Next: `GAZE_CALIBRATION_TASK_CODE` once wl-xtasks allocates it; wl-xcon's demos with eye codes (central, then its
  9-point calibration block) as end-to-end tests; one parse per file in the detect stage and EyeQuality.

**Before that, `17db07a`**: the merge of `fix/calibration-valid-frames`, after
`4fd7715` (`fix/frozen-nwb-committed`) and `f2cec1a` (`feat/nwb-reader`).
- **The NWB reader wl-xeval reads with** (its ask P1; `handoffs/2026-12-08-nwb-reader.md`): `nwb/read.py`, layout 1,
  and nine frozen test files under `docs/fixtures/nwb/v1`. CI on `f2cec1a` failed because `.gitignore`'s `*.nwb` had
  kept the frozen files out of git; `4fd7715` commits them, with a test that they are tracked (`docs/learnings.md`).
- **Calibration from measured frames only** (`handoffs/2026-12-08-calibration-valid-frames.md`): each hold's point
  leaves out tracker-lost frames and padded blinks, and a hold under half measured is dropped and counted.
  wl-xcon's online map is read only as `xcon/eye_calibration.yaml`, the name its writer uses.
- CI on `4fd7715` and `17db07a` is green on both interpreters (`gh run view 48368041310`, `48371767226`).
- Next: wl-xcon's subject spelling (`Ziggy`) read as its animal ID (`ziggy`), and the calibration review's minors,
  on `fix/subject-case-and-minors`; `GAZE_CALIBRATION_TASK_CODE` once wl-xtasks allocates it.

**Before that, `5e4ec99`**: the merge of `fix/ps-wide`, after `f1f5a62`, the merge of
`feat/behaviour-minors`. The behaviour job's thirteen review minors are fixed
(`docs/superpowers/specs/2026-12-08-behaviour-minors-design.md`; its review and suite are in
`handoffs/2026-12-07-behaviour-job.md`); five minors of that branch's own review are left there. CI on `f1f5a62`
failed: Linux's `ps` cut command lines to `$COLUMNS`, which also hid a crashed daemon's `wlxe` from `kill_left`.
`5e4ec99` reads them whole (`docs/learnings.md`). CI read off `5e4ec99` is green on both interpreters
(`gh run view 48038558553`). Next: P1, this repository's NWB reader for wl-xeval.

**Before that, `5fb6ecc`**: the merge of `feat/behaviour-job`, **the behaviour
job** (`handoffs/2026-12-07-behaviour-job.md`). wl.works' 18b requests (`POST /jobs` with `domain: "behaviour"`, no
experimenter) become jobs the daemon's behaviour stage runs with wl-xeval's `wlxe`, fetched at `main` for each job;
results are frozen, hashed and served from `GET /behaviour/results` and each file's own path. Real files fail with
P1's error until this repository's NWB reader (wl-xeval's ask P1). `--auto-analyse` stays off until then. Both units
need `--behaviour-root`; serv needs outbound GitHub and `uv`. The edge to wl-xeval is `consumes: wlxe-run`, the lab
owner's decision through wl-orchestrator. CI read off `5fb6ecc` is green (`gh run view 47946395008`). wl.works and
xcon are told.

**Before that, `6f39f2e`**: the merge of `feat/rename-xpreproc`. **wl-preproc is wl-xpreproc**
(`handoffs/2026-12-06-rename-xpreproc.md`). The repository is renamed on GitHub, the checkout is
`~/GitHub/wl-xpreproc`, and wl-orchestrator's registry has it with the alias `wl-preproc` (its `94ebd0f`). CI read off
`6f39f2e` is green on both interpreters (`gh run view 47771356941`). wl-phantom has switched (its `0b8fc2a`); wl-xcon
and wl-xeval switch on wl-xcon's next branch bound for main, and the `wl_preproc` alias goes only after both.

**Before that, `d0cb211`**: the merge of `feat/auto-reclaim`. `wlxpp daemon --auto-reclaim`
frees a session's scratch copy once every reclamation condition clears unforced and its canonicals have been published
7 days, at most 5 a pass, through `free_session`, recorded as the daemon's (`handoffs/2026-12-06-auto-reclaim.md`).
CI read off `d0cb211` is green (`gh run view 47669299553`). The full suite with every reference set passed 4001 on each
interpreter, its one failure fixed in `bc6755c`.
- **Earlier on 2026-12-06, `d0c19d1`, lab time, part 4a:** see below.
- **Lab time, part 4a:**
  - A session with no NI recording, or whose SpikeGLX landed without one, and no sync box, is timed by the rig's
    host-clock lines: t = 0 at process 0's `opened`, resumed processes joined, stretches split at losses, tier L.
  - A session holding any device lab time cannot yet place (an eye tracker, a camera) stays at tier D until part 4c,
    the requester's ruling of 2026-12-06 (amendment 100), and its clock's reason says so first.
  - wl-xcon's real lab-time sessions are fixtures (`tests/fixtures/xcon_lab_time/`).
- **Earlier on 2026-12-06, `f1c1cf8`:** the demo marking (CI green, 3948 on each interpreter).
- **The demo marking:**
  - `config.json`'s `demo` marks a demo by its presence. It is stored in `core.SessionDemo`, listed as
    `SessionEntry.demo`, and named in `GET /nwb`'s description. A demo's file ends its session description with a
    sentence saying it is a wl-xcon demo, not an animal's data, and what stood in for the eye. A demo is processed as
    any session, never refused.
  - The full suite with every reference set passed 3982 on each interpreter at `7b1ffa4`, but for
    `test_land_without`'s known `LATER` flake.
- **Renamed wl-preproc → wl-xpreproc (2026-12-06)**, the requester's decision, so the package reads as part of the
  wlx pipeline: import `wl_xpreproc`, command `wlxpp`, DataJoint prefix `wlxpp_`, environment `WLXPP_*`, `/etc/wlxpp`,
  the share marker `.wlxpp-archive-share`. `wl_preproc` stays one release as an alias of the same modules
  (`handoffs/2026-12-06-rename-xpreproc.md`). Dated specs, plans and handoffs keep the old name.
- **Next:**
  - the requester's design session for wl-xeval's and wl.works' asks (a light NWB reader, test files, the behaviour
    job over the lab link, requests without a name, units), chosen 2026-12-06 to follow the rename;
  - wl-xcon's drawings revision when it merges; XC-625 (a held chrony reading's bound by age) when its row change
    arrives.
- **The ethics approval fields (`c44e0a7`, CI green, run 47414307380, 3931 on each):**
  - wl.works' request may send `ethics_approval` (the ECD number) and `nts_identifier`, each 1 to 64 characters. Each
    file states its own request's as its `protocol` (`ECD <a>; NTS <b>`, only the parts sent), and `GET /nwb`'s
    `identity` echoes both. Correcting a written file waits for wl.works' 20b-1c.
  - The full suite with every reference set passed 3967 on each interpreter at `e7c52af`.
- **Paradigms (`7051ea2`, CI green, run 47196144448, 3922 on each):**
  - `TaskTypeCode` 1-7 are retired (the PI's ruling, wl-xcon's paradigm design answer 5b): a code is wl-xtasks'
    (100-255) or 0, named by the rig's record, never here. A whole calibration block is one carrying the
    gaze-calibration task's code, None until wl-xtasks allocates it. The synthetic rig's tasks are `SyntheticTask`.
  - Each run's `task_file`, paradigm, config, its settings and the settings changed from it at the run's start and
    end are read from `runs.jsonl`, stored in `core.RunConfig`, listed on `ListedRun` ("not recorded" and "no
    config" kept apart, as wl.works asked) and published as runs-table columns where carried. A recorded task code
    the stream contradicts is a flag and a note.
  - The full suite with every reference set passed 3957 (3.11) and 3955 (3.13) at `e94e2c3`, but for the protocol's
    field names, fixed in `ce9cef9`, and 3.13's known `LATER` flake.
- **The older minors (`b0d0c40`, CI green, run 47104151293, 3897 on each):**
  - 16 published texts made true and 19 behaviour defects fixed, each test-first. Among them: a known sex is no longer
    overwritten by a request that states none; a rig line joins no trial only where no trial of the session has it;
    files of one system differing only in case are refused by name; `h5py` and `hdmf` are declared.
  - A ring or a bar drawn in a color set's light lacks its light only before wl-xcon's XC-565 (2026-12-01).
  - b8, XC-502's demo marking, is its own piece. The full suite with every reference set passed 3932 on each
    interpreter at `5ee725c`, but for one CLI test fixed in `907e911`.
- **A sync box restart bridged (`e5960b7`, CI green, run 46875000292, 3871 on each):**
  - A later box clock is placed on session time by a device that recorded through the restart (the NI, an Intan, the
    eye tracker, the behaviour camera, in that order, each to its own limit), else by the task PC's clock through the
    coded moments both sides record, at rate 1 with at least two pairs; with neither it stays unbridged.
  - The box's downtime is filled from the NI where it recorded through it and both records agree at each end; else it
    is a loss, and a session whose loss overlaps a run is tier D. A bridged session earns its tier otherwise.
  - Each segment records its bridge, offset, pairs and precision; each fill its stretch; each device recording the box
    clock it rests on. The daily report and the NWB notes name each bridge and its precision.
  - A session with no restart changes in nothing. An unreadable device file is left out with a WARNING.
  - The full suite with every reference set passed 3906 (3.11) and 3904 (3.13) at `8fe4bab`, but for one test-only
    identity fixed in `08cab63` and two pre-existing ingest tests whose `LATER` is fixed at import.
- **Each look's light as drawn (`34d94ed`, CI green, run 46621590991, 3757 on each):**
  - wl-xcon's `light_xyz_cd_m2` (XC-562), the CIE 1931 XYZ in cd/m² the rig drew a look with, is a column of both
    stimulus tables, only where the record carries it. Its Y is CIE luminance, not the macaque luminance a colour set
    holds (`macaque_row` times the XYZ; they agree only at D65's chromaticity).
  - The colour texts name it as the light as drawn; a file without it keeps the rule to compute it. A ring drawn in a
    colour set's light records none yet (wl-xcon's XC-565).
  - The protocol's `PUT /positions` refusals read as the code gives them: a schema `422` (`detail[].msg`) before
    the `404`.
  - The full suite with every reference set passed 3792 on each interpreter at `0cdaa98`.
- **wl-xcon's pop-out revision read (`d7b5224`, CI green, run 46281678748, 3749 on each):**
  - Each trial says its kind (`trial_kind`) and whether it stepped on its staircase (`stepped`); `rig_outcome` is the
    rig's own word for how it ended, beside the coded `outcome`, so a held catch reads `correct_reject` (the
    requester's choice of 2026-11-29; every session with trial lines gains it).
  - Each array says what tells the animal its target (`found_by`: look, cue or none) and, for one with none, the place
    an odd one would hold (`odd_place`); each object whether it was drawn; each run its declared `specials`.
  - Each new column but `rig_outcome` is written only where the record carries it. The reopen schemas' `reason` is
    wl.works' account, not a person's text (descriptions only).
  - The full suite with every reference set passed 3784 on each interpreter at `beef24f`.
- **Positions reopened after a session fires (`ea7f964`, CI green, run 46251336240, 3734 on each):**
  - wl.works sends a correction after the first accepted request as `PUT /positions` with `reopen: {reason}` and a
    higher seq; it waits for a placing pass, and plain changes before that pass are accepted (the latest wins).
  - The pass matches what it derives to what is stored: an unchanged montage or group keeps its id, a changed one gets
    an id never used before, and the rest are retired. A retired montage's files are kept, readable, marked
    `superseded_by_positions_seq` in `GET /nwb`, and never built or deleted.
  - `GET /sessions` lists `reopening`, the retired montages and groups with their activations, and every reopen. A
    request names `selection.positions_seq`; the new refusals carry a `code` (`montage_retired`,
    `positions_seq_out_of_range`, `positions_reopening`), and a retry is answered before any check.
  - Also: a position that covers no run splits nothing; flags carry the probe's serial, insertion and edge; a
    canonical names no shared group by id; reclaim counts current montages only.
  - The full suite with every reference set passed 3769 on each interpreter at `b2ebddc`, but for one guardrail,
    fixed in `651a6b7`.
- **wl-xcon's console settings read (`bd4788f`, CI green, run 46176535127, 3653 on each):**
  - The change log reads `form` (a person's act), `shaping` and `withdrawn` rows; a withdrawal's stager, and any
    person in a field this host does not know, reaches a file only by kind.
  - Each trial carries its training switch (`shaping`); each look and object its `size_deg`, `window_deg` and
    `light_xy`, in the stimulus tables only when a recording carries them.
  - A block may end `shaping`, a size may vary `scaled`, and the colour texts say `xyz` times a fraction is a look's
    light only at saturation 1.
  - The light itself in cd/m² waits on wl-xcon writing `light_xyz_cd_m2` (accepted by the requester 2026-11-28).
  - The full suite with every reference set passed 3689 on each interpreter at `ec4de20`.
- **Montages recognized here (`afc3419`, CI green, run 45665080319, 3620 on each):**
  - wl.works sends each probe's positions with `PUT /positions`, the whole set ordered by its `positions_seq`. Each
    move is placed between runs exactly as wl.works' `place()` does it.
  - A montage is one position and one channel selection per probe. Electrodes kept at one position across montages
    form shared groups, which may overlap and are sorted across them always (the sorting itself waits on Phase 2b).
  - `GET /sessions` lists `montages`, `shared_groups`, `positions_status` and `positions_seq`. A request names a
    listed montage (`montage_boundaries` is retired), and a new `shared` request names a listed group.
  - Each SpikeGLX file joins every insertion whose position covers it, so a moved probe is no longer area `unknown`.
  - The full suite with every reference set passed 3656 on each interpreter at `2641c33`.
  - wl.works is told the merge commit and pins three schema files.
- **The piece facing wl.works (`b75cc85`, CI green, run 45448653376, 3484 on each):**
  - A request can mark a run bad with a reason, and give the animal's nickname (stored, and stated in the NWB
    subject). Listed runs carry the task's hash.
  - `GET /sessions` and `GET /nwb` page with `?since=&limit=`.
  - t = 0's wall time is stored once (`timebase.ClockReference`) and listed with its source.
  - A run, block or SpikeGLX file that ends before it starts is left out and flagged `ends_before_start`.
  - The rig's own pauses are counted apart from a person's.
  - The full suite with every reference set passed 3520 on each interpreter at `afdaac7`.
  - wl.works is told the merge commit and re-vendors three schema files.
- **The eye placed by its analog copy (spec amendments 77-86; `8fd6f26`, CI green, run 45028287108, 3405 on each):**
  - Under the NI, an OpenIrisDPI file whose copy is on one of the NI's analog inputs is placed over its whole
    recording by that copy (`time_source` `analog`), so a session whose eye file holds no barcode can be tier N.
  - The copy's lag is measured against the barcodes where the box covered the file, carried from the rig's last
    good measurement otherwise, and labelled unmeasured where neither exists.
  - A copy found but refused, or an eye file that is not the one its copy placed, is `no_analog_match` and makes
    the session D. The daily report gains "Eye placed by its analog copy (24 h)".
  - Five of the NI's NWB column texts are reworded for every NI session.
  - The full suite with every reference set passed 3441 on each interpreter at `170c5ed`.
  - wl.works is told, and has confirmed that nothing in its 20b-1a reader breaks.
  - Its camera half (amendment 83) waits on the camera package.
- **Part 3b-3 (`291bbea`, CI green, run 44906246212, 3323 on each):**
  - Under the NI, the NI's own barcodes are the barcode reference. The sync box, the eye tracker and the cameras
    are placed by them over the part the box covered (its covered span, stored on `TimingProvenance`).
  - A file whose barcodes all lie outside that span is left out and named (`outside_covered_span`), not failed. A
    file with no barcode still fails.
  - The box's code words, cut to what it recorded, must all be found in order in the NI's (containment, 0.999),
    or the session is D.
  - Eye data is used and published only inside the span. The daily report counts no eye validity outside it.
  - The full suite with every reference set passed 3357 on each interpreter at `bb532d1`.
  - wl.works and wl-xcon are told.
- **What waits on hardware** is now one list, `hardware-checks.md` (the requester's choice, 2026-11-21).
- **wl-sync's notes 7 and 8 (`c31dd89`, CI green, run 44842081433, 3263 on each):**
  - Its timebases `rp1-pio-si` and `rp1-pio` share one rate, and under them a roll in place may step by 3 when
    its ticks agree.
  - A desync the box left open is closed by the first code word after it, and fails the timing check only where
    it overlaps a measured run, as a gap does. This is the requester's choice of 2026-11-20, which accepts the
    gaps' hole of a swallowed `RUN_START`.
  - The wl-sync pin moved to `fc18551`; the exported schemas are unchanged. Notes 4-8 are filed in
    `HANDOVER-wl-sync.md`.
  - The full suite with every reference set passed 3294 on each interpreter at `a829dfe`.
- **Part 3b-2, Intan by strobes (`2c35577`, CI green, run 44810622901, 3253 on each):**
  - Under the NI's clock, each Intan recording is placed by matching its strobe rising edges to the
    NI's. Edges carry no values, so the match is by pattern alone.
  - The matcher (`timebase/strobes.py`) refuses rather than matches wrongly. It took three review
    rounds, each closing a wrong-match path: periodic streams, a rate change across a silent break,
    and sparse strobes through a break.
  - Its rate and offset come from the barcode least squares, which now takes pairs.
  - `SystemTimebase.time_source` is `strobes`. A recording that cannot anchor is rejected as
    `no_strobe_anchor`, named in a warning, and not searched again.
  - An NI-and-Intan session can be tier N. Under the NI, the NWB file's `system_clocks` says how
    each system was placed.
  - The full suite with every reference set passed 3287 on each interpreter at `bf6efde`.
  - No residual limit gates a published fit (the requester's choice of 2026-11-20). One limit for
    every device's fit, barcodes included, waits for real rig data.
  - wl.works is told.
- **Part 3b-1, the NI keeps time (`36aac64`, CI green, run 44753017144, 3162 on each):** the sync box keeps a session's time when it has a log, was not
  landed without, decodes a barcode, and its codes hold every run, reach the end of the rig's last
  run (SESSION_END or the last run's RUN_END decoded, or else the last trial line), or it
  restarted. Otherwise the NI keeps time if its codes hold every run, as tier `N` with clock
  `nidq`; a session neither can time is refused (a `ClockRefusal` row, no `SessionClock`) and is
  decided again each pass, and again under new rules (`CHOICE_RULES`), until lab time, part 4. The
  segment key is the file's path (`segment_id`). The daemon counts the clocks a pass recorded, so
  a refused session is not counted every pass. The full suite with every reference set passed
  3196 on each interpreter at `817f02c`. wl.works is told what changed in what it reads; a session with only the sync box
  whose box stops inside the last run is refused, the requester's choice of 2026-11-20.
- **SpikeGLX 20260115's `~imroTbl` header:** probeinterface `>=0.5`, no ceiling (the requester's
  rule of 2026-11-19: keep standards up to date), reads the header naming the type, `(1030,384)`,
  and the one naming the part number, `(NP1032,384)`, and both place the same sites through the
  census and the NWB file. The synthetic generator writes either, as SpikeGLX would. A header naming
  another part number than `imDatPrb_pn` is a recorded problem. Seven sites each of NP1000 and
  NP1032 are pinned, in place of the old ceiling, against a release that renumbers contacts. The
  reference-gated files passed 271 on each interpreter. wl.works is told its known issue can close.
- **v4 of the saccade fixtures, and joining first:** `docs/fixtures/saccade/v4.json` (SHA-256
  `6e61259f...`) holds v3's traces unchanged and six of its own pinning the join. Engbert-Kliegl
  joins touching runs before it applies `min_duration_samples`, counted over the joined run's
  parts (the requester's choice of 2026-11-19). On the reference recording 0 of 5,028 left, 0 of
  4,951 right and 0 of 4,728 two-eye rows contradict their size; the reference-gated files passed
  271 on each interpreter. wl-xcon was sent v4 on 2026-11-19 and will check its online detector
  against v1-v4 (its XC-532); wl.works stores no eye-event rows and needs nothing.
- **A two-eye row's label from the measurement it stores:** a two-eye span is labelled by
  `classify` over the size `_run_row` stores, on the same eye and the same widening across a
  carried loss; Engbert-Kliegl joins a run opening on the sample right after the landing a carried
  loss gave the run before it. On the reference recording 0 rows of any trace contradict their
  size; the reference-gated files, the OpenIris recording among them, passed 271 on each
  interpreter, where the recording's eye test had failed on `main` since `fe0e2f3`. wl-xcon asked
  for a contract fixture trace pinning the join: v4, just above (`a390c58`, just before).
- **Full-precision trial and block times:** `core.TrialTime` and `core.BlockTime` hold each trial's
  and block's measured start and stop as doubles, and the NWB file, the listing, `TrialCoverage` and
  the main sequence read them; element-event's float32 copy was 3.9 ms a step from 9.1 hours on. Run
  membership is exact. serv is purged before this deploys. Reference-gated tests with every reference
  set: 265 passed, 1 failed, the OpenIris recording's eye test, failing as on `main` since `fe0e2f3`
  (2026-11-07): two-eye rows whose label contradicts their stored size, the next piece. wl.works was
  told on 2026-11-19, with the scaling piece's BMD note, and was told how our census meets its
  SpikeGLX 20260115 header finding.
- **Scaling to long sessions:** a 12-hour session, the longest wl-xcon runs, processes in 2 h 46 min
  with its peak at 18.5 GB, its results unchanged. NI and Intan channels are read memory-mapped in
  chunks; the eye file and camera sidecar once per process; U'n'Eye in windows; the binocular
  conjunction, the code agreement and detector agreement without per-sample loops; a trace's runs
  stored 10,000 rows per statement. BMD runs only when a session asks for it
  (`wlxpp daemon --with-detector bmd`). The future tasks the requester accepted are in the handoff's
  "Not built". CI on the merge itself (`44075110954`) failed one test, a speed bound in seconds that
  CI's slower runners missed; `9723a82` bounds it as a ratio to today's code, as every other
  scaling test is bounded. wl.works was told on 2026-11-19 that BMD's events are in an NWB file only
  when the session asked for BMD (no wl.works session was running at the merge).
- **The pop-out search, read** (`d8fe06b`, just before): two change kinds, `suggested` and `declined`, counted in no act;
  the `drawn` column names a pool and a staircase; each run's `start_block`, `stages_left` and
  `color_sets`; each trial's `color_realized`; a confirming move keeps its `suggestion` in the
  change's detail. The descriptions said a look's light is its colour's `xyz` times its fraction;
  since the console-settings reader (2026-11-28) they say that holds only at saturation 1, and
  that at any saturation a look's drawn chromaticity is its `light_xy`. wl-xcon was told on 2026-11-14 and merged its
  side the same day (its `1d77392`, which writes `color_realized`).
- **The rig record minors** (`bc5df71`, just before): three descriptions say what an empty value is; a change kind it
  cannot read is none and one no build writes is said; the change log's time and the module's
  description say what they hold; a per-eye stimulus counts both eyes' objects and has each eye's
  place checked; a run's directions shape its own conditions, and a file's pooled summary its own
  runs'; a block ended twice keeps its first end; when neither clock fit holds, the reason is the
  session's own. The amendments to wl-works now say it vendors no copy of our schemas yet, and a
  pinned copy must be at or after each change.
- **The rig's record, read whole** (`295f9c9`, just before): each trial's count, repeats, aids, structure, draws and
  planned place; where each stimulus was; each run's plan and end, each block's end and what each
  run owed; a condition's own values apart from drawn and person-held ones; the change log by kind
  and act, each row's own fields as `detail`, a row that strobed nothing timed through the rig's
  clock. All read when the NWB file is built, with no database change. wl-xcon was told on
  2026-11-07 that it may stop writing clears and switches twice (its XC-442), and wl.works of the
  description's new fields and the count of a person's acts.
- **Lost data and the screen region** (`7ec509e`, just before): a saccade is carried across a short loss of data, counted
  and flagged, while a sample present but invalid still ends it; the mask's screen region is each
  session's recorded visible field plus 2 degrees, the placeholder only where none was recorded
  (`core.SessionSetup`). v3 of the saccade fixtures (`docs/fixtures/saccade/v3.json`, SHA-256
  `9b3f16d2...`) states the rule for wl-xcon, whose detector agrees with it at its version 11
  (`991191c`, under its review) on all but the blink trace, which its input cannot yet express;
  wl-xcon was sent the digest on 2026-11-07.
- **wl-sync's header change is read** (`915a825`, just before): the pin moved to wl-sync's `fe1ea63`; a clock is a process,
  a roll in place one clock; the barcode delay is added and each process's late first barcode
  dropped; the box's `L` records are stored and fail a session where they cost a run's codes; code
  words on a split clock are named in the report. wl-sync was told on 2026-11-06 that the box may
  run its change, and asked to confirm that a `W` tick is the time since its process's capture
  began. A gap that swallows a whole run fails a session only where it overlaps a measured run
  (the requester's answer of 2026-11-06).
- **Saccades in true visual angle** (XC-398, `82380d2`, just before): every detector measures size, peak speed and direction
  in true angle by default, and each event's endpoints carry their eccentricity and polar
  angle; Engbert-Kliegl detects in the eye's local frame; per axis is a paramset registered on
  request; fixations carry their positions; each NWB file holds each eye's `gaze_polar_{eye}`.
  v2 of the saccade fixtures (`docs/fixtures/saccade/v2.json`, SHA-256 `501e6309...`) and
  amendment 1's commit were sent to wl-xcon with the merge, and wl.works told of the NWB
  series, both on 2026-11-06.
- **The sync box's logs are read as the box writes them** (wl-sync part 1, `920048a`, just
  before): the wl-sync pin moved to
  `27c0e97`; barcodes come from its `B` records; each segment is its own clock, session time
  from the first holding a barcode, a restart never mixed in: a recording sharing no barcode
  with session time is rejected as `no_shared_barcode`, `timebase.SyncBoxSegment` records each
  segment, and the daily report names every restart. Synthetic logs are written as the box
  writes them. wl-sync fixed how its box unwraps code-word ticks (`HANDOVER-wl-sync.md`, ask 6)
  on 2026-10-30, its `d309bf1`, and pushed its header change on 2026-10-30 (`fe1ea63`): a
  per-process id, so that a roll within one process is not read as a restart, the measured
  barcode delay, the clocks the ticks count, and lost events. The pin moved past both with the
  header follow-up (above).
- **The saccade detector's v1 fixtures** were merged just before (`065da53`):
  `docs/fixtures/saccade/v1.json`, today's
  per-axis geometry as inputs and this code's outputs (the median scale, velocity, the
  intervals detected with their labels, each interval's size), and its companion
  `v1-thresholds.json` (each v1 trace's thresholds, and two near-threshold traces that
  catch lambda off by 5% or a wider ellipse), each pinned by its digest and never
  edited. wl-xcon's contract tests read them rather than import this package, so a
  change of behaviour reaches them as v2 beside them. Declared in `wl.yaml` as
  `saccade-detector-fixtures`.
- **A session without the sync box is taken in** (part 3a, `f43a014`, just before): a
  manifest need not list it, and
  `expects_rig_record` holds a session until `xcon/DONE`, a DONE marker listing the
  rig's files, which are checked on arrival and archived. A person lands a stalled
  session without a system, or the rig's record, by `wlxpp land-without`, recorded
  with who, why and when; it is never timed by a sync box it was landed without, and
  the daemon leaves a session no clock can time alone until part 3b or 4 can. Its
  partial files are archived as they are. wl-xcon has been told the marker's shape.
- **wl-xcon's training records** were merged just before (`b74d4f3`):
  `parameter_changes.jsonl` and `controls.jsonl` are
  kept in `core.ParameterChange` and `core.RigControl`, each row timed by the code it
  strobed or, for a control that strobed nothing, by the rig's clock fitted to the
  recording (`core.RigClock`), and otherwise untimed. The NWB file's `rig_record`
  module gains both tables, naming no one; its description and the listing gain their
  counts, and the listing the clock that kept the session's time. wl.works must take
  the two contracts' new fields first (`pending-wl-works-amendments.md`).
- **The session's clock, recorded,** before them (`789e825`):
  `timebase.SessionClock` records which clock
  keeps each session's time, chosen once, by the daemon before its events stage;
  every stage reads the session's time through `timebase/clock.py`. The sync box
  is still the only clock, and every session's results are unchanged. The design's
  spec, its asks of wl-xcon and wl-xcon's answer came with it.
- **The correction marker's minors** before it (`ad9ccb6`): the
  records-only catch-up is checked to clear the
  marker in its own pass, and the adoption test goes through `publish._adopt`.
  The review found an older defect there: an adopted file whose scratch copy
  had been corrected kept a correction note it never received, and lost the
  next one's. A description's correction notes are now the file's own lines,
  after its build notes.
- **Ask 5's five deferred minors** before them (`ad52b79`): another
  animal's `config.json` keeps its problem and no session row; a warning joins
  a run only through its start row; a time that is not finite reads as none,
  and a warning's run that cannot be stored is flagged by its line; the listing
  reads no colour model. Ask 5 itself, below, before them (`9e13ba5`).
- **Each session's kind** (training, piloting or recording), the display
  calibration it and each run ran against, and the warnings it accepted, read
  from wl-xcon's record into `core.SessionRecord`, `core.RunCalibration` and
  `core.AcceptedWarning`. Carried, never acted on.
- **The listing and the NWB file carry them:** who accepted a warning by name
  and wl.works account in the listing, never the token, and no one in the
  file. wl.works' amendment and `docs/ops/lab-host-protocol.md` say what
  changed; its session record allows `training` and `recording` only, so a
  piloting session needs its decision (told to its session 2026-10-18).
- **The eye minors were merged just before** (`0e4df0f`, CI green): three tests
  for the blink pads, the `ALTER TABLE` checked on a copy, descriptions made
  true, the gated tests' scale documented.
- **Blink padding was merged before them** (`55142c6`, CI green; spec
  `specs/2026-10-11-blink-padding-design.md`): each blink's flanks withheld,
  50 ms before the pupil is lost and 80 ms after it returns; on the reference
  recording the stored mask keeps 0.69% fewer of the left eye's frames and
  0.53% fewer of the right's (amendment 5).
- **The eye-loss fix was merged before it** (`1dda41b`, CI green; spec
  `specs/2026-10-11-eye-loss-design.md`): one rule reads a lost eye from the
  zeros OpenIrisDPI writes, for the validity mask and `EyeQuality`; and two
  asks of wl-xcon for its P10 tracker (`docs/pending-wl-xcon-amendments.md`).
- **M4, the correction marker, was merged before that** (`caf1d63`, CI green;
  spec `specs/2026-10-11-correction-marker-design.md`): a correction marks its
  file before the swap and the records' transaction clears the mark, so a file
  whose records failed is found even if the animal's details are changed back.
- **Seven-way agreement's five deferred minors were merged before it**
  (`c899a9d`, CI green): a lone detector's blend undefined rather than an
  error, "0 samples compared" in the report, and the noise test skipped where
  a detector cannot run.
- **Seven-way detector agreement was merged before them** (`3a45a09`, CI
  green; spec `specs/2026-10-08-seven-way-agreement-design.md`):
  - **each detection trace gets a seven-way score:** Krippendorff's α across
    every detector the code has, each by its default paramset (amendment 5),
    under both glissade conventions, over the samples the validity mask
    keeps. A trace is scored only once every detector has computed it; BMD
    abstains on the saccades it copies from Engbert–Kliegl;
  - **a score names the detections it blends** (`DetectionQuality.Detection`),
    so deleting one to detect a session again takes its scores with it, and
    the next pass blends the new labels (amendment 6);
  - **the daily report shows seven-way agreement per session per eye:** both
    conventions, each against the median of the same animal's earlier
    sessions scored alike, or the reason there is no figure (amendment 2).
- **The main sequence's four deferred minors were merged before it**
  (`b22af97`, CI green): a condition holds only the saccades inside its own
  block, and the four paths the review named untested are tested.
- **U'n'Eye's three deferred minors were merged before them** (`7dcf37f`, CI
  green): numba is kept off OpenMP for the whole process, in its config and in the
  environment it re-reads: BMD pins it at import, and U'n'Eye before torch
  loads, so a numba kernel launched after U'n'Eye no longer crashes the
  process; and the `wlxpp doctor` tests open no database.
- **The saccade main sequence and vigor were merged before those** (`ff8aeb9`,
  CI green; spec `specs/2026-10-07-main-sequence-design.md`, handoff
  `handoffs/2026-10-07-main-sequence.md`):
  - **each detection trace gets a main-sequence fit:** each eye and the
    both-eyes trace, under every detector, from saccades of 1 deg and up,
    refused with its reason when there are too few saccades, too narrow a
    range of sizes, or V_max or C cannot be pinned down (spec amendment 1);
  - **each block and each condition gets a gain** against its session's own
    curve, conditions keyed by their place in the block, since MySQL's
    collation would merge names differing only in case (amendment 4);
  - **the daily report shows saccade vigor per session per eye:** every
    detector's figure against the same animal's earlier sessions, computed
    when the report is built.
- **U'n'Eye's four review minors were merged before it** (`22dbb70`, CI
  green): `wlxpp daemon` and `wlxpp doctor` name a missing install, and U'n'Eye
  stops with an error rather than hang beside numba's OpenMP.
- **U'n'Eye itself was merged before them** (`5b41770`, CI green):
  - **it runs from its authors' own code and trained networks,** copied at
    `f97ca88`, always on the CPU. Its defaults are the requester's: the
    network trained at 500 Hz, and a 20 ms merge gap, without which it split
    a quarter of large saccades into several (spec amendments 1 and 7);
  - **BMD's numba kernels run on numba's own thread pool:** beside torch's,
    a second OpenMP runtime hung U'n'Eye with no error (amendment 6).
- **Fresh identities for database-backed tests** were merged before it
  (`a9982f3`, `tests/identities.py`).
- **All four pieces that make a real wl-xcon recording usable are merged,**
  and with them everything wl.works asked of this repository for January.

CI on later heads is recorded here only once read, not before.

*This header named `bc5df71` (the rig record minors' merge, CI green, 2794 passed on each
interpreter, `42392547952`) until the pop-out search's merge; true when written.*

*This header named `295f9c9` (the rig's record's merge, CI green, 2785 passed on each interpreter,
`42374492163`) until its minors' merge; true when written.*

*This header named `01f2a57` (lost data and the screen region's merge and its test-only fix, CI green,
2741 passed on each interpreter, `42355463512`) until the rig's record's merge; true when written.*

*This header named `71771b3` (the header follow-up's merge and its test-only fix, CI green, 2669
passed on each interpreter, `42236157334`) until lost data and the screen region's merge; true when
written.*

*This header named `82380d2` (XC-398's merge, CI green, 2594 passed on each interpreter,
`42184114399`) until the header follow-up's merge; true when written.*

*This header named `920048a` (wl-sync part 1's merge, CI green, 2520 passed on each
interpreter, `41023961314`) until XC-398's merge; true when written.*

*This header named `065da53` (the saccade fixtures' merges, CI green, 2498 passed on each
interpreter, `39417126304`) until wl-sync part 1's merge; true when written.*

*This header named `f43a014` (part 3a's merge, CI green, 2490 passed on each
interpreter, `39316746072`) until the saccade fixtures' merges; true when written.*

*This header named `b74d4f3` (part 1's merge, CI green, 2454 passed on each
interpreter, `39216015572`) until part 3a's merge; true when written.*

*This header named `789e825` (part 2's merge, CI green, 2410 passed on each
interpreter, `39152694853`) until part 1's merge; true when written.*

*This header named `ad9ccb6` (the correction marker's minors' merge, CI green,
2395 passed on each interpreter, `39123167628`) until part 2's merge; true when
written.*

*This header named `ad52b79` (the ask-5 minors' merge, CI green, 2395 passed on
each interpreter, `39109197433`) until the correction marker's minors' merge;
true when written.*

*This header named `9e13ba5` (the ask-5 merge, CI green, 2388 passed on each
interpreter, `39092580654`) until its minors' merge; true when written.*

*This header named `0e4df0f` (the eye-minors merge, CI green, 2343 passed on
each interpreter, `38468704997`) until the ask-5 merge; true when written.*

*This header named `55142c6` (the blink-padding merge, CI green, 2340 passed
on each interpreter, `38453320426`) until the eye-minors merge; true when
written.*

*This header named `1dda41b` (the eye-loss merge, CI green, 2330 passed on
each interpreter, `38174521182`) until the blink-padding merge; true when
written.*

*This header named `caf1d63` (the correction-marker merge, CI green, 2308
passed on each interpreter, `38141210544`) until the eye-loss merge; true when
written.*

*This header named `c899a9d` (the seven-way-minors merge, CI green, 2296
passed on each interpreter, `38076369335`) until the correction-marker merge;
true when written.*

*This header named `3a45a09` (the seven-way merge, CI green, 2294 passed on
each interpreter, `38052463665`) until the seven-way-minors merge; true when
written.*

*This header named `b22af97` (the main-sequence-minors merge, CI green, 2267
passed on each interpreter, `37787193207`) until the seven-way merge, and
that morning it opened with a note that seven-way agreement was in flight on
`spec/seven-way-agreement`, not merged (`50fa85c`); true when written.*

*This header named `7dcf37f` (the U'n'Eye-deferred-minors merge, CI green,
2264 passed on each interpreter, `37764553083`) until the main-sequence-minors
merge; true when written.*

*This header named `ff8aeb9` (the main-sequence merge, CI green, 2262 passed
on each interpreter, `37747737452`) until the U'n'Eye-deferred-minors merge;
true when written.*

*This header named `22dbb70` (the U'n'Eye-minors merge, CI green, 2225 passed
on each interpreter, `37609431704`) until the main-sequence merge; true when
written.*

*This header named `5b41770` (the U'n'Eye merge, CI green, 2213 passed on each
interpreter, `37595275228`) until the U'n'Eye-minors merge; true when
written.*

*This header named `a9982f3` (the test-identities merge, CI green, 2194 passed
on each interpreter, `37442837339`) until the U'n'Eye merge; true when
written.*

*This header named `7cfc852` (the listing-minors-pass-cost merge, CI green,
2184 passed on each interpreter, `37375521346`) until the test-identities
merge; true when written.*

*This header named `a32394d` (the subject-corrections-minors merge, CI green,
2177 passed on each interpreter, `37352455155`) until the listing-minors-pass-cost
merge; true when written.*

*This header named `6f5ddbe` (the subject-corrections merge, CI green, 2167
passed on each interpreter, `37307075826`) until the subject-corrections-minors
merge; true when written.*

*This header named `762c17d` (the run-requests-minors merge, CI green, 2140
passed on each interpreter, `37274614661`) until the subject-corrections merge;
true when written.*

*This header named `ecd1616` (the run-requests merge, CI green, 2130 passed on
each interpreter, `37048465105`) until the run-requests-minors merge; true
when written.*

*This header named `63fd606` (the listing-minors merge, CI green, 2097 passed
on each interpreter, `36910191677`) until the run-requests merge; true when
written.*

*This header named `eb1ff06` (the session-listing merge, CI green, 2091 passed
on each interpreter, `36902548593`) until the listing-minors merge; true when
written.*

*This header named `b0f8b52` (the runs-and-trials merge, CI green, 2050 passed
on each interpreter, `36852547804`) until the session-listing merge; true when
written.*

*This header named `8983ee5` (the probes-and-areas merge, CI green, 2028 passed
on each interpreter, `36824228829`) until the runs-and-trials merge; true when
written.*

*This header named `f106bb2` (the lifecycle-minors merge, CI green, 1955 passed
on each interpreter, `36718097838`) until the probes-and-areas merge; true when
written.*

*This header named `9fa7c1f` (the canonical-lifecycle merge, CI green, 1944
passed on each interpreter, `36704973720`) until the lifecycle-minors merge;
true when written.*

*This header named `1f02d59` (the minors merge, CI green, 1910 passed on each
interpreter, `36678124790`) until the canonical-lifecycle merge; true when
written.*

*This header named `7075799` (the archive-share merge, CI green, 1903 passed on
each interpreter, `36623205590`) until the minors merge; true when written.*

*This header named `d63be54` (the NWB publishing merge, CI green, 1899 passed on
each interpreter, `36615133955`) until the archive-share merge; true when
written.*

*Before that it named `a8e1642` — the NWB builder merge, CI green, 1828 passed
on each interpreter, `36557961229` — until the NWB publishing merge; true when
written.*

*Before that it named `0aa4928` — the xcon rename merge after the
glitch-repair merge `f7095aa`, CI green, 1780 passed on each interpreter,
`36463681187` — until the NWB builder merge; true when written.*

*This header named `cadef7e` — the conjunction floor merge, CI green, 1767
passed on each interpreter, `36449262350` — until the glitch and rename
merges; true when written.*

*This header named `dda2de3` — the both-eyes fallback merge, CI green, 1757
passed on each interpreter, `36434229836` — until the floor merge; true when
written.*

*This header named `a8d26da` — the saccade geometry merge, CI
`36393583335` — until the both-eyes merge. `main` had by then also taken the
unmatched-saccades measurement (`a80e061`) and the usable-data guard
(`978a3a3`, CI green, 1733 passed on each interpreter, `36415852458`), which
this header never named; true when written.*

*This header named `3312725` — BMD's CI fix after its merge `cfd6765`, CI
`36354069223` — until the geometry merge; true when written.*

*This header named `4dbbaa3` — the validity fix's merge, 1620 passed on 3.11
and 1619 on 3.13, CI `36329654715` — until BMD's merge; true when written.*

*This header named `c7903dd` — NSLR-HMM's merge, the fifth registered
detector, 1642 passed on 3.11 and 1641 on 3.13, CI `36325492781` — until the
validity fix merged the same day; true when written.*

*This header named `cef2ce4` — REMoDNaV's merge, 1572 passed on 3.11 and 1571
on 3.13, CI `36296476263` — until the NSLR merge. `main` had by then moved to
`86ce4cc`, the wl-exptasks rename merge, which this header never named; true
when written.*

*This header named `d4f390c` — the archive line's last merge, 1501 passed on
3.11 and 1500 on 3.13, CI `36256864205` — until the REMoDNaV merge; true when
written.*

*This header named `141022b`, with CI read for `56be4f1`, until the later
merges above; true when written.*

*This header said "describing branch `spec/rehydration` — NOT merged" until the
requester chose to merge the same day; true when written.*

> ## Start here next session
>
> *Rewritten 2026-10-05. Until then this block was a running log begun
> 2026-09-19, 545 lines by the end; it is in git at
> `817c204:docs/CHECKPOINT.md`, lines 116–660; true when written.*
>
> **Where things stand.** All four pieces that make a real wl-xcon recording
> usable here are merged, and with them everything wl.works asked of this
> repository for January's canonical NWBs:
> - runs and trials from wl-xcon's codes (`b0f8b52`);
> - the landed-session listing, `GET /sessions` (`eb1ff06`, its minors `63fd606`);
> - requests that name runs, and the NWB description at version 3 (`ecd1616`,
>   its minors `762c17d`);
> - subject corrections in files already built (`6f5ddbe`).
>
> Before them, and merged: the NWB builder, publishing to the NAS shares and
> the canonical lifecycle (Phase 3 pieces 1, 2a and 2b), probes and areas in
> the file, the eye subsystem with calibration and six saccade detectors (a
> seventh, U'n'Eye, merged after them: `5b41770`),
> archival with rehydration, and ingest with the timebase. "What is built",
> below, and `handoffs/` have each piece.
>
> **Hardware: ask whether it has changed.** It had not on 2026-10-18, when the
> requester chose the correction marker's three minors.
> - **The rig.** The barcode and timebase alignment path has never met real
>   data, and cannot with the recording the lab has, which carries no wl-sync
>   barcodes (below). A few minutes of recording with the sync box live would
>   test the whole timing chain before January: the cheapest large risk
>   reduction there is, and not a code task.
> - **The compute machine.** Spike sorting waits on it: Phase 2b, and the NWB
>   export's units (the sorter will read each probe's runs from
>   `request.ActivationProbeRun`). It is the bulk of what remains, and outranks
>   every hardware-free item once the machine exists.
>
> *Until the correction marker's minors' merge (`ad9ccb6`) this said they were
> built, not merged, with the merge question next; true when written.*
>
> *Until 2026-10-18 the hardware line said it had not changed on 2026-10-14, when
> the requester chose wl-xcon's ask 5; true when written.*
>
> *Until 2026-10-18, latest, this listed the correction marker's three minors as
> open; true when written.*
>
> *Until 2026-10-18, later still, this said ask 5's minors were built, not merged,
> with the merge question next; true when written.*
>
> *Until 2026-10-18, later, this listed ask 5's five minors as open; true when
> written.*
>
> *Until 2026-10-18 this said ask 5 was built, not merged, with the merge question
> next; true when written.*
>
> *Until 2026-10-14, later, this said ask 5's review came next; true when written.*
>
> *Until 2026-10-14 this said it had not on 2026-10-13; true when written.*
>
> *Until 2026-10-13 this said it had not on 2026-10-11; true when written.*
>
> *Until 2026-10-11 this said it had not on 2026-10-05; true when written.*
>
> **Hardware-free:** the requester's choices of 2026-10-08, 2026-10-10 and
> 2026-10-11 are merged: seven-way detector agreement (`3a45a09`), its five
> deferred minors (`c899a9d`), and M4, the correction marker (`caf1d63`).
> wl-xcon's eleven open asks of 2026-10-11 (`HANDOVER-wl-expcontroller.md`,
> recorded by `7183347`) were sorted the same day and answered there, the
> requester deciding 2, 7, 8, 11 and the online-detector offer:
> - **1:** the unread SQLite file cannot fail ingest; its records' reading
>   needs a design;
> - **2:** the task assigns condition numbers; the "overridden" flag accepted;
> - **7:** the camera sidecar's version 2, for free-running cameras;
> - **8:** the `pupil − CR1` fallback carried, designed after wl-xcon's XC-006;
> - **9:** the eye spec corrected; **10:** staleness not in `EyeQuality`;
> - **11:** wl-xcon writes `session_manifest.yaml` where it runs; a session
>   with no task PC still needs a writer;
> - **the offer:** a separate online-versus-offline saccade measure, after
>   January.
>
> Ask 9 found a defect here: `EyeQuality` counts tracking loss and blinks
> from `DataQuality` below 100, which is 100 on every frame of the OpenIris
> recording, so both read zero. **The fix, the requester's choice, is merged**
> (`1dda41b`; `handoffs/2026-10-11-eye-loss.md`): one rule reads a lost eye
> from the 0s OpenIrisDPI writes, for the validity mask and `EyeQuality`, with
> the requester's decision that `DataQuality` below 100 is a lost reflection,
> not a blink. **Blink padding, the requester's choice, is merged**
> (`55142c6`; `handoffs/2026-10-11-blink-padding.md`): each blink's flanks
> padded in the mask, 50 ms before and 80 ms after, measured on the reference
> recording; the adaptive pad waits for data to validate it against. **The
> eye minors, the requester's choice of 2026-10-13, are merged** (`0e4df0f`):
> blink padding's five deferred minors and the eye-loss fix's five (§7 of each
> handoff). **wl-xcon's ask 5, the requester's choice of 2026-10-14, is merged**
> (`9e13ba5`; `handoffs/2026-10-14-session-kind.md`): each session's kind,
> display calibration and accepted warnings, carried into the database, the
> listing and the NWB file; **its five deferred minors, the requester's choice of
> 2026-10-18, are merged** (`ad52b79`, §7 of the handoff). Still to build: 1's
> records, 2's flag, 3, 6, 7 and 8, sorted by what January needs on 2026-10-14:
> 1 next; 3, 6 and 2's flag wait on wl-xcon's builds T and F; 4 is read, its
> record designed by wl-xcon's build K. **The correction marker's three
> deferred minors, the requester's choice of 2026-10-18, are merged** (`ad9ccb6`,
> §7 of `handoffs/2026-10-11-correction-marker.md`), its review's five findings
> fixed. **wl-xcon's ask 1, the requester's choice of 2026-10-18, is designed**
> with a clock for a session without the sync box
> (`specs/2026-10-18-training-records-and-backup-clock-design.md`), in five parts:
> **part 2, the clock as a recorded choice, is merged** (`789e825`,
> `handoffs/2026-10-18-clock-choice.md`), its review's one Important finding fixed
> and five Minor deferred (§6); **part 1, the training records, is merged**
> (`b74d4f3`, `handoffs/2026-10-18-training-records.md`), its review's three findings
> fixed and four Minor deferred (§6). **Part 4, lab time, is designed in full** (the
> requester's choice of 2026-10-19: amendments 20-26, merged `02fd6c0`), its asks of
> wl-xcon filed there as XC-391 to XC-393 (its build C7). **Part 3a, taking a session
> in without the sync box, is merged** (`f43a014`, `handoffs/2026-10-19-ni-ingest.md`;
> amendments 27-38, M2 decided as amendment 28), its review's one Critical and four
> Important findings fixed and six Minor deferred (§6); `xcon/DONE` lists the rig's files
> (amendment 35), and wl-xcon has been told the shape. **wl-xcon's XC-398, saccades in true
> visual angle** (the PI's choice of 2026-10-19, widened the same day to each event's true
> direction and endpoints and each sample's true eccentricity and polar angle), is accepted
> as a spec to write; its v1 fixtures, today's per-axis behaviour, and their thresholds
> companion are merged (`10ea913`, `065da53`).
> **wl-sync's asks of 2026-10-19 are designed**
> (`specs/2026-10-22-syncbox-records-and-segments-design.md`, the requester's decisions of
> 2026-10-20 and 2026-10-22, in two parts), and **part 1, reading the box's logs as it writes
> them today, is merged** (`920048a`, `handoffs/2026-10-22-syncbox-records.md`), its review's
> three Important findings fixed (one re-graded from Minor) and nine Minor deferred (§6); wl-sync
> fixed how its box unwraps code-word ticks (its ask 6; its `d309bf1`). **XC-398, saccades in
> true visual angle, is merged** (`82380d2`, CI green, `42184114399`;
> `specs/2026-10-30-true-angle-saccades-design.md`, the requester's decisions of 2026-10-30;
> `handoffs/2026-10-30-true-angle-saccades.md`): every detector measures in true angle by
> default, Engbert-Kliegl detects in it, per axis is a paramset registered on request, fixations
> carry positions, the NWB file each eye's eccentricity and polar angle, and v2 of the fixtures
> is made; its final review found nothing Critical or Important, and the two Minors re-graded
> Important are fixed (handoff §6); wl-xcon and wl.works were told on 2026-11-06. **wl-sync's
> header follow-up is merged** (`915a825`, CI green at `71771b3`, `42236157334`;
> `specs/2026-11-04-syncbox-header-design.md`, approved 2026-11-06;
> `handoffs/2026-11-04-syncbox-header.md`): the pin moves to wl-sync's `fe1ea63`, a clock is a
> process, the barcode delay is added and each process's late first barcode dropped, the box's
> lost events are stored and fail a session where they cost a run's codes, and a split clock is
> named in the report; its final review's four findings are fixed (handoff §6); wl-sync was told
> on 2026-11-06. **Lost data and the screen region, first of wl-xcon's asks, is merged**
> (`7ec509e`, CI green at `01f2a57`, `42355463512`; `specs/2026-11-06-eye-lost-data-and-region-design.md`,
> approved 2026-11-06; `handoffs/2026-11-06-eye-lost-data-and-region.md`): a saccade is carried
> across a short loss of data, counted and flagged, an invalid sample still ending it; the mask's
> region is each session's recorded field plus 2 degrees; v3 of the saccade fixtures is made.
> Its final review's one Critical and five Important are fixed (handoff §6); wl-xcon was sent
> v3's digest on 2026-11-07. **The rest of wl-xcon's asks (engine builds C2a, C2b and C3;
> XC-399; and a setting's value that is an appearance) are merged** (`295f9c9`, CI green,
> `42374492163`; `specs/2026-11-07-rig-record-fields-design.md`, approved 2026-11-07;
> `handoffs/2026-11-07-rig-record-fields.md`, its §6 the review's three fixes): the rig's new
> fields are read when the NWB file is built, with no database change. **Its seven minors are
> merged** (`bc5df71`, CI green, `42392547952`; handoff §7; spec amendments 15-21). **wl-xcon's
> pop-out search, the lab's first real task, is read** (`d8fe06b`, CI green, `43612215033`; its fields
> agreed with wl-xcon on 2026-11-07 and 2026-11-14; `handoffs/2026-11-07-popout-fields.md`). **The
> pipeline's scaling to long sessions is merged** (`d5efc2b`, with `9723a82`, a speed test bounded
> as a ratio once CI's slower runners failed its bound in seconds;
> `specs/2026-11-14-scaling-long-sessions-design.md`, approved 2026-11-14, amendments 1-8;
> `handoffs/2026-11-14-scaling-long-sessions.md`): a 12-hour session in 2 h 46 min, its peak 18.5 GB,
> results unchanged; BMD off by default. Its future tasks, accepted by the requester, are in the
> handoff's "Not built". **Full-precision trial and block times are merged**
> (`a01b736`, CI green, 3053 passed on each interpreter) (`specs/2026-11-17-full-precision-trial-times-design.md`,
> approved 2026-11-17; `handoffs/2026-11-17-full-precision-trial-times.md`): `core.TrialTime` and
> `core.BlockTime` hold the measured doubles every reader uses, where element-event's float32 copy was about
> 4 ms coarse at 12 hours; serv is purged before it deploys. It merged by the requester's choice of
> 2026-11-19, with the reference recording's eye test failing as it does on `main` since 2026-11-07. **The fix
> for two-eye rows whose label contradicts their stored size is merged** (`a390c58`, CI green, 3059 passed on
> each interpreter) (`specs/2026-11-19-two-eye-label-design.md`, approved 2026-11-19;
> `handoffs/2026-11-19-two-eye-label.md`): a two-eye span is labelled from the measurement it stores, and
> Engbert-Kliegl joins a run opening on the sample right after the landing a carried loss gave the run before
> it; on the reference recording 0 rows of any trace now contradict their size, and the reference-gated files
> pass, 271 on each interpreter. **v4 of the saccade contract fixtures**, the join pinned for wl-xcon, is merged
> (`0f3edf8`, CI green, 3069 passed on each interpreter) (`handoffs/2026-11-19-saccade-fixtures-v4.md`), with
> Engbert-Kliegl joining touching runs before it applies the minimum duration. **Reading SpikeGLX
> 20260115's `~imroTbl` header**, which names the part number (wl.works' finding of 2026-11-18), is merged
> (`6638fcb`, CI green, 3084 passed on each interpreter) (`specs/2026-11-19-spikeglx-pn-header-design.md`, approved 2026-11-19;
> `handoffs/2026-11-19-spikeglx-pn-header.md`): probeinterface `>=0.5`, no ceiling (the requester: keep
> standards up to date), reads both header forms, which place the same sites; the synthetic header is
> corrected; seven sites each of NP1000 and NP1032 are pinned against a release that renumbers contacts. The
> reference-gated files passed 271 and the full suite 3044 on each interpreter. Next, part 3b; then our reader of
> wl-xcon's console settings (XC-513, accepted 2026-11-18: `form` and `shaping` rows, sizes in degrees,
> `light_xy`); then, in the requester's order of 2026-10-31, the NI as the clock, part 2, the bridges, and the
> older minors in one branch.
> Fine-tuning U'n'Eye to the DPI tracker waits for hand-labelled lab data.
>
> *Until XC-398 was built, this said its plan was being proved; until its review, that the review
> was next; until its merge, that the merge was next; until the header follow-up was built, that
> its plan was being proved; until its review, that the review was next; until its merge, that the
> merge was next; until lost data and the screen region was built, that its plan was being proved;
> until its review, that the review was next; until its merge, that the merge was next; until
> wl-xcon's other asks were built, that their plan was being proved; until their merge, that it was
> next; until their minors were built, that they were next; until their minors' merge, that it was
> next; until the pop-out search was built, that it was next; until its merge, that the merge was
> next; until scaling was built, that it was next; until its merge, that the merge was next; until
> full-precision times were built, that they were next; until their merge, that it was next; until the
> two-eye fix was built, that it was next; until its merge, that the merge was next; until v4's merge, that it was next; until the SpikeGLX header was built,
> that it was next; until its merge, that the merge was next; each true when written.*
>
> *Until part 1's merge, this said it was built and reviewed, and next was the merge; true when
> written.*
>
> *Until part 1's review, this said it was built and next was the review; true when written.*
>
> *Until wl-sync's asks were built, this named them as next, unbuilt; true when written.*
>
> *Until the saccade fixtures' merge, this named wl-sync's asks and part 3b as next, without
> XC-398; true when written.*
>
> *Until part 3a's merge, this said it was built and reviewed, not merged, and that the
> merge came next; true when written.*
>
> *Until part 3a's review, this said it was built and next was the review; true when
> written.*
>
> *Until part 3a was built, this said lab time was on `spec/lab-time`, its asks to be sent
> once reviewed, and part 3 built once M2 was decided; true when written.*
>
> *Until lab time was designed, this said part 3 could be planned next; true when
> written.*
>
> *Until part 1's merge, this said it was built, not merged, and that the merge
> question came next; true when written.*
>
> *Until part 1's review was answered, this said the review came next; true when
> written.*
>
> *Until part 1 was built, this said it could be planned, wl-xcon's `event_code`
> being on its `main` (`67d7028`); true when written.*
>
> *Until part 2's merge, this said it was built, not merged, and that part 1
> waited on wl-xcon's `event_code`; true when written.*
>
> *Until part 2's review was answered, this said the review came next; true when
> written.*
>
> *Until part 2 of the training-records design was built, this named ask 1 as
> next by the January sort, undesigned; true when written.*
>
> *Until 2026-10-14 this said the eye minors were built, not
> merged, with the merge question next; true when written.*
>
> *Until 2026-10-13, at night, this said the eye minors' review came next;
> true when written.*
>
> *Until 2026-10-13, later still, this listed the eye minors as open; true when
> written.*
>
> *Until 2026-10-13, later, this said blink padding was built, not merged,
> with the merge question next; true when written.*
>
> *Until 2026-10-13 this said the blink padding's review came next; true when
> written.*
>
> *Until 2026-10-12, later, this said the blink padding's plan was being
> written; true when written.*
>
> *Until 2026-10-12 this said the eye-loss fix was built, not merged,
> with the merge question next; true when written.*
>
> *Until 2026-10-11, at night, this said the eye-loss fix's review came next;
> true when written.*
>
> *Until 2026-10-11, in the evening, this said the fix came next; true when written.*
>
> *Until 2026-10-11, later, this said asks 7, 8 and 11 and the online-detector
> offer went to the requester first; true when written.*
>
> *Until 2026-10-11, afternoon, this said to ask what comes next, wl-xcon's
> asks unanswered here; true when written.*
>
> *Until 2026-10-11, at the merge, this named M4 as built on
> `fix/correction-marker`, reviewed and not merged, with the merge question
> next; true when written.*
>
> *Until 2026-10-11, later, this said the whole-branch review came next; true
> when written.*
>
> *Until 2026-10-11 this said to ask what comes next, M4 open; true when written.*
>
> *Until 2026-10-10, at night, this named the five minors as built on
> `fix/seven-way-minors`, reviewed and not merged, with the merge question
> next; true when written.*
>
> *Until 2026-10-10, night, this said to ask what comes next, the five
> deferred minors open; true when written.*
>
> *Until 2026-10-10, later, this named seven-way detector agreement as built
> on `spec/seven-way-agreement`, reviewed and not merged, with the merge
> question next; true when written.*
>
> *Until 2026-10-10 this said the requester's choices of 2026-10-07 and
> 2026-10-08 were merged: the saccade main sequence and vigor (`ff8aeb9`), the
> U'n'Eye minors branch's three deferred minors (`7dcf37f`), and the main
> sequence's four (`b22af97`); and to ask what comes next. True when
> written.*
>
> *Until 2026-10-08 this also listed the main sequence's four deferred minors
> as open; true when written.*
>
> *Until 2026-10-08 this also listed the U'n'Eye minors branch's three
> deferred minors as open; true when written.*
>
> *Until 2026-10-08 this named the main sequence and vigor as built on
> `spec/main-sequence` and not merged; true when written.*
>
> *Until 2026-10-08 this said the requester's list of 2026-10-05 was done, and
> to ask what comes next; true when written.*
>
> *Until 2026-10-07 this named U'n'Eye as item 1, built on `spec/uneye` and
> not merged; true when written.*
>
> Done: part 1 of reading the sync box's logs as it writes them today (`920048a`). Before it,
> the saccade detector's v1 fixtures and their thresholds companion for wl-xcon
> (`10ea913`, `14daba6`, `065da53`). Before them,
> part 3a of the training-records design, taking a session in without the
> sync box (`f43a014`). Before it, part 1, wl-xcon's training records
> (`b74d4f3`). Before it, part 2, the session's clock as a recorded
> choice (`789e825`). Before it, the correction marker's three deferred minors and
> its review's five
> findings (`ad9ccb6`). Before them, ask 5's five deferred minors (`ad52b79`).
> Before them, wl-xcon's ask 5
> (`9e13ba5`): each session's kind, display calibration
> and accepted warnings, carried into the database, the listing and the NWB
> file. Before it, the eye minors (`0e4df0f`): blink padding's five deferred minors and
> the eye-loss fix's five, among them three tests for the pads and the
> `ALTER TABLE` checked on a copy. Before them, blink padding (`55142c6`):
> each blink's flanks, 50 ms before the
> pupil is lost and 80 ms after it returns, withheld from the detectors.
> Before it, the eye-loss fix (`1dda41b`): one rule reads a lost eye from the 0s
> OpenIrisDPI writes, so `EyeQuality`'s tracking loss and blink rate, and the
> mask's blinks, no longer read zero on real data. Before it, M4, the
> correction marker (`caf1d63`): a correction marks its file
> before the swap and the records' transaction clears the mark, so a file
> whose records failed is found even if the animal's details are changed back.
> Before it, seven-way agreement's five deferred minors (`c899a9d`): a lone
> detector's blend undefined rather than an error, "0 samples compared" in the
> report, the noise test skipped where a detector cannot run, and two
> documents corrected. Before it, seven-way detector agreement (`3a45a09`):
> each detection trace's Krippendorff's α across every detector's default
> paramset, per glissade convention, and the report's line for each eye
> against the animal's own history. Before that, the main sequence's four
> deferred minors (`b22af97`): a condition held to its own block's span, and
> the four untested paths tested. Before them, the U'n'Eye minors branch's
> three deferred minors (`7dcf37f`): numba
> kept off OpenMP for the whole process, and doctor tests that open no
> database. Before it, the saccade main sequence and vigor (`ff8aeb9`): each
> detection trace's fit, each block's and condition's gain, and the report's
> vigor line. Before that, U'n'Eye, the seventh detector (`5b41770`): its authors' code and
> five networks, on the CPU, with the 500 Hz network and a 20 ms merge gap.
> Before that: piece 4's seven deferred minors (`a32394d`; M4, left open then by
> the requester's choice, was fixed in `caf1d63`); the session listing's
> minors M6 and M9 with the NWB stages' per-file placement lookups (`7cfc852`,
> `handoffs/2026-10-01-session-listing.md` §8); and fresh identities for
> database-backed tests, merged from `feat/test-identities`
> (`handoffs/2026-10-06-test-identities.md`): a new test takes its animal,
> sessions, serials and request keys from `tests/identities.py` instead of
> picking them by hand.
>
> **Other repositories' to act on:**
> - **wl.works** vendors `job_request.json` and `nwb_description.json` at its
>   build 20b-1, and has the subject-corrections entry in
>   `pending-wl-works-amendments.md` to read.
> - **wl-xcon's XC-026:** until it lands, a crash restart reuses run numbers,
>   and the restarted runs cannot go into a canonical.
> - **A development database** needs `NwbChange.kind` altered (subject
>   corrections, handoff §3) and `TimingProvenance` redeclared (run requests,
>   handoff §3). No real database exists yet.
>
> **A priority the code does not imply**, stated by the requester on
> 2026-09-19: **glissades are peripheral.** Three rounds were pso-motivated —
> Nyström–Holmqvist was chosen because it is the pso-capable detector, and the
> conjunction-shape spec was rewritten around storing `pso`. That work is
> correct and stands, but its weight in these documents overstates its weight
> to the lab. Read eye findings saccade-first.

*This header named `d30cbc6` and the branch tip `f9e02c7` while the work was
unmerged. Both were true when written. The branch merged as `f5fb642`, two
commits later than `f9e02c7` because a whole-branch review found a Critical
defect after that header was composed — see below.*

*The line above said `30d4761` until this update. `main` had moved twice past
it — `dee5073` and `d30cbc6`, both docs commits made after that header was
written and neither of which updated it. Seventh instance of this file's own
recurring failure: a status sentence is only true of the commit it names.*

**THE LAB'S ONLY REAL RECORDING CARRIES NO wl-sync BARCODES AT ALL, SO THE
BARCODE AND TIMEBASE ALIGNMENT PATH HAS NEVER BEEN EXERCISED AGAINST REAL
DATA — AND CANNOT BE WITH THE RECORDING THIS LAB CURRENTLY HAS.** Measured
2026-09-19 directly off `OpenIris-2024Jul31-114628.txt`'s own `Int0` line
(1,177,799 rows, 498.55 Hz from its own timestamps, zero frame gaps):
**5,789 transitions**; **2,894 complete HIGH pulses** of a consistent
**124.4–126.4 ms**; 2,894 complete LOW runs of **124.4 ms to 1,251.6 ms**,
median 748.2 ms; rise-to-rise median 874.5 ms, so about **1.2 Hz**. Its
**shortest complete feature is 124.4 ms — 24.9× a 5 ms `BIT_SLOT_US`** — so
no arrangement of those edges can express a 32-bit word in a 200 ms
`FRAME_US` frame, and `decode_edges` recovers **zero** barcodes from it. It
is **OpenIrisDPI's own tutorial recording**, not a session from this lab's
synced rig. *(The file's very last HIGH pulse is cut off by the end of the
recording at 36.1 ms; both boundary runs are excluded as incomplete, which is
why the counts are 2,894 and not 2,895.)*

**Every barcode test in this repository therefore runs on synthetic
fixtures.** The reference recording can pin that gap handling is INERT on a
gap-free file — real evidence, and what
`test_the_reference_recording_is_untouched_by_gap_handling` asserts — but it
cannot exercise decoding, rate fitting or offset alignment, because it
carries nothing to decode. **This is the same shape as the three
`WLXPP_OHDPI_REFERENCE`-gated checks found on 2026-09-12 to have never run,
and it gets the same prominence here for the same reason.** The unblock is a
session recorded on the synced rig with the sync box actually driving the
ohDPI digital line — the same hardware unblock a calibrated session would be
for Otero-Millan's provisional rows.

**GAP-AWARE BARCODE EXTRACTION IS BUILT AND MERGED as `f5fb642`**, 24
commits `d30cbc6..f56ad59` plus the fix wave — from the spec commit
`66e9cf2` through `5a80156`, spec and plan included.

> *This paragraph read "NOT MERGED, NOT PUSHED, AND CI HAS NEVER RUN ON IT"
> and said 22 commits. All three clauses were true when written and the
> count was right for that moment; a whole-branch review then found a
> Critical defect (below) and its fix added two commits. Left recorded
> rather than edited, per this file's own convention — and it is the ninth
> time this project has watched a status sentence go stale between writing
> and landing.*
`extract_ohdpi` no longer refuses a recording with a dropped frame: it
rebuilds the trace at true length from the file's own frame-number column
(`np.repeat`, hold-previous fill, so no transition is invented) and
`scan_system` discards only the barcode words a gap actually falls inside.
`Segment` records `n_frame_gaps`/`n_frames_missing`/`n_barcodes_dropped`, a
file whose barcodes the gaps destroyed is rejected as `gap_corrupted`, `synth`
can plant dropped frames, and **validity criterion 4 fires end to end for the
first time** — item 5 below, whose 2026-09-01 remedy this supersedes. 26 new
tests. `wl-sync` untouched; `docs/schemas/` untouched and needing no
re-export, which corrects a claim the spec itself first made the other way.

**Verified before any merge, not after: 1394 passed, 11 skipped, 1 deselected,
1 xfailed on 3.11 in the venv, and 1393 passed, 13 skipped, 1 xfailed on 3.13
against a dependency set compiled fresh that day** — 24 packages different
from the venv (numpy 2.4.6 → 2.5.3, pandas 3.0.5 → 3.0.6, scipy 1.17.1 →
1.18.1 among them), `datajoint` at **2.3.3 on both sides**. **The mutation
battery ran all eight mutations; seven were caught by the named test the plan
predicted and ONE SURVIVED** — `Segment.make` writing a literal `0` for
`n_barcodes_dropped` left the covering suites entirely green, because
`gapped_session`'s gap costs no word and `heavily_gapped_session` is rejected
and stores no row, so the column was only ever pinned at the value the
mutation writes. Closed in `f9e02c7` with a third fixture; eight of eight now
caught. `docs/handoffs/2026-09-19-gap-aware-barcode-extraction-built.md` has
the full table and both suite counts.

**THE DAY'S TWO EARLIER FINDINGS BOTH UNDERSTATED THE COST, AND THE SACCADE
NUMBER WAS AN ORDER OF MAGNITUDE OUT.** Both counted only the runs §1 drops
for a KIND DISAGREEMENT; §1 drops the `alone` bucket too — a run the other
eye did not detect at all — and that bucket had never been attributed by
kind. With both counted, **`pso` 0.5359 / 0.5681** (better than a half, not
a third) and **`saccadic` 0.0464 / 0.0685** (4.6–6.9%, not 0.2–0.4%).

**It also reverses which finding is load-bearing.** For `saccadic` the
disagreement half is 10 and 20 runs; essentially all of its cost is **225
and 337 saccades one eye detected and the other did not detect at all**.
That is not a labelling disagreement, not boundary placement, and nothing
the glissade mechanism explains — and it is the only part of this cost that
touches a pipeline with no interest in glissades. See
`handoffs/2026-09-19-what-the-agreement-rule-costs-saccades.md`.

**MERGED as `30d4761`, CI green on both interpreters** — read off
`gh run view 35445656987`. Verified before merging: 1370 passed on 3.11,
1369 on 3.13 against a freshly compiled dependency resolution, identical to
both earlier compiles today.

> **Priority note, 2026-09-19, from the requester and not derivable from
> this repository:** glissades are **peripheral** to what this pipeline is
> for. Three of the eye subsystem's recent rounds were pso-motivated —
> Nyström–Holmqvist was chosen *because* it is the pso-capable detector, and
> the conjunction-shape spec was rewritten around storing `pso`. That work
> stands and its findings are correct, but its practical weight is not what
> the documents around it imply. **The saccade numbers are the ones to read
> first**, and NH's standing value here is as a third SACCADE detector.

**THE MECHANISM BEHIND THE GLISSADE COST IS MEASURED, AND IT IS NOT THE ONE
PREDICTED.** The morning's finding — that §1's binocular agreement rule
discards 35–39% of every detected glissade (itself later corrected to
53.6–56.8%, above) — was explained by a hypothesis:
the two eyes placing a saccade's offset *about a glissade's duration* apart.
Measured, that displacement is **10.03 ms against a 6.02 ms control on
saccades the eyes agree about** — about 1.7× ordinary boundary jitter, not
one glissade. What destroys the agreement is that the glissade is SHORT
(median 14.04/16.05 ms), so ordinary jitter lands inside it. **No detector
change removes this**; the lever is §1's rule itself, which makes it a
design question rather than a defect. Separately, a quarter to a third of
the disagreements are not boundary placement at all but the other eye
carrying a much longer saccade over the whole event. Spec §6 and
`handoffs/2026-09-19-the-glissade-is-short-not-the-eyes-disagreeing.md`
carry the numbers, the control, and the truncation caveat — **read those
rather than trusting numbers recalled here.**

**MERGED as `eb5a979`, pushed, CI GREEN on both interpreters** — read off
the run: `gh run view 35444119197`, `test (3.11): success`,
`test (3.13): success`. Verified before merging rather than after: 1366
passed on 3.11, and 1365 passed / 12 skipped / 1 xfailed on 3.13 against a
fresh dependency resolution that came back identical to the morning's, so
nothing moved upstream between the day's two merges.

*The first 2026-09-19 header described `main` at `b996447` — the
which-kinds-disagree merge, CI green on both interpreters — and is where the
finding this branch explains came from.*

**WHICH kinds the two eyes disagree about is measured.** Conjunction-shape
spec §6's last open sub-question, and the item at the top of the 2026-09-12
handoff's own "not measured" list. The answer: `pso` against `saccadic` in
essentially every disagreement (721 of 721 left→right, 855 of 855
right→left), but **almost entirely in one direction** — one eye calling a
stretch a glissade while the other is still calling it a saccade, at about
2× its chance share, with the mirror depleted to a thirtieth of chance.
Restated as cost, §1's binocular agreement rule discards **35–39% of every
detected glissade against 0.2–0.4% of saccades**, so the "about a fifth"
recorded on 2026-09-12 is a true average over two kinds that are not
affected alike, and it concealed this. *(Both figures in that sentence are
themselves understatements, corrected later the same day to 53.6–56.8% and
4.6–6.9% — see this file's own header. They counted only kind
disagreements, not the `alone` bucket the same rule drops. Left standing
rather than edited, because the way it went wrong is the useful part.)*

**MERGED as `b996447`, pushed, CI GREEN on both interpreters** — read off
the run: `gh run view 35442225561` reports `test (3.11): success` and
`test (3.13): success`, Manifest green on the same push. Exact CI counts are
not quoted because the API truncates a log this size; the count evidence is
the pre-merge run below. *The clause this replaced said "Not merged, not
pushed, CI has not run" and warned that it would be false the moment the
branch landed. It was, within the hour — the sixth instance.*

**The dependency set was re-resolved before merging this time**, which is
the rule 2026-09-13 left behind and the first time it has been carried out
and recorded. `uv pip compile --extra dev --python-version 3.13` differs
from the development venv on **24 packages** (numpy 2.4.6 → 2.5.3, pandas
3.0.5 → 3.0.6, scipy 1.17.1 → 1.18.1 among them), `datajoint` pins to 2.3.3
on both sides, and the full suite against that fresh resolution on 3.13 is
**1353 passed, 11 skipped, 1 xfailed**. On 3.11 in the venv: **1354 passed,
9 skipped, 1 deselected, 1 xfailed**; with `WLXPP_OHDPI_REFERENCE` set,
**1362 passed**.

*The 2026-09-13 header this replaced described `main` at `ea08678` and is
still where the DataJoint pin move came from; `5f68161` is the docs commit
on top of it.*

*The 2026-09-06 header this replaced described `main` at `534e8b5`, the
merge commit that landed `spec/nystrom-holmqvist` — sixteen commits
`19daf07..2f93374`, spec and plan included. That is still where the
detector came from; it is simply no longer the tip.*

**THE REFERENCE-GATED CHECKS HAVE RUN, AND MAIN IS MERGED, PUSHED AND CI
GREEN ON BOTH INTERPRETERS.** Read off the run, not asserted: `gh run view
34761368613` reports `test (3.11): success` and `test (3.13): success`, with
Manifest green on the same push — **1345 passed, 11 skipped, 1 xfailed** on
3.13 in CI. Locally on this machine: **1346 passed, 9 skipped, 1 deselected,
1 xfailed** without the recording, **1354 passed, 1 skipped** with
`WLXPP_OHDPI_REFERENCE` set.

**It took two pushes, and the first one turned `main` red.** `1dc1676` — the
merge itself — failed CI on BOTH interpreters, in a test that had nothing to
do with the work being merged: DataJoint **2.3.3** was released between this
repository's last green run (2026-09-06) and this one, and it turned the
silent `longblob` corruption that `tests/schema/test_harness.py` pinned into
a loud `DataJointError`. The constraint is `datajoint>=2.3,<3` and the
development venv was resolved at **2.3.2**, so every local run was green
while `main` was red. Fixed in `ea08678`; the full account is in the Traps
section below, because the shape of it will recur.

Check `git log --oneline -1`; if `main` has moved past `ea08678`, this file
is stale and the spec wins.

*The paragraph above replaced one that said "Not merged, not pushed" and
named the branch tip. It was true when written and false within the hour —
the branch merged and CI ran. That is this file's own recurring failure
mode and the fourth instance of it on this project: a status sentence is
only true of the commit it names, and merging is exactly when it stops
being. If you are updating this file from a branch, assume your own header
will be wrong the moment the branch lands.*

**`84247d1` closed every finding the whole-branch review raised** — eight
mutation-testing gaps in the adaptive offset threshold (seven new tests,
`tests/eye/detect/test_nystrom_holmqvist.py`, each mutation verified caught
by literal source mutation and revert), the missing test that the real
detector's own conjunction ever stores a `pso`
(`test_a_real_saccade_and_glissade_produce_a_binocular_pso_conjunction_run`,
`tests/schema/test_detect_populate.py`, verified to fail when
`_glissade_bounds` is mutated to find nothing), the stale `detect()`
signature in the parent spec, `measure.py`'s stale justification for
splitting out `amplitude`, three false production docstrings, four false
claims in the handoff and in this file's own body (below, where this
paragraph's own predecessor sat uncorrected in place), and six further
staleness findings. The review itself was conducted from a task brief, not
from a document committed anywhere in this repository; commit `84247d1`'s
own message has the itemised account of what it closed.

`main` itself is not what this file's 2026-09-05 update described, either.
That update named `main` at `76a8199` — the conjunction-shape merge — as
locally merged but not yet pushed. `main` has since taken one further merge,
`fix/detector-carries-its-defaults` (`19daf07`): a `Detector` now carries its
own paramset defaults rather than a hardcoded two-entry dict, which is what
let a third detector register at all. `origin/main` is at `19daf07` today —
so `main` was pushed at some point in between, and `76a8199`'s own
"not pushed" claim is stale too. This file records what moved; it does not
re-assert that either move was checked against CI.

**The full local suite, freshly run for this update**
(`.venv/bin/python -m pytest -q`, `__pycache__` cleared,
`PYTHONDONTWRITEBYTECODE=1`, from the repo root): **1341 passed, 8 skipped, 1
deselected, 1 xfailed, zero warnings**, Python 3.11 — 1333 (`a78dcf0`'s own
count, above) plus the eight tests `84247d1`'s fix wave added. **CI on
3.11/3.13 has never run for any commit on this branch** — it has never been
pushed — so every number in this file is evidence about 3.11 on macOS arm64
and nothing else. **The whole-branch review IS now done** — `84247d1` is
its fix wave, closing every finding it raised (above) — but pushing and
reading CI off the run are still on the plan's own "before opening a PR"
checklist; neither is done.

*This file's 2026-09-05 status paragraph — describing `main` at `76a8199` —
had itself replaced one written four commits earlier that said "not yet
merged" and named ten commits. It was true when written and false within the
hour — three more commits landed and the branch merged. That is this file's
own recurring failure mode, and the reason its header is part of every
update. It has now recurred twice more in one day: `main` moved again after
that update (to `19daf07`, above), and this paragraph is itself the
NH-branch's turn at the same lesson.*

*This header named `bfdfd7f` for two commits after the body had moved past it — the
file's own test catching its own author. If you update this file, the header is part of
the update.*

This file went **nine days and three merged subsystems stale** before its
2026-09-02 update — it then still claimed 688 tests and an unmerged 1c-4. If you
are reading it after a gap, distrust the numbers before you distrust the
reasoning.

> **The local suite cannot see everything CI sees, and this has already cost a day.** The
> venv is Python 3.11; CI runs **3.11 and 3.13**, because 3.11 is wl-sync's floor and 3.13
> is what Fedora ships on the preprocessing server. The eye merge (`e7c8ea4`) left CI red
> on 3.13 alone for a day while every local run was green, and the "CI green" claim in the
> table below was false for that whole period. A green local run is evidence about 3.11 on
> macOS arm64 and nothing else — **push and check `gh run list` before believing the
> table.**
>
> The table below was verified this way on 2026-09-01: `gh run list --branch main`
> shows CI and Manifest both `success` on `99ac078` (the wl-expcontroller merge) and on
> `d224632` (the saccade-detection merge). Not asserted — read off the runs.
>
> It caught a real one the same day. Merging `main` into `spec/expcontroller-asks` put
> that branch's tests beside a 3.13 interpreter for the first time: **seven failed on
> 3.13 while all 1175 passed on 3.11**, the same `CalibrationMap.conditioning` nan
> defect as `27917b4`, in tests written in parallel with that fix and so never exposed
> to it. Fixed in `ea9b94b` before the merge, not after.

**The lab starts January 2027.** Everything here is being built before any real data exists,
so that January validates rather than discovers.

---

## The three repositories, and what each owns

| Repo | Visibility | State |
|---|---|---|
| **wl-sync** | **public**, CI green on 3.11/3.13 | Session identity, barcode codec, log format, backend protocol, PIO FIFO decoding. **Task 5b — the PIO program and `piolib` binding — awaits a Pi 5.** |
| **wl-xpreproc** | private, CI green on 3.11 and 3.13 (verified 2026-09-02 off `gh run list`, see above), **1284 tests, 5 skipped, 1 deselected, 1 xfailed** — 1288 passed with `WLXPP_OHDPI_REFERENCE` set, which flips four gated real-recording tests. **Stale**: `main` has since taken the conjunction-shape and defaults-carries-its-own-paramset merges (now at `19daf07`, see header) and this row was not re-counted against it — do not trust it without a fresh `gh run list` and test run. | Phase 0 contracts, 1a synthetic generator, 1b Intan RHS, 1b2 the RHS header, 1c-1 schemas, 1c-2 ingest watcher, 1c-3 responder — all merged. **1c-4, 1c-5, 2a, 2b-2's front half, archival-and-compression, the eye reader/calibration/gaze, second-order calibration, the saccade-detection substrate (stage 1), **saccade detection stage 2A** and wl-expcontroller's five asks are all merged.** Phase 1c is done. |
| **wl-works** | — | The ELN and lab site. **Another worker owns it, including its remote.** Do not push, do not create branches; check `git branch --show-current` before any read. |

**The dependency runs one way only.** `wl-sync` owns everything the sync box produces —
session identity, the barcode codec, the log format — and `wl-xpreproc` depends on it via a
direct git reference. `wl-sync` must never import from `wl-xpreproc`. CI enforces this: a
step asserts `wl_sync.session` and `wl_sync.log` do not resolve inside `wl_xpreproc`.

---

## What is built

**wl-sync** — `wl_sync/{session,barcode,log,backend,service,rp1/pio_capture}.py`. All pure
Python; `pigpio` is gone and `piolib` sits behind an optional extra, so the whole suite runs
with no Pi libraries installed.

**wl-xpreproc Phase 0** — every frozen interface in spec §3.5 is executable, except the NWB
target layout (Phase 3). Six JSON Schemas are committed under `docs/schemas/`, and CI fails
if a model changes without re-exporting them. Three of those schemas are **published
contracts other projects build against**: `behavior_camera_sidecar.json` for the separate
FLIR project, and `job_request.json` / `health_response.json` for wl.works, whose 18b tests
run against a *fake* wl-xpreproc.

**wl-xpreproc Phase 1a** — `wl_xpreproc/synth/`. `wlxpp synth generate --profile ci` writes a
complete session directory that SpikeInterface opens; `--profile benchmark` writes a
realistic 384-channel hour for the P6000 benchmark. **A SpikeGLX run emits two streams** — the
imec AP pair and an NI (`nidq`) pair — and **the barcode is on the NI digital line**, per §4.5,
with the imec SY channel emitted but undriven. That was corrected in 1c-4; see the trap below.

**wl-xpreproc Phase 1b** — `wl_xpreproc/synth/{stim,rhs}.py`. `wlxpp synth generate --profile
stim` writes a **standalone-Intan** session: no NI, no SpikeGLX, stim planted as ground truth
and rendered into both the stim words and the amplifier artifacts so the two cannot disagree.
Three tick origins now exist (sync box 1.0 s, SpikeGLX 0.7 s, RHS 0.45 s), so a pipeline that
never computes an offset fails.

**wl-xpreproc Phase 1b2** — `wl_xpreproc/synth/rhs_header.py`. `info.rhs` was a 20-byte
identification stub that `spikeinterface.read_intan` could not open; it is now a **byte-correct
Standard Intan RHS header**, transcribed from the vendor document and cross-checked field by
field against neo's own tables. `read_intan` opens the emitted sessions, returns the four
channels at 30 kHz, reshapes `amplifier.dat` correctly and reports the declared stim step size
as the Stim stream's gain. **The reader-as-oracle test that verified SpikeGLX now covers RHS
too**, so the claim the Phase 1b plan made — and did not test — is now the thing CI enforces.
The strict xfail that pinned the gap is gone, having done its job.

> A header that parses is not the same as a header that is true, so
> `write_rhs_header` refuses to write one that is not: a reader reshapes `amplifier.dat` by the
> header's **enabled** channel count, and a declared count that differs from `n_ap_channels` —
> or an amplifier channel marked `enabled=False` — silently mis-shapes every sample instead of
> failing. It is checked in the writer rather than the recipe because `model_copy(update=...)`
> does not re-run pydantic validators.

**wl-xpreproc Phase 1c-1** — `wl_xpreproc/schema/`. DataJoint 2.3.2 plus four Elements
(lab/animal/session/event), all five git dependencies commit-pinned. Custom tables for sync,
segments, requests and paramsets. A guardrail sweep auto-discovers every schema module and
fails on a bare `longblob`; `wlxpp delete` prints a cascade and defaults to a dry run.

**wl-xpreproc Phase 1c-2** — `wl_xpreproc/ingest/`. `wlxpp ingest --root` scans a storage root
once: a session is complete when a `DONE` marker names every file with a blake3 digest, and
**quiescence is an alarm, never a trigger** — a stalled transfer and a finished one are both
quiet. Device absence never blocks ingest; transfer integrity does. `wlxpp report` writes the
daily status file. The watcher deliberately never calls `submit()`: landing the parent rows
*is* the trigger, which is what let it avoid needing a montage it cannot measure.

**wl-xpreproc Phase 1c-3** — `wl_xpreproc/responder/`. `wlxpp responder --port --root` serves
`GET /health` and `POST /jobs` behind a bearer token from `WLXPP_RESPONDER_TOKEN` and one
process-wide lock that is load-bearing for correctness, not only thread safety. Stdlib only —
no web framework. An AST guardrail over the whole package enforces §11.1, that this host never
initiates a connection. **It also ships `docs/ops/lab-host-protocol.md`**, the cross-repo
interface contract wl.works cites from eleven places and neither repository had written:
endpoints, status codes, the token, the verdict values, and the three timing constants their
Plan 10 leaves unfilled. **It is proposed, not agreed** — the token and `408` are real work on
their side.

**wl-xpreproc Phase 1c-4** — `wl_xpreproc/timebase/` and `wl_xpreproc/schema/timebase.py`. Every
system's recordings become session time: one extraction function per system (`EXTRACTORS`, whose
set equality against `SYSTEMS` is the phase's completeness claim), then shared decode, rate fit
per `(system, session)`, offset fit per `(system, segment)`, rejection, coverage and provenance.
**Decode reliability is measured rather than asserted** — the suite prints recovered-versus-emitted
per system on every run, currently 100% on clean fixtures for all five including ohdpi at its
2.5-samples-per-bit margin. This project's **first Computed tables** are declared here, and
`_computed_tables()` stops being empty.

> The generator gained as much as the pipeline did. `--profile eye` and `--profile drift` are
> new; the camera runs at 500 Hz because 200 Hz could not decode a barcode at all; SpikeGLX
> emits an NI stream; `ohdpi` has an emitter for the first time; and **clock drift is per
> system**, since applying it to the sync box too had made it cancel exactly.

---

**wl-xpreproc archival and compression** — merged 2026-08-27 (`25cd7bf`). `wl_xpreproc/archive/`.
A session compresses to a Zarr store, verifies the store reconstructs the original bytes,
publishes to the NAS, confirms the copy and stamps a sentinel. A five-condition predicate
decides when the scratch copy may be freed. **`wlxpp reclaim` previews and deletes nothing**,
deliberately: rehydration is what makes reclamation safe and it is not built. Ingest now
refuses new sessions below the scratch floor `doctor.py` already owned.

*Corrected 2026-09-26: true when written. Rehydration is now built on
`spec/rehydration`, and `wlxpp reclaim --no-dry-run --confirm <session>
--nas-root <mount>` deletes, behind a proof against the NAS copy — see this
file's own header.*

**wl-xpreproc eye: reader, calibration, gaze** — merged 2026-08-31 (`e7c8ea4`).
`wl_xpreproc/eye/`. Reads the real OpenIrisDPI format, fits a per-eye map over the
dual-Purkinje vector, exposes canonical gaze as a **computation, never a stored array**.
Records per session how the calibration was obtained — fitted, borrowed from the map in
use online during acquisition, carried forward, or refused with a stated reason.

**wl-xpreproc second-order calibration** — merged 2026-08-31 (`2b75720`), eight
tasks. Replaces the eye branch's
affine choice with a **model ladder**: second-order first, affine where the geometry
cannot constrain twelve parameters, both `calibration_source = fitted`. Twelve schema
columns named for the basis term each multiplies, plus a `calibration_model` column that
is the authority rather than a derivation. `monkeylogic` becomes `online` everywhere it is
a *role*; `eye/bhv2.py` keeps the vendor name. The protocol gains
`TaskTypeCode.CALIBRATION` and a `CALIBRATION_START`/`END` pair — both mechanisms, ruled
2026-08-31.

Three corrections it forced, each measured rather than argued:
`_conditioning` moved from bare target positions to their **mean-centred basis expansion**
(a ring of 8 constrains an affine perfectly at 1.0000 and a quadratic not at all at
0.0000; dropping the centring would have falsely refused an off-axis grid at 0.0404
against 0.1966); the **synthetic generator could not produce a session reaching the
second-order rung at all** — best quadratic conditioning 0.0739 over 40,000 window
placements — so `SessionRecipe.eye_fixations` now holds the gaze at stated raw positions,
which is what a calibration block is; and `read_ohdpi` **reports dropped-frame gaps
instead of losing the session over one**, with the refusal moved to `extract_ohdpi`, the
one caller whose sample-index-to-time map a gap actually breaks.

**This corrected five wrong assumptions Phase 1c-4 shipped**, which survived because the
fixture generator and the reader agreed with each other by construction: three wrong column
names, a timestamp unit off by 10⁶, a contiguity check requiring a zero start, and a `*.csv`
glob for `.txt` files. `find_recordings` returned nothing on every real session.
`tests/fixtures/ohdpi/OpenIris-sample.txt` is now a committed slice of a genuine recording,
and a test pins the synthetic generator's header to it. 1c-4's spec carries a new §14.


## What is next

**2026-08-31 — what is actually next, and what each needs.**

1. **Second-order calibration — MERGED 2026-08-31** (`2b75720`), all eight tasks.
   `specs/2026-08-31-second-order-calibration-design.md`,
   `plans/2026-08-31-second-order-calibration.md`, and
   `handoffs/2026-08-31-second-order-calibration-built-detection-is-next.md` for what it
   changed and what it left open. It superseded the eye spec's §3.3 affine choice:
   OpenIrisDPI's own tutorial notebook shows the P1−P4 nonlinearity is real and a
   second-order term accounts for much of it. **Sequenced before detection deliberately** —
   detection thresholds are tuned against the gaze signal, so tuning against affine gaze
   and then changing the model means validating twice. That ordering held.
2. **Saccade detection stage 1 — MERGED 2026-09-01** (`d224632`), all nine tasks.
   `specs/2026-08-31-saccade-detection-design.md` and
   `handoffs/2026-09-01-detection-substrate-built.md`. Stage 1 shipped the substrate plus
   **ONE** detector — Engbert–Kliegl, the zero-dependency baseline — the five-criterion
   validity mask, the eight-label taxonomy with five labels produced, runs-as-rows storage,
   per-eye and conjunction traces, and the report section. **No `torch` is declared**; the
   earlier "all three, with PyTorch" ruling described the whole of detection, not stage 1.

   **Measured, not estimated:** 12,767 left / 12,631 right / 10,703 conjunction = **36,101
   rows** for one session and one detector, against the reference recording itself — about
   14% under §5's extrapolation, so the runs-as-rows storage argument holds.

   **A whole-branch review found ten defects the nine per-task reviews could not see.** The
   worst was silent: nothing in production ever registered the detection paramsets, so both
   `key_source`s named zero candidates, the subsystem wrote no rows, and `run_once` reported
   no error while the report rendered an empty pipeline identically to a clean one. Every
   test registered the paramsets itself, which is exactly why it stayed invisible. Read the
   handoff's own account before trusting a per-task green in future work.

3. **Saccade detection stage 2A — MERGED 2026-09-02** (`a8fd3cb`), CI green on both
   interpreters. `handoffs/2026-09-01-consensus-and-otero-millan-built.md`. A second
   detector (Otero-Millan, reimplemented), the coarsening lattice and comparability
   rule, `event_f1` and `cohen_kappa` with their registry, the `DetectorAgreement`
   table, and the report's agreement line. Measured on the reference recording: 4,700
   events against Engbert–Kliegl's 5,972, `event_f1` 0.8012 (left) / 0.7834 (right).

   **Read the handoff before building on it.** Otero-Millan's rows are PROVISIONAL —
   no oracle-free statistic on an uncalibrated recording discriminates it, so **a
   calibrated session is the highest-value unblock for this subsystem.** And a
   validation check was WITHDRAWN rather than relaxed, because a duration-matched
   random-span control and a deliberately broken detector both scored higher than the
   correct one. The rule that follows binds the next no-oracle validation: **an
   oracle-free statistic is worthless until a null has been run against it.**

4. **Saccade detection stage 2B — the glissade decision is WITHDRAWN, not
   answered.** This item used to read "blocked on a DECISION, not on code,"
   naming four detectors that "trip `_conjunction_label`'s raise" and calling
   the decision "the cheapest item on this list." **That is now false, and
   the reversal is recorded rather than quietly edited.**
   `docs/superpowers/specs/2026-09-05-conjunction-shape-design.md` (branch
   `spec/conjunction-shape`, thirteen commits `c0838b8..7680563`, **merged to
   `main` as `76a8199`** — 1301 passed on the merged tree on 3.11, CI never
   run) ruled
   that the premise was wrong: a conjunction's label does not have to come
   from a detector, because when both eyes independently call a stretch the
   same KIND, their agreement on kind supplies the label. A binocular
   glissade now stores as `pso`, not as an assignment to a saccade or a
   fixation.

   **What actually blocked the four was a defect, not an open question.**
   `schema/detect.py::_overlapping` intersected every left run against every
   right run on time alone and never read a label — correct only while every
   detector emits one kind (true of Engbert–Kliegl and Otero-Millan, false
   for all four blocked detectors, which all emit `fixation` alongside a
   non-saccadic label, so a left `fixation` crossed with a right `saccade`
   would have survived as a binocular event). No stage-1 or stage-2A test
   could have caught it — catching it needs a detector emitting more than
   one kind, and neither stage registers one. Fixed by grouping both eyes'
   runs by kind before intersecting (`_conjunction_runs`): `saccade` and
   `microsaccade` stay one kind, labelled by `classify` exactly as before;
   every other emitted label is its own kind and labels itself; `fixation`
   is not intersected at all, being the synthesized background rather than a
   detector's finding. **Byte-identical rows for Engbert–Kliegl, Otero-Millan
   and U'n'Eye**, because each emits one kind and grouping by kind is then a
   partition into one group — today's loop, unchanged. Verified by an
   exact-tuple pin for Engbert–Kliegl alone
   (`test_engbert_kliegl_conjunction_rows_are_unchanged`), against the
   suite's SYNTHETIC stepped-session fixture, not the reference recording.
   Otero-Millan is not separately pinned; U'n'Eye is unwritten and
   unregistered, so there is nothing of its own to pin yet — the one test
   that touches the real reference recording
   (`test_the_run_count_measured_against_the_reference_recording`) is
   env-gated and skipped by default.

   **What a glissade is, since this file used the word a dozen times before
   `c3f6c5e` finally said so — still accurate and still worth reading.**
   After a saccade the eye's lens keeps moving relative to the optical axis,
   so the tracker sees a small wobble immediately after every large
   movement. Deubel & Bridgeman measured it on a dual-Purkinje tracker —
   this rig's instrument — at up to **0.5° of retinal image displacement
   from lens movement alone**, which is *half* the default 1° microsaccade
   threshold. So a detector that does not model it reports a microsaccade
   after every saccade, systematically. Nyström & Holmqvist call the same
   thing a **glissade**, find it in about half of all saccades at ~24 ms,
   and say researchers "must actively choose whether to assign the
   glissades to saccades or fixations", because current algorithms assign
   them "largely arbitrarily" and the choice moves saccade and fixation
   durations significantly. `pso` — post-saccadic oscillation — is this
   pipeline's label for it (spec §2.5).

   `docs/handoffs/2026-09-02-the-conjunction-label-decision.md` is
   **SUPERSEDED**, marked as such at its own top — none of its four candidate
   conventions was adopted. `docs/handoffs/2026-09-05-conjunction-shape-built.md`
   has the full account, including two things worth knowing before writing
   the next detector: a **pre-existing production defect found on this
   branch and deliberately NOT fixed** [**corrected 2026-09-06: this is now
   false, not merely stale — see the dated block below. The defect WAS
   fixed, on `main`, before this branch's own first commit.**] —
   `register_default_paramsets` hardcodes a two-entry `defaults` dict and
   raises `KeyError` inside a dict comprehension over `DETECTORS`, uncaught,
   in `daemon.run_once()`, the moment a third detector is registered without
   also extending that dict, aborting the ENTIRE daemon pass rather than
   just that registration — and the **open question that matters most**:
   how often the two eyes disagree on KIND (one calls a stretch `saccade`,
   the other `pso`) is unmeasured and unmeasurable until a pso-capable
   detector exists [**corrected 2026-09-06: also now false as stated — a
   pso-capable detector exists and is registered (below), so this is
   measurable, though STILL unmeasured**], so §1's agreement requirement
   rests on reasoning rather than a number. Nyström–Holmqvist — the
   simplest of the four — is what measures it, and that measurement should
   be the first thing stage 2B does.

   **Task 8's own report claimed both corrections above were made in
   place; only the registry-count one below actually was — this paragraph's
   own two claims sat uncorrected until this note.** Recorded here, rather
   than silently rewritten, per this file's own convention: a reader who
   stops at this paragraph — this file's own recurring failure mode, named
   in its header — must not be left believing either defect is still true.

   **U'n'Eye's obstacles are unchanged by any of this** — it declares
   `{saccade}`, a subset of the amplitude-derived vocabulary, so it never
   depended on the glissade question either way. Its obstacles remain
   **PyTorch declared properly** — `where: serv`, following `kilosort`'s
   precedent, since a CNN detector belongs on the preprocessing server and
   not a rig — plus vendoring and a GPU. **`registry.py::DETECTORS`
   registers THREE today** — Engbert-Kliegl, Otero-Millan,
   Nystrom-Holmqvist — corrected 2026-09-06 from "only Engbert-Kliegl and
   Otero-Millan" above, which this section said before Nystrom-Holmqvist
   existed. The other four (NSLR, REMoDNaV, Bayesian microsaccade
   detection, U'n'Eye) are specified (design spec §3.1) but unwritten.
   Five of the seven declared vocabularies take the degenerate
   saccadic-slice branch — only Engbert-Kliegl and Otero-Millan declare
   both sides of the amplitude cut and reach `classify`; Nystrom-Holmqvist
   is now one of the five degenerate ones for real, not hypothetically.

   *Corrected 2026-09-26: true when written. REMoDNaV is now the fourth
   registered detector, on `spec/remodnav`, and a second degenerate one for
   real — see "Start here" item 2.*

   Also stage 2B, unchanged by any of the above: the N-way `blended_agreement`,
   saccade vigor and the main-sequence fits (which need an amplitude floor
   AND a duration ceiling — 18–20% of accepted events sit below the floor
   they were accepted by), `pursuit`/`drift` as PRODUCED labels (`pso` now
   IS produced, by Nystrom-Holmqvist — see below), and wl-expcontroller's
   online detector as an eighth registry entry.

   **2026-09-06 — Nystrom-Holmqvist is written, tested and registered. NOT
   merged.** Branch `spec/nystrom-holmqvist`, eleven commits
   `6e952f6..a78dcf0` past its own plan commit (thirteen from where the
   branch actually forks `main` at `19daf07`, spec and plan commits
   included), reviewed per-task throughout but not yet whole-branch
   reviewed, not pushed (`docs/handoffs/2026-09-05-nystrom-holmqvist-built.md`
   has the full account; design spec
   `docs/superpowers/specs/2026-09-05-nystrom-holmqvist-design.md` is the
   binding authority). It is the **third registered detector**, and the
   **first ever to emit `pso` and `fixation`** — declared vocabulary
   `{saccade, pso, fixation}`, saccadic slice `{saccade}` alone, so its
   conjunction runs take the degenerate branch above. Along the way the
   shared `DetectFn`/`Detector.detect` contract gained a positional
   `fs_hz` (between `available` and `params`), because Nystrom-Holmqvist
   specifies its durations in milliseconds rather than samples.

   **Two claims made about stage 2B before this detector existed are now
   corrected, not silently edited.** The "PRE-EXISTING production defect
   ... deliberately not fixed" named above — `register_default_paramsets`
   hardcoding a two-entry `defaults` dict and raising `KeyError` on a
   third detector — **is fixed**, on `main`, before this branch's own
   first commit: `fix/detector-carries-its-defaults` (merged `19daf07`)
   made `Detector` carry its own required `defaults` field, and
   Nystrom-Holmqvist registered without incident. And the open question
   called "unmeasured and unmeasurable until a pso-capable detector
   exists" is now **MEASURED — 2026-09-12**, and this sentence read "still
   unmeasured" until that day. Kind disagreement is **0.1112**
   (left→right) and **0.1286** (right→left), against a duration- and
   kind-matched random control's **0.376–0.470** across seeds 0–19: the two
   eyes agree about three and a half times better than chance, so the
   statistic measures binocularity rather than the vocabulary's kind mix,
   and the check discriminates and is RETAINED. **The binocular agreement
   requirement drops 18.6% of the left eye's detected events and 21.5% of
   the right's** — conjunction-shape spec §6's "conservative or costly"
   framing answered at about a fifth. Unexpected, and worth carrying: in
   both directions the eyes more often detect an event and **name it
   differently** (721, 855 runs) than one eye **misses it entirely** (595,
   733). Which kind pairs disagree — almost certainly `saccade` against
   `pso`, the two eyes placing a glissade boundary differently — is not
   measured and is the obvious next question. Full account in
   `docs/superpowers/specs/2026-09-05-conjunction-shape-design.md` §6,
   amended in place, and in
   `docs/handoffs/2026-09-12-the-reference-checks-ran-and-the-eyes-agree.md`.
   It ran against the **PER-EYE traces, never the
   conjunction** — when the eyes disagree on kind, no
   intersection covers those samples, so `_insert_trace`'s fill paints
   them `fixation`, indistinguishable from genuine binocular fixation, and
   a query against the conjunction's own `pso` fraction would silently
   report zero rather than "unmeasured" (design spec section 6).

   **The null result, this branch's strongest evidence.** Following the
   rule the Otero-Millan round left behind — an oracle-free statistic is
   worthless until a null has been run against it — the glissade-rate
   statistic's null was built and run BEFORE the check itself: a
   duration-matched random-span control (500 fake saccades, 500 fake
   glissades, placed uniformly at random over 500,000 samples) scores
   **0.016 at the test's own pinned seed (7), 0.008–0.030 measured
   directly across seeds 0–19** — far under the check's 0.10 ceiling and
   nowhere near the paper's 47.8%. Mutating the check to drop its
   `tau_samples` adjacency window (counting any later glissade anywhere in
   the recording, rather than one within the paper's own window) raises
   the same control to **0.998**, confirming the check would also catch a
   version of itself that stopped discriminating. The check **discriminates
   and is RETAINED** — the opposite outcome from the Otero-Millan round,
   where a random control and a deliberately broken detector both scored
   HIGHER than the correct detector and the check was withdrawn as
   invalid.

   **MEASURED 2026-09-12. This paragraph said "have never been run" until
   that day, and every clause of it is now false** — recorded rather than
   silently edited, per this file's own convention. The recording was on
   this machine the whole time, at
   `~/Downloads/Tutorial/OpenIris-2024Jul31-114628/`. All three checks run
   and all three pass:

   | check | measured | paper |
   |---|---|---|
   | glissade rate | 0.399 left / 0.416 right | 0.478 reading, 0.591 scene |
   | glissade duration | 18.4 ± 10.8 ms / 19.5 ± 10.5 ms | 22.2 ± 9.8 ms reading |
   | REMoDNaV saccade count | 571 vs 574 (L), 570 vs 565 (R) | — (oracle, 2× tolerance) |

   **Spec section 9 item 1 is answered: the velocity estimator does NOT
   smooth glissades away.** That was the predicted failure mode of using the
   shared five-point differentiator in place of the paper's Savitzky-Golay,
   and the rate came back at 0.4, not at zero. Both the rate and the
   duration do land BELOW the paper in the same direction, which one
   mechanism explains — mild truncation of every glissade by that smoother,
   lowering the mean and pushing the shortest below the minimum-duration
   criterion — but both sit inside the paper's own sd, and this tutorial
   recording's task is neither reading nor scene perception, so it is not
   necessarily an artefact.

   **REMoDNaV is installed and the oracle check has executed.** This file
   and `wl.yaml` both said it could not be: "this project's `.venv` has no
   `pip` installed at all, so `remodnav` cannot be installed into it". That
   is wrong — `uv pip install --python .venv/bin/python 'remodnav>=1.1'`
   installs into a venv with no `pip`, and `uv` is on this machine. Five
   packages added (`remodnav`, `statsmodels`, `formulaic`, `patsy`,
   `interface-meta`), nothing upgraded or downgraded. Its two `numpy.core`
   DeprecationWarnings, from remodnav's own source, are the suite's only
   warnings when the recording is present.

   *What the original paragraph said, kept because the reasoning is still
   right even though the status was wrong: spec section 9 items 1 and 3
   (whether the shared Engbert–Kliegl-style velocity estimator preserves
   glissades at all, and whether 47.8% really is the union of both
   glissade criteria per spec section 3) were both open because the checks
   had not run. Item 1 is now answered above; item 3 — whether 47.8% is the
   union of both criteria — is NOT, and is untouched by this measurement.* Separately, the REMoDNaV oracle comparison is unverified even
   as CODE: its API (`remodnav.EyegazeClassifier`, `.preproc()`,
   `.__call__()`) was read from a DOWNLOADED remodnav wheel's own source --
   corrected from an earlier draft that said "the installed PyPI package":
   remodnav is not installed anywhere, in this project's `.venv` or in any
   other environment this branch has touched (below) -- rather than
   recalled, and the test is written against it correctly, but it has
   never executed — this project's `.venv` has no `pip` installed at all,
   so `remodnav` cannot be installed into it regardless of the recording's
   availability.

   **Registering a third detector broke 19 pre-existing tests** that
   hardcoded "exactly 2 detectors / 1 pair"
   (`tests/schema/test_consensus_populate.py`, 8 failed;
   `tests/cli/test_detect_report.py`, 1 failed;
   `tests/cli/test_consensus_report.py`, 10 errored — corrected from an
   earlier draft's `9/1/9`, recounted by checking out the pre-fix commit
   and re-running: pytest's own `9 failed, 15 passed, 10 errors`, matching
   commit `3d1c1ab`) — fixed by deriving counts from the registry
   (`len(DETECTORS)`, its triangular pair count) rather than hardcoding a
   new literal, precisely so a fourth detector does not break them again.
   One of those fixes is itself a standing caution:
   `tests/cli/test_consensus_report.py`'s own isolation strategy relies on
   picking a vocabulary string "no REGISTERED pair can produce"
   (its own module docstring) — Nystrom-Holmqvist's real vocabulary
   collided with the constant chosen for that role by a prior detector
   that didn't yet exist, and today's fix (a different constant,
   `drift,fixation`) is documented inline but the strategy itself was not
   re-architected. A fourth detector may collide with it again.

   **Full local suite at `a78dcf0`: 1333 passed, 8 skipped, 1 deselected, 1
   xfailed, zero warnings**, Python 3.11, `.venv/bin/python -m pytest -q`
   from the repo root with `__pycache__` cleared. **At `84247d1`, the
   whole-branch review's own fix wave (this section's header): 1341
   passed**, same other counts, zero warnings — eight new tests, none
   removed. CI has not run for any of it.

   **2026-09-19 — stage 2B's measurement half is finished, and it moved the
   conclusion.** Two rounds landed on top of the merged detector. The first
   (`1dc1676`, merged, CI green) ran the three reference-gated checks and
   measured that the two eyes disagree on kind 11–13% of the time, costing
   about a fifth of each eye's detected events. **The second
   (`measure/which-kinds-disagree`, this branch) asked which kinds, and the
   aggregate turned out to be hiding the finding**: the disagreements are
   `pso` against `saccadic` in essentially every case, almost entirely in
   one direction, and the cost is **53.6–56.8% of every detected glissade
   against 4.6–6.9% of saccades** (both corrected upward 2026-09-19 from
   35–39% and 0.2–0.4%, which omitted the `alone` bucket). §1's agreement
   rule is not a uniform tax;
   it falls almost entirely on the one kind the conjunction-shape spec exists
   to store. Spec §6 and
   `handoffs/2026-09-19-which-kinds-disagree.md` carry the numbers and the
   mechanism hypothesis — **read those rather than trusting numbers recalled
   here.** The next measurement is named there: the saccade-offset
   difference between the eyes over those events, which settles whether
   boundary placement is the cause.
5. **Gap-aware barcode extraction — BUILT AND MERGED 2026-09-19 as `f5fb642`.**
   24 commits `d30cbc6..5a80156`, the spec commit `66e9cf2` first.
   `specs/2026-09-19-gap-aware-barcode-extraction-design.md`,
   `plans/2026-09-19-gap-aware-barcode-extraction.md` and
   `handoffs/2026-09-19-gap-aware-barcode-extraction-built.md`. The problem this item
   described is unchanged and was correctly stated: `extract_ohdpi` raised on any dropped
   frame, so a recording with one gap got no `SystemTimebase` row, no `core.Segment` and
   therefore no eye pipeline at all — and left no `RejectedSegment` row either, existing
   only as a line in `run_once`'s error list. The refusal's REASONING was also correct and
   is kept: a frame index IS a time on that line, so every barcode edge after a gap would
   be early by the dropped frames' duration.

   **What is superseded is the remedy.** This item read *"The fix is to decode each
   contiguous run as its own segment"* from 2026-09-01 until this update. It is not, and
   the 2026-09-01 ruling was reasonable rather than wrong: it was made before anyone had
   noticed that an OpenIrisDPI file carries its own frame-number column, so the only
   apparent way to keep index arithmetic honest was to stop indexing across the gap. The
   file states exactly which frames are absent and where, so the index is now CORRECTED
   rather than the recording DIVIDED — one `np.repeat` of hold-previous fill, no schema
   restructuring — and only the barcode words a gap actually falls inside are discarded.
   Splitting would additionally have needed a `RejectedSegment` keyed on more than
   `file_path`, a per-run rather than pooled rate fit, and several `Segment` rows where
   there is one today — **and would still have needed the word-level exclusion anyway.**
   Design spec §0 carries the full reasoning; it is written there rather than as an edit
   because what changed is a fact about the file format, not a change of mind.

   **Validity criterion 4 — the frame-gap window, dead code in production until now —
   fires end to end on this branch**, which was the point. Note what has NOT changed: the
   reference recording still has zero gaps across 1,177,799 rows, so real data has still
   never exercised any of this. See the header — that recording carries no decodable
   barcode at all, which is a larger problem than this item. Detection spec §2 carries the
   full chain.
6. **Rehydration** — BUILT 2026-09-26 on `spec/rehydration`; see this file's
   header. Spec `2026-09-26-rehydration-design.md`, plan
   `plans/2026-09-26-rehydration.md`.
7. **The eye subsystem's two open decisions are both settled.** The calibration-block
   marker (2026-08-31): both a reserved `TaskTypeCode` and a `CALIBRATION_START`/`END`
   pair, Task 4 of the second-order plan. And where an experiment-controller log sits
   (2026-08-31, `ac7ead2`): `<session>/expcontroller/`, named for the ROLE so MonkeyLogic's
   `.bhv2` and `wl-expcontroller`'s own format share one path, and deliberately not a
   `SYSTEMS` entry — see `contracts/paths.py::EXPCONTROLLER_DIRNAME`. *Renamed `xcon/`
   (`XCON_DIRNAME`) on 2026-09-28, the requester's decision when wl-expcontroller became
   wl-xcon; true when written.* **What remains is
   yours to emit, not to decide**: §4's `TARGET_POSITION` encoding from the task, which the
   eye spec specifies exactly.

**Everything in Phase 2b proper still needs the compute machine.** The subsystems merged
this week were chosen precisely because they needed no GPU and no container. Stage 2B's
four glissade-freed detectors were Nyström–Holmqvist, NSLR, REMoDNaV, Bayesian
microsaccade detection (item 4 above); Nyström–Holmqvist is now written, tested and
registered (2026-09-06, on an unmerged branch), and NSLR, REMoDNaV and BMD are the
remaining ones of that kind, each still simply unwritten. U'n'Eye is the first piece of
this project that genuinely wants the GPU. Gap-aware extraction and rehydration are both
hardware-free; the first of those is now built (item 5 above, unmerged), which leaves
rehydration as the only hardware-free piece outstanding.

*Corrected 2026-09-26: true when written. Rehydration is now built too, on
`spec/rehydration` — see this file's own header and item 6 above.*

*Corrected 2026-09-26 again: REMoDNaV is built too, on `spec/remodnav`, which
leaves NSLR and BMD — see "Start here" item 2.*

*Corrected 2026-09-27: NSLR is built too, on `spec/nslr`, which leaves
Bayesian microsaccade detection as the only remaining hardware-free detector
— see "Start here" item 2.*

**Phase 2a is merged** (`056ee57`, follow-ups `068c8b0`), so item 1 as this section stood on
2026-08-22 — *"resolve `element-array-ephys` #230 here"* — is **closed, and not the way the brief
expected.** The dependency was **declined** rather than patched: its `Clustering` key cannot carry
`activation_id`, which §5.2 requires, so fixing all fourteen blobs would still have left the branch
unusable. The ephys tables are custom. See
`specs/2026-08-22-phase-2a-ephys-schema-design.md` §2.

1. **Phase 1c-5 — event decoding. It RAN** (built 2026-08-23 on `phase-1c5-events`). This entry
   read *"It runs NEXT"*, decided the same day for a hardware reason as much as a dependency one:
   Phase 2b's first two pieces both need the compute machine, which had not arrived, and 1c-5
   needed none. That ordering held. See item 3 below for what it did — **item 3, not the item 2
   this entry used to point at**, which is Phase 2b — and
   `specs/2026-08-23-phase-2b-decomposition-design.md` §8 item 2 for the argument that put it
   first.
2. **Phase 2b — the ephys branch proper.** Decomposed 2026-08-23 into a spike and eight pieces:
   `specs/2026-08-23-phase-2b-decomposition-design.md`. Two of its rulings are worth knowing before
   reading it: **containers come first**, before any processing stage (§6.6.1's setup cost is
   explicitly one to pay in October); and the **P6000 benchmark is a spike that runs first**, not a
   Phase 2 deliverable that runs last, because its whole purpose is producing a number that
   justifies a card in a budget request.

   **2026-08-26: 2b-2 is designed, and its front half is built.**
   `specs/2026-08-26-phase-2b2-reader-and-chain-design.md` designs the reader seam and the
   reordered preprocessing chain; its own §1 records why the design grew a front half: the
   synthetic generator had no spatial structure at all, so none of Phase 2b's questions were
   measurable against it. Correcting that fixture is now built
   — the generator plants unit identity, multi-channel spike footprints with a real amplitude-decay
   bias, spatially correlated noise, and an LF band. **`wl_xpreproc/ephys/` is no longer only
   `geometry.py`** — `sorter_geometry.py` now sits beside it, deriving Kilosort's
   `dminx`/`max_channel_distance` from the probe rather than accepting its 32 µm default. The
   decomposition's §0.1 claim that *"no signal reading exists yet"* **still holds**: neither module
   reads a sample of signal, and a reader should not infer otherwise from a second file appearing in
   that directory. **The back half — the reader seam itself, the chain, the Kilosort seam and the
   paramset work (design spec §4, §5, §6, §8) — is unbuilt and waits on 2b-1**, same as the rest of
   Phase 2b.
3. **What 1c-5 is — and it is built.** It decodes the 16-bit event stream, builds the canonical
   trial list, fills per-trial coverage, and **resolves the data-quality tier**.

   **This entry used to describe a wait. Every clause of that wait is now false**, and the
   reversal is recorded rather than quietly edited. It read: *"`TimingProvenance.tier` holds
   `'pending'` for every session, and `pending_inputs` names the three things it waits for —
   `event_code_agreement`, `trial_count_agreement`, `camera_trigger_count`. Tiers A/B/C are
   unreachable until they exist."* The tier now resolves to **A, B, C or D on every session**;
   `'pending'` is **retired from the enum** rather than merely left unwritten, because a stored
   value no code path can produce is worse than no value at all. `pending_inputs` is `''` on every
   row. All three inputs are measured in `TimingProvenance.make()` — the Pi's word stream against
   the NI's, trial counts decoded from the codes against the task file, and the behaviour-camera
   sidecar — so A/B/C are reachable, and each input is stored in its own column so §4.7's
   *"derived, not asserted"* holds on the row itself.

   **The same entry also put the measured block boundary in the wrong table, and that clause was
   wrong before this phase rather than made wrong by it.** It read *"in its own Computed table"*.
   There is no such table: `schema/events.py` declares none at all — it is a module of functions —
   and `populate_session` inserts the measured boundary into element-event's
   `pipeline.trial.Block`, cross-validated against wl.works' asserted `core.Block`, where a
   disagreement is its own tier-D condition. Spec §5's adoption table assigns *"Events, trials,
   blocks"* to `element-event`; the entry contradicted it.

   > **This entry used to say nothing downstream was blocked by it. That is now false**, and the
   > reversal is recorded rather than quietly edited. Phase 2b's §6.8 characterization registry
   > keys on block type (`rf_map`, `resting_dark`, `passive_flash`, *"any task with in-RF stimulus
   > events"*), and §6.9's chain runs `RF estimation → in-RF trial selection → task-evoked CSD →
   > laminar depth`. Both need the canonical trial list and decoded event codes. **1c-5 is a
   > prerequisite for 2b-7 and 2b-8** — see the decomposition's §4. It still does **not** block
   > 2b-0 through 2b-6, so it may be built in parallel with them.

   *Transcription fix, 2026-08-23, not a change of position: the last sentence of the blockquote
   above had lost its "not" and so read "It still blocks 2b-0 through 2b-6, so it may be built in
   parallel with them", which contradicts itself — a phase that blocks those pieces cannot be built
   alongside them. Restored against the decomposition's §4, which reads "1c-5 does not block 2b-0
   through 2b-6." Corrected in place rather than recorded-and-left, because nothing was ever
   believed here that the correction reverses.*

   > **Satisfied 2026-08-23**, by the phase above being built. The blockquote is kept rather than
   > deleted because the dependency it records is *why* 1c-5 ran first; nothing downstream waits on
   > it now — 2b-7 and 2b-8 have their canonical trial list and decoded event codes.
4. **Phase 3 onward** — see spec §12. Phase 2's window is Oct–Nov 2026; Phase 1's was Sep–Oct and
   finished 2026-08-22, about six weeks early.

**Phase 1c-5 is merged to `main`** (2026-08-23, `5d81ef8..03db020`, 38 commits, 765 tests). With it
done, **every remaining piece of Phase 2b is blocked on the compute machine** — 2b-0 needs the
P6000 and 2b-1 needs x86_64 with SELinux and GPU passthrough, and §5 forces 2b-1 before everything
else. 1c-5 was the piece chosen to be productive while the box was in transit, so that gap is open
again. What is still unblocked, and why, is in
`handoffs/2026-08-23-next-session-phase-2b-is-hardware-blocked.md`.

**The NI cards are ordered** (2026-08-23), closing the item that stood here as the longest-lead
purchase on §12's list. **The compute machine is bought or on order** as of the same date, which is
what makes the P6000 spike runnable — it gates nothing else in Phase 2b.

---

## Decisions that are settled and should not be relitigated

Each of these was argued and is recorded with its reasoning in the spec. Reopening one is a
defensible call, but it is a reversal rather than a gap.

- **Sync box: Raspberry Pi 5 with RP1 PIO, running Raspberry Pi OS.** The distribution is
  part of the constraint — mainline RP1 support lags and PIO is the piece this design
  depends on entirely. §4.3.
- **Server: Fedora.** Independent of the above; they are different machines. §4.3.
- **One container per stage**, built at deploy and never per run; the image digest is the
  provenance identity. §6.6.1.
- **Canonical NWB is per `(session, recording montage)`**, not per session. §8.3.
- **All continuous data at 500 Hz**; anything whose value is its *timing* is stored as event
  times instead. §8.1.1.
- **16-bit event codes** to the sync box and NI, **strobe only** to Intan RHS. §4.2.
- **Transport is pull-only.** wl.works opens every connection; everything this machine needs
  from the ELN arrives in the request payload. §11. **As of 1c-3 this is enforced by a test over
  the whole package, not just intended** — and it is a tripwire against a convenient callback
  added months from now, not a sandbox. Its documented limits are in the guardrail's own
  docstring.
- **The responder is stdlib-only.** No web framework, no new runtime dependency — the whole
  HTTP surface is `http.server` plus `hmac`. Argued in the 1c-3 design spec.
- **The barcode reaches SpikeGLX on an NI digital line, not the imec SY channel**, leaving the
  imec SMA free. §4.5, and it is why §12 orders a card with 32 hardware-timed Port 0 lines. The
  1a fixture contradicted this until 1c-4; the fixture was corrected, not the spec.
- **Every device's clock drifts against session time; the sync box's does not**, because session
  time *is* its timeline. §4.5. `SessionRecipe.system_drift_ppm` is per system for that reason.
- **Rate is read from each recording's own metadata, never from a constant** — `.nidq.meta`,
  `info.rhs`, the ohdpi file's own timestamps, the sidecar's `frame_rate_hz`. Every fixture in
  the repo samples at 30 kHz or 500 Hz, so a hardcoded rate is indistinguishable from a read one
  unless a test supplies a rate that is neither. Each of the four has such a test.

---

## Traps that cost real time, recorded so they are paid for once

- **A red `main` on a DOCS-ONLY commit is probably the MySQL testcontainer, not
  your change.** Found 2026-09-19, and it cost a full diagnosis pass before the
  cause was visible. `dee5073` touched `docs/` and `wl.yaml` and nothing else;
  its 3.13 job failed with ~40 tests in `ERROR at setup`, spread across
  `tests/responder/`, `tests/ingest/` and `tests/schema/` — which looks exactly
  like a real breakage in an unrelated subsystem. It is not. The real message
  is buried in the ERRORS section, ~1,900 lines into the log:

      TimeoutError: Container did not emit logs containing
      '.*: ready for connections.*' within 120.000 seconds.

  `tests/conftest.py::dj_conn` starts a `MySqlContainer("mysql:8.0")` at SESSION
  scope, so when it times out **every database-backed test in the run ERRORs at
  setup at once**, and the failure surface has nothing to do with the cause.
  The container had started and was still initialising 70 seconds in when the
  120-second budget expired. Re-running the job was green on both interpreters
  with no change.

  **What makes it hard to see, and how to skip the whole pass next time.**
  `gh run view --job <id> --log` TRUNCATES for a run this size, and the ERRORS
  section sits past the truncation point — the filtered views show only the
  cascade. `gh api repos/<owner>/<repo>/actions/jobs/<id>/logs` returns the
  whole thing; grep it for `ERROR at setup` or `TimeoutError`. Before assuming
  a code cause, check two things that took two commands and settled it here:
  `git diff --name-only <last-green> <red>` (docs-only means it is not your
  change), and diff the `Successfully installed ...` lines of the two jobs
  (identical dependency sets means it is not a dependency float either — the
  trap above).

  **Not fixed, and worth deciding on.** Two things make this recurrent rather
  than unlucky: the image tag `mysql:8.0` FLOATS (it resolved to 8.0.46 here),
  so a cold pull of a new patch image lands inside the same 120-second budget
  as a warm start; and that budget is testcontainers' default, never chosen for
  this suite. Raising the timeout, pinning the image by digest, or both would
  close it. Left as a decision rather than a unilateral change to shared test
  infrastructure.

- **A patch release of a pinned-by-range dependency can turn `main` red while every
  local run stays green, and the axis is the VERSION, not the interpreter.** Found
  2026-09-13. `pyproject.toml` says `datajoint>=2.3,<3`; the development venv had been
  resolved at **2.3.2** months earlier and never re-resolved, while CI resolves fresh on
  every run and got **2.3.3**. 2.3.3 changed a behaviour this repository pins on purpose —
  a bare `longblob` now raises `DataJointError` on an ndarray instead of silently
  corrupting it — so `tests/schema/test_harness.py` failed on both 3.11 and 3.13, in a
  test with no connection to the work being merged. 1,344 of 1,345 passed.
  - **This is the same shape as the 3.13 breakages recorded below**, and it is worth
    seeing as one family rather than two incidents: the local environment is ONE
    resolution of the constraints, CI is another, and anything the range admits is
    untested here until CI says otherwise. A green local run is evidence about the
    versions you happen to have.
  - **The test did its job, and that is the part worth copying.** Its docstring said: *"If
    a future DataJoint makes bare longblob safe again, this test fails and the rule can be
    revisited deliberately rather than by assumption."* It failed, and the rule was
    revisited rather than the test deleted or the version pinned. `<blob>` stands; its
    justification moved from "corrupts your data" to "refuses it at insert time, on a real
    session, after the pipeline has already done the work", and
    `test_guardrails.py::test_no_table_declares_a_bare_longblob` — which catches it at
    DECLARATION, earlier than 2.3.3's own error — is therefore worth strictly more after
    the bump, not less. `ea08678`.
  - **The rewritten pin was verified to discriminate in both directions**, not assumed: it
    passes on 2.3.3 and FAILS on 2.3.2, so a future revert trips it exactly as the original
    intended.
  - To re-resolve the local venv against what CI will actually install:
    `uv pip install --python .venv/bin/python --upgrade datajoint`. Doing it before a merge
    is cheaper than doing it after a red `main`.

- **A double quote on a definition's FIRST comment line breaks table declaration.**
  DataJoint emits only that first `#` line as the table's SQL `COMMENT`, wrapped in
  **unescaped double quotes**, and drops every later comment line
  (`declare.py`: `table_comment = definition.pop(0)[1:].strip()`). So a `"` there closes
  the string early — `COMMENT "… -- not "the configuration of a"` → 42000, *syntax error
  near 'the configuration of a"'*. Later comment lines are harmless, which is exactly why
  `core.RejectedSegment` and `request.Activation` carry double quotes and declare fine.
  **Found the hard way in Phase 2a**, where the reviewer's first instinct — "those two
  tables prove the diagnosis is wrong" — was itself wrong, and only reverting the
  character reproduced it. Two consequences beyond the trap: the `Key: (...)` line usually
  **never reaches the database at all**, and `test_every_table_documents_its_key_in_schema`
  only asserts `startswith("#")` — so that convention is enforced by neither the test nor
  the DDL, only by review.
- **The hand-listed-module shape bit a THIRD time, in a file no plan mentioned.**
  `ingest` (1c-2) and `timebase` (1c-4) are recorded below. Phase 2a added `ephys` as a
  **seventh** schema module and missed `wl_xpreproc/daemon.py`'s `_PROJECT_SCHEMA_MODULES`
  tuple — a list the phase spec never named, while that same spec claimed vendoring
  "retires that risk". **What saved it was the guard written after the second bite**:
  `test_every_schema_module_is_swept_for_job_tables` compares the hand-list against
  `pkgutil` discovery, and `daemon.py`'s own comment predicted the rescue verbatim — *"a
  seventh module fails the suite rather than being silently skipped."* The lesson is not
  "remember the list" — that has now failed three times. It is that **every hand-written
  list of modules needs a discovering test beside it**, and that a claim of "this shape is
  retired" must name the files it was checked against.

- **An upstream Element can be right about types and wrong about keys, and the key is the one
  that cannot be shimmed.** `element-array-ephys` was kept out for its 14 bare `longblob`s
  (below), and that was the whole recorded reason for eight months. The decisive defect was
  elsewhere: its `Clustering` is keyed `(subject, session_datetime, insertion_number,
  paramset_idx)`, with `EphysRecording` one row per (session, insertion) and **nowhere to put
  `activation_id`** — which §5.2 requires and states in bold. Two derivative activations over
  different block sets would have collided on one primary key. **A blob defect is a definition
  change; a key defect is a rewrite**, and the project spent eight months tracking the cheaper
  one. **When evaluating an upstream schema, diff the primary keys before the column types.**
  §5.1.1, and `specs/2026-08-22-phase-2a-ephys-schema-design.md` §2.3.
- **A dependency's own `install_requires` can re-import a moving git ref you already closed.**
  `pyproject.toml`'s five pins were converted from branches to commit SHAs on 2026-08-14 for
  exactly this reason. Adding `element-array-ephys` would have brought **four unpinned git refs
  back transitively** — `spikeinterface`, `element-interface`, `neo`, `probeinterface` — and,
  worse, **silently satisfied this repo's own pinned `spikeinterface>=0.101` with SpikeInterface
  `main`**, replacing the format oracle that `tests/synth/` validates both emitters against, with
  no error. Measured with `uv pip compile`: +104 packages onto 66. **A pin you control says
  nothing about what your dependencies pin**; resolve the lock, do not read the pin list.

- **A bare `longblob` silently destroys array data under DataJoint 2.x.** 2.x declares it as a
  raw binary column rather than a DataJoint blob, so a numpy array is stored as its *string
  repr* — with the middle elided by numpy above ~1000 elements — and **nothing raises on insert
  or on fetch**. Measured: a 384 × 82 float32 waveform set, 31,488 values, became 488 bytes and
  is unrecoverable. Declare **`<blob>`** instead. The fix is definition-only and needs no table
  migration **only while no row has yet been written under 2.x** — so it must cover this repo's
  own custom tables, not just the Elements', and it must land before January. §5.1.1.
- **PyTorch must come from the `cu126` index.** cu128 dropped Pascal at 2.7, and PyPI's
  default moved to CUDA 13 at 2.11 — so a plain `pip install torch` silently yields a build
  that cannot run on the P6000. §6.6.
- **Intan numbers bits from 1.** "Bit 16 (the MSB)" is bit 15 zero-based; reading the
  document literally keys the artifact blanking mask to charge recovery instead of amplifier
  settle, silently. §6.3.
- **MonkeyLogic's strobe `T1` is the pulse, not a setup interval before it**, and the latch
  is `T1`'s far edge. §4.2 originally specified "data stable ≥0.5 ms before and after a ≥1 ms
  strobe," which is a shape ML does not implement, so the requirement could not be
  transcribed into the software that emits it. Same class as the Intan trap: right about the
  intent, wrong about the mechanism. §4.2.1.
- **`eventmarker()` blocks the task loop for `T1 + T2`.** Not jitter — a hard stall, on a
  1 kHz software-timed system, and §4.2's "jitter is measured rather than inherited" does not
  cover it. A multi-word trial start costs ≈2.25 ms and must stay out of timing-critical
  epochs. §4.2.1.
- **`requires-python <3.12` was invented** and propagated by being cited rather than
  re-derived. There is no Python constraint from Pascal. §6.6.
- **Barcode alignment is 2.0 s / 3.0 s, not 2.2 s.** The decoder requires a preceding idle,
  which adds one inter-frame interval to every bound. §4.1. **This one bit a second time**, in
  Phase 1b: the plan set the RHS pre-roll to 0.35 s, under `IDLE_MIN_US` of 0.4 s, so the
  first barcode silently failed to decode (11 of 12 recovered). **Any emitter's pre-roll must
  exceed 400 ms.** When a rule has cost you twice, suspect the next new emitter too.
- **A strobe as wide as the word spacing is not a strobe.** Phase 1b wrote a 1 ms pulse at
  1 ms `CODE_WORD_SPACING_S`, so consecutive strobes were *contiguous* — they merged into one
  long high with no falling edge between, and 31 code words rendered as 5 countable edges.
  The tier-B "independent strobe witness" (§4.7) silently stopped witnessing. **The pulse must
  be strictly narrower than the spacing**; it is now 500 µs, matching §4.2.1's `T1`.
- **§4.2's old strobe requirement was arithmetically impossible**, and nothing caught it for
  months because no code rendered a strobe. It demanded ≥1 ms strobe plus 0.5 ms each side —
  2 ms per word — while Phase 1a spaced words 1 ms apart. Two independent investigations, one
  from the emitter (MonkeyLogic, §4.2.1) and one from the receiver (the RHS fixture), landed
  on the same 500 µs. **A spec number no code has executed yet is a hypothesis.**
- **A dependency that imports is not a dependency that works, and the first error hides the
  rest.** Probing the Elements on DataJoint 2.x, the first failure (`dj.schema` removed) masked
  everything behind it, and a one-line shim made all seven modules import — which looked like
  the answer and was not. Behind it sat a dropped attribute type, then generated-SQL failures,
  then the silent blob corruption above, which **activation tests cannot see at all** because
  the tables declare perfectly and only lose data once written to. **Peel every layer before
  concluding, and for a data store, test a round-trip rather than a declaration.**
- **A plan can assert a capability that none of its tasks tests.** Phase 1b's plan justified
  its whole file layout on "SpikeInterface reads them" and specified no test for it; the
  emitted fixtures cannot in fact be opened by `read_intan`. Every task passed its own review,
  because the claim lived in the Architecture paragraph and in no task's diff. **When a plan
  argues from a capability, check that some task actually exercises it.**
- **"Well under 1 ppm" is a claim about a session, and a 15 s fixture cannot hold it.** §4.5 says
  a full session fits rate to well under 1 ppm, and Phase 1c-4's plan turned that into a flat
  `abs=1.0` assertion on a short fixture. It is not achievable there and never was: a sampled edge
  is known only to within one sample period, so a slope across a span `T` cannot beat
  **one sample period / T** — 2.4 ppm at 30 kHz over 14 s, and **143 ppm at 500 Hz**. Measured: at
  a realistic 47 ppm the ohdpi fixture fitted **0.000 ppm with a zero residual**, because every
  barcode landed in the frame it would have occupied with no drift at all; and RHS missed its
  planted drift by exactly one 30 kHz sample per second, which is a staircase rather than noise
  and so does not average down with barcode count. Tolerances are now derived from
  `sample_period / span` per system, and the two camera fixtures carry deliberately unrealistic
  drift magnitudes — the honest alternative to a camera test that cannot fail. **A tolerance
  copied from a spec sentence is the same hypothesis as a timing number no code has executed.**
- **Drift applied to the reference cancels exactly, and every fixture had it.** `session.py` passed
  `recipe.drift_ppm` to *every* emitter including the sync box — but session time **is** the sync
  box's timeline, so drifting it alongside the devices left zero relative drift for the rate fit to
  find. It was invisible for three phases because all four shipped recipes left the value at `0.0`,
  where the bug and the correct behaviour are identical. **A knob every fixture leaves at its
  default is not a tested knob**; the `drift` profile now exercises it, per system.
- **A fixture no reader has consumed is a hypothesis, exactly like a spec number no code has
  executed.** §4.5 says the barcode reaches SpikeGLX on **one NI digital line**, leaving the imec
  SMA free — and §12 orders the PXIe-6353 for the 32 Port 0 lines that requires. Phase 1a's
  generator put the barcode on the **imec SY channel** instead, with a passing test whose
  docstring asserted that layout was how the pipeline aligns. It survived from 1a to 1c-4
  because **nothing extracted a SpikeGLX barcode in between**: the fixture was written, read by
  `read_spikeglx` for *format* validity, and never once consumed for the thing it existed to
  carry. 1c-4's own plan then wrote a test globbing `*.nidq.bin` — correct against the spec,
  matching no file on disk. **A fixture is only pinned by a consumer that needs its content,
  and "the reader opens it" is not that consumer.**
- **neo cannot parse a header out of `io.BytesIO`.** `read_variable_header` reads every
  non-QString field with `np.fromfile`, which needs a real OS file descriptor, so a BytesIO
  raises `UnsupportedOperation: fileno` on the very first field — before a byte of header
  content is examined. Phase 1b2's plan specified four tests that way and every one of them
  failed identically, which reads exactly like a broken header when the header is fine. **Any
  test that parses an Intan header must hand neo an open file**, so round-trip through
  `tmp_path` rather than staying in memory.
- **Check `git log main..<branch>` before merging, and read it.** Not doing so once
  fast-forwarded twenty unrelated commits of an unmerged feature onto `wl-works` `main`.
- **`in_transaction` is not a read-only check.** DataJoint's `insert()` calls
  `connection.query()` directly and never touches the transaction machinery, so
  `in_transaction is False` is equally true of a writing function and a reading one. **This has
  now misled five separate investigations.** To prove a function does not write, snapshot rows —
  `tests/conftest.py` has session-scoped `table_snapshot` and `deep_equal`.
- **A rule derived correctly, then applied one case too narrowly.** Phase 1c-3's
  outbound-connection guardrail took three fix rounds because each closed the escape that had
  been demonstrated and left the next one live. The reason round 2 missed round 3 was written in
  round 2's own docstring: it stated the correct rule, then narrowed the consequence to one AST
  node type. It converged only when *what is forbidden* changed shape rather than *which nodes
  are visited*. **When a fix is the third of its kind, the defect is the rule's shape, not its
  coverage.**
- **Fixing code without sweeping the document that describes it.** Three times in one phase, a
  status code, exit code or message changed and `docs/ops/lab-host-protocol.md` kept describing
  the old one — once because a table was rewritten *for accuracy* and a one-line fix invalidated
  it a commit later. Anything that changes what a client or an operator sees needs that document
  opened in the same commit. And **re-derive a whole table rather than patching three of its
  rows**: that caught a further defect three separate times.
- **A test that reds by timeout is not a test.** A hang burns a CI job's whole budget instead of
  failing one case, and it was twice reported as a pass because a harness timed out. Every
  subprocess helper needs an explicit `timeout=`.
- **A broad outer guard can subsume the only failure a narrow-guard test detects**, leaving the
  suite green with the narrow guard deleted. Anywhere one is added, re-mutation-test the guards
  it now covers.
- **A DataJoint `make()` that inserts nothing counts as a SUCCESS and leaves its key
  outstanding.** So a stage that legitimately has nothing to write re-runs on **every daemon
  pass, forever**, doing its full I/O each time and reporting keys "populated". Measured in 1c-4:
  `success_count` stayed at 2 across four consecutive passes with no row ever appearing, and the
  work being redone was extracting and decoding every recording of the affected systems. **Every
  `make()` must insert at least one row on every key its `key_source` yields** — which usually
  means a status column recording that the thing was attempted and could not be done, not an
  absent row. An absent row also cannot distinguish "checked, failed" from "not reached yet".
- **NULL, not zero, for a measurement that was never made.** A stored drift of `0.0` ppm with a
  `0.0` µs residual is exactly what a *flawless* fit looks like, so a system that was never
  fitted reads as the best-aligned one in the session. Same shape as the tier: an input treated
  as passing because it is absent is a false claim, not a default.
- **A knob every fixture leaves at its default is not a tested knob.** `drift_ppm` was applied to
  every emitter *including the sync box* — which **defines** session time, so it cancelled
  exactly and every fixture had zero relative drift. Three phases missed it because all four
  recipes left the value at `0.0`, where the bug and the correct behaviour are identical.

> The full defect lists — twelve tests that passed while proving nothing, seventeen instances of
> prose asserting what the code does not support — are in
> `docs/handoffs/2026-08-15-phase-1c2-rulings.md` and
> `docs/handoffs/2026-08-16-phase-1c3-rulings.md`, with the rulings that produced them.
> **The habit that finds all of them: mutate, don't read.**

---

## Open items

Spec §13 carries the full list. None now gate other work — these are named because each
leaves something behind that does:

- **ANSWERED 2026-09-01: we agree.** `TaskEvent` 256–4095 is wl-exptasks' to allocate; our
  256–259 transfer as **already-allocated** (ownership moving is not permission to
  renumber — that would silently relabel every event in every recording on disk).
  wl-expcontroller is no longer confined to 4096–32767 on our account. Recorded in
  `contracts/events.py`'s module docstring AND on the `TaskEvent` enum itself, where
  someone adding a value would be standing, and as a `consumes: task-event-vocabulary`
  edge in `wl.yaml`.

  **The enum stays here, as a mirror.** wl-exptasks publishes `task-event-vocabulary` as
  `stability: planned` and defines no `TaskEvent` in code, so ours is the only
  implementation and this pipeline must decode those values today. Same shape as
  wl-expcontroller mirroring `PAYLOAD_WORD_COUNTS`. When wl-exptasks ships a package this
  becomes a pinned `requires` edge the way wl-sync is. Until then the risk is real and
  named: two places could disagree, and only convention stops them.

  The original ask, for context — wl-expcontroller's
  `ADR-0007-event-vocabulary-ownership.md` was *"Accepted 2026-08-31, with one clause
  pending wl-xpreproc"*. The rule — ownership splits on
  **decodability versus meaning**, so framing/escapes/checksum/payload-counts/DVA and
  `Marker` 1–255 are ours while `TaskEvent`, `TaskTypeCode` and the task-specific range are
  wl-exptasks' — is accepted and is now recorded in `contracts/events.py`'s own docstring
  (`bfdfd7f`). **The unsettled clause: moving `TaskEvent` 256–4095 to wl-exptasks needs our
  agreement, because we allocated 256–259 into it and ownership moving is explicitly not
  permission to renumber.** Until we answer, wl-expcontroller allocates only in
  4096–32767, whose ownership is undisputed, so a decline costs them no rework.

  That ADR exists because two manifests contradicted each other: `wl-exptasks/wl.yaml`
  published `task-event-vocabulary` claiming *"wl-xpreproc reads event handling from here
  rather than defining it"*, while `contracts/events.py` was already the frozen interface
  defining it. **`wlo validate` cannot catch that** — it checks that a published name
  resolves to exactly one publisher, not that a description is true. It was found by
  reading both repositories.

  Its "Alternatives considered" also **rejects relocating the vocabulary** to a neutral
  home, on the grounds that moving a frozen interface out of a repository with ~1,000
  tests under active development is high cost and real risk for a tidier manifest line,
  and rejects outright anything that makes a third definition. A `wl-codes` repository was
  discussed here on 2026-08-31 before that ADR was read; **it is that rejected
  alternative** and should not be created without reopening the ADR first. Note that
  wl-expcontroller's `encode.py` mirrors `PAYLOAD_WORD_COUNTS` **deliberately** — "so the
  rig carries no pipeline dependency" — writes no decoder, and tests conformance by
  round-tripping through our `decode_stream`. That is a designed arrangement, not drift.

- **Item 4 is closed (2026-08-13).** MonkeyLogic declares behavioral-code lines multiline
  with no cap, so **the 16-bit protocol was never at risk** and no frozen contract moved.
  What it left behind is a *procurement clock*: the task-PC board is an **NI PCIe-6343** (§12,
  corrected 2026-08-16 from the 6363), whose lead time is the least slack of any purchase on that
  list against January and wants re-confirming for the corrected model. The 6321/6323 went end-of-life 31 Dec 2024 — and the 6323 is the board
  NIMH's own documentation uses in its examples, so it is easy to inherit by accident.
- **Items 9 and 10 are closed (2026-08-13), and together they hand Phase 1c a requirement.**
  Block rows are created by the session planner in wl.works; wl-xpreproc cross-validates its
  decoded boundaries and **never writes**. An absent row quarantines and reports, carrying the
  decoded boundaries so the person entering the row has the machine's work in front of them.
  The canonical delay is **12 hours** — the tight end, buying morning availability and paying
  in regeneration. §8.3.1, argued in `docs/handoffs/2026-08-13-open-item-9-block-rows.md`.
  **The requirement: at 12 h the ELN will often not be current, so quarantine is ordinary and
  the activation must re-fire automatically once the missing rows land.** At 48 h that could
  have been a manual nudge; at 12 h it cannot. Whatever implements the canonical trigger must
  treat "waiting on ELN" as retryable with no human step.
- **NEW, found 2026-08-23 while wiring Phase 1c-5's daemon stage: an errored key is never
  retried, and that collides with the requirement two items above.** Measured against
  DataJoint 2.3.2 on a live probe — three consecutive `run_once` passes gave **2 errors, then
  0, then 0**, with `make()` called only on the first. `_populate_distributed` draws solely
  from `jobs.pending`, and `Job.refresh()` re-pends *completed* jobs but not errored ones (its
  step 3 only deletes rows whose key has left `key_source`). Because `run_once` passes
  `suppress_errors=True`, **one transient failure parks that session permanently** and the
  daily report names it once, never again.
  This is not merely an operational nuisance. Items 9 and 10 above require that a session
  quarantined *"waiting on ELN"* **re-fire automatically with no human step** — and at the
  canonical 12-hour delay that quarantine is ordinary, not exceptional. If waiting on ELN ever
  surfaces as a populate error rather than as an empty `key_source`, the retry that requirement
  depends on will not happen. Deciding the retry policy — what is transient, how many attempts,
  what backoff — is a design question, so it is recorded here rather than patched into 1c-5.
  Outside `reap_stale_jobs`' contract: that function was audited in the same pass and **is**
  correct, since a `make()` that raises ends at `status='error'` and is never left reserved.
- **Item 12 narrowed.** No machine creates a block, so the actor question is now only about
  the canonical activation row itself.
- **One question is out with the wl.works owner**, and nothing blocks on the answer: can the
  block-entry UI display a pipeline-supplied boundary proposal? If no, the rule above still
  holds and only the decision aid is lost.
- **The montage precondition dissolved in 1c-3, and the requirement above is what survives it.**
  `MetadataBundle` carries `blocks` and `montage_boundaries` **inbound with every request**, so
  neither the watcher nor the responder needs a montage source it cannot have. **The residual is
  exactly the automatic canonical trigger** — nothing yet re-fires an activation when the missing
  ELN rows land, and at a 12-hour canonical delay that cannot be a manual nudge.
- **1c-4 leaves four things recorded rather than closed.**
  - **The FLIR project has not been told.** `behavior_camera_sidecar.json` gained `digital_line`
    and `frame_rate_hz`, both **optional**, so nothing they emit today breaks — but a proposal
    nobody has received is not an agreement, and until they emit both fields `bcam` alignment is
    *specified and unavailable*. `extract_bcam` refuses such a sidecar by name rather than
    falling back on the generator's `CAMERA_FPS`, which is the fixture's camera and not theirs.
  - **`time_source` is `'barcode'` on every row**, because nothing is trigger-timed yet. Whether
    the sync box can also trigger `ohdpi`'s frames is the open hardware question (1c-4 design
    §12.2); answering it *yes* removes the 2 ms edge quantisation that is the dominant error term
    for both camera systems.
  - **A system whose files are all rejected is re-scanned on every daemon pass.** Deliberate —
    it is what lets a corrected or re-transferred file be picked up with no manual step — but it
    is unbounded rework on a permanently broken device, and worth revisiting if the daemon loop
    is ever run at a fast cadence.
  - **`RejectedSegment` still has no correction path**, inheriting the gap 1c-2 recorded for a
    landed `Ingestion` row. Nothing consumes a re-align command.
- **1c-3 left three things recorded rather than closed**, all in
  `docs/handoffs/2026-08-16-phase-1c3-rulings.md`: `GET /health` holds the process-wide lock
  while walking each *incomplete* session's directory tree, and `POST /jobs` contends for it —
  so the proposed 10 s health timeout is exposed to that walk and should be **re-derived on real
  hardware before anyone raises the poll rate**; there is **no job-status endpoint**, so nothing
  can ask what became of an activation; and the **privileged-port errno in the protocol document
  is unmeasured** — this development machine bound port 81 without complaint, so Linux's errno 98
  is stated as a claim about Linux and wants confirming once on the lab host.
- **`runs_on: [serv]` reaches every server (2026-11-20).** wl-stack's machine classes now give `serv`
  the roles `preproc`, `gpu`, `mem` and `nas`; the manifest ("deployed to the preprocessing server")
  should narrow to `serv/preproc`. Not done here: the manifest is the PI's to edit.

---

## Working notes

- Both `wl-sync` and `wl-xpreproc` use `uv` with a `.venv`; develop against **3.11**, the
  floor, since CI also tests 3.13.
- **The `.venv` has no `pip`, and that does NOT mean packages cannot be installed into
  it.** This file and `wl.yaml` both concluded the opposite — "this project's `.venv` has
  no `pip` installed at all, so `remodnav` cannot be installed into it" — and that
  inference was wrong for eleven days, keeping a written test from ever executing.
  `uv pip install --python .venv/bin/python <spec>` installs into a venv with no `pip`,
  and `uv` is on this machine. Use it.
- **Two packages were added to the `.venv` on 2026-09-12/13 and are not in a lockfile**,
  because this project has none: `remodnav==1.1.2` (plus `statsmodels`, `formulaic`,
  `patsy`, `interface-meta`), which `pyproject.toml`'s `dev` extra already declared and
  nothing had installed; and `datajoint` moved **2.3.2 → 2.3.3** to match what CI
  resolves. A fresh checkout gets both from `pip install -e ".[dev]"`; an existing venv
  does not, which is the whole of the trap recorded above.
- **The `.pth` trap is one root cause, and it was diagnosed on 2026-08-16 after two workers had
  worked around its symptoms separately.** Every `.pth` in
  `.venv/lib/python3.11/site-packages/` carries macOS's BSD **`UF_HIDDEN`** flag, and CPython
  3.11+'s `site.addpackage()` has an explicit `if st.st_flags & stat.UF_HIDDEN: return` — so
  **no `.pth` executes at all**, not the editable install's finder and not `_virtualenv.pth`.
  `sys.meta_path` holds only the three built-ins.
  - **`ls -la` does not show it. Only `ls -lO` prints `hidden`.**
  - Fix: `chflags nohidden .venv/lib/python3.11/site-packages/*.pth`. **A reinstall does not
    help** — it writes new files the same sync pass re-hides, which is what made this look like
    a broken editable install. It recurred within minutes, twice, on the day it was found. The
    durable fix is excluding `.venv` from whatever syncs `~/Documents/GitHub`; the tell is the
    duplicate `__editable__… 2.pth` collision artifacts.
  - **It hides itself well**: `python -m pytest` from the repo root is immune, because
    `sys.path[0]` is the repo. So the suite stays green while the shipped `wlxpp` console script
    is broken, and any CLI test that shells out via `PYTHONPATH=<repo> python -m
    wl_xpreproc.cli.main` cannot see it either. **Anything measuring the CLI as an operator will
    use it must invoke the real entry point.**
  - This supersedes two earlier notes that recorded the symptoms as separate facts: that
    `.venv/bin/pytest` "does not put the package on `sys.path`" (it does — the `.pth` was
    hidden), and that `wl-sync` had to be installed non-editable because "an editable install's
    `.pth` did not execute" (same cause).
- `wl-xpreproc` depends on `wl-sync` by **pinned git SHA** in `pyproject.toml`, not a local path
  — one of the five commit pins CI enforces. Installed non-editably as a real package directory.
- **Run the suite as `.venv/bin/python -m pytest`, from the repo root**, which is immune to the
  above regardless of the flag's state.
- **Twelve amendments to the wl.works corpus.** Eleven are in spec §14's table, all applied. The
  twelfth is §14.1, raised while designing 1c-2 and **applied to their `main` locally on
  2026-08-15** — it narrowed their open item rather than closing it, because whether they accept
  the split is theirs to answer. The reasoning for each lives in that repo's own specs as dated
  amendment blocks.
  - **§14.1 is now stale in our favour and wants a decision.** It argues that
    `animal_session_block` and the montage boundaries are *"a blocking precondition for every
    automatic activation"*. Phase 1c-3 dissolved that: `MetadataBundle` carries both **inbound
    with every request**, so nothing here needs to fetch them. What survives is only the
    automatic canonical trigger. Whether to amend §14.1 — and whether to tell wl.works their
    half of the precondition is gone — has not been decided.
