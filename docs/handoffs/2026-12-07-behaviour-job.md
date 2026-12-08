# The behaviour job: wl-xeval's analyses run here, their results served to wl.works

wl.works' Plan 18 (18b) asks this host to run per-task behavioural analysis on a canonical NWB file and hand the
results back. wl-xeval is that analysis, and its ask P3 asks this host to run it. On 2026-12-07 the requester chose:
build the job now and the NWB reader (P1) next, so real jobs fail with P1's error until then; also analyse every
canonical here, opt-in, turned on after P1; a daemon stage rather than a separate worker; and a request covering only
some of a task's runs kept apart, never in history or flags.

- **Spec:** `docs/superpowers/specs/2026-12-07-behaviour-job-design.md`, approved 2026-12-07, amended for wl-xeval's
  `--past-from`.
- **Plan:** `docs/superpowers/plans/2026-12-07-behaviour-job.md`, nine tasks, native.
- **Branch:** `feat/behaviour-job`, from `spec/behaviour-job`, from main at `c0edb0e`.

## What changed

| Task | What | Commit |
|---|---|---|
| 1 | `BehaviourRequest` (no `metadata`), `BehaviourResults` and their entries in `contracts/protocol.py`; `docs/schemas/behaviour_request.json` and `behaviour_results.json`. `job_request.json` is unchanged. | `1c4e29c` |
| 2 | `schema/behaviour.py`: `BehaviourJob` (with the keys it answers) and `BehaviourResult` (with its `File`s and `Refused` files). | `2c1d3cb`, `c9dd282` |
| 3 | `behaviour/accept.py`: a request becomes a waiting job, joins one in flight, or is refused; `tree` is `side` when it leaves out a run of its task. | `ef82a3e` |
| 4 | `POST /jobs` reads `domain` first; a behaviour request goes to its own model and its own accept; an unknown domain is a 422. | `c243cec` |
| 5 | `GET /behaviour/results` and `GET /behaviour/results/<id>/<path>`; the `behaviour` action; `wlxpp responder --behaviour-root`. | `4112c09` |
| 6 | `behaviour/code.py`: wl-xeval, wl-xtasks and wl-xcon fetched at `main` for each job; one `uv` environment per (wl-xeval, wl-xpreproc) commit pair. | `8c34ebd` |
| 7 | `behaviour/run.py`: `wlxe run` in its own process group with a time limit; outcomes from its exit and manifest; the frozen copy, hashed and read-only. | `11cc4db` |
| 8 | `behaviour/stage.py`: the host lock, crash recovery, oldest first; `wlxpp daemon --behaviour-root --auto-analyse --behaviour-timeout`; `wlxpp behaviour rerun`; the daily report's `## Behaviour (24 h)`. | `8b48408`, `54b2b06` |
| 9 | This handoff, the protocol document's `## Behaviour`, the parent design's amendments, `wl.yaml`, the wl.works amendments. | `fda1fb0` |
| Fix pass | The final review's I1-I3 and its minor 7, re-graded Important. | `9ee4018` |

## Rulings

Every ruling is in the branch's ledger and in the final message to the requester; the ones a reader of the code needs:

- **`BehaviourResult.reason` is `mediumtext`**, not `varchar(4096)`: it carries up to 64 KiB of `wlxe`'s stderr.
- **wl-xeval's byte bounds are read from the fetched checkout's `docs/schemas/`** (each schema's `x-max-bytes`, the
  PNG's at `task_report.json`'s `$defs.FigureEntry`), with build-1's values as defaults where a file is missing.
- **`--library` is wl-xcon's `docs/references/library.bib`.**
- **A file of a kind this host does not serve** (neither JSON nor PNG) is refused, as is a link.
- **A placement on a share this host is not given** is an error result naming the share, not a wait.
- **The edge to wl-xeval is `consumes: wlxe-run`, not `requires`** (spec section 9, settled by the lab owner through
  wl-orchestrator on 2026-12-07): wl-xeval already requires this package for its NWB readers, and an edge back would
  close a cycle. Its `why` names the wl-xtasks checkout and wl-xcon's bibliography the job passes; neither gets an
  edge of its own. wl-xeval publishes `wlxe-run` on its branch `publish-wlxe-run` (970818c), reaching its `main` with
  `build-1`; until then `wlo validate` warns V014 on it, a warning only. `consumes: analysis-report-tree` is recorded
  too, since the frozen copy reads its schemas' bounds.

## The whole-branch review

One review on the most capable model, of `c0edb0e..fda1fb0`: no Critical, three Important, fourteen Minor, "with
fixes". It checked our side against wl-xeval's `build-1`: the options, exit codes, manifest rows, tree, lock path and
every byte bound match. Fixed in one pass, each by a test that failed first:

- **I1:** a file whose manifest names no task returned 0 results, which the stage read as "not placed", so the job
  ran again on every pass. It is now one `error` with no task (spec section 4), and an unplaced file is `None`.
- **I2:** a job's results and its finish were separate commits, and any failure sent the job back to waiting, so a
  deterministic failure re-ran `wlxe` for ever and re-listed results. Now every result, its copy and the job's finish
  are one transaction; a failure removes the copies and finishes the job with one error naming it. A job a crash left
  `running` with results is finished, not run again.
- **I3:** an environment whose build failed or was cut short was reused for good. It now counts as built only once a
  marker is written after its build, and is otherwise removed and built again.
- **Minor 7, re-graded Important:** `wlxe` ran in the daemon's folder with its `HOME`, where a DataJoint configuration
  file would be readable, and a child left after a normal exit was not killed. It now runs in `<root>/home/`, which
  is also its `HOME`, and its process group is killed when it ends.

## Deferred minors

From the review. The requester chose on 2026-12-08 to fix them before P1: 1-13 are fixed on
`feat/behaviour-minors` (`docs/superpowers/specs/2026-12-08-behaviour-minors-design.md`), each by a
test that failed first; 14 is wl-xeval's, now pushed on its `build-1` (`970818c`).

1. An auto job covers every manifest row, including a row an earlier wl-xeval run left; cover only this run's rows. *Fixed `438bb3a`.*
2. The manifest that decides outcomes is read outside wl-xeval's identifier lock. *Fixed `333e768`.*
3. A symlinked task or identifier folder is followed when frozen. *Fixed `333e768`.*
4. A file is read whole before its bound is checked. *Fixed `333e768`.*
5. A new key can join a job whose result was already listed (the in-flight lookup does not lock). *Fixed `c579322`.*
6. One activation that raises in `queue_auto` stops queueing every later file that pass. *Fixed `877e3b1`.*
7. A daemon killed outright leaves `wlxe` running while the next pass starts another. *Fixed `e2bd9e7`.*
8. A re-run side job reuses its side tree rather than a fresh one. *Fixed `e2bd9e7`.*
9. A fetch failure records no commits, not those already fetched. *Fixed `e1c72d5`.*
10. `wlxpp behaviour rerun` requires an unused `--behaviour-root` and reads the session time without its offset. *Fixed in the branch's last commit.*
11. The stand-in `wlxe` exits 0 for a task the file lacks, where wl-xeval exits 1: the result is an error either way,
    but its reason is wl-xeval's traceback, not "not recorded in this file". *Fixed `438bb3a`.*
12. One pass runs every waiting job, so the first pass with `--auto-analyse` delays archival for hours. *Fixed `877e3b1`.*
13. `responder/health.py` still says no stage exists. *Fixed in the branch's last commit.*
14. `--past-from` is on wl-xeval's local `build-1` only, not pushed; side jobs exit 2 until it reaches `main`. *Pushed by wl-xeval 2026-12-08.*

**The minors branch's own review** (Opus, 2026-12-08: 0 Critical, 1 Important, 8 Minor) found that a manifest of the
wrong shape re-ran its job every pass; that, and three of its minors re-graded Important (an unbounded wait on
wl-xeval's lock, a wlxe left unrecorded when its pid file cannot be written, links followed before being refused),
are fixed in `047819e`. Five minors are left: a manual `wlxe` landing between ours and the lock; `kill_left`'s
substring match and its reliance on `ps`; the stand-in's exit-1 wording; the reason given for a manifest with no run
stamps; and two first requests at once deadlocking under `FOR UPDATE`, unreachable while the responder serialises
them. Its suite at `047819e`, both interpreters side by side with every reference set: 4126 passed on each, with
`test_land_without`'s two timing flakes (13 of 13 alone on each).

**Environments are never pruned** (spec section 12 left it to the builder): one per wl-xeval commit under
`<root>/envs/`, removable by hand at any time, since a missing one is built again.

## The suite

With every reference set and `TC_MAX_TRIES=600`:

- **At `9ee4018`:** 4099 passed and 6 failed on each interpreter. The behaviour tests left published files in the
  shared test database, and later daemon passes tried to publish and correct them. Fixed in `a2324a2`: each behaviour
  test's planted rows are removed after it.
- **At `a2324a2`, the two interpreters run side by side:** 4103 passed and 2 failed on each. Both failures were
  `tests/ingest/test_land_without.py`'s known timing flake (a stalled sync box read as incomplete under load). That
  file then passed 13 of 13 on each interpreter run alone.

## Deploy

- **Both units take `--behaviour-root PATH`**, the same path: the daemon runs jobs there, and the responder serves
  their results and publishes the action. Without it on the responder, behaviour requests are still accepted but
  never served; without it on the daemon, accepted jobs wait.
- **serv needs outbound HTTPS to GitHub** (the three repositories are public) and **`uv` on the daemon's `PATH`**.
  Each wl-xeval commit builds one environment under `<root>/envs/`; a host with no network fails each job with an
  `error` naming the fetch.
- **`--auto-analyse` is turned on only after P1 merges, by the requester.** Before then every job's result is P1's
  error, and auto jobs would make one per canonical file.
- **The `wl-xpreproc` the daemon runs from must be a clean commit**: a job refuses to name a commit for a tree with
  uncommitted changes.
- **wl-xeval's `build-1` must merge first** (after wl-xtasks' and wl-xcon's `popout-analysis`): `main` has no `wlxe
  run` with `--past-from`, no exit 3, and no published bounds.
- New tables `behaviour_job` and `behaviour_result`. The database is rebuilt, never migrated.
