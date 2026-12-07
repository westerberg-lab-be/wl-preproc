"""The daemon's NWB share options (design spec
`2026-09-29-nwb-publishing-design.md` section 3), refused at parse time when
given by halves, before anything touches the database."""

from __future__ import annotations

import pytest


def test_a_share_given_by_halves_is_refused(tmp_path, capsys):
    from wl_xpreproc.cli.main import main

    with pytest.raises(SystemExit) as raised:
        main(["daemon", "--nwb-slow-root", str(tmp_path)])
    assert raised.value.code == 2
    assert "--nwb-slow-share" in capsys.readouterr().err


def test_the_fast_share_needs_the_slow_one(tmp_path, capsys):
    from wl_xpreproc.cli.main import main

    with pytest.raises(SystemExit) as raised:
        main(["daemon", "--host", "wl-serv-nas0", "--nwb-fast-root", str(tmp_path), "--nwb-fast-share", "nvme"])
    assert raised.value.code == 2
    assert "long-term home" in capsys.readouterr().err


def test_a_negative_fast_share_margin_is_refused(tmp_path, capsys):
    from wl_xpreproc.cli.main import main

    with pytest.raises(SystemExit) as raised:
        main(["daemon", "--host", "wl-serv-nas0", "--nwb-slow-root", str(tmp_path), "--nwb-slow-share", "hdd",
              "--nwb-fast-root", str(tmp_path), "--nwb-fast-share", "nvme", "--nwb-fast-headroom-gb", "-1"])
    assert raised.value.code == 2
    assert "--nwb-fast-headroom-gb" in capsys.readouterr().err


def test_a_relative_nwb_root_is_stored_absolute(tmp_path, monkeypatch):
    """The older minors' b42: a relative `--nwb-root` was stored relative, so
    a file's recorded path depended on where the command was run."""
    from wl_xpreproc.cli.main import absolute_path

    monkeypatch.chdir(tmp_path)
    assert absolute_path("nwb") == tmp_path.resolve() / "nwb"
    assert absolute_path(str(tmp_path / "x")) == (tmp_path / "x").resolve()


def test_a_command_that_runs_no_detector_does_not_import_the_registry():
    """The older minors' b9: `--with-detector`'s choices imported every
    detector (about 0.8 s) for every `wlxpp` command; the name is checked once
    parsed, by the commands that run detectors."""
    import subprocess
    import sys

    code = ("import sys\n"
            "from wl_xpreproc.cli.main import main\n"
            "try:\n    main(['schemas', '--help'])\nexcept SystemExit:\n    pass\n"
            "print('wl_xpreproc.eye.detect.registry' in sys.modules)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.strip().splitlines()[-1] == "False"


@pytest.mark.parametrize("command", [
    ["daemon"], ["doctor"],
    ["nwb", "build", "--subject", "s", "--session-datetime", "2027-01-01T00:00:00", "--montage-id", "1",
     "--activation-id", "0", "--nwb-root", "/tmp/x"],
])
def test_an_unknown_detector_is_refused_by_every_command_that_takes_one(command, capsys):
    """The older minors' b9 and b10: `wlxpp nwb build` and `wlxpp doctor` take
    `--with-detector` too, since the request is per process, and a name that
    is not opt-in exits 2 naming it."""
    from wl_xpreproc.cli.main import main

    # `main` returns 2, as for every other usage error, never raising
    # (the older minors' full suite, test_daemon_takes_with_detector).
    assert main([*command, "--with-detector", "no-such-detector"]) == 2
    assert "no-such-detector" in capsys.readouterr().err


def test_auto_reclaim_is_off_unless_asked_and_needs_the_nas(monkeypatch, capsys):
    """Automatic reclamation (design spec `2026-12-06-auto-reclaim-design.md`):
    `--auto-reclaim` reaches the pass; it frees from the NAS's proof, so it
    needs `--nas-root`."""
    from wl_xpreproc import daemon
    from wl_xpreproc.cli.main import main

    seen = []

    def fake_run_once(**kwargs):
        seen.append(kwargs.get("auto_reclaim"))
        return {"populated": 0, "stale_jobs_reaped": 0, "freed_skipped": 0, "archived": None, "nwb": None,
                "nwb_published": None, "nwb_moved": None, "nwb_corrected": None, "auto_reclaimed": None,
                "errors": []}

    monkeypatch.setattr(daemon, "run_once", fake_run_once)
    monkeypatch.setattr("wl_xpreproc.eye.detect.registry.unavailable_detectors", lambda: {})
    assert main(["daemon"]) == 0 and seen == [False]
    with pytest.raises(SystemExit) as raised:
        main(["daemon", "--auto-reclaim"])
    assert raised.value.code == 2
    assert "--auto-reclaim needs --nas-root" in capsys.readouterr().err
    assert main(["daemon", "--auto-reclaim", "--nas-root", "/tmp/nas"]) == 0 and seen[-1] is True
