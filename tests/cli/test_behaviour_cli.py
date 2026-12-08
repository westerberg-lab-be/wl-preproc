"""`wlxpp daemon`'s behaviour switches and `wlxpp behaviour rerun` (design
spec `2026-12-07-behaviour-job-design.md` sections 5.1 and 5.5)."""

from __future__ import annotations

import pytest

from tests.behaviour.helpers import purged  # noqa: F401 -- autouse: planted rows go after each test

from wl_xpreproc.cli.main import main


def test_auto_analyse_without_the_root_exits_2(monkeypatch, capsys, tmp_path):
    import pytest

    from wl_xpreproc import daemon

    seen = []

    def fake_run_once(**kwargs):
        seen.append((kwargs.get("behaviour"), kwargs.get("auto_analyse")))
        return {"populated": 0, "stale_jobs_reaped": 0, "freed_skipped": 0, "archived": None, "nwb": None,
                "nwb_published": None, "nwb_moved": None, "nwb_corrected": None, "auto_reclaimed": None,
                "behaviour": 2, "behaviour_queued": 1, "errors": []}

    monkeypatch.setattr(daemon, "run_once", fake_run_once)
    monkeypatch.setattr("wl_xpreproc.eye.detect.registry.unavailable_detectors", lambda: {})
    with pytest.raises(SystemExit) as raised:
        main(["daemon", "--auto-analyse"])
    assert raised.value.code == 2
    assert "--auto-analyse needs --behaviour-root" in capsys.readouterr().err
    assert main(["daemon"]) == 0 and seen[-1] == (None, False)
    root = tmp_path / "root"
    assert main(["daemon", "--behaviour-root", str(root), "--auto-analyse", "--behaviour-timeout", "60"]) == 0
    config, auto = seen[-1]
    assert auto is True and config.root == root and config.timeout_s == 60.0
    out = capsys.readouterr().out
    assert "behaviour results: 2" in out and "behaviour jobs queued: 1" in out


def test_rerun_needs_no_behaviour_root(dj_conn, prefix, tmp_path, capsys):
    from tests.behaviour.helpers import placed_canonical
    from wl_xpreproc.schema import behaviour

    key = placed_canonical("bhvcli1", prefix=prefix, share_root=tmp_path / "slow", runs={1: "popout"})
    code = main(["behaviour", "rerun", key["subject"], key["session_datetime"].isoformat(), str(key["montage_id"]),
                 str(key["activation_id"]), "--prefix", prefix])
    assert code == 0
    [job] = (behaviour.BehaviourJob & {"subject": "bhvcli1"}).to_dicts()
    assert job["origin"] == "auto" and job["state"] == "waiting"
    assert f"queued behaviour job {job['job_id']}" in capsys.readouterr().out


@pytest.mark.parametrize("when", ["2027-01-05T10:00:00+01:00", "2027-01-05T09:00:00Z"])
def test_rerun_reads_an_offset_as_utc(dj_conn, prefix, tmp_path, when):
    """Minor 10 and Review Focus 5: every stored time is naive UTC; a time
    given with an offset, or with `Z`, is converted, never read as local."""
    from tests.behaviour.helpers import placed_canonical
    from wl_xpreproc.schema import behaviour

    placed_canonical("bhvcli2", prefix=prefix, share_root=tmp_path / "slow", runs={1: "popout"})
    code = main(["behaviour", "rerun", "bhvcli2", when, "1", "1", "--prefix", prefix])
    assert code == 0 and len(behaviour.BehaviourJob & {"subject": "bhvcli2"}) == 1
