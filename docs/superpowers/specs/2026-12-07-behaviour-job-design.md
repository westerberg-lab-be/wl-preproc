# The behaviour job: wl-xeval's analyses run here, their results served over the lab link

- **Date:** 2026-12-07.
- **Written at:** `c0edb0e` on `main` (the rename's pointer).
- **Status:** brainstormed with the requester 2026-12-07 in the question menu. **He approved it** (*"Approve as
  written"*, 2026-12-07), the calls marked *(builder check)* named to him. Not planned, not built.
- **Builder check:** a fresh subagent read it read-only on 2026-12-07. It raised seven questions and found four
  statements false. The four are corrected here. One question was the requester's (ruling 4). The other six are
  settled below as my calls, each marked *(builder check)*.
- **Answers:** wl-xeval's P3 (`~/GitHub/wl-xeval/docs/pending-wl-preproc-amendments.md`, read at its `main` `42eb17f` and
  its `build-1`) and wl.works' three asks for the behaviour job (its
  `docs/superpowers/specs/2026-12-06-base-analyses-on-wl-works-design.md` §3 and §10, read at its `origin/main`
  `ac004ff9`).
- **Amends** the parent design (`2026-08-12-wl-preproc-design.md`): §11.4's `behaviour` row (`wl-bhveval` is
  wl-xeval, and it reads wl-xtasks), §12.1's "18b Post-January" line (built now), and §6.7's session enrichments (the
  behavioural summary leaves this repository, §8 below).

## 1. Why

The requester wants every wl-xtasks task to have "a 'base' set of analyses ... so that once preproc has run, the
xtasks specific base analysis can be auto run", enough "to (1) understand what the monkey is doing and how well ...
and (2) ... rapidly eval the neural data" (wl-xeval's design, 2026-12-06, quoted in wl.works' design). wl-xeval is
the package that computes them. wl.works shows them, and it can reach this host only over the lab link: it reaches no
lab storage, and lab machines never open a connection to it (parent design §11.1). So this host runs wl-xeval and
serves what it wrote.

**The requester's rulings in this session (2026-12-07):**
1. **The job now, the reader next.** wl-xeval cannot open a real canonical file until this repository publishes an NWB
   reader (its P1): `wl_xeval.preproc.open_nwb` raises `ReaderUnpublished`, and `wlxe` exits 3. The job is built and
   tested now against a stand-in `wlxe`, and P1 is designed straight after. Until P1 merges, every real job ends as
   an error naming P1 (§5.4). **Before that, wl-xeval's own `build-1` must merge:** its `main` (`42eb17f`) is still
   the scaffold, with no `wlxe`, so a job fetching `main` today fails while setting `wlxe` up (§5.4's third row).
2. **Also run on our own.** Besides wl.works' requests, this host analyses each canonical file it writes, without
   waiting to be asked, so January's sessions have reports on lab storage from day one (§4). wl.works' own requests
   still run as asked, even when that runs a file a second time.
3. **A daemon stage.** The jobs run in the existing populate daemon, the one job runner that holds the machine
   (parent design §11.3), not in a second worker.
4. **A request covering only some of a task's runs is kept apart.** It is analysed into a side tree, served as usual,
   and never replaces the file's report in the live tree, so it never enters history or flags (§5.3).

## 2. Goals, non-goals, anti-goals

**Goals.**
- A behaviour request from wl.works runs wl-xeval on one task of one canonical file, with no person's name in it.
- Every canonical this host writes is analysed here, every task in it, without anyone pressing anything.
- Each result is kept as its own unchanging copy, listed in a log read since a cursor, and its files are served by
  path, within stated bounds.
- Each result names the wl-xeval, wl-xtasks and wl-xpreproc commits that made it.

**Non-goals.**
- Computing any analysis here. wl-xeval computes; this host runs it, copies what it wrote, and serves it.
- The NWB reader (P1), the test files (P2) and the neural blocks (P4). Each has its own design.
- Judging a run from a report, or changing any record because of one.
- Sending anything to wl.works. It pulls (§11.1).

**Anti-goals.** It fails, even if it works, when:
- **a failing or hanging analysis blocks, delays without bound, or changes preprocessing**, a file, or any table but
  its own;
- **a result's files change after it is listed**, or a later run's files are served under an earlier result;
- **a file is served cut short**: over its bound it is refused whole, with the reason;
- **a person's name enters a behaviour request or its result**;
- **a string from a report becomes markup**: everything wl-xeval writes is untrusted (§11.2), and is served as bytes,
  never interpolated into this host's own JSON except as escaped text.

## 3. A request from wl.works

### 3.1 Its shape

`POST /jobs` with `domain: "behaviour"`. Today `POST /jobs` reads every body as a neural `JobRequest` whatever its
`domain` (`responder/handler.py`'s `_parse_job_request` validates the body as `JobRequest`, which requires
`selection`, `parameters` and `metadata` and forbids other fields; `jobs.py::accept` then stores `request.domain` as
`task_type` and checks nothing else). So a behaviour request is refused today by validation. **The handler's parse
dispatches on `domain` first** (read from the body before validating it against a model), and an unknown domain is a
422 naming the published ones. `accept_fn`'s type widens to take either model *(builder check)*. A behaviour request
is its own model in `contracts/protocol.py`:

```
BehaviourRequest {
  domain: "behaviour"
  idempotency_key: 1..64 characters
  activation: ActivationKey          # the canonical file: subject, session_datetime, montage_id, activation_id
  task: 1..255 characters            # the task's declared name (wl.works' Plan 18 §15 answer 1)
  run_numbers: [int, ...]            # the file's runs of that task that wl.works holds; at least one
}
```

**It has no `metadata` at all** (wl.works' ask 2), so no `experimenter` and no other person's name: the file exists,
and its metadata was frozen when it was written. `Request.requested_by` stays null. `JobRequest` itself is
unchanged for the neural domain. The exported `job_request.json` becomes a `oneOf` keyed on `domain` *(builder's
choice of how, as long as wl.works' vendored neural shape still validates unchanged)*.

### 3.2 What is refused

A 422, before anything is written, for:
- an activation with no `NwbFile` row, or one whose status is not `written` (a file written but **not yet placed** is
  accepted, and its job waits until the file is placed, §5.1) *(builder check)*;
- a derivative's file (a behaviour request analyses canonicals only, as wl.works' design does);
- a demo's file (wl.works never fires a demo; a request naming one is a mistake) *(my call)*;
- run numbers the file does not hold.

A shared activation has no file of its own and is refused by the first rule. **A file that has since been superseded
is accepted**: wl.works may re-run an old file's task on purpose, and wl-xeval's report says which file it read.
**A task the file does not record is not refused here**: this host's database names tasks only as wl-xcon recorded
them, and deciding a declared name is wl-xeval's (`session.task_name`). `wlxe` says so, and the result is an error
carrying its words (§5.4) *(my call: one place decides what a task is)*.

### 3.3 Retries and duplicates

As parent design §11.3 and the existing `POST /jobs`:
- the same key with the same content is a retry, answered with the stored answer, writing nothing (`schema_request.
  answered`); the same key with other content is a `KeyReuseError`, a 409;
- **a request whose `(activation, task, run_numbers)` is already waiting or running is answered with that job**, not a
  second one;
- **once that job has finished, the same `(activation, task, run_numbers)` under a new key runs again.** That is what
  wl.works' Re-run is.

The answer is `200` with `{"job": <job id>, "accepted": true}`, as the neural domain's is `{"activation", "accepted"}`,
and a retry gets exactly that stored answer. **It carries no state**: an idempotency key's answer never changes
(`schema/request.py`'s `answered`), and the state is read from the log (§7) *(builder check)*. A request attached to a
job already in flight is answered with that job's id, and its key is recorded against the job, so the log names every
key a result answers (§7).

## 4. Analyses this host starts itself

- **Which files:** every canonical this host has written (`NwbFile.status = 'written'`, role `canonical`), demos
  included. A demo is an end-to-end test (the requester's ruling of 2026-11-14), and wl-xeval already marks a demo's
  report as one and leaves it out of history and flags. Derivatives and shared activations are not analysed
  *(my call, after wl.works' design: a shared file's runs are another session's selection)*.
- **One job per file, every task in it.** The job runs `wlxe run` without `--task`, and wl-xeval finds the file's
  tasks itself (`SessionView.tasks()`). Each task folder it writes becomes **one result**, so a result is always one
  (file, task), the unit wl.works uses. *(My call: this host does not reimplement wl-xeval's task naming to split the
  job beforehand.)* A job that ends before writing any task folder is one result with no task (§5.4).
- **Only placed files.** A written file not yet placed waits for its placement *(builder check)*.
- **Opt-in**, `wlxpp daemon --auto-analyse`, as `--auto-reclaim` is. **The requester turns it on after P1 merges.**
  Before then each job would only record the reader's absence.
- **Oldest first.** The stage takes the canonicals with no job of origin `auto` yet, ordered by session time, one at a
  time. Turning it on therefore analyses every canonical already written, oldest first, which wl-xeval's flags and
  history need: each report reads the reports dated before it.
- **A replacement canonical** is a new file and is analysed when written. The superseded file's results stay.
- **Origin:** `Request.origin = 'auto'`, a key minted here (`auto-behaviour-<activation>`), `requested_by` null.

## 5. The run

### 5.1 Where it runs

**A bespoke stage in `daemon.run_once`, after the NWB stages**, as the NWB and archive stages are, not a
`dj.Computed` in `_computed_tables()` *(builder check, correcting the draft)*:
- `_computed_tables()` runs before the montage, link and NWB stages in `run_once`, and every table in it is keyed by
  session and skipped for a freed session (`_not_freed`). A behaviour job reads only the placed file on the share, so
  **a freed session's file is still analysed**.
- A `make()` runs inside populate's transaction, here for up to 30 minutes, and cannot be given a configured root
  (`schema/nwb.py`'s docstring says why the NWB stage avoided it). The jobs are `dj.Manual` rows, filled by the stage
  and by `wlxpp behaviour rerun`.
- *Amended 2026-12-08 (`2026-12-08-behaviour-minors-design.md`, minor 12):* the stage is the pass's last, after
  archival and automatic reclamation, and starts no job once the pass has spent one time limit
  (`--behaviour-timeout`) on behaviour; the rest wait for the next pass.

The stage, for each waiting job whose file is placed, one at a time, oldest session first:
1. takes **a host-wide behaviour lock** (a file lock under the behaviour root), held from the subprocess's start to the
   end of the freeze, so no other `wlxe` started by this host can write into the tree between them, and an
   overlapping daemon pass waits *(builder check: `wlxe`'s own identifier lock is released when it exits, before the
   copy)*;
2. resolves the code (§5.2);
3. runs `wlxe` as a subprocess (§5.3);
4. freezes what it wrote (§6);
5. records the outcome.

Running after the NWB stages means an analysis never holds up a file being written. **The `behaviour` action is
published in `/health` when the responder is given the behaviour root**, which it needs to serve results (§7).
`actions.py` gains that one condition beside its `_TABLE_DOMAINS` mapping *(builder check)*.

### 5.2 Where the code comes from

As parent design §11.4 says: each job **fetches `main` of wl-xeval, of wl-xtasks and of wl-xcon from GitHub** into
clones this host keeps, checks out the commits fetched, and records them. wl-xtasks is a checkout passed as
`--xtasks DIR`. wl-xcon is fetched only for its `library.bib`, passed as `--library`, so a report's citation keys are
checked *(builder check: without it every task row carries the note that its keys were not checked)*.

wl-xeval runs in **its own environment**, built once and reused (`uv`), keyed by **the pair (wl-xeval commit,
wl-xpreproc commit)**. It holds wl-xeval at its commit and **wl-xpreproc at this host's own installed commit**: the
reader this host publishes now, which is to read every file this host has written, older ones included (an obligation
on P1's design). The commit that wrote each file is in its description (`pipeline.commit`); the result records the
reader's commit, and the file's identifier says which file it read *(builder check)*.

- **This host needs outbound access to GitHub and a git client** (§11.4 named this). A fetch that fails is an error
  result naming it. No older clone is used in its place *(my call: a result always says which code made it, and a
  silent fallback would make that the wrong code)*.
- **A push to wl-xeval's `main` reaches lab data at the next job.** That is the intent: a re-run runs under the
  current declarations. wl-xeval's `main` only moves on the requester's merge.

### 5.3 The subprocess

```
wlxe run --nwb <the canonical file> --xtasks <the wl-xtasks checkout> --reports <reports root>
         [--task NAME --runs N,M]          # a wl.works request
         --commit <wl-xeval sha> --xtasks-commit <wl-xtasks sha>
```

- **The file** is read where it is placed now (the latest `placement`), never copied.
- **The reports root** is wl-xeval's own live tree, the one its flags and history read (`read_past`). It is a
  directory on lab storage given to the daemon and the responder (`--behaviour-root`), so people can read reports
  there by hand *(builder: one root holding `reports/`, `side/`, `results/`, `clones/` and `envs/`)*.
- **A request covering only some of the task's runs** (its `run_numbers` are not all of the file's runs of that task)
  runs with `--reports` set to a fresh, empty side tree of its own (`side/<job id>/`), never the live one, and
  `--past-from` set to the live tree, so its history and flags read the live past while nothing is written there.
  Its result says `tree: "side"` (ruling 4). *(Amended 2026-12-07: wl-xeval accepted `--past-from DIR` and is
  building it on its `build-1`, a partial report marked so it is never read as past.)* All of a task's runs, and
  every `auto` job, use the live tree.
- **A time limit**, 30 minutes by default and configurable, after which the process is killed and the result is an
  error naming the limit *(my call; to be re-measured on real sessions)*.
- **Its own environment and its own process group**, with a bounded copy of its stderr kept (64 KiB, the last part)
  *(my call)*. Nothing it does touches a DataJoint table: it has no credentials.

### 5.4 Outcomes

| `wlxe` exit | The result |
|---|---|
| 0 | **one result per task the job covers, read from `manifest.json`'s row for it**: `ok` where wl-xeval wrote the task's folder (a report is written even when blocks failed; their statuses are in it); `not_analysed` where it wrote none (`no_declaration`, `declaration_refused`, `no_trials`), carrying the row's status and reason |
| 3 | `error`, reason "wl-xeval cannot read this file: wl-xpreproc publishes no NWB reader yet (wl-xeval's ask P1)" |
| any other, a kill at the limit, a fetch or environment failure | `error`, with a reason naming which, and the stderr's last part as plain text |

*(Builder check:)* `not_analysed` is today's usual case, not an edge: wl-xtasks' `main` declares no task's analysis
yet, so every task of every file is `no_declaration` until wl-xtasks declares them. wl.works' session line has that
state, and learns it only from us. An exit-0 job whose task (a wl.works request's) has no manifest row is an `error`
naming the task as not recorded in the file. An `error` with no task is one result for the job.

An error is a result like any other: listed in the log, with no files, and with its reason. Silence means not yet.
**An error is not retried by itself.** wl.works re-runs by asking again. For an `auto` job, the requester re-runs it
with `wlxpp behaviour rerun <activation>` *(my call: a command beside `wlxpp reclaim`)*.

## 6. The frozen copy

When `wlxe` exits 0, for each `ok` task, the daemon copies into `results/<result_id>/`:
- `manifest.json` as it stands at that moment;
- the task's `report.json`, each `numbers.json` and each PNG, keeping their paths inside the task folder.

**Then the copy is never changed.** A later run of the same file writes a new result under a new id. The copy is made
under the host-wide behaviour lock (§5.1) and also under wl-xeval's identifier lock (`report.locked`, a `flock` on
`<subject>/.<identifier>.lock`), taken after `wlxe` has exited and released it, so nothing this host starts, and no
hand-run `wlxe`, can replace the tree mid-copy *(builder check)*.

Each file's **bound** is the `x-max-bytes` of its schema in the wl-xeval commit that ran it (today: `manifest.json`
and `report.json` 256 KiB, `numbers.json` 8 MiB, a PNG 2 MiB). A file over its bound is not copied. It is recorded as
refused with its size and its bound. **A PNG is checked by its signature**, and one without it is refused the same
way. Each copied file's size and SHA-256 are recorded.

**The copies are kept.** They are a few MiB per task. Scratch reclamation never touches the behaviour root
*(my call; revisit with real sizes)*.

## 7. Serving results over the lab link

Two endpoints, under the responder's bearer token and its one lock:

**`GET /behaviour/results[?since=<cursor>][&limit=<n>]`**: the log, by the same rules as `GET /nwb` (`_get_since`):
each result changed after the cursor, oldest change first, and the next cursor. A result is listed once it is
finished, and never changes after that, so the cursor only moves forward over new results. Each entry:

```
{ result_id, job_id, origin: "wl_works" | "auto",
  idempotency_keys: [ ... ],         # every wl.works key the job answers (§3.3); empty for "auto"
  activation: ActivationKey, identifier,   # the file
  task,                              # null for an error before any task was read
  run_numbers,                       # as requested; null for "auto"
  tree: "live" | "side",             # ruling 4
  outcome: "ok" | "not_analysed" | "error",
  status, reason,                    # the manifest row's status for "not_analysed"; the reason for each non-ok
  commits: { wl_xeval, wl_xtasks, wl_xcon, wl_xpreproc },
  started_at, finished_at,
  files: [ { path, n_bytes, sha256 } ],
  refused: [ { path, n_bytes, bound, reason } ] }
```

**`GET /behaviour/results/<result_id>/<path>`**: one listed file's bytes. `application/json` for a JSON file,
`image/png` for a PNG: the first answer on the lab link that is not JSON (wl.works' ask 1). A path the result does not
list is a 404. A refused file is a 404 whose JSON body carries the refusal's reason. `..` and absolute paths are
refused before any filesystem access.

**Both kinds are listed.** wl.works files its own results by `idempotency_key` and can ignore `auto` ones. Whether
its go-live run (its ruling 8) adopts our `auto` results instead of analysing every file again is wl.works' to
decide. We tell it they exist (§10).

## 8. What leaves this repository's design

Parent design §6.7's "behavioural summary (trials, hit rate, RT distribution, per block)" is wl-xeval's
`behavior_summary` and `reaction_times` blocks, and is struck there with a pointer to this design. Eye quality
(tracking loss, blink rate, calibration residual) stays ours, and wl-xeval reads it (P3's own words).

## 9. The manifest (`wl.yaml`)

- `third_party`: git, and uv for wl-xeval's environments, each with its `why`.
- `runs_on: serv` unchanged. The operational need is outbound GitHub, in `status` and the runbook.
- Not `requires: wl-xeval`. Nothing here imports it; it is run as a program fetched at run time. Whether the registry
  wants a run-time edge recorded is asked of wl-orchestrator *(builder: ask, then record its answer)*.
- The protocol artifact gains the behaviour request and the two endpoints.

## 10. Who is told

- **wl.works**: the request's shape (§3.1), the refusals, the two endpoints and the entry's shape, that `auto`
  results exist and are listed, and that real files fail with P1's error until the reader merges.
- **wl-xeval (through `xcon`)**: P3 accepted as amended here. We rely on exit code 3 meaning `ReaderUnpublished`, on
  `--commit`, `--xtasks-commit` and `--library`, on `x-max-bytes` in its exported schemas, on `manifest.json`'s
  per-task status rows, and on its identifier lock. Changing any of them is an ask of us. These exist on its
  `build-1`, which must merge before any real job can run (after wl-xtasks' and wl-xcon's `popout-analysis`), and
  `--past-from` (accepted 2026-12-07).

## 11. Testing

- **A stand-in `wlxe`**: a small script that writes a sample tree (wl-xeval's own `docs/fixtures/reports/`, T14) or
  exits as told (0, 0 with a task `no_declaration`, 3, other, hang, a file over its bound, a PNG without its
  signature). The stage's tests run it in
  place of the fetched one. No test reaches GitHub. The fetch step is tested against local bare repositories.
- **The refusals and retries** of §3 against the existing responder test database.
- **Immutability**: a second run of the same file leaves the first result's bytes and SHA-256 unchanged.
- **No name**: a behaviour request carrying `metadata` or any unknown field is a 422.
- **The guardrail source scans** (`test_guardrails`) cover the new modules.

## 12. Left to the builder

- Table names and their exact columns.
- How `auto` keys are minted, within 64 characters.
- How the environment cache is keyed and pruned.
- The stage's place in `_computed_tables()` relative to the NWB stages, as long as §5.1 holds.
- The exact reason texts.
