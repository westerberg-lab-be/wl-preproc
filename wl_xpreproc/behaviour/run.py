"""One behaviour job: `wlxe run` in its own process, its outcomes, and the
frozen copy of what it wrote (design spec `2026-12-07-behaviour-job-design.md`
sections 5.3, 5.4 and 6).

`wlxe` runs in its own process group, with only `PATH` and `HOME` from this
host's environment (it has no database credentials and needs none), and is
killed with its whole group at the time limit. What it wrote is read from the
tree it was given: `manifest.json`'s row for each task the job covers. A task
it analysed is frozen: `manifest.json` and every regular file under the task's
folder are copied into `<root>/results/<result_id>/`, each checked against
wl-xeval's own bound for it and, for a PNG, its signature, then hashed and
made read-only. A file over its bound, a PNG that is not one, or a link, is
refused whole and listed with its reason: never cut, never served."""

from __future__ import annotations

import contextlib
import datetime
import fcntl
import hashlib
import json
import os
import shutil
import signal
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path

from wl_xpreproc.behaviour.accept import _NAME_MAX, _NAME_MIN, _NAME_RULE
from wl_xpreproc.behaviour.code import BehaviourConfig, Code
from wl_xpreproc.schema import DEFAULT_PREFIX

P1_REASON = "wl-xeval cannot read this file: wl-xpreproc publishes no NWB reader yet (wl-xeval's ask P1)"
# wl-xeval's XE-018: `wlxe run` exits 5 when our reader refuses the file, with
# one stderr line `wlxe run: the reader refused <file>: <message>`. Exit 3
# keeps P1_REASON for a wlxe fetched before that switch.
REFUSED_EXIT = 5
REFUSED_LINE = "wlxe run: the reader refused "
REFUSED_REASON = "wl-xeval's reader refused this file: "
# The last part of wlxe's stderr kept in an error's reason (spec section 5.3).
STDERR_TAIL = 65536
# wl-xeval's published bounds (`wl_xeval/report.py` `BOUNDS` on its build-1,
# each also `x-max-bytes` in `docs/schemas/`), used where a checkout states none.
DEFAULT_BOUNDS = {"manifest": 262144, "report": 262144, "numbers": 8388608, "png": 2097152}
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_ACTIVATION = ("subject", "session_datetime", "montage_id", "activation_id")
_COMMITS = ("wl_xeval", "wl_xtasks", "wl_xcon", "wl_xpreproc")


def _now() -> datetime.datetime:
    # Naive UTC, as every other behaviour time (accept.py, stage.py).
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


def _valid_task(task: object) -> bool:
    return isinstance(task, str) and _NAME_MIN <= len(task) <= _NAME_MAX and bool(_NAME_RULE.fullmatch(task))


def _this_run(manifest: dict) -> dict[str, dict]:
    """Task name to row, for the rows this run of wlxe wrote: those whose
    `run_at` is the manifest's `created_at`. wl-xeval keeps the rows of tasks
    it did not run this time (`merge_manifest`), and stamps both from one
    datetime, so they are compared as written. A manifest without the stamps
    has no row of this run's."""
    if not isinstance(manifest, dict) or not isinstance(manifest.get("tasks"), list) or not all(
            isinstance(row, dict) for row in manifest["tasks"]):
        # Caught as an unreadable manifest: one error, never a re-run (the
        # final review's Important 1).
        raise TypeError("it is not shaped as wl-xeval's manifest: an object whose tasks are objects")
    created = manifest.get("created_at")
    if created is None:
        return {}
    return {row["task"]: row for row in manifest["tasks"] if row.get("run_at") == created}


def bounds_for(xeval_checkout: Path | None) -> dict[str, int]:
    """The byte bound of each kind of file, read from the wl-xeval checkout's
    `docs/schemas/`: each schema's top-level `x-max-bytes`, and the PNG's from
    `task_report.json`'s `FigureEntry`. A file that is missing or unreadable
    keeps its default."""
    bounds = dict(DEFAULT_BOUNDS)
    if xeval_checkout is None:
        return bounds
    schemas = Path(xeval_checkout) / "docs" / "schemas"
    for kind, name in (("manifest", "report_manifest.json"), ("report", "task_report.json"),
                       ("numbers", "block_numbers.json")):
        try:
            schema = json.loads((schemas / name).read_text())
        except (OSError, ValueError):
            continue
        if isinstance(schema, dict) and isinstance(schema.get("x-max-bytes"), int):
            bounds[kind] = schema["x-max-bytes"]
        if kind == "report" and isinstance(schema, dict):
            figure = schema.get("$defs", {}).get("FigureEntry", {}).get("x-max-bytes")
            if isinstance(figure, int):
                bounds["png"] = figure
    return bounds


def _bound(path: str, bounds: dict[str, int]) -> tuple[int, str | None]:
    """`(bound, refusal)` for one tree-relative path: a refusal when the file
    is of a kind this host does not serve."""
    name = path.rsplit("/", 1)[-1]
    if path == "manifest.json":
        return bounds["manifest"], None
    if name == "numbers.json":
        return bounds["numbers"], None
    if name.endswith(".png"):
        return bounds["png"], None
    if name.endswith(".json"):
        return bounds["report"], None
    return 0, "not a JSON file or a PNG"


def argv(job: dict, config: BehaviourConfig, code: Code, nwb: Path, identity: dict) -> list[str]:
    """`wlxe run`'s command line for `job` (`identity` is unused by wl-xeval's
    options and kept for the caller's record)."""
    root = Path(config.root)
    reports = root / "side" / str(job["job_id"]) if job["tree"] == "side" else root / "reports"
    line = [str(code.wlxe), "run", "--nwb", str(nwb), "--xtasks", str(code.xtasks), "--reports", str(reports),
            "--library", str(code.library), "--commit", code.commits["wl_xeval"] or "",
            "--xtasks-commit", code.commits["wl_xtasks"] or ""]
    if job["origin"] == "wl_works":
        line += ["--task", job["task"], "--runs", ",".join(str(n) for n in json.loads(job["run_numbers"]))]
    if job["tree"] == "side":
        line += ["--past-from", str(root / "reports")]
    return line


def _insert_result(job: dict, *, task: str | None, outcome: str, commits: dict, status: str | None = None,
                   reason: str = "") -> int:
    import datajoint as dj

    from wl_xpreproc.schema import behaviour

    behaviour.BehaviourResult.insert1({
        "job_id": job["job_id"], "task": task, "outcome": outcome, "status": status, "reason": reason,
        **{f"commit_{name}": commits.get(name) for name in _COMMITS}, "finished_at": _now()})
    return int(dj.conn().query("SELECT LAST_INSERT_ID()").fetchone()[0])


def _finish(job: dict) -> None:
    """Mark `job` finished, inside the caller's transaction: a job's results
    and its finish are written together, so a job is never finished without
    them nor left to run again with them (the final review's I2)."""
    from wl_xpreproc.schema import behaviour

    behaviour.BehaviourJob.update1({"job_id": job["job_id"], "state": "finished", "finished_at": _now()})


def record_error(job: dict, reason: str, commits: dict, prefix: str = DEFAULT_PREFIX, task: str | None = None) -> int:
    """One `error` result for `job`, and the job finished, in one
    transaction. Returns 1, the number of results written."""
    import datajoint as dj

    from wl_xpreproc.schema import behaviour

    behaviour.activate(prefix=prefix)
    with dj.conn().transaction:
        _insert_result(job, task=task, outcome="error", commits=commits, reason=reason)
        _finish(job)
    return 1


class LockHeld(TimeoutError):
    """wl-xeval's identifier lock was not free within the time given."""


@contextlib.contextmanager
def identifier_lock(tree: Path, subject: str, identifier: str, timeout_s: float) -> Iterator[None]:
    """Hold wl-xeval's lock for the identifier (`<tree>/<subject>/.<identifier>.lock`,
    an exclusive `flock`), as `wl_xeval/report.py`'s `locked` takes it.
    Waited for at most `timeout_s`, then `LockHeld`: a holder that never
    lets go stops one job, never the daemon (the final review's minor 1)."""
    lock = Path(tree) / subject / f".{identifier}.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    with open(lock, "a") as handle:
        deadline = time.monotonic() + timeout_s
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise LockHeld(f"wl-xeval's lock on this file was still held after {timeout_s:g} s, so nothing "
                                   "was read") from None
                time.sleep(0.1)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def freeze(tree_root: Path, subject: str, identifier: str, task: str, result_id: int, bounds: dict[str, int],
           root: Path) -> tuple[list[dict], list[dict]]:
    """Copy `manifest.json` and every regular file under `<task>/` of the
    identifier's folder in `tree_root` into `<root>/results/<result_id>/`.
    The caller holds `identifier_lock`. Returns `(files, refused)`: each
    file's path, size and SHA-256; each refusal's path, size, bound and
    reason. A linked task folder is one refusal, `<task>/`, and nothing
    under it is read; a file over its bound is refused from its size."""
    folder = Path(tree_root) / subject / identifier
    target = Path(root) / "results" / str(result_id)
    files: list[dict] = []
    refused: list[dict] = []
    candidates = [folder / "manifest.json"]
    if (folder / task).is_symlink():
        refused.append({"path": f"{task}/", "n_bytes": 0, "bound": 0, "reason": "a link"})
    else:
        for directory, dirnames, filenames in os.walk(folder / task):
            for name in sorted(dirnames):
                if (Path(directory) / name).is_symlink():
                    candidates.append(Path(directory) / name)
            candidates += [Path(directory) / name for name in sorted(filenames)]
    for source in candidates:
        path = source.relative_to(folder).as_posix()
        bound, refusal = _bound(path, bounds)
        if source.is_symlink():
            refused.append({"path": path, "n_bytes": 0, "bound": bound, "reason": "a link"})
            continue
        if not source.is_file():
            continue
        size = source.stat().st_size
        if refusal is None and size > bound:
            refused.append({"path": path, "n_bytes": size, "bound": bound,
                            "reason": f"{size} bytes, over its bound of {bound}"})
            continue
        if refusal is not None:
            refused.append({"path": path, "n_bytes": size, "bound": bound, "reason": refusal})
            continue
        body = source.read_bytes()
        if len(body) > bound:
            refusal = f"{len(body)} bytes, over its bound of {bound}"
        elif path.endswith(".png") and not body.startswith(PNG_SIGNATURE):
            refusal = "not a PNG"
        if refusal is not None:
            refused.append({"path": path, "n_bytes": len(body), "bound": bound, "reason": refusal})
            continue
        destination = target / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        partial = destination.with_name(destination.name + ".partial")
        partial.write_bytes(body)
        partial.rename(destination)
        destination.chmod(0o444)
        files.append({"path": path, "n_bytes": len(body), "sha256": hashlib.sha256(body).hexdigest()})
    return files, refused


def _refused(stderr: str) -> str:
    """Exit 5's reason: the reader's own message, from stderr's last line
    that says it refused (the file's path cut off), or stderr whole."""
    lines = [line for line in stderr.splitlines() if line.startswith(REFUSED_LINE)]
    if lines:
        _path, sep, message = lines[-1][len(REFUSED_LINE):].partition(": ")
        if sep:
            return REFUSED_REASON + message
    return f"wlxe exited {REFUSED_EXIT} (the reader refused the file)\n{stderr}".rstrip("\n")


def _run_wlxe(line: list[str], timeout_s: float, home: Path, pidfile: Path) -> tuple[int | None, str]:
    """`(exit code, stderr's last part)`; `None` when killed at the limit.
    `wlxe` runs in `home`, which is also its `HOME`, so it reads no
    configuration file of the daemon's (spec section 5.3: it has no
    credentials). Its process group is killed when it ends, so nothing it
    started outlives it. While it runs, `pidfile` names its process group,
    so a daemon killed outright leaves a record of it (`kill_left`).
    `OSError` when it cannot be started."""
    environment = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(home)}
    pidfile.parent.mkdir(parents=True, exist_ok=True)
    process = subprocess.Popen(line, start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.PIPE, env=environment, cwd=home)
    try:
        pidfile.write_text(f"{process.pid}\n")
    except OSError:
        # No wlxe runs unrecorded (the final review's minor 3).
        _kill_group(process.pid)
        process.communicate()
        raise
    try:
        _, stderr = process.communicate(timeout=timeout_s)
        code: int | None = process.returncode
    except subprocess.TimeoutExpired:
        _kill_group(process.pid)
        _, stderr = process.communicate()
        code = None
    _kill_group(process.pid)
    pidfile.unlink(missing_ok=True)
    return code, stderr[-STDERR_TAIL:].decode("utf-8", "replace")


def kill_left(root: Path, job_id: int) -> None:
    """Kill the wlxe a daemon killed outright left running for `job_id`, as
    `<root>/running/<job_id>.pid` names it, then remove the file. Killed only
    while that process is alive and its command line names `wlxe`: after a
    reboot the number may be another program's (minor 7)."""
    pidfile = Path(root) / "running" / f"{job_id}.pid"
    try:
        pid = int(pidfile.read_text().strip())
    except (OSError, ValueError):
        pidfile.unlink(missing_ok=True)
        return
    # `-ww`: Linux's ps cuts the line to $COLUMNS otherwise, and `wlxe`
    # sits far into a long environment path (CI run 48017936435).
    command = subprocess.run(["ps", "-ww", "-o", "command=", "-p", str(pid)], capture_output=True, text=True).stdout
    if "wlxe" in command:
        _kill_group(pid)
    pidfile.unlink(missing_ok=True)


def _kill_group(pgid: int) -> None:
    try:
        os.killpg(pgid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def _record_tasks(job: dict, covered: list[str], rows: dict, *, tree: Path, subject: str, identifier: str,
                  root: Path, bounds: dict[str, int], commits: dict, prefix: str) -> int:
    """Every covered task's result, its frozen copy and parts, and the job
    finished, in one transaction. On any failure nothing of it is kept: the
    copies made are removed and the job finishes with one error naming the
    failure, never to be run again by itself (spec section 5.4)."""
    import datajoint as dj

    from wl_xpreproc.schema import behaviour

    made: list[Path] = []
    try:
        with dj.conn().transaction:
            for task in covered:
                row = rows[task]
                if not _valid_task(task):
                    raise ValueError(f"wl-xeval's manifest names a task {task!r} that is not a task name")
                if row.get("status") == "analyzed":
                    result_id = _insert_result(job, task=task, outcome="ok", commits=commits)
                    made.append(root / "results" / str(result_id))
                    files, refused = freeze(tree, subject, identifier, task, result_id, bounds, root)
                    for entry in files:
                        behaviour.BehaviourResult.File.insert1({"result_id": result_id, **entry})
                    for entry in refused:
                        behaviour.BehaviourResult.Refused.insert1({"result_id": result_id, **entry})
                else:
                    parts = [row.get("reason") or "", *(row.get("lines") or [])]
                    _insert_result(job, task=task, outcome="not_analysed", commits=commits,
                                   status=str(row.get("status"))[:32],
                                   reason="\n".join(str(part) for part in parts).strip("\n"))
            _finish(job)
    except Exception as exc:  # noqa: BLE001 -- recorded as the job's one error, below
        for folder in made:
            shutil.rmtree(folder, ignore_errors=True)
        return record_error(job, f"recording wlxe's results failed: {type(exc).__name__}: {exc}", commits, prefix)
    return len(covered)


def run_job(job: dict, config: BehaviourConfig, code: Code, prefix: str = DEFAULT_PREFIX) -> int | None:
    """Run `job`, record its results and finish it; returns how many results
    it wrote, or None when its file is not placed (the job then waits).
    Raises only what recording an error cannot survive, such as a lost
    database connection: the stage then leaves the job waiting."""
    from wl_xpreproc.nwb.publish import current_placement
    from wl_xpreproc.schema import behaviour
    from wl_xpreproc.schema import nwb as nwb_schema

    behaviour.activate(prefix=prefix)
    nwb_schema.activate(prefix=prefix)
    activation = {k: job[k] for k in _ACTIVATION}
    commits = code.commits
    placement = current_placement(activation)
    if placement is None:
        return None
    share = {"slow": config.slow, "fast": config.fast}.get(placement["tier"])
    if share is None:
        return record_error(job, f"the file is on the {placement['tier']} share, which this host is not given",
                            commits, prefix)
    nwb = share.local(placement["path"])
    identifier = (nwb_schema.NwbFile & activation).fetch1("nwb_identifier")
    subject = job["subject"]
    root = Path(config.root)
    (root / "reports").mkdir(parents=True, exist_ok=True)
    home = root / "home"
    home.mkdir(exist_ok=True)
    tree = root / "side" / str(job["job_id"]) if job["tree"] == "side" else root / "reports"
    if job["tree"] == "side":
        # Spec section 5.3: a fresh, empty side tree, on every run (minor 8).
        shutil.rmtree(tree, ignore_errors=True)
    tree.mkdir(parents=True, exist_ok=True)

    try:
        exit_code, stderr = _run_wlxe(argv(job, config, code, nwb, {"subject": subject, "identifier": identifier}),
                                      config.timeout_s, home, root / "running" / f"{job['job_id']}.pid")
    except OSError as exc:
        return record_error(job, f"wlxe could not be started: {exc}", commits, prefix)
    if exit_code is None:
        reason = f"wlxe was still running after {config.timeout_s:g} s and was killed, with its children"
        return record_error(job, f"{reason}\n{stderr}".rstrip("\n"), commits, prefix)
    if exit_code == 3:
        return record_error(job, P1_REASON, commits, prefix)
    if exit_code == REFUSED_EXIT:
        return record_error(job, _refused(stderr), commits, prefix)
    if exit_code != 0:
        return record_error(job, f"wlxe exited {exit_code}\n{stderr}".rstrip("\n"), commits, prefix)

    # Minor 3: nothing is read, nor the lock taken, through a link (the
    # final review's minor 5: a dangling one would raise outside any handler).
    if any(path.is_symlink() for path in (tree / subject, tree / subject / identifier,
                                          tree / subject / identifier / "manifest.json")):
        return record_error(job, "wlxe's report folder or manifest for this file is a link, so nothing was read "
                            "from it", commits, prefix)
    # Minor 2: the manifest that decides the outcomes, and every copy made
    # from it, are read under one hold of wl-xeval's lock.
    try:
        with identifier_lock(tree, subject, identifier, config.timeout_s):
            return _read_and_record(job, code, tree=tree, subject=subject, identifier=identifier, root=root,
                                    prefix=prefix)
    except LockHeld as exc:
        return record_error(job, str(exc), commits, prefix)


def _read_and_record(job: dict, code: Code, *, tree: Path, subject: str, identifier: str,
                     root: Path, prefix: str) -> int:
    """The results of the run whose report tree is `tree`; the caller holds
    the identifier's lock."""
    commits = code.commits
    try:
        manifest = json.loads((tree / subject / identifier / "manifest.json").read_text())
        rows = _this_run(manifest)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return record_error(job, f"wlxe exited 0 but its manifest.json could not be read: {exc}", commits, prefix)
    if job["origin"] == "wl_works":
        if job["task"] not in rows:
            return record_error(job, f"task {job['task']!r} is not recorded in this file", commits, prefix,
                                task=job["task"])
        covered = [job["task"]]
    else:
        covered = sorted(rows)
    if not covered:
        # Spec section 4: a job that ends before writing any task folder is
        # one result with no task (the final review's I1).
        return record_error(job, "wlxe wrote no task's report: the file records no task wl-xeval reads",
                            commits, prefix)
    return _record_tasks(job, covered, rows, tree=tree, subject=subject, identifier=identifier, root=root,
                         bounds=bounds_for(code.xeval), commits=commits, prefix=prefix)
