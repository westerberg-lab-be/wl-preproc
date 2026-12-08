"""One behaviour job: `wlxe` in its own process, its outcomes, the frozen copy
(design spec `2026-12-07-behaviour-job-design.md` sections 5.3, 5.4 and 6),
with `stand_in_wlxe.py` in place of wl-xeval."""

from __future__ import annotations

import hashlib
import json
import os
import stat
import sys
import time
from pathlib import Path

import pytest

from tests.behaviour.helpers import NOW, placed_canonical

STAND_IN = Path(__file__).with_name("stand_in_wlxe.py")
P1 = "wl-xeval cannot read this file: wl-xpreproc publishes no NWB reader yet (wl-xeval's ask P1)"


@pytest.fixture
def setting(tmp_path):
    """`(config, code, xtasks)`: a root, the slow and fast shares, and a
    `Code` whose `wlxe` is the stand-in, launched by this interpreter."""
    from wl_xpreproc.behaviour.code import BehaviourConfig, Code
    from wl_xpreproc.nwb.publish import Share

    wlxe = tmp_path / "bin" / "wlxe"
    wlxe.parent.mkdir()
    wlxe.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{STAND_IN}" "$@"\n')
    wlxe.chmod(0o755)
    xtasks, xeval = tmp_path / "xtasks", tmp_path / "xeval"
    xtasks.mkdir()
    (xeval / "docs" / "schemas").mkdir(parents=True)
    (xeval / "docs" / "schemas" / "block_numbers.json").write_text(json.dumps({"x-max-bytes": 1000}))
    config = BehaviourConfig(root=tmp_path / "root", timeout_s=30.0,
                             slow=Share("slow", tmp_path / "slow", "nas", "slow"),
                             fast=Share("fast", tmp_path / "fast", "nas", "fast"))
    code = Code(wlxe=wlxe, xtasks=xtasks, library=tmp_path / "library.bib", xeval=xeval,
                commits={"wl_xeval": "e" * 40, "wl_xtasks": "t" * 40, "wl_xcon": "c" * 40, "wl_xpreproc": "p" * 40})
    return config, code, xtasks


def _stand_in(xtasks: Path, mode: str, key: dict, tasks=("popout",)) -> None:
    (xtasks / "stand_in_mode").write_text(mode)
    (xtasks / "stand_in_identity.json").write_text(json.dumps({
        "subject": key["subject"], "identifier": f"{key['subject']}_2027-01-05_01_m1_a1", "tasks": list(tasks)}))


def _job(key: dict, *, origin="wl_works", task="popout", run_numbers=(1, 2), tree="live") -> dict:
    import datajoint as dj

    from wl_xpreproc.schema import behaviour

    behaviour.BehaviourJob.insert1({**key, "origin": origin, "task": task if origin == "wl_works" else None,
                                    "run_numbers": json.dumps(list(run_numbers)) if origin == "wl_works" else None,
                                    "tree": tree, "state": "running", "requested_at": NOW, "started_at": NOW})
    job_id = int(dj.conn().query("SELECT LAST_INSERT_ID()").fetchone()[0])
    return (behaviour.BehaviourJob & {"job_id": job_id}).fetch1()


def _results(job: dict) -> list[dict]:
    from wl_xpreproc.schema import behaviour

    return (behaviour.BehaviourResult & {"job_id": job["job_id"]}).to_dicts(order_by="result_id")


def _files(result: dict) -> dict[str, dict]:
    from wl_xpreproc.schema import behaviour

    return {row["path"]: row for row in (behaviour.BehaviourResult.File & {"result_id": result["result_id"]}).to_dicts()}


def _refused(result: dict) -> list[dict]:
    from wl_xpreproc.schema import behaviour

    return [{k: row[k] for k in ("path", "n_bytes", "bound", "reason")}
            for row in (behaviour.BehaviourResult.Refused & {"result_id": result["result_id"]}).to_dicts(
                order_by="path")]


def _placed(subject, prefix, config, **kwargs):
    return placed_canonical(subject, prefix=prefix, share_root=config.slow.mount, runs={1: "popout", 2: "popout"},
                            **kwargs)


def test_ok_freezes_each_task_with_its_hashes(dj_conn, prefix, setting):
    from wl_xpreproc.behaviour.run import run_job

    config, code, xtasks = setting
    key = _placed("bhvrun1", prefix, config)
    _stand_in(xtasks, "ok", key)
    job = _job(key)
    assert run_job(job, config, code, prefix=prefix) == 1
    [result] = _results(job)
    assert result["outcome"] == "ok" and result["task"] == "popout"
    assert result["commit_wl_xeval"] == "e" * 40 and result["commit_wl_xpreproc"] == "p" * 40
    files = _files(result)
    assert set(files) == {"manifest.json", "popout/report.json", "popout/behavior_summary/numbers.json",
                          "popout/behavior_summary/rate.png"}
    for path, row in files.items():
        copy = config.root / "results" / str(result["result_id"]) / path
        assert hashlib.sha256(copy.read_bytes()).hexdigest() == row["sha256"]
        assert copy.stat().st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH) == 0


def test_no_declaration_is_not_analysed_with_its_status(dj_conn, prefix, setting):
    from wl_xpreproc.behaviour.run import run_job

    config, code, xtasks = setting
    key = _placed("bhvrun2", prefix, config)
    _stand_in(xtasks, "no_declaration", key, tasks=("popout", "rf_map"))
    job = _job(key, origin="auto")
    assert run_job(job, config, code, prefix=prefix) == 2
    results = _results(job)
    assert [(r["task"], r["outcome"], r["status"]) for r in results] == [
        ("popout", "not_analysed", "no_declaration"), ("rf_map", "not_analysed", "no_declaration")]
    assert "no analysis.toml" in results[0]["reason"]
    assert _files(results[0]) == {}


def test_exit_3_names_p1(dj_conn, prefix, setting):
    from wl_xpreproc.behaviour.run import run_job

    config, code, xtasks = setting
    key = _placed("bhvrun3", prefix, config)
    _stand_in(xtasks, "exit3", key)
    job = _job(key)
    run_job(job, config, code, prefix=prefix)
    [result] = _results(job)
    assert (result["outcome"], result["reason"], result["task"]) == ("error", P1, None)


def test_a_refused_file_is_recorded_in_the_readers_words(dj_conn, prefix, setting):
    from wl_xpreproc.behaviour.run import REFUSED_EXIT, run_job

    config, code, xtasks = setting
    key = _placed("bhvrfd1", prefix, config)
    _stand_in(xtasks, "refused", key)
    job = _job(key)
    run_job(job, config, code, prefix=prefix)
    [result] = _results(job)

    assert REFUSED_EXIT == 5
    assert (result["outcome"], result["reason"], result["task"]) == (
        "error", "wl-xeval's reader refused this file: LayoutUnknown: /x/y.nwb carries layout 99", None)


def test_exit_5_without_its_line_keeps_stderr(dj_conn, prefix, setting):
    from wl_xpreproc.behaviour.run import run_job

    config, code, xtasks = setting
    key = _placed("bhvrfd2", prefix, config)
    _stand_in(xtasks, "exit5_bare", key)
    job = _job(key)
    run_job(job, config, code, prefix=prefix)
    [result] = _results(job)

    assert result["reason"] == "wlxe exited 5 (the reader refused the file)\nsomething else went wrong"


def test_other_exits_carry_the_stderr_tail(dj_conn, prefix, setting):
    from wl_xpreproc.behaviour.run import run_job

    config, code, xtasks = setting
    key = _placed("bhvrun4", prefix, config)
    _stand_in(xtasks, "exit1", key)
    job = _job(key)
    run_job(job, config, code, prefix=prefix)
    [result] = _results(job)
    assert result["outcome"] == "error" and result["reason"].startswith("wlxe exited 1")
    assert result["reason"].rstrip().endswith("THE-LAST-LINE")
    assert len(result["reason"].encode()) <= 65536 + 200


def test_a_hang_is_killed_with_its_children(dj_conn, prefix, setting):
    """Review Focus 4."""
    import dataclasses

    from wl_xpreproc.behaviour.run import run_job

    config, code, xtasks = setting
    config = dataclasses.replace(config, timeout_s=3.0)
    key = _placed("bhvrun5", prefix, config)
    _stand_in(xtasks, "fork_and_hang", key)
    job = _job(key)
    run_job(job, config, code, prefix=prefix)
    [result] = _results(job)
    assert result["outcome"] == "error" and "3" in result["reason"] and "killed" in result["reason"]
    child = int((config.root / "reports" / "child.pid").read_text())
    for _ in range(50):
        try:
            os.kill(child, 0)
        except ProcessLookupError:
            break
        time.sleep(0.1)
    else:
        pytest.fail(f"wlxe's child {child} outlived the kill")


@pytest.mark.parametrize("mode", ["oversize", "bad_png"])
def test_an_oversize_file_and_a_bad_png_are_refused_whole(dj_conn, prefix, setting, mode):
    from wl_xpreproc.behaviour.run import run_job
    from wl_xpreproc.schema import behaviour

    config, code, xtasks = setting
    key = _placed(f"bhvr{mode[:4]}", prefix, config)
    _stand_in(xtasks, mode, key)
    job = _job(key)
    run_job(job, config, code, prefix=prefix)
    [result] = _results(job)
    refused = {row["path"]: row for row in (behaviour.BehaviourResult.Refused & {"result_id": result["result_id"]}).to_dicts()}
    path = "popout/behavior_summary/numbers.json" if mode == "oversize" else "popout/behavior_summary/rate.png"
    assert set(refused) == {path}
    assert path not in _files(result)
    assert not (config.root / "results" / str(result["result_id"]) / path).exists()
    if mode == "oversize":
        assert (refused[path]["n_bytes"], refused[path]["bound"]) == (2000, 1000)


def test_a_side_job_writes_only_its_side_tree(dj_conn, prefix, setting):
    from wl_xpreproc.behaviour.run import run_job

    config, code, xtasks = setting
    key = _placed("bhvrun6", prefix, config)
    _stand_in(xtasks, "ok", key)
    job = _job(key, run_numbers=(1,), tree="side")
    run_job(job, config, code, prefix=prefix)
    argv = json.loads((config.root / "side" / str(job["job_id"]) / "argv.json").read_text())
    assert argv[argv.index("--reports") + 1] == str(config.root / "side" / str(job["job_id"]))
    assert argv[argv.index("--past-from") + 1] == str(config.root / "reports")
    assert argv[argv.index("--runs") + 1] == "1" and argv[argv.index("--task") + 1] == "popout"
    assert list((config.root / "reports").iterdir()) == []
    assert [r["outcome"] for r in _results(job)] == ["ok"]


def test_the_file_is_read_where_it_is_now(dj_conn, prefix, setting):
    """Review Focus 5."""
    from wl_xpreproc.behaviour.run import run_job
    from wl_xpreproc.nwb.publish import insert_change

    config, code, xtasks = setting
    key = _placed("bhvrun7", prefix, config)
    _stand_in(xtasks, "ok", key)
    job = _job(key)
    relative = "nwb/bhvrun7/moved.nwb"
    (config.fast.mount / relative).parent.mkdir(parents=True)
    (config.fast.mount / relative).write_bytes(b"x")
    insert_change(key, "moved", {"tier": "fast", "host": "nas", "share": "fast", "path": relative, "n_bytes": 1})
    run_job(job, config, code, prefix=prefix)
    argv = json.loads((config.root / "reports" / "argv.json").read_text())
    assert argv[argv.index("--nwb") + 1] == str(config.fast.mount / relative)


def test_a_second_run_leaves_the_first_copy_unchanged(dj_conn, prefix, setting):
    from wl_xpreproc.behaviour.run import run_job

    config, code, xtasks = setting
    key = _placed("bhvrun8", prefix, config)
    _stand_in(xtasks, "ok", key)
    first_job = _job(key)
    run_job(first_job, config, code, prefix=prefix)
    [first] = _results(first_job)
    before = {path: (config.root / "results" / str(first["result_id"]) / path).read_bytes()
              for path in _files(first)}
    second_job = _job(key)
    run_job(second_job, config, code, prefix=prefix)
    [second] = _results(second_job)
    assert second["result_id"] != first["result_id"]
    assert _files(second)["popout/report.json"]["sha256"] != _files(first)["popout/report.json"]["sha256"]
    for path, content in before.items():
        assert (config.root / "results" / str(first["result_id"]) / path).read_bytes() == content


def test_a_task_the_file_does_not_record_is_wlxes_own_error(dj_conn, prefix, setting):
    """Minor 11: wl-xeval refuses a task the file does not record (exit 1,
    its own words last on stderr); the stand-in does the same."""
    from wl_xpreproc.behaviour.run import run_job

    config, code, xtasks = setting
    key = _placed("bhvrun9", prefix, config)
    _stand_in(xtasks, "ok", key)
    job = _job(key, task="search")
    run_job(job, config, code, prefix=prefix)
    [result] = _results(job)
    assert result["outcome"] == "error" and result["task"] is None
    assert result["reason"].startswith("wlxe exited 1\n")
    assert result["reason"].endswith("the file records no task 'search'; it records popout")


def _identifier_folder(config, key) -> Path:
    return Path(config.root) / "reports" / key["subject"] / f"{key['subject']}_2027-01-05_01_m1_a1"


def test_rows_an_earlier_run_left_are_not_this_runs(dj_conn, prefix, setting):
    """Minor 1: wl-xeval keeps the rows of tasks it did not run this time;
    only rows stamped with this run's `created_at` become results."""
    from wl_xpreproc.behaviour.run import run_job

    config, code, xtasks = setting
    key = _placed("bhvrn14", prefix, config)
    folder = _identifier_folder(config, key)
    folder.mkdir(parents=True)
    (folder / "manifest.json").write_text(json.dumps({
        "created_at": "2026-01-01T00:00:00+00:00",
        "tasks": [{"task": "rf_map", "status": "analyzed", "run_at": "2026-01-01T00:00:00+00:00"}]}))
    _stand_in(xtasks, "ok", key)
    job = _job(key, origin="auto")
    run_job(job, config, code, prefix=prefix)
    assert [result["task"] for result in _results(job)] == ["popout"]


def test_a_manifest_with_no_run_stamps_is_one_error(dj_conn, prefix, setting, monkeypatch):
    """Review Focus 1: a manifest from a wl-xeval that stamps no run has no
    row of this run's: one error, never a crash."""
    from wl_xpreproc.behaviour import run

    config, code, xtasks = setting
    key = _placed("bhvrn15", prefix, config)

    def unstamped(line, timeout_s, home, *args, **kwargs):
        folder = _identifier_folder(config, key)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "manifest.json").write_text(json.dumps({"tasks": [{"task": "popout", "status": "analyzed"}]}))
        return 0, ""

    monkeypatch.setattr(run, "_run_wlxe", unstamped)
    job = _job(key, origin="auto")
    run.run_job(job, config, code, prefix=prefix)
    [result] = _results(job)
    assert result["outcome"] == "error"
    assert result["reason"] == "wlxe wrote no task's report: the file records no task wl-xeval reads"


def test_an_unplaced_file_waits(dj_conn, prefix, setting):
    from wl_xpreproc.behaviour.run import run_job

    config, code, xtasks = setting
    key = _placed("bhvrn10", prefix, config, placed=False)
    job = _job(key)
    assert run_job(job, config, code, prefix=prefix) is None
    assert _results(job) == []


def _state(job: dict) -> str:
    from wl_xpreproc.schema import behaviour

    return (behaviour.BehaviourJob & {"job_id": job["job_id"]}).fetch1("state")


def test_run_job_finishes_the_job_with_its_results(dj_conn, prefix, setting):
    from wl_xpreproc.behaviour.run import run_job

    config, code, xtasks = setting
    key = _placed("bhvrn11", prefix, config)
    _stand_in(xtasks, "ok", key)
    job = _job(key)
    run_job(job, config, code, prefix=prefix)
    assert _state(job) == "finished"


def test_a_file_with_no_tasks_is_one_error(dj_conn, prefix, setting):
    """The review's I1: wlxe exits 0 with a manifest of no rows."""
    from wl_xpreproc.behaviour.run import run_job

    config, code, xtasks = setting
    key = _placed("bhvrn12", prefix, config)
    _stand_in(xtasks, "ok", key, tasks=())
    job = _job(key, origin="auto")
    assert run_job(job, config, code, prefix=prefix) == 1
    [result] = _results(job)
    assert (result["outcome"], result["task"]) == ("error", None)
    assert result["reason"] == "wlxe wrote no task's report: the file records no task wl-xeval reads"
    assert _state(job) == "finished"


def test_a_failure_while_recording_leaves_one_error_and_no_copies(dj_conn, prefix, setting, monkeypatch):
    """The review's I2: a job's results are written all together or not at
    all, and a copy made for results that were rolled back is removed."""
    from wl_xpreproc.behaviour import run

    config, code, xtasks = setting
    key = _placed("bhvrn13", prefix, config)
    _stand_in(xtasks, "ok", key, tasks=("popout", "rf_map"))
    real_freeze = run.freeze
    calls = []

    def freeze_then_fail(*args, **kwargs):
        calls.append(args)
        out = real_freeze(*args, **kwargs)
        if len(calls) == 2:
            raise OSError("the disk went away")
        return out

    monkeypatch.setattr(run, "freeze", freeze_then_fail)
    job = _job(key, origin="auto")
    assert run.run_job(job, config, code, prefix=prefix) == 1
    [result] = _results(job)
    assert (result["outcome"], result["task"]) == ("error", None)
    assert result["reason"] == "recording wlxe's results failed: OSError: the disk went away"
    assert _state(job) == "finished"
    assert sorted(p.name for p in (config.root / "results").iterdir()) == []


def test_a_wlxe_that_cannot_start_is_an_error(dj_conn, prefix, setting):
    import dataclasses

    from wl_xpreproc.behaviour.run import run_job

    config, code, xtasks = setting
    key = _placed("bhvrn14", prefix, config)
    _stand_in(xtasks, "ok", key)
    job = _job(key)
    run_job(job, config, dataclasses.replace(code, wlxe=config.root / "no-such-wlxe"), prefix=prefix)
    [result] = _results(job)
    assert result["outcome"] == "error" and result["reason"].startswith("wlxe could not be started: ")
    assert _state(job) == "finished"


def test_wlxe_runs_away_from_the_daemons_home_and_folder(dj_conn, prefix, setting):
    """Spec section 5.3: it has no credentials, so it reads no config file
    from the daemon's home or working folder."""
    import os

    from wl_xpreproc.behaviour.run import run_job

    config, code, xtasks = setting
    key = _placed("bhvrn15", prefix, config)
    _stand_in(xtasks, "ok", key)
    run_job(_job(key), config, code, prefix=prefix)
    where = json.loads((config.root / "reports" / "where.json").read_text())
    assert Path(where["home"]).resolve() == (config.root / "home").resolve()
    assert Path(where["cwd"]).resolve() == (config.root / "home").resolve()
    assert where["home"] != os.environ.get("HOME")


def test_a_child_left_after_a_normal_exit_is_killed(dj_conn, prefix, setting):
    """Review Focus 4, after an exit rather than a hang."""
    from wl_xpreproc.behaviour.run import run_job

    config, code, xtasks = setting
    key = _placed("bhvrn16", prefix, config)
    _stand_in(xtasks, "fork_and_exit", key)
    job = _job(key)
    run_job(job, config, code, prefix=prefix)
    assert [r["outcome"] for r in _results(job)] == ["ok"]
    child = int((config.root / "reports" / "child.pid").read_text())
    for _ in range(50):
        try:
            os.kill(child, 0)
        except ProcessLookupError:
            break
        time.sleep(0.1)
    else:
        pytest.fail(f"wlxe's child {child} outlived wlxe")


def test_the_manifest_is_read_under_the_lock(dj_conn, prefix, setting, monkeypatch):
    """Minor 2: the manifest that decides the outcomes is read under
    wl-xeval's identifier lock, so a wlxe holding it is waited for."""
    import fcntl
    import threading

    from wl_xpreproc.behaviour import run

    config, code, xtasks = setting
    key = _placed("bhvrn16", prefix, config)
    _stand_in(xtasks, "ok", key)
    real = run._run_wlxe
    held = threading.Event()

    def rewrite_under_the_lock():
        folder = _identifier_folder(config, key)
        with open(folder.parent / f".{folder.name}.lock", "a") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            held.set()
            time.sleep(0.5)
            manifest = json.loads((folder / "manifest.json").read_text())
            for row in manifest["tasks"]:
                row["status"] = "no_declaration"
            (folder / "manifest.json").write_text(json.dumps(manifest))
            fcntl.flock(handle, fcntl.LOCK_UN)

    def run_then_hold(*args, **kwargs):
        out = real(*args, **kwargs)
        threading.Thread(target=rewrite_under_the_lock).start()
        held.wait(10)
        return out

    monkeypatch.setattr(run, "_run_wlxe", run_then_hold)
    job = _job(key, origin="auto")
    run.run_job(job, config, code, prefix=prefix)
    [result] = _results(job)
    assert result["outcome"] == "not_analysed"


def test_a_linked_identifier_folder_is_an_error(dj_conn, prefix, setting):
    """Minor 3: nothing is read through a linked identifier folder."""
    from wl_xpreproc.behaviour.run import run_job

    config, code, xtasks = setting
    key = _placed("bhvrn17", prefix, config)
    _stand_in(xtasks, "link_identifier", key)
    job = _job(key, origin="auto")
    run_job(job, config, code, prefix=prefix)
    [result] = _results(job)
    assert result["outcome"] == "error" and "is a link" in result["reason"]


def test_a_linked_task_folder_is_refused_whole(dj_conn, prefix, setting):
    """Minor 3: a linked task folder is one refusal; nothing under it is copied."""
    from wl_xpreproc.behaviour.run import run_job

    config, code, xtasks = setting
    key = _placed("bhvrn18", prefix, config)
    _stand_in(xtasks, "link_task", key)
    job = _job(key, origin="auto")
    run_job(job, config, code, prefix=prefix)
    [result] = _results(job)
    assert result["outcome"] == "ok" and set(_files(result)) == {"manifest.json"}
    assert _refused(result) == [{"path": "popout/", "n_bytes": 0, "bound": 0, "reason": "a link"}]


def test_an_oversize_file_is_refused_unread(dj_conn, prefix, setting, monkeypatch):
    """Minor 4: a file over its bound is refused from its size, never read."""
    from wl_xpreproc.behaviour.run import run_job

    config, code, xtasks = setting
    key = _placed("bhvrn19", prefix, config)
    _stand_in(xtasks, "oversize", key)
    real = Path.read_bytes

    def read_bytes(self):
        assert self.name != "numbers.json", "an oversize file was read"
        return real(self)

    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    job = _job(key, origin="auto")
    run_job(job, config, code, prefix=prefix)
    [result] = _results(job)
    assert result["outcome"] == "ok"
    assert "popout/behavior_summary/numbers.json" in [row["path"] for row in _refused(result)]


def _command(pid: int) -> str:
    import subprocess

    return subprocess.run(["ps", "-ww", "-o", "command=", "-p", str(pid)], capture_output=True, text=True).stdout


def test_a_side_job_starts_from_an_empty_tree(dj_conn, prefix, setting):
    """Minor 8: spec section 5.3's "a fresh, empty side tree", on every run."""
    from wl_xpreproc.behaviour.run import run_job

    config, code, xtasks = setting
    key = _placed("bhvrn20", prefix, config)
    _stand_in(xtasks, "ok", key)
    job = _job(key, tree="side", run_numbers=(1,))
    side = Path(config.root) / "side" / str(job["job_id"])
    side.mkdir(parents=True)
    (side / "stale.txt").write_text("left by an earlier run")
    run_job(job, config, code, prefix=prefix)
    assert not (side / "stale.txt").exists()


def test_the_running_wlxe_is_named_by_a_pid_file(dj_conn, prefix, setting):
    """Minor 7: while wlxe runs, `<root>/running/<job_id>.pid` names its
    process group; it is gone once the job is done."""
    import dataclasses
    import threading

    from wl_xpreproc.behaviour.run import run_job

    config, code, xtasks = setting
    config = dataclasses.replace(config, timeout_s=2.0)
    key = _placed("bhvrn21", prefix, config)
    _stand_in(xtasks, "hang", key)
    job = _job(key, origin="auto")
    pidfile = Path(config.root) / "running" / f"{job['job_id']}.pid"
    seen: dict = {}
    done = threading.Event()

    def watch():
        while not done.is_set():
            if pidfile.exists() and "pid" not in seen:
                text = pidfile.read_text().strip()
                if text:
                    seen["pid"] = int(text)
                    seen["command"] = _command(seen["pid"])
            time.sleep(0.05)

    watcher = threading.Thread(target=watch)
    watcher.start()
    try:
        run_job(job, config, code, prefix=prefix)
    finally:
        done.set()
        watcher.join()
    assert "pid" in seen and "wlxe" in seen["command"]
    assert not pidfile.exists()


def _after_wlxe(monkeypatch, then):
    """`run._run_wlxe` runs the stand-in, then `then()`, before the job reads."""
    from wl_xpreproc.behaviour import run

    real = run._run_wlxe

    def run_then(*args, **kwargs):
        out = real(*args, **kwargs)
        then()
        return out

    monkeypatch.setattr(run, "_run_wlxe", run_then)


def test_a_manifest_of_the_wrong_shape_is_one_error(dj_conn, prefix, setting, monkeypatch):
    """The final review's Important 1: a manifest whose rows are not objects
    is one error that finishes the job, never an exception that re-runs it."""
    from wl_xpreproc.behaviour.run import run_job

    config, code, xtasks = setting
    key = _placed("bhvrn22", prefix, config)
    _stand_in(xtasks, "ok", key)
    folder = _identifier_folder(config, key)
    _after_wlxe(monkeypatch, lambda: (folder / "manifest.json").write_text(
        json.dumps({"created_at": "x", "tasks": ["popout"]})))
    job = _job(key, origin="auto")
    run_job(job, config, code, prefix=prefix)
    [result] = _results(job)
    assert result["outcome"] == "error" and "manifest.json could not be read" in result["reason"]
    assert _state(job) == "finished"


def test_a_lock_held_past_the_limit_is_an_error(dj_conn, prefix, setting):
    """The final review's minor 1: the lock is waited for only within the
    job's time; a holder that never lets go stops one job, not the daemon."""
    import dataclasses
    import fcntl

    from wl_xpreproc.behaviour.run import run_job

    config, code, xtasks = setting
    config = dataclasses.replace(config, timeout_s=2.0)
    key = _placed("bhvrn23", prefix, config)
    _stand_in(xtasks, "ok", key)
    folder = _identifier_folder(config, key)
    folder.parent.mkdir(parents=True)
    with open(folder.parent / f".{folder.name}.lock", "a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        job = _job(key, origin="auto")
        began = time.monotonic()
        run_job(job, config, code, prefix=prefix)
        waited = time.monotonic() - began
    [result] = _results(job)
    assert result["outcome"] == "error" and "lock" in result["reason"] and waited < 10


def _dead(pid: int) -> bool:
    import subprocess

    state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return state == "" or state.startswith("Z")


def test_wlxe_is_killed_when_its_pid_file_cannot_be_written(dj_conn, prefix, setting, monkeypatch):
    """The final review's minor 3: no wlxe runs unrecorded."""
    import subprocess

    from wl_xpreproc.behaviour import run

    config, code, xtasks = setting
    key = _placed("bhvrn24", prefix, config)
    _stand_in(xtasks, "hang", key)
    started: list[int] = []
    real_popen = subprocess.Popen

    def popen(*args, **kwargs):
        process = real_popen(*args, **kwargs)
        started.append(process.pid)
        return process

    real_write = Path.write_text

    def write_text(self, *args, **kwargs):
        if self.suffix == ".pid":
            raise OSError("No space left on device")
        return real_write(self, *args, **kwargs)

    monkeypatch.setattr(run.subprocess, "Popen", popen)
    monkeypatch.setattr(Path, "write_text", write_text)
    job = _job(key, origin="auto")
    try:
        run.run_job(job, config, code, prefix=prefix)
    finally:
        monkeypatch.setattr(Path, "write_text", real_write)
        monkeypatch.setattr(run.subprocess, "Popen", real_popen)
    [pid] = started
    for _ in range(100):
        if _dead(pid):
            break
        time.sleep(0.05)
    alive = not _dead(pid)
    if alive:
        os.killpg(pid, 9)
    assert not alive
    [result] = _results(job)
    assert result["outcome"] == "error"


def test_a_dangling_subject_link_is_one_error(dj_conn, prefix, setting, monkeypatch):
    """The final review's minor 5: links are refused before the lock is taken."""
    import shutil

    from wl_xpreproc.behaviour.run import run_job

    config, code, xtasks = setting
    key = _placed("bhvrn25", prefix, config)
    _stand_in(xtasks, "ok", key)
    subject = Path(config.root) / "reports" / key["subject"]

    def dangle():
        shutil.rmtree(subject)
        subject.symlink_to(subject.parent / "nowhere")

    _after_wlxe(monkeypatch, dangle)
    job = _job(key, origin="auto")
    run_job(job, config, code, prefix=prefix)
    [result] = _results(job)
    assert result["outcome"] == "error" and "is a link" in result["reason"]


def test_a_linked_manifest_is_one_error(dj_conn, prefix, setting, monkeypatch):
    """The final review's minor 5: the manifest that decides the outcomes is
    never read through a link."""
    from wl_xpreproc.behaviour.run import run_job

    config, code, xtasks = setting
    key = _placed("bhvrn26", prefix, config)
    _stand_in(xtasks, "ok", key)
    manifest = _identifier_folder(config, key) / "manifest.json"

    def link():
        moved = manifest.parent.parent / "elsewhere.json"
        manifest.rename(moved)
        manifest.symlink_to(moved)

    _after_wlxe(monkeypatch, link)
    job = _job(key, origin="auto")
    run_job(job, config, code, prefix=prefix)
    [result] = _results(job)
    assert result["outcome"] == "error" and "is a link" in result["reason"]
