# The behaviour job's minors Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix the thirteen minor findings the behaviour job's final review left, each proved by a test that fails first.

**Architecture:** All changes are inside `wl_xpreproc/behaviour/` (run, stage, code, accept), the daemon's pass order,
the `behaviour rerun` command, and one comment. The stand-in `wlxe` is brought closer to wl-xeval's `build-1` so the
tests exercise what the real program does.

**Tech Stack:** Python 3.11/3.13, DataJoint 2.3.3 on MySQL testcontainers, pytest, `fcntl`, `subprocess`.

**Spec:** `docs/superpowers/specs/2026-12-08-behaviour-minors-design.md` (approved 2026-12-08); its parent
`docs/superpowers/specs/2026-12-07-behaviour-job-design.md`.

## Global Constraints

- The contracts `docs/schemas/behaviour_request.json` and `behaviour_results.json` do not change.
- Every behaviour time is naive UTC.
- Tests run with `PYTHONPATH=$PWD TC_MAX_TRIES=600`, from the worktree, with `~/GitHub/wl-xpreproc/.venv/bin/python -m pytest`.
- Every behaviour test file imports `tests.behaviour.helpers.purged` (autouse) so planted rows go after each test.
- `tests/test_guardrails.py` runs with every task's tests (it scans all source).
- Commits end with the two attribution lines from the session.

## Review Focus

1. **A manifest whose `created_at` or a row's `run_at` is missing** (a wl-xeval older than build-1): no row is this
   run's, so an auto job is the "no task's report" error, never a crash. Test in Task 1.
2. **The identifier lock held by wl-xeval itself for minutes** (a concurrent `wlxe` on the same file): the job waits,
   inside its time; nothing is read half-written. Covered by Task 2's lock test.
3. **A pid file whose process is gone, or is another program** after a reboot: nothing is killed, the file is removed,
   the job runs again. Test in Task 3.
4. **A pass whose first job alone outlasts the budget**: that job still finishes; no second job starts. Test in Task 6.
5. **A session time given with `Z`** to `behaviour rerun`: read as UTC. Test in Task 7.

---

### Task 1: The stand-in fails as wl-xeval does, and only this run's rows count (#11, #1)

**Files:**
- Modify: `tests/behaviour/stand_in_wlxe.py`, `wl_xpreproc/behaviour/run.py` (`run_job`, a new `_this_run`)
- Test: `tests/behaviour/test_run.py`

**Interfaces:**
- Produces: `_this_run(manifest: dict) -> dict[str, dict]` in `run.py`: task name to row, for rows whose `run_at`
  equals the manifest's `created_at` (both present, compared as strings, since wl-xeval serialises both from one
  datetime). Task 2 calls it.
- Stand-in: the manifest carries `created_at` (`datetime.now(timezone.utc).isoformat()`), each row it writes has
  `run_at` equal to it, and rows of an existing `manifest.json` for tasks not run this time are kept unchanged
  (wl-xeval's `merge_manifest`). `--task T` for a task not in the identity's tasks prints
  `the file records no task 'T'; it records <tasks, comma-separated>` to stderr and exits 1.

- [ ] **Step 1: Write the failing tests**

```python
def test_a_task_the_file_does_not_record_is_wlxes_own_error(...):  # replaces test_a_task_the_file_does_not_record_is_an_error
    # "ok" stand-in, job task="search"
    [result] = _results(job)
    assert result["outcome"] == "error" and result["task"] is None
    assert result["reason"].startswith("wlxe exited 1\n")
    assert result["reason"].endswith("the file records no task 'search'; it records popout")

def test_rows_an_earlier_run_left_are_not_this_runs(...):
    # before the run, write <root>/reports/<subject>/<identifier>/manifest.json with
    # {"created_at": "2026-01-01T00:00:00+00:00", "tasks": [{"task": "rf_map", "status": "analyzed",
    #  "run_at": "2026-01-01T00:00:00+00:00"}]}; "ok" stand-in with tasks ("popout",); auto job
    assert [r["task"] for r in _results(job)] == ["popout"]

def test_a_manifest_with_no_run_stamps_is_one_error(...):
    # monkeypatch run._run_wlxe to write a manifest with tasks [{"task": "popout", "status": "analyzed"}]
    # and no created_at, returning (0, ""); auto job
    [result] = _results(job)
    assert result["outcome"] == "error"
    assert result["reason"] == "wlxe wrote no task's report: the file records no task wl-xeval reads"
```

- [ ] **Step 2: Run them; expect FAIL** — the first gets the old "not recorded" reason, the second gets two results,
  the third gets an `ok` result.

Run: `pytest tests/behaviour/test_run.py -k "wlxes_own or earlier_run or no_run_stamps" -q -p no:randomly`

- [ ] **Step 3: Implement** the stand-in changes and `_this_run`; `run_job` builds `rows` from `_this_run(manifest)`.
  A wl.works job whose task has no row of this run keeps the error "task 'X' is not recorded in this file".

- [ ] **Step 4: Run `tests/behaviour/test_run.py` whole; expect PASS.**

- [ ] **Step 5: Commit** `fix(behaviour): only this run's manifest rows become results; the stand-in fails as wlxe does`

### Task 2: One lock hold, links refused, sizes checked first (#2, #3, #4)

**Files:**
- Modify: `wl_xpreproc/behaviour/run.py` (`freeze`, `run_job`, a new `identifier_lock`)
- Test: `tests/behaviour/test_run.py`, with a `_refused(result)` helper beside `_files`; stand-in modes `link_task`, `link_identifier`

**Interfaces:**
- Consumes: `_this_run` (Task 1).
- Produces: `identifier_lock(tree: Path, subject: str, identifier: str)`, a context manager taking wl-xeval's lock
  `<tree>/<subject>/.<identifier>.lock` exclusively. `freeze` keeps its signature and no longer locks: its caller
  holds the lock. `run_job` holds it from reading `manifest.json` until `_record_tasks` returns.
- A linked `<subject>` or `<identifier>` folder: `record_error(job, "wlxe's report folder for this file is a link, so nothing was read from it", ...)`.
- A linked `<task>` folder: the task's `ok` result has no files but `manifest.json`, and one refusal
  `{"path": "<task>/", "n_bytes": 0, "bound": 0, "reason": "a link"}`.
- A regular file's size is read with `stat()` before it is read; over its bound it is refused unread. The length
  check after reading stays (a file may grow).

- [ ] **Step 1: Write the failing tests**

```python
def test_the_manifest_is_read_under_the_lock(...):
    # wrap run._run_wlxe: call the real one, then start a thread that opens the lock file, flocks it LOCK_EX,
    # sets an Event, sleeps 0.5 s, rewrites manifest.json with popout's status "no_declaration" (same created_at
    # and run_at), and unlocks; the wrapper waits for the Event before returning.
    [result] = _results(job)
    assert result["outcome"] == "not_analysed"

def test_a_linked_identifier_folder_is_an_error(...):   # mode link_identifier
    [result] = _results(job)
    assert result["outcome"] == "error" and "is a link" in result["reason"]

def test_a_linked_task_folder_is_refused_whole(...):    # mode link_task
    [result] = _results(job)
    assert result["outcome"] == "ok" and set(_files(result)) == {"manifest.json"}
    assert _refused(result) == [{"path": "popout/", "n_bytes": 0, "bound": 0, "reason": "a link"}]

def test_an_oversize_file_is_refused_unread(...):        # mode oversize
    # monkeypatch pathlib.Path.read_bytes to raise AssertionError for a path named numbers.json
    [result] = _results(job)
    assert result["outcome"] == "ok"
    assert "popout/behavior_summary/numbers.json" in [r["path"] for r in _refused(result)]
```

- [ ] **Step 2: Run them; expect FAIL** (`ok`; linked files followed; linked files copied; an error result from the
  patched `read_bytes`).

Run: `pytest tests/behaviour/test_run.py -k "under_the_lock or linked or unread" -q -p no:randomly`

- [ ] **Step 3: Implement** the stand-in modes (`link_identifier`: write the folder elsewhere under `<reports>/..` and
  symlink it in; `link_task`: the same for `<task>/`), `identifier_lock`, and the changes to `freeze` and `run_job`.

- [ ] **Step 4: Run `tests/behaviour/test_run.py` whole; expect PASS.**

- [ ] **Step 5: Commit** `fix(behaviour): the manifest and every copy under one hold of the lock; links refused; sizes read first`

### Task 3: A fresh side tree; a crashed daemon's wlxe is killed (#8, #7)

**Files:**
- Modify: `wl_xpreproc/behaviour/run.py` (`run_job`, `_run_wlxe`, a new `kill_left`), `wl_xpreproc/behaviour/stage.py` (`_run_waiting`)
- Test: `tests/behaviour/test_run.py`, `tests/behaviour/test_behaviour_stage.py`

**Interfaces:**
- `_run_wlxe(line, timeout_s, home, pidfile: Path)` writes the process group id (wlxe's pid) to `pidfile` right
  after starting it, and removes the file after the group is killed. `run_job` passes `<root>/running/<job_id>.pid`.
- `kill_left(root: Path, job_id: int) -> None` in `run.py`: when `<root>/running/<job_id>.pid` exists, and the process
  with that pid is alive and its command line (`ps -o command= -p <pid>`) contains `wlxe`, kill its group with
  SIGKILL; then remove the file. `_run_waiting` calls it for every job it finds `running`, before resetting it.
- A side job's `side/<job_id>/` is removed and made again before `wlxe` starts.

- [ ] **Step 1: Write the failing tests**

```python
def test_a_side_job_starts_from_an_empty_tree(...):
    # before run_job, write <root>/side/<job_id>/stale.txt
    assert not (config.root / "side" / str(job["job_id"]) / "stale.txt").exists()

def test_the_running_wlxe_is_named_by_a_pid_file(...):
    # mode hang, timeout 2 s; a thread polls <root>/running/<job_id>.pid while run_job runs
    assert seen_pid is not None and "wlxe" in _command(seen_pid)
    assert not (config.root / "running" / f"{job['job_id']}.pid").exists()

def test_a_crashed_daemons_wlxe_is_killed_before_the_job_runs_again(...):   # stage test
    # Popen [wlxe stand-in path, "run", ...] in its own session (mode hang); write its pid to the pid file;
    # the job left running; run_stage
    assert _gone(process)                 # waitpid within 5 s

def test_a_pid_file_naming_another_program_kills_nothing(...):              # stage test
    # Popen ["sleep", "600"] in its own session; its pid in the pid file; run_stage
    assert process.poll() is None and not pidfile.exists()
```

- [ ] **Step 2: Run them; expect FAIL.**

Run: `pytest tests/behaviour -k "empty_tree or pid_file or crashed_daemons" -q -p no:randomly`

- [ ] **Step 3: Implement** as the Interfaces block says.

- [ ] **Step 4: Run `tests/behaviour` whole; expect PASS.**

- [ ] **Step 5: Commit** `fix(behaviour): a side job's tree starts empty; a crashed daemon's wlxe is killed before its job runs again`

### Task 4: A fetch failure keeps the commits already fetched (#9)

**Files:**
- Modify: `wl_xpreproc/behaviour/code.py` (`CodeUnavailable`, `resolve`), `wl_xpreproc/behaviour/stage.py`
- Test: `tests/behaviour/test_code.py`, `tests/behaviour/test_behaviour_stage.py`

**Interfaces:**
- `CodeUnavailable(message: str, commits: dict[str, str] | None = None)`, with `.commits` (`{}` by default), keyed
  as `Code.commits` is (`wl_xeval`, `wl_xtasks`, `wl_xcon`, `wl_xpreproc`).
- `resolve` re-raises any `CodeUnavailable` with the commits it has so far. `_run_waiting` passes `exc.commits` to
  `record_error`.

- [ ] **Step 1: Write the failing tests**

```python
def test_a_failed_fetch_keeps_the_commits_before_it(tmp_path):     # test_code: wl-xcon's remote does not exist
    with pytest.raises(CodeUnavailable) as caught:
        resolve(config)
    assert set(caught.value.commits) == {"wl_xeval", "wl_xtasks"}

def test_code_unavailable_records_its_commits(...):                 # stage: resolve raises CodeUnavailable("x", {"wl_xeval": "e" * 40})
    assert result["commit_wl_xeval"] == "e" * 40
```

- [ ] **Step 2: Run them; expect FAIL** (`.commits` missing).

Run: `pytest tests/behaviour/test_code.py tests/behaviour/test_behaviour_stage.py -k "commits" -q -p no:randomly`

- [ ] **Step 3: Implement.**

- [ ] **Step 4: Run both files whole; expect PASS.**

- [ ] **Step 5: Commit** `fix(behaviour): a fetch failure records the commits fetched before it`

### Task 5: A new key never joins a job that has just finished (#5)

**Files:**
- Modify: `wl_xpreproc/behaviour/accept.py` (`accept_behaviour`)
- Test: `tests/behaviour/test_accept.py`

**Interfaces:**
- The in-flight lookup is a locking read: `SELECT job_id FROM <BehaviourJob.full_table_name> WHERE <the activation,
  origin, task and run_numbers> AND state IN ('waiting','running') FOR UPDATE`, inside the existing transaction,
  values passed as query arguments.

- [ ] **Step 1: Write the failing test**

```python
def test_a_new_key_waits_for_a_finish_in_progress(...):
    # job running; a thread on a second dj.Connection (dj.config's host, user, password, port) starts a transaction,
    # updates the job to finished, sets an Event, sleeps 1 s, commits. After the Event, accept a new key.
    assert answer["job"] != job["job_id"]
```

- [ ] **Step 2: Run it; expect FAIL** (the new key joins the finishing job).

Run: `pytest tests/behaviour/test_accept.py -k finish_in_progress -q -p no:randomly`

- [ ] **Step 3: Implement.**

- [ ] **Step 4: Run `tests/behaviour/test_accept.py` and `tests/responder/test_behaviour_http.py`; expect PASS.**

- [ ] **Step 5: Commit** `fix(behaviour): a new key reads in-flight jobs with a lock, so it never joins one finishing`

### Task 6: Queue each file alone; behaviour last in a pass, within a budget (#6, #12)

**Files:**
- Modify: `wl_xpreproc/behaviour/stage.py` (`queue_auto`, `_run_waiting`), `wl_xpreproc/daemon.py` (`run_once`)
- Test: `tests/behaviour/test_behaviour_stage.py`

**Interfaces:**
- `queue_auto(prefix) -> tuple[int, list[str]]`: each file's placement check and insert in its own `try`; a failure
  is `f"Behaviour: queueing {subject} @ {session_datetime} failed: {Type}: {exc}"`. `run_once` extends its errors
  with them. Existing tests that read the count take `[0]`.
- `_run_waiting` starts no job once `time.monotonic()` minus the stage's start is at least `config.timeout_s`; the
  rest stay waiting.
- In `run_once` the behaviour block moves after `_auto_reclaim_stage`; its comment says why (spec #12).

- [ ] **Step 1: Write the failing tests**

```python
def test_one_file_failing_to_queue_stops_no_other(...):   # monkeypatch stage._insert_auto to raise for one subject
    queued, errors = queue_auto(prefix=prefix)
    assert queued == 1 and len(errors) == 1 and "bhvst" in errors[0]

def test_a_pass_starts_no_job_past_its_budget(...):        # config.timeout_s = 0.5; fake run_job sleeps 0.6 s; 3 jobs
    assert len(ran) == 1

def test_behaviour_runs_after_archival_and_reclamation(...):
    # monkeypatch daemon._archive_stage, daemon._auto_reclaim_stage and stage.run_stage to append their names
    assert order[-1] == "behaviour"
```

- [ ] **Step 2: Run them; expect FAIL.**

Run: `pytest tests/behaviour/test_behaviour_stage.py -k "failing_to_queue or budget or after_archival" -q -p no:randomly`

- [ ] **Step 3: Implement**, and update the parent spec section 5.1's "after placement and before archival" with a
  dated amendment line pointing at this spec.

- [ ] **Step 4: Run `tests/behaviour` and `tests/schema/test_daemon.py`; expect PASS.**

- [ ] **Step 5: Commit** `fix(behaviour): each file queued alone; the stage runs last in a pass and within one time limit`

### Task 7: `behaviour rerun` without the root, UTC times; the health comment; the records (#10, #13)

**Files:**
- Modify: `wl_xpreproc/cli/main.py`, `wl_xpreproc/behaviour/stage.py` (`rerun(activation, prefix)`),
  `wl_xpreproc/responder/health.py:297-301`, `docs/ops/lab-host-protocol.md:1250-1251`,
  `docs/handoffs/2026-12-07-behaviour-job.md` (each deferred minor marked fixed with its commit), `docs/CHECKPOINT.md`
- Test: `tests/cli/test_behaviour_cli.py`, `tests/behaviour/test_behaviour_stage.py` (its `rerun` call)

**Interfaces:**
- `rerun(activation: dict, prefix: str = DEFAULT_PREFIX) -> int`; `--behaviour-root` removed from `behaviour rerun`.
- The session time: `fromisoformat`, then, when it has an offset, `.astimezone(timezone.utc).replace(tzinfo=None)`.
- The health comment's last sentence becomes: "Today that is `behaviour`, published only by a responder given the
  behaviour root."

- [ ] **Step 1: Write the failing tests**

```python
def test_rerun_needs_no_behaviour_root(...):     # the existing test without --behaviour-root
    assert code == 0

def test_rerun_reads_an_offset_as_utc(...):      # the session is 09:00 UTC; pass "2027-01-05T10:00:00+01:00"
    assert code == 0 and len(behaviour.BehaviourJob & {"subject": "bhvcli2"}) == 1

def test_rerun_reads_z_as_utc(...):              # "2027-01-05T09:00:00Z"
    assert code == 0
```

- [ ] **Step 2: Run them; expect FAIL** (argparse exit 2; "no written NWB file").

Run: `pytest tests/cli/test_behaviour_cli.py -q -p no:randomly`

- [ ] **Step 3: Implement**, the comment, and the records.

- [ ] **Step 4: Run `tests/cli/test_behaviour_cli.py tests/behaviour tests/test_guardrails.py`; expect PASS.**

- [ ] **Step 5: Commit** `fix(behaviour): rerun needs no root and reads times as UTC; the health comment; records`
