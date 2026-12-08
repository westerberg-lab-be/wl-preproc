"""The behaviour stage (design spec `2026-12-07-behaviour-job-design.md`
section 5.1): auto jobs, the host lock, and what a crash or a fetch failure
leaves. `resolve` and `run_job` are replaced: `test_code.py` and
`test_run.py` cover them."""

from __future__ import annotations

import datetime
import fcntl
import os
import time
from pathlib import Path

import pytest

from tests.behaviour.helpers import placed_canonical

COMMITS = {"wl_xeval": "e" * 40, "wl_xtasks": "t" * 40, "wl_xcon": "c" * 40, "wl_xpreproc": "p" * 40}


@pytest.fixture
def stage_setting(tmp_path, monkeypatch):
    """`(config, ran)`: `ran` lists the subject of each job `run_job` was
    handed, in order."""
    from wl_xpreproc.behaviour import stage
    from wl_xpreproc.behaviour.code import BehaviourConfig, Code
    from wl_xpreproc.nwb.publish import Share

    ran: list[str] = []
    code = Code(wlxe=tmp_path / "wlxe", xtasks=tmp_path, library=tmp_path / "library.bib", commits=COMMITS)
    monkeypatch.setattr(stage, "resolve", lambda config: code)

    def run_job(job, config, code, prefix):
        # As the real one does: its results and the job's finish together.
        from wl_xpreproc.schema import behaviour

        ran.append(job["subject"])
        behaviour.BehaviourJob.update1({"job_id": job["job_id"], "state": "finished"})
        return 1

    monkeypatch.setattr(stage, "run_job", run_job)
    config = BehaviourConfig(root=tmp_path / "root", slow=Share("slow", tmp_path / "slow", "nas", "slow"))
    return config, ran


def _jobs(subjects) -> list[dict]:
    from wl_xpreproc.schema import behaviour

    return (behaviour.BehaviourJob & [{"subject": s} for s in subjects]).to_dicts(order_by="job_id")


def _placed(subject, prefix, config, **kwargs):
    return placed_canonical(subject, prefix=prefix, share_root=config.slow.mount, runs={1: "popout"}, **kwargs)


def test_auto_jobs_are_queued_once_per_canonical_oldest_first(dj_conn, prefix, stage_setting):
    from wl_xpreproc.behaviour.stage import queue_auto, run_stage

    config, ran = stage_setting
    for subject, day in (("bhvstg2", 7), ("bhvstg1", 5), ("bhvstg3", 9)):
        _placed(subject, prefix, config, session_datetime=datetime.datetime(2027, 1, day, 9))
    _placed("bhvstgd", prefix, config, role="derivative")
    _placed("bhvstgu", prefix, config, placed=False)
    _placed("bhvstgm", prefix, config, demo=True, session_datetime=datetime.datetime(2027, 1, 11, 9))
    subjects = ("bhvstg1", "bhvstg2", "bhvstg3", "bhvstgd", "bhvstgu", "bhvstgm")
    queue_auto(prefix=prefix)
    jobs = _jobs(subjects)
    assert sorted(job["subject"] for job in jobs) == ["bhvstg1", "bhvstg2", "bhvstg3", "bhvstgm"]
    assert {(job["origin"], job["tree"], job["task"], job["run_numbers"], job["state"]) for job in jobs} == {
        ("auto", "live", None, None, "waiting")}
    assert queue_auto(prefix=prefix)[0] == 0
    written, errors = run_stage(config, prefix=prefix)
    assert errors == []
    assert [s for s in ran if s in subjects] == ["bhvstg1", "bhvstg2", "bhvstg3", "bhvstgm"]
    assert {job["state"] for job in _jobs(subjects)} == {"finished"}


def test_an_auto_key_is_the_files_own(dj_conn, prefix, stage_setting):
    from wl_xpreproc.behaviour.stage import auto_key
    from wl_xpreproc.schema import behaviour

    config, _ran = stage_setting
    key = _placed("bhvstgk", prefix, config)
    assert auto_key(key) == "auto-behaviour-bhvstgk-20270105T090000-1-1"
    long = {**key, "subject": "s" * 60}
    assert len(auto_key(long)) == 64 and auto_key(long) != auto_key({**long, "activation_id": 2})
    from wl_xpreproc.behaviour.stage import queue_auto

    queue_auto(prefix=prefix)
    [job] = _jobs(["bhvstgk"])
    assert (behaviour.BehaviourJob.Key & {"job_id": job["job_id"]}).fetch1("idempotency_key") == auto_key(key)


def test_a_job_left_running_by_a_crash_waits_again(dj_conn, prefix, stage_setting):
    """Review Focus 1."""
    from wl_xpreproc.behaviour.stage import queue_auto, run_stage
    from wl_xpreproc.schema import behaviour

    config, ran = stage_setting
    _placed("bhvstgc", prefix, config)
    queue_auto(prefix=prefix)
    [job] = _jobs(["bhvstgc"])
    behaviour.BehaviourJob.update1({"job_id": job["job_id"], "state": "running"})
    run_stage(config, prefix=prefix)
    assert "bhvstgc" in ran and _jobs(["bhvstgc"])[0]["state"] == "finished"


def test_a_busy_lock_runs_nothing(dj_conn, prefix, stage_setting):
    from wl_xpreproc.behaviour.stage import queue_auto, run_stage

    config, ran = stage_setting
    _placed("bhvstgl", prefix, config)
    queue_auto(prefix=prefix)
    config.root.mkdir(parents=True, exist_ok=True)
    with open(config.root / ".behaviour.lock", "a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        assert run_stage(config, prefix=prefix) == (0, ["Behaviour: another wlxpp process holds the behaviour lock"])
    assert ran == [] and _jobs(["bhvstgl"])[0]["state"] == "waiting"


def test_a_freed_session_is_still_analysed(dj_conn, prefix, stage_setting):
    from wl_xpreproc.behaviour.stage import queue_auto, run_stage
    from wl_xpreproc.schema import archive

    config, ran = stage_setting
    key = _placed("bhvstgf", prefix, config)
    archive.activate(prefix=prefix)
    archive.ScratchReclamation.insert1({"subject": key["subject"], "session_datetime": key["session_datetime"],
                                        "reclaimed_at": datetime.datetime(2027, 2, 1), "bytes_freed": 1})
    queue_auto(prefix=prefix)
    run_stage(config, prefix=prefix)
    assert "bhvstgf" in ran


def test_code_unavailable_is_an_error_result(dj_conn, prefix, stage_setting, monkeypatch):
    from wl_xpreproc.behaviour import stage
    from wl_xpreproc.behaviour.code import CodeUnavailable
    from wl_xpreproc.schema import behaviour

    config, ran = stage_setting

    def unavailable(config):
        raise CodeUnavailable("fetching wl-xtasks: could not resolve host")

    monkeypatch.setattr(stage, "resolve", unavailable)
    _placed("bhvstge", prefix, config)
    stage.queue_auto(prefix=prefix)
    written, _errors = stage.run_stage(config, prefix=prefix)
    [job] = _jobs(["bhvstge"])
    [result] = (behaviour.BehaviourResult & {"job_id": job["job_id"]}).to_dicts()
    assert job["state"] == "finished" and ran == []
    assert (result["outcome"], result["reason"], result["task"]) == (
        "error", "fetching wl-xtasks: could not resolve host", None)


def test_another_failure_leaves_the_job_waiting(dj_conn, prefix, stage_setting, monkeypatch):
    from wl_xpreproc.behaviour import stage

    config, _ran = stage_setting

    def broken(job, config, code, prefix):
        raise RuntimeError("disk full")

    monkeypatch.setattr(stage, "run_job", broken)
    _placed("bhvstgx", prefix, config)
    stage.queue_auto(prefix=prefix)
    _written, errors = stage.run_stage(config, prefix=prefix)
    assert any("disk full" in error for error in errors)
    assert _jobs(["bhvstgx"])[0]["state"] == "waiting"


def test_an_unplaced_job_is_not_started(dj_conn, prefix, stage_setting):
    """A wl.works job accepted before its file was placed waits."""
    import json

    from wl_xpreproc.behaviour.stage import run_stage
    from wl_xpreproc.schema import behaviour

    config, ran = stage_setting
    key = _placed("bhvstgw", prefix, config, placed=False)
    behaviour.BehaviourJob.insert1({**key, "origin": "wl_works", "task": "popout", "run_numbers": json.dumps([1]),
                                    "tree": "live", "state": "waiting",
                                    "requested_at": datetime.datetime(2027, 1, 6)})
    run_stage(config, prefix=prefix)
    assert "bhvstgw" not in ran and _jobs(["bhvstgw"])[0]["state"] == "waiting"


def test_rerun_queues_a_new_job(dj_conn, prefix, stage_setting):
    from wl_xpreproc.behaviour.stage import auto_key, queue_auto, rerun
    from wl_xpreproc.schema import behaviour

    config, _ran = stage_setting
    key = _placed("bhvstgr", prefix, config)
    queue_auto(prefix=prefix)
    job_id = rerun(key, prefix=prefix)
    jobs = _jobs(["bhvstgr"])
    assert len(jobs) == 2 and jobs[-1]["job_id"] == job_id and jobs[-1]["state"] == "waiting"
    assert (behaviour.BehaviourJob.Key & {"job_id": job_id}).fetch1("idempotency_key") == auto_key(key) + "-r1"
    assert queue_auto(prefix=prefix)[0] == 0


def test_run_once_runs_the_stage(dj_conn, prefix, stage_setting):
    from wl_xpreproc import daemon

    config, ran = stage_setting
    _placed("bhvstgo", prefix, config)
    without = daemon.run_once(prefix=prefix)
    assert without["behaviour"] is None and without["behaviour_queued"] is None
    manual = daemon.run_once(prefix=prefix, behaviour=config)
    assert manual["behaviour_queued"] is None and "bhvstgo" not in ran
    auto = daemon.run_once(prefix=prefix, behaviour=config, auto_analyse=True)
    assert auto["behaviour_queued"] >= 1 and auto["behaviour"] >= 1 and "bhvstgo" in ran


def test_the_daily_report_names_results_and_errors(dj_conn, prefix, stage_setting, tmp_path):
    from tests.behaviour.helpers import NOW, finished_result
    from wl_xpreproc.cli.report import _behaviour_lines
    from wl_xpreproc.schema import behaviour

    config, _ran = stage_setting
    key = _placed("bhvstgp", prefix, config)
    finished_result(key, root=tmp_path, files={"manifest.json": b"{}"})
    error_id = finished_result(key, root=tmp_path, files={}, outcome="error", task=None)
    behaviour.BehaviourResult.update1({"result_id": error_id, "reason": "wlxe exited 1\nTraceback\nboom"})
    lines = _behaviour_lines(NOW + datetime.timedelta(hours=1), prefix=prefix)
    text = "\n".join(lines)
    assert lines[0].startswith("## Behaviour (24 h) — ")
    assert "ok 1" in text and "error 1" in text
    assert f"result {error_id}" in text and "bhvstgp_2027-01-05_01_m1_a1" in text and "wlxe exited 1" in text
    assert "boom" not in text
    assert not any("bhvstgp" in line for line in _behaviour_lines(NOW + datetime.timedelta(days=2), prefix=prefix))


def test_a_file_with_no_tasks_runs_once_with_the_real_runner(dj_conn, prefix, tmp_path, monkeypatch):
    """The review's I1, through the stage with the real `run_job` and the
    stand-in wlxe: the job finishes with one error and is not run again."""
    import json
    import sys
    from pathlib import Path

    from wl_xpreproc.behaviour import stage
    from wl_xpreproc.behaviour.code import BehaviourConfig, Code
    from wl_xpreproc.nwb.publish import Share
    from wl_xpreproc.schema import behaviour

    stand_in = Path(__file__).with_name("stand_in_wlxe.py")
    wlxe = tmp_path / "wlxe"
    wlxe.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{stand_in}" "$@"\n')
    wlxe.chmod(0o755)
    xtasks = tmp_path / "xtasks"
    xtasks.mkdir()
    code = Code(wlxe=wlxe, xtasks=xtasks, library=tmp_path / "library.bib", commits=COMMITS)
    monkeypatch.setattr(stage, "resolve", lambda config: code)
    config = BehaviourConfig(root=tmp_path / "root", slow=Share("slow", tmp_path / "slow", "nas", "slow"))
    key = _placed("bhvstgn", prefix, config)
    (xtasks / "stand_in_mode").write_text("ok")
    (xtasks / "stand_in_identity.json").write_text(json.dumps(
        {"subject": "bhvstgn", "identifier": "bhvstgn_2027-01-05_01_m1_a1", "tasks": []}))
    stage.queue_auto(prefix=prefix)
    stage.run_stage(config, prefix=prefix)
    [job] = _jobs(["bhvstgn"])
    assert job["state"] == "finished"
    (config.root / "reports" / "argv.json").unlink()
    stage.run_stage(config, prefix=prefix)
    assert not (config.root / "reports" / "argv.json").exists()
    assert len(behaviour.BehaviourResult & {"job_id": job["job_id"]}) == 1
    assert key["subject"] == "bhvstgn"


def test_a_job_left_running_with_its_results_is_finished_not_run(dj_conn, prefix, stage_setting):
    from wl_xpreproc.behaviour.stage import queue_auto, run_stage
    from wl_xpreproc.schema import behaviour

    config, ran = stage_setting
    _placed("bhvstgq", prefix, config)
    queue_auto(prefix=prefix)
    [job] = _jobs(["bhvstgq"])
    behaviour.BehaviourJob.update1({"job_id": job["job_id"], "state": "running"})
    behaviour.BehaviourResult.insert1({"job_id": job["job_id"], "task": "popout", "outcome": "ok", "reason": "",
                                       "finished_at": datetime.datetime(2027, 1, 6)})
    run_stage(config, prefix=prefix)
    assert "bhvstgq" not in ran and _jobs(["bhvstgq"])[0]["state"] == "finished"


def _left_running(subject, prefix, config) -> tuple[dict, "Path"]:
    from wl_xpreproc.behaviour.stage import queue_auto
    from wl_xpreproc.schema import behaviour

    _placed(subject, prefix, config)
    queue_auto(prefix=prefix)
    [job] = _jobs([subject])
    behaviour.BehaviourJob.update1({"job_id": job["job_id"], "state": "running"})
    pidfile = config.root / "running" / f"{job['job_id']}.pid"
    pidfile.parent.mkdir(parents=True, exist_ok=True)
    return job, pidfile


def test_a_crashed_daemons_wlxe_is_killed_before_the_job_runs_again(dj_conn, prefix, stage_setting, tmp_path,
                                                                    monkeypatch):
    """Minor 7: a daemon killed outright leaves wlxe running in its own
    group; the next pass kills that group before running the job again."""
    import subprocess

    from wl_xpreproc.behaviour.stage import run_stage

    config, ran = stage_setting
    # A narrow terminal: Linux's ps cuts its lines to $COLUMNS unless told
    # not to, and a real wlxe's command line is long (CI run 48017936435).
    monkeypatch.setenv("COLUMNS", "40")
    job, pidfile = _left_running("bhvstgk", prefix, config)
    wlxe = tmp_path / "bin" / "wlxe"
    wlxe.parent.mkdir()
    wlxe.write_text("#!/bin/sh\nsleep 600\n")
    wlxe.chmod(0o755)
    process = subprocess.Popen([str(wlxe), "run"], start_new_session=True)
    try:
        pidfile.write_text(str(process.pid))
        time.sleep(0.2)
        run_stage(config, prefix=prefix)
        assert process.wait(timeout=5) is not None
        assert "bhvstgk" in ran and not pidfile.exists()
    finally:
        if process.poll() is None:
            os.killpg(process.pid, 9)


def test_a_pid_file_naming_another_program_kills_nothing(dj_conn, prefix, stage_setting):
    """Review Focus 3: a pid reused by another program after a reboot is
    never killed; the stale file is removed and the job runs again."""
    import subprocess

    from wl_xpreproc.behaviour.stage import run_stage

    config, ran = stage_setting
    job, pidfile = _left_running("bhvstgp", prefix, config)
    process = subprocess.Popen(["sleep", "600"], start_new_session=True)
    try:
        pidfile.write_text(str(process.pid))
        run_stage(config, prefix=prefix)
        assert process.poll() is None and not pidfile.exists()
        assert "bhvstgp" in ran
    finally:
        process.kill()
        process.wait()


def test_code_unavailable_records_its_commits(dj_conn, prefix, stage_setting, monkeypatch):
    """Minor 9: the commits fetched before the failure are the result's."""
    from wl_xpreproc.behaviour import stage
    from wl_xpreproc.behaviour.code import CodeUnavailable
    from wl_xpreproc.schema import behaviour

    config, _ran = stage_setting

    def unavailable(config):
        raise CodeUnavailable("fetching wl-xcon: could not resolve host", commits={"wl_xeval": "e" * 40})

    monkeypatch.setattr(stage, "resolve", unavailable)
    _placed("bhvstgm", prefix, config)
    stage.queue_auto(prefix=prefix)
    stage.run_stage(config, prefix=prefix)
    [job] = _jobs(["bhvstgm"])
    [result] = (behaviour.BehaviourResult & {"job_id": job["job_id"]}).to_dicts()
    assert result["commit_wl_xeval"] == "e" * 40 and result["commit_wl_xcon"] is None


def test_one_file_failing_to_queue_stops_no_other(dj_conn, prefix, stage_setting, monkeypatch):
    """Minor 6: each file is queued on its own; a failure is named."""
    from wl_xpreproc.behaviour import stage

    config, _ran = stage_setting
    _placed("bhvstq1", prefix, config)
    _placed("bhvstq2", prefix, config, session_datetime=datetime.datetime(2027, 1, 6, 9, 0))
    real = stage._insert_auto

    def insert(activation, key):
        if activation["subject"] == "bhvstq1":
            raise RuntimeError("the row would not go in")
        return real(activation, key)

    monkeypatch.setattr(stage, "_insert_auto", insert)
    queued, errors = stage.queue_auto(prefix=prefix)
    assert queued >= 1 and [job["subject"] for job in _jobs(["bhvstq1", "bhvstq2"])] == ["bhvstq2"]
    [error] = [line for line in errors if "bhvstq1" in line]
    assert error.startswith("Behaviour: queueing bhvstq1 @ ") and "RuntimeError: the row would not go in" in error


def test_a_pass_starts_no_job_past_its_budget(dj_conn, prefix, stage_setting, monkeypatch):
    """Minor 12: once a pass has spent one time limit on behaviour it starts
    no new job; the rest wait for the next pass."""
    import dataclasses

    from wl_xpreproc.behaviour import stage

    config, ran = stage_setting
    config = dataclasses.replace(config, timeout_s=0.5)
    fake = stage.run_job

    def slow(job, config, code, prefix):
        time.sleep(0.6)
        return fake(job, config, code, prefix)

    monkeypatch.setattr(stage, "run_job", slow)
    for number, subject in enumerate(("bhvstb1", "bhvstb2", "bhvstb3")):
        _placed(subject, prefix, config, session_datetime=datetime.datetime(2027, 1, 5 + number, 9, 0))
    stage.queue_auto(prefix=prefix)
    stage.run_stage(config, prefix=prefix)
    assert len([s for s in ran if s.startswith("bhvstb")]) == 1


def test_behaviour_runs_after_archival_and_reclamation(dj_conn, prefix, stage_setting, monkeypatch):
    """Minor 12: behaviour is the pass's last stage."""
    from wl_xpreproc import daemon
    from wl_xpreproc.behaviour import stage

    config, _ran = stage_setting
    order: list[str] = []
    monkeypatch.setattr(daemon, "_auto_reclaim_stage", lambda *a, **k: (order.append("reclaim"), (None, []))[1])
    monkeypatch.setattr(stage, "run_stage", lambda *a, **k: (order.append("behaviour"), (0, []))[1])
    daemon.run_once(prefix=prefix, behaviour=config)
    assert order == ["reclaim", "behaviour"]
