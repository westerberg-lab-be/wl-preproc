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
| 9 | This handoff, the protocol document's `## Behaviour`, the parent design's amendments, `wl.yaml`, the wl.works amendments. | this commit |

## Rulings

Every ruling is in the branch's ledger and in the final message to the requester; the ones a reader of the code needs:

- **`BehaviourResult.reason` is `mediumtext`**, not `varchar(4096)`: it carries up to 64 KiB of `wlxe`'s stderr.
- **wl-xeval's byte bounds are read from the fetched checkout's `docs/schemas/`** (each schema's `x-max-bytes`, the
  PNG's at `task_report.json`'s `$defs.FigureEntry`), with build-1's values as defaults where a file is missing.
- **`--library` is wl-xcon's `docs/references/library.bib`.**
- **A file of a kind this host does not serve** (neither JSON nor PNG) is refused, as is a link.
- **A placement on a share this host is not given** is an error result naming the share, not a wait.
- **No `requires` edge to wl-xeval** (spec section 9): it is run as a fetched program, never imported. Whether the
  registry wants a run-time edge is asked of wl-orchestrator. `consumes: analysis-report-tree` is recorded, since the
  frozen copy reads its schemas' bounds.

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
