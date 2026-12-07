# The behaviour job Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Run wl-xeval's analyses on canonical NWB files, both when wl.works asks and on this host's own initiative. Keep each (file, task) result as an unchanging copy, and serve the results over the lab link.

**Architecture:** A behaviour request is its own contract model, dispatched in the handler's parse, and accepted into a
`BehaviourJob` row with no person's name. A bespoke daemon stage, after the NWB stages, runs one job at a time under a
host-wide lock. It fetches wl-xeval, wl-xtasks and wl-xcon, runs `wlxe` as a subprocess with a time limit, freezes
each task's files into `results/<result_id>/` and records a `BehaviourResult`. The responder serves the results log
since a cursor, and each file's bytes.

**Tech Stack:** Python 3.11/3.13, DataJoint (MySQL), pydantic 2, stdlib `http.server`, `subprocess`, `fcntl`, git,
uv.

**Spec:** `docs/superpowers/specs/2026-12-07-behaviour-job-design.md` (approved 2026-12-07; `2d2fd45` on
`spec/behaviour-job`). Executors read both. Section numbers below (§n) are the spec's.

## Global Constraints

- No person's name in a behaviour request or result: `BehaviourRequest` has no `metadata`, forbids extra fields;
  `Request.requested_by` is null.
- The neural `JobRequest`, its exported `job_request.json`, and every existing `POST /jobs` answer stay byte-identical.
- A behaviour request answers `200 {"job": <int>, "accepted": true}`, never a state; a retry gets the same answer.
- Bounds from the run's wl-xeval schemas' `x-max-bytes`; when a schema is missing, these defaults: `manifest.json`
  262144, `report.json` 262144, `numbers.json` 8388608, PNG 2097152. Over a bound: refused whole, never cut.
- A PNG is copied only if it starts with `b"\x89PNG\r\n\x1a\n"`.
- `wlxe` time limit: 1800 s default, configurable (`--behaviour-timeout`); stderr kept: its last 65536 bytes.
- Exit 3's reason, verbatim: `wl-xeval cannot read this file: wl-xpreproc publishes no NWB reader yet (wl-xeval's ask P1)`.
- `auto` keys: `auto-behaviour-<subject>-<YYYYmmddTHHMMSS>-<montage_id>-<activation_id>`, truncated to 64 with a
  12-hex SHA-256 suffix when longer.
- Every new module is covered by `tests/schema/test_guardrails.py`'s source scans; fix code, never exempt it.
- Targeted tests per task; both interpreters, with every reference set, once at merge.
- Never reach GitHub in a test: fetches are tested against local bare repositories.

## Review Focus

1. **A crashed daemon leaves a job `running`.** At the next pass, once the host lock is held, it must go back to
   `waiting`, not stay stuck forever. Task 7 adds `test_a_job_left_running_by_a_crash_waits_again`.
2. **A path from the result's file list that tries to escape** (`../`, absolute, symlinks inside `results/`). It must
   be a 404 before any read. Task 5 adds `test_a_path_outside_the_result_is_404` with `..%2F`, `/etc/passwd`, and a
   symlink planted in the copy.
3. **wl.works retries the same key while the job is still running, then again after it finished.** Both get the
   identical `{"job", "accepted"}`. A new key with the same content during the run joins that job; after it, a new
   job. Task 3 adds `test_retry_answers_are_identical_across_the_job_life`.
4. **`wlxe` hangs or forks children.** The kill takes the whole process group, and the next job still runs.
   Task 6 adds `test_a_hang_is_killed_with_its_children`.
5. **A file goes from placed to moved between acceptance and run** (placement moves slow↔fast). The job reads the
   placement current at run time, never one stored with the job. Task 7 adds `test_the_file_is_read_where_it_is_now`.

---

## File structure

| File | Responsibility |
|---|---|
| `wl_xpreproc/contracts/protocol.py` (modify) | `BehaviourRequest`, `BehaviourResultEntry`, `BehaviourResults` |
| `wl_xpreproc/schema/behaviour.py` (create) | `BehaviourJob` (+ `Key` part), `BehaviourResult` (+ `File`, `Refused` parts) |
| `wl_xpreproc/behaviour/__init__.py` (create) | empty package marker |
| `wl_xpreproc/behaviour/accept.py` (create) | a `BehaviourRequest` becomes a job: refusals, retries, joining |
| `wl_xpreproc/behaviour/code.py` (create) | fetch the three repositories, build or reuse the environment |
| `wl_xpreproc/behaviour/run.py` (create) | one job: argv, subprocess, outcomes, freeze |
| `wl_xpreproc/behaviour/stage.py` (create) | the daemon stage: auto jobs, crash recovery, one job at a time |
| `wl_xpreproc/responder/behaviour.py` (create) | the log and one file's bytes, for the handler |
| `wl_xpreproc/responder/handler.py`, `server.py`, `actions.py` (modify) | dispatch, two GET routes, the action |
| `wl_xpreproc/daemon.py`, `cli/main.py` (modify) | stage wiring; `--behaviour-root`, `--auto-analyse`, `behaviour rerun` |
| `tests/behaviour/` (create) | `conftest.py` (`placed_canonical`, `stand_in_wlxe`), one test file per module |

`BehaviourConfig` (Task 6) is the one object the daemon, the stage and the CLI pass around.

---

### Task 1: The contract models and their exported schemas

**Files:**
- Modify: `wl_xpreproc/contracts/protocol.py` (after `JobRequest`, ~line 373)
- Modify: `wl_xpreproc/cli/main.py:47` (the export dict)
- Create: `docs/schemas/behaviour_request.json`, `docs/schemas/behaviour_results.json` (by `wlxpp schemas export`)
- Test: `tests/responder/test_behaviour_contract.py`

**Interfaces:**
- Produces:
  - `BehaviourRequest(domain: Literal["behaviour"], idempotency_key: str[1..64], activation: ActivationKey, task: str[1..255], run_numbers: list[int] (min 1 item, each ≥ 1))`, with `extra="forbid", frozen=True`.
  - `BehaviourResultEntry(result_id: int, job_id: int, origin: Literal["wl_works","auto"], idempotency_keys: list[str], activation: ActivationKey, identifier: str, task: str | None, run_numbers: list[int] | None, tree: Literal["live","side"], outcome: Literal["ok","not_analysed","error"], status: str | None, reason: str, commits: BehaviourCommits, started_at: datetime | None, finished_at: datetime, files: list[ResultFile], refused: list[RefusedFile])`.
  - `BehaviourCommits(wl_xeval, wl_xtasks, wl_xcon, wl_xpreproc: str | None)`.
  - `ResultFile(path: str, n_bytes: int, sha256: str)`.
  - `RefusedFile(path: str, n_bytes: int, bound: int, reason: str)`.
  - `BehaviourResults(cursor: int, results: list[BehaviourResultEntry])`.

- [ ] **Step 1: Write the failing tests**

```python
def test_a_behaviour_request_has_no_metadata():
    body = {"domain": "behaviour", "idempotency_key": "k", "task": "popout",
            "activation": {"subject": "s", "session_datetime": "2027-01-05T10:00:00", "montage_id": 1, "activation_id": 2},
            "run_numbers": [1, 2]}
    assert BehaviourRequest.model_validate(body).task == "popout"
    with pytest.raises(ValidationError):
        BehaviourRequest.model_validate({**body, "metadata": {"experimenter": "x"}})
    with pytest.raises(ValidationError):
        BehaviourRequest.model_validate({**body, "run_numbers": []})
    with pytest.raises(ValidationError):
        BehaviourRequest.model_validate({**body, "domain": "neural"})

def test_job_request_json_is_unchanged(tmp_path):
    # export, then compare with the committed docs/schemas/job_request.json byte for byte
    ...
    assert (tmp_path / "job_request.json").read_bytes() == Path("docs/schemas/job_request.json").read_bytes()

def test_the_two_behaviour_schemas_are_exported(tmp_path):
    # after export: behaviour_request.json has no "metadata" property; behaviour_results.json's
    # outcome enum is ["ok", "not_analysed", "error"]
```

- [ ] **Step 2: Run them to see them fail**

Run: `pytest tests/responder/test_behaviour_contract.py -v`. Expected: FAIL with `ImportError: cannot import name 'BehaviourRequest'`.

- [ ] **Step 3: Add the models and the two export entries** (`"behaviour_request": BehaviourRequest`,
  `"behaviour_results": BehaviourResults`). Run `wlxpp schemas export docs/schemas` and commit the two new files.

- [ ] **Step 4: Run them to see them pass**, plus `pytest tests/cli/test_schemas_export.py tests/responder/test_protocol_document.py -v`. Expected: PASS.

- [ ] **Step 5: Commit** `feat(contracts): a behaviour request without metadata, and its results log`.

---

### Task 2: The tables

**Files:**
- Create: `wl_xpreproc/schema/behaviour.py`
- Modify: `wl_xpreproc/daemon.py:346-361` (`("behaviour", behaviour)` in `_PROJECT_SCHEMA_MODULES`, alphabetical)
- Test: `tests/schema/test_behaviour_tables.py`

**Interfaces:**
- Produces (`schema/behaviour.py`, with `activate(prefix)` like its siblings):
  - `BehaviourJob(dj.Manual)`:
    - key: `job_id : int unsigned auto_increment`;
    - `-> request.Activation` (secondary);
    - `origin : enum('wl_works','auto')`;
    - `task = null : varchar(255)`;
    - `run_numbers = null : varchar(4096)` (JSON list);
    - `tree : enum('live','side')`;
    - `state : enum('waiting','running','finished')`;
    - `requested_at`, `started_at = null`, `finished_at = null` : `datetime(6)`.
  - `BehaviourJob.Key(dj.Part)`: `-> master`, `-> request.Request` (every wl.works key answered by the job).
  - `BehaviourResult(dj.Manual)`:
    - key: `result_id : int unsigned auto_increment`, which is the cursor;
    - `-> BehaviourJob`;
    - `task = null`;
    - `outcome : enum('ok','not_analysed','error')`;
    - `status = null : varchar(32)`, `reason = '' : varchar(4096)`;
    - `commit_wl_xeval`, `commit_wl_xtasks`, `commit_wl_xcon`, `commit_wl_xpreproc` = null : `varchar(64)`;
    - `finished_at : datetime(6)`.
  - `BehaviourResult.File(dj.Part)`: `path : varchar(512)` key; `n_bytes : bigint unsigned`; `sha256 : char(64)`.
  - `BehaviourResult.Refused(dj.Part)`: `path : varchar(512)` key; `n_bytes`, `bound : bigint unsigned`;
    `reason : varchar(1024)`.

- [ ] **Step 1: Write the failing tests:**
  - `test_the_behaviour_schema_is_swept` (the module is in `_project_schemas()`);
  - `test_a_result_belongs_to_one_job` (an insert naming a missing job fails);
  - `test_result_ids_only_increase` (two inserts, the second's id is greater).
- [ ] **Step 2: Run them.** Expected: FAIL with `ModuleNotFoundError: wl_xpreproc.schema.behaviour`.
- [ ] **Step 3: Write the module** following `schema/nwb.py`'s header and `activate()` pattern. Each table's
  comment names the spec section it serves.
- [ ] **Step 4: Run them, plus `tests/schema/test_daemon.py -k swept`.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(schema): behaviour jobs and their frozen results`.

---

### Task 3: Accepting a behaviour request

**Files:**
- Create: `wl_xpreproc/behaviour/__init__.py`, `wl_xpreproc/behaviour/accept.py`
- Create: `tests/behaviour/conftest.py`, `tests/behaviour/test_accept.py`

**Interfaces:**
- Consumes: Task 1's `BehaviourRequest`; Task 2's tables; `request.Request`; `nwb.NwbFile`; `core.SessionDemo`;
  `request.Activation.role`; `core.Run`.
- Produces:
  - `accept_behaviour(request: BehaviourRequest, prefix: str = DEFAULT_PREFIX) -> dict`, returning
    `{"job": int, "accepted": True}`. It raises `ValueError` (the handler's 422) for §3.2's refusals and
    `request.KeyReuseError` for a key reused with other content.
  - `tests/behaviour/conftest.py::placed_canonical(subject, *, runs, task_of_run, demo=False, placed=True, role="canonical") -> dict` returns the activation key. It inserts `Session`, `Run`s, `Request`, `Activation`, `NwbFile(status="written")`, a `built` `NwbChange` and, when `placed`, a `published` `NwbChange` with its `NwbPlacement` under a tmp slow share, a small real file at its path.

Behaviour, in order:
1. **A retry.** `Request` under the key with equal `task_type="behaviour"`, `origin="wl_works"`, `requested_by=None`
   and payload (`model_dump(mode="json")`) gets the job it is a `Key` of: the same answer, whatever that job's state.
2. **The refusals** (each a `ValueError` naming which):
   - no `NwbFile`, or not `written`;
   - role not `canonical`;
   - a `SessionDemo` row;
   - run numbers that are not `Run`s of the session.
3. **`tree`.** It is `side` unless `run_numbers` equals every run of the session whose recorded task (RunConfig
   `task_file` stem, or `Run.task`) is `task`; when no run records the task at all, `live`, and wl-xeval reports it.
4. **Joining.** A `waiting` or `running` job with the same activation, task, sorted `run_numbers` and `wl_works`
   origin gets a new `Key` row, and its id is the answer.
5. **Otherwise** insert `Request` and a new `BehaviourJob(state="waiting")` with its `Key`, in one transaction.

- [ ] **Step 1: Write the failing tests**
  - `test_a_request_becomes_a_waiting_job_with_no_name` (`Request.requested_by is None`; `BehaviourJob.state == "waiting"`)
  - `test_refusals_write_nothing` (parametrised: unwritten, derivative, demo, a run the session lacks; `len(Request)` unchanged)
  - `test_an_unplaced_file_is_accepted` (`placed=False` → a waiting job)
  - `test_retry_answers_are_identical_across_the_job_life` (Review Focus 3: the same key while waiting, then after
    setting `state="finished"`, gives the same dict; a new key while waiting gets the same `job`; a new key after
    finished gets a new `job`)
  - `test_a_reused_key_with_other_content_is_refused` (`KeyReuseError`)
  - `test_a_subset_of_the_tasks_runs_is_a_side_job` (runs 1, 2 of task A; request `[1]` → `tree == "side"`; `[1, 2]` → `live`)
- [ ] **Step 2: Run** `pytest tests/behaviour/test_accept.py -v`. Expected: FAIL (`ModuleNotFoundError`).
- [ ] **Step 3: Implement `accept_behaviour`.** The task stem rule is wl-xeval's `session.task_name`: a declared
  name is itself, otherwise the stem of `task_file`. Write it as `_declared_task(task: str | None, task_file: str | None) -> str | None`, with a docstring citing `wl_xeval/session.py::task_name` at wl-xeval `1ab2045`.
- [ ] **Step 4: Run.** Expected: PASS. Then `pytest tests/schema/test_guardrails.py -v`: PASS.
- [ ] **Step 5: Commit** `feat(behaviour): accept a behaviour request as a job, with no name`.

---

### Task 4: `POST /jobs` dispatches on `domain`

**Files:**
- Modify: `wl_xpreproc/responder/handler.py` (`make_handler`'s `accept_fn` type; `_parse_job_request`; the `200` answer at ~line 840)
- Modify: `wl_xpreproc/responder/server.py` (`locked_accept_fn` routes by type)
- Test: `tests/responder/test_behaviour_http.py`

**Interfaces:**
- Consumes: Task 1's `BehaviourRequest`, Task 3's `accept_behaviour`.
- Produces:
  - `accept_fn: Callable[[JobRequest | BehaviourRequest], dict]`.
  - The handler sends `accept_fn`'s dict as the whole body for a `BehaviourRequest`, and keeps
    `{"activation": result, "accepted": True}` for a `JobRequest`.

The `domain` is read from the parsed JSON object before model validation:
- `"behaviour"` → `BehaviourRequest`;
- any other string the published domains hold → `JobRequest` (unchanged);
- missing or not a string → `JobRequest`, whose own error stands.

An unknown string is a 422 `{"error": "unknown domain '<d>'; the domains are behaviour, neural, export, atlas,
calibration"}` (names from `actions.DOMAIN_LABELS`, sorted).

- [ ] **Step 1: Write the failing tests**
  - `test_a_behaviour_request_is_answered_with_its_job` (fake `accept_fn` → `200`, body `{"job": 7, "accepted": true}`)
  - `test_a_behaviour_request_with_metadata_is_422`
  - `test_an_unknown_domain_is_422_naming_the_domains`
  - `test_neural_requests_answer_as_before` (an existing `test_http.py` body passes through unchanged)
- [ ] **Step 2: Run** `pytest tests/responder/test_behaviour_http.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** The body is read once and parsed once; `_parse_body(model)` is reused with the chosen
  model.
- [ ] **Step 4: Run it and `tests/responder/ -q`.** Expected: PASS, with no existing test changed.
- [ ] **Step 5: Commit** `feat(responder): POST /jobs dispatches a behaviour request to its own model`.

---

### Task 5: The results log, one file's bytes, and the action

**Files:**
- Create: `wl_xpreproc/responder/behaviour.py`
- Modify: `handler.py` (`make_handler(..., behaviour_list_fn=None, behaviour_file_fn=None)`; routes `GET /behaviour/results` through `_get_since`; `GET /behaviour/results/<int>/<path>`; a `_send_bytes(status, content_type, body)`)
- Modify: `server.py` (`serve(..., behaviour_root: Path | None = None)`), `actions.py` (`available_actions(prefix, behaviour_root=None)`), `health.py` (passes it through), `cli/main.py` (responder `--behaviour-root`)
- Test: `tests/responder/test_behaviour_results_http.py`

**Interfaces:**
- Consumes: Task 2's tables, Task 1's `BehaviourResults`.
- Produces:
  - `list_results(since: int | None, limit: int | None, prefix) -> dict`: results with `result_id > since`,
    ascending, the first `limit`, and the cursor (the page's last id, else `since or 0`). It is validated through
    `BehaviourResults`.
  - `result_file(root: Path, result_id: int, path: str, prefix) -> tuple[int, str, bytes]`. It returns
    `(200, content_type, bytes)`, `(404, "application/json", {"error"})`, or for a refused file a 404 carrying the
    refusal's reason. The content type is `application/json` for `.json` and `image/png` for `.png`; nothing else is
    ever listed.

`result_file` answers only paths listed in `BehaviourResult.File` for that id. It resolves `root/results/<id>/<path>`,
then checks `resolved.is_relative_to((root/"results"/str(id)).resolve())` before opening. It reads the file and checks
its SHA-256 against the row; a mismatch is a 500 `{"error": "result <id>'s <path> changed on disk"}`.

`available_actions` adds `behaviour` when `behaviour_root` is given and `root/"results"` is a directory. The
existing `_TABLE_DOMAINS` mapping is unchanged.

- [ ] **Step 1: Write the failing tests**
  - `test_the_log_pages_by_cursor` (three results, `limit=2`: ids `[1,2]` then `[3]`; cursors 2 then 3; an empty page keeps `since`)
  - `test_a_listed_json_and_png_are_served_with_their_types`
  - `test_a_path_outside_the_result_is_404` (Review Focus 2: `../x`, `%2E%2E/x`, `/etc/passwd`, a symlink in the copy pointing out, an unlisted file present on disk)
  - `test_a_refused_file_is_404_with_its_reason`
  - `test_a_changed_copy_is_500_never_served`
  - `test_the_behaviour_action_needs_the_root` (absent without `behaviour_root`, present with it)
- [ ] **Step 2: Run** `pytest tests/responder/test_behaviour_results_http.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** `_send_bytes` sets `Content-Length`, the type, and `X-Content-Type-Options: nosniff`.
- [ ] **Step 4: Run it and `tests/responder/ -q`.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(responder): serve behaviour results since a cursor, and each file's bytes`.

---

### Task 6: The code a job runs

**Files:**
- Create: `wl_xpreproc/behaviour/code.py`
- Test: `tests/behaviour/test_code.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) BehaviourConfig`:
    - `root: Path`;
    - `remotes: dict[str, str]`, keyed `wl-xeval`, `wl-xtasks`, `wl-xcon` (default: `https://github.com/westerberg-lab-be/<name>.git`);
    - `branch: str = "main"`;
    - `timeout_s: float = 1800.0`;
    - `xpreproc_source: Path` (default: the repository containing `wl_xpreproc/`);
    - `slow: Share | None`, `fast: Share | None`;
    - `build_env: Callable[[Path, Path, Path], Path] = uv_env` (environment dir, wl-xeval checkout, wl-xpreproc
      source → the env's `wlxe` executable).
  - `@dataclass(frozen=True) Code`: `wlxe: Path`, `xtasks: Path`, `library: Path`,
    `commits: dict[str, str | None]` (keys `wl_xeval`, `wl_xtasks`, `wl_xcon`, `wl_xpreproc`).
  - `class CodeUnavailable(Exception)`, its message naming the repository and the git or uv error.
  - `fetch(config, name) -> tuple[Path, str]`: a clone under `root/clones/<name>`, made once, then
    `git fetch origin <branch>` and `git checkout --detach FETCH_HEAD`. Returns (path, sha). Never falls back to the
    clone's old head.
  - `xpreproc_commit(source: Path) -> str`: `git rev-parse HEAD`. `CodeUnavailable` if the tree is dirty
    (`git status --porcelain` not empty), naming that a result must say which code made it.
  - `resolve(config) -> Code`: fetch all three, then `build_env(root/"envs"/f"{xeval[:12]}-{xpreproc[:12]}", ...)`,
    reused when the env's `wlxe` exists.
  - `uv_env(env, xeval, source) -> Path`: `uv venv <env>` then `uv pip install --python <env> <xeval> <source>`;
    returns `env/bin/wlxe`.

- [ ] **Step 1: Write the failing tests** (a local bare repo made in `tmp_path` stands in for each remote)
  - `test_fetch_clones_once_and_follows_the_branch` (a second commit pushed to the bare repo is the next fetch's sha)
  - `test_a_failed_fetch_never_uses_the_old_clone` (remove the bare repo → `CodeUnavailable`)
  - `test_a_dirty_source_is_refused`
  - `test_an_env_is_built_once_per_pair` (a counting fake `build_env`: two `resolve` calls build once; a new xeval commit builds again)
- [ ] **Step 2: Run** `pytest tests/behaviour/test_code.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** Use `subprocess.run([...], check=True, capture_output=True, text=True)` with no
  `shell=True`. A `CalledProcessError`'s stderr goes into `CodeUnavailable`.
- [ ] **Step 4: Run.** Expected: PASS. `uv_env` itself is exercised only on serv (Task 9's check).
- [ ] **Step 5: Commit** `feat(behaviour): fetch wl-xeval, wl-xtasks and wl-xcon, and build an environment per pair`.

---

### Task 7: One job: the subprocess, its outcomes, the freeze

**Files:**
- Create: `wl_xpreproc/behaviour/run.py`
- Create: `tests/behaviour/stand_in_wlxe.py`. It is a script: it parses `wlxe run`'s options, and a
  `STAND_IN_MODE` env var selects `ok`, `no_declaration`, `exit3`, `exit1`, `hang`, `oversize`, `bad_png` or
  `fork_and_hang`. For `ok` it writes `<reports>/<subject>/<identifier>/manifest.json` (a `ReportManifest`-shaped
  dict with `tasks: [{task, status: "analyzed", report: "<task>/report.json", reason: "", run_at, wl_xeval}]`),
  `<task>/report.json`, `<task>/behavior_summary/numbers.json` and one PNG. It records its argv to
  `<reports>/argv.json`.
- Test: `tests/behaviour/test_run.py`

**Interfaces:**
- Consumes: Task 6's `BehaviourConfig`, `Code`; Task 2's tables; `nwb.publish.current_placement`, `Share.local`.
- Produces:
  - `run_job(job: dict, config: BehaviourConfig, code: Code, prefix: str) -> int`: runs the job and records its
    results, returning how many it wrote, or 0 with the job left waiting when the file is not placed. Each result is
    recorded in one transaction: insert its `BehaviourResult` row (which gives the `result_id`), `freeze`, then insert
    its `File` and `Refused` parts. Only one runner writes, under the host lock, so ids are listed in the order they
    finished.
  - `record_error(job: dict, reason: str, commits: dict, prefix: str) -> int`: one `error` result with no task; used
    here and by Task 8 for `CodeUnavailable`.
  - `argv(job, config, code, nwb: Path, identity: dict) -> list[str]`: `[wlxe, "run", "--nwb", nwb, "--xtasks", xtasks, "--reports", R, "--library", library, "--commit", c, "--xtasks-commit", c]`.
    - For a wl.works job, append `--task T --runs N,M`.
    - For `tree == "side"`, `R = root/side/<job_id>`, plus `--past-from root/reports`.
    - Otherwise `R = root/reports`.
  - `freeze(tree_root: Path, subject: str, identifier: str, task: str, result_id: int, bounds: dict[str, int], root: Path) -> tuple[list[dict], list[dict]]`: (files, refused).
  - `bounds_for(xeval_checkout: Path) -> dict[str, int]`, read from `docs/schemas/{report_manifest,task_report,block_numbers}.json`'s top-level `x-max-bytes`, and the PNG bound from `task_report.json`'s figure property. It falls back to the Global Constraints' defaults per missing file.

`run_job` does this:
1. Find the file: `current_placement(activation)` is the share-relative path, joined to the share whose `tier`
   matches, read now (Review Focus 5). With no placement the job is not run; return `[]`, and the stage leaves it
   waiting.
2. Read `subject` and `identifier` from `NwbFile.nwb_identifier`.
3. Run `subprocess.Popen(argv, start_new_session=True, stderr=PIPE, stdout=DEVNULL, env={"PATH": ..., "HOME": ...})`.
   Wait with `communicate(timeout=config.timeout_s)`. On timeout, `os.killpg(pgid, SIGKILL)`.
4. Map the exit to outcomes per §5.4. For exit 0, read the tree's `manifest.json` and take each `tasks[]` row the
   job covers (all of them for `auto`, the requested task for `wl_works`):
   - `analyzed` → `ok`, then freeze;
   - otherwise → `not_analysed` with `status` and `reason`, plus `lines` joined by newlines.
   - A requested task with no row → `error` `task '<t>' is not recorded in this file`.
   - An unreadable manifest → `error`.
5. `freeze`, per `ok` task, takes the identifier's flock (`<tree>/<subject>/.<identifier>.lock`, `fcntl.flock(LOCK_EX)`). It copies
   `manifest.json` and every file under `<task>/` (regular files only; a symlink is refused with the reason "a link")
   into `root/results/<result_id>/`, keeping the paths, after checking the bound and the PNG signature. It
   records the SHA-256, writes to `<name>.partial` then renames, and finally `chmod 0o444`.

- [ ] **Step 1: Write the failing tests** (`placed_canonical` + `stand_in_wlxe` as `Code.wlxe`, with `sys.executable` shebang)
  - `test_ok_freezes_each_task_with_its_hashes` (the files' SHA-256 matches; the copy is read-only)
  - `test_no_declaration_is_not_analysed_with_its_status`
  - `test_exit_3_names_p1` (the reason equals the Global Constraints' text exactly)
  - `test_other_exits_carry_the_stderr_tail` (the stand-in writes 100 KiB of stderr; the reason ends with its last bytes, at most 65536)
  - `test_a_hang_is_killed_with_its_children` (Review Focus 4: `fork_and_hang`, `timeout_s=2`; afterwards no process of the group is alive; the outcome is `error` naming the limit)
  - `test_an_oversize_file_and_a_bad_png_are_refused_whole` (each in `refused` with its bound; neither is in `results/`)
  - `test_a_side_job_writes_only_its_side_tree` (`argv.json` has `--past-from <root>/reports`; `root/reports` is unchanged)
  - `test_the_file_is_read_where_it_is_now` (Review Focus 5: move the placement to the fast share after acceptance; the argv's `--nwb` is the fast path)
  - `test_a_second_run_leaves_the_first_copy_unchanged`
- [ ] **Step 2: Run** `pytest tests/behaviour/test_run.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement `run.py`.**
- [ ] **Step 4: Run.** Expected: PASS. Then `tests/schema/test_guardrails.py`: PASS.
- [ ] **Step 5: Commit** `feat(behaviour): run wlxe in its own process and freeze each task's result`.

---

### Task 8: The daemon stage, auto jobs and the CLI

**Files:**
- Create: `wl_xpreproc/behaviour/stage.py`
- Modify: `wl_xpreproc/daemon.py` (`run_once(..., behaviour: BehaviourConfig | None = None, auto_analyse: bool = False)`; call after placement, before archive; the return gains `"behaviour": int | None`, `"behaviour_queued": int | None`)
- Modify: `wl_xpreproc/cli/main.py`:
  - `daemon --behaviour-root PATH --auto-analyse --behaviour-timeout S`, where `--auto-analyse` without the root exits 2, as `--auto-reclaim` does;
  - `behaviour rerun SUBJECT SESSION_DATETIME MONTAGE_ID ACTIVATION_ID --behaviour-root PATH`.
- Modify: `wl_xpreproc/cli/report.py`: the daily report names behaviour results and errors.
- Test: `tests/behaviour/test_stage.py`, `tests/cli/test_behaviour_cli.py`

**Interfaces:**
- Consumes: Tasks 2, 6, 7.
- Produces:
  - `queue_auto(prefix) -> int`: one `auto` job for each canonical whose `NwbFile.status == "written"`, that is
    placed, not a demo-exempt case (demos ARE queued), and has no `auto` job yet. Each gets a `Request` with
    origin `auto` and the Global Constraints' key, and `tree="live"`, `task=None`, `run_numbers=None`. Returns how
    many it queued.
  - `run_stage(config, prefix) -> tuple[int, list[str]]` (results written, errors), in this order:
    1. Take `root/.behaviour.lock` with `fcntl.flock(LOCK_EX | LOCK_NB)`. If it is busy, return
       `(0, ["Behaviour: another wlxpp process holds the behaviour lock"])`.
    2. Set every `running` job back to `waiting` (Review Focus 1).
    3. For each placed `waiting` job, ordered by `session_datetime` then `job_id`: mark it `running`, `resolve`,
       `run_job`, mark it `finished`.
       - A `CodeUnavailable` is `record_error(job, str(exc), commits_so_far)`, and the job is `finished`.
       - Any other exception is an error string, and the job goes back to `waiting`.
  - `rerun(activation: dict, config, prefix) -> int`: a new `auto` job for that file under the key with a `-r<n>`
    suffix, `n` being the count of earlier auto jobs. Returns its id.

- [ ] **Step 1: Write the failing tests**
  - `test_auto_jobs_are_queued_once_per_canonical_oldest_first` (three sessions out of order → jobs run in session order; a second `queue_auto` queues 0; a derivative and an unplaced file are not queued; a demo is)
  - `test_a_job_left_running_by_a_crash_waits_again`
  - `test_a_busy_lock_runs_nothing`
  - `test_a_freed_session_is_still_analysed` (mark the session freed via `currently_freed`'s table; its job runs)
  - `test_code_unavailable_is_an_error_result`
  - `test_run_once_runs_the_stage_after_placement` (`run_once(behaviour=cfg)`'s return has `"behaviour"`; `None` without config)
  - `test_auto_analyse_without_the_root_exits_2`; `test_rerun_queues_a_new_job`
- [ ] **Step 2: Run** `pytest tests/behaviour/test_stage.py tests/cli/test_behaviour_cli.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** `run_once` wraps the stage in `try/except Exception` like its neighbours, so a failing
  stage never stops the others.
- [ ] **Step 4: Run them, plus `tests/schema/test_daemon.py tests/schema/test_daemon_skips_freed_sessions.py -q`.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(daemon): the behaviour stage, opt-in auto analysis, and wlxpp behaviour rerun`.

---

### Task 9: Records, manifest and the handoff

**Files:**
- Modify: `docs/superpowers/specs/2026-08-12-wl-preproc-design.md`:
  - §6.7 (line 762): strike "behavioural summary (...)" with a pointer to this spec §8;
  - §11.4's `behaviour` row: `wl-bhveval` → wl-xeval and wl-xtasks, with a pointer;
  - §12.1's 18b line: built, pointer.
- Modify: `wl.yaml`:
  - `third_party`: `git` and `uv`, each with a `why`;
  - the protocol artifact names the two schemas and endpoints;
  - `status`.
- Modify: `docs/CHECKPOINT.md` (a dated entry).
- Create: `docs/handoffs/2026-12-07-behaviour-job.md`. It covers the operator lines:
  - `--behaviour-root` on both units;
  - outbound GitHub from serv;
  - `uv` on `PATH`;
  - `--auto-analyse` is turned on only after P1 merges, by the requester.
- Modify: `docs/pending-wl-works-amendments.md` and the xeval asks' P3 status line, where ours are recorded.

- [ ] **Step 1: Make the edits.**
- [ ] **Step 2: Check the manifest.** Run `pip install git+https://github.com/westerberg-lab-be/wl-manifest.git && wl-check`.
  Expected: exit 0. Any all-digit SHA is quoted.
- [ ] **Step 3: Run the full suite once, both interpreters, every reference set** (`TC_MAX_TRIES=600`). Expected: the
  previous count plus this branch's tests, with no failure but the known `LATER` flake.
- [ ] **Step 4: On serv (with the requester, not in CI): one real `resolve` + `uv_env`** against GitHub. Its expected
  outcome until wl-xeval's `build-1` merges is `CodeUnavailable` or exit != 0 when setting up `wlxe`. Record the
  outcome in the handoff.
- [ ] **Step 5: Commit** `docs: the behaviour job's records, manifest and handoff`.
