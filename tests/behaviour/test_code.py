"""The code a behaviour job runs (design spec `2026-12-07-behaviour-job-design.md`
section 5.2). Local bare repositories stand in for GitHub: no test reaches it."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from wl_xpreproc.behaviour.code import BehaviourConfig, CodeUnavailable, fetch, resolve, xpreproc_commit


def _git(*args, cwd: Path) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def _remote(tmp_path: Path, name: str) -> tuple[Path, Path]:
    """A bare repository `name`.git with one commit on main, and the working
    copy that pushes to it."""
    bare = tmp_path / "remotes" / f"{name}.git"
    work = tmp_path / "work" / name
    bare.mkdir(parents=True)
    work.mkdir(parents=True)
    _git("init", "--bare", "-b", "main", cwd=bare)
    _git("init", "-b", "main", cwd=work)
    _git("config", "user.email", "t@example.invalid", cwd=work)
    _git("config", "user.name", "t", cwd=work)
    (work / "README").write_text(name)
    _git("add", "README", cwd=work)
    _git("commit", "-m", "one", cwd=work)
    _git("remote", "add", "origin", str(bare), cwd=work)
    _git("push", "origin", "main", cwd=work)
    return bare, work


def _push_another(work: Path) -> str:
    (work / "README").write_text("two")
    _git("commit", "-am", "two", cwd=work)
    _git("push", "origin", "main", cwd=work)
    return _git("rev-parse", "HEAD", cwd=work)


def _config(tmp_path: Path, **changes) -> BehaviourConfig:
    remotes = {name: str(_remote(tmp_path, name)[0]) for name in ("wl-xeval", "wl-xtasks", "wl-xcon")}
    source = _remote(tmp_path, "wl-xpreproc")[1]
    return BehaviourConfig(root=tmp_path / "root", remotes=remotes, xpreproc_source=source, **changes)


def test_fetch_clones_once_and_follows_the_branch(tmp_path):
    config = _config(tmp_path)
    clone, first = fetch(config, "wl-xeval")
    assert clone == config.root / "clones" / "wl-xeval"
    second = _push_another(tmp_path / "work" / "wl-xeval")
    again, sha = fetch(config, "wl-xeval")
    assert again == clone and sha == second != first
    assert (clone / "README").read_text() == "two"


def test_a_failed_fetch_never_uses_the_old_clone(tmp_path):
    import shutil

    config = _config(tmp_path)
    fetch(config, "wl-xtasks")
    shutil.rmtree(tmp_path / "remotes" / "wl-xtasks.git")
    with pytest.raises(CodeUnavailable, match="wl-xtasks"):
        fetch(config, "wl-xtasks")


def test_a_dirty_source_is_refused(tmp_path):
    config = _config(tmp_path)
    assert len(xpreproc_commit(config.xpreproc_source)) == 40
    (config.xpreproc_source / "README").write_text("edited")
    with pytest.raises(CodeUnavailable, match="uncommitted"):
        xpreproc_commit(config.xpreproc_source)


def test_an_env_is_built_once_per_pair(tmp_path):
    built = []

    def build_env(env: Path, xeval: Path, source: Path) -> Path:
        built.append(env.name)
        wlxe = env / "bin" / "wlxe"
        wlxe.parent.mkdir(parents=True)
        wlxe.write_text("#!/bin/sh\n")
        return wlxe

    config = _config(tmp_path, build_env=build_env)
    first = resolve(config)
    assert first.commits["wl_xpreproc"] == xpreproc_commit(config.xpreproc_source)
    assert first.library == config.root / "clones" / "wl-xcon" / "docs" / "references" / "library.bib"
    assert first.xeval == config.root / "clones" / "wl-xeval"
    assert first.xtasks == config.root / "clones" / "wl-xtasks"
    resolve(config)
    assert len(built) == 1
    _push_another(tmp_path / "work" / "wl-xeval")
    resolve(config)
    assert len(built) == 2 and built[0] != built[1]


def test_an_unfinished_environment_is_built_again(tmp_path):
    """The review's I3: an environment counts as built only once its build
    finished; a failed or interrupted one is removed and built again."""
    built = []

    def build_env(env: Path, xeval: Path, source: Path) -> Path:
        built.append(env.name)
        wlxe = env / "bin" / "wlxe"
        wlxe.parent.mkdir(parents=True, exist_ok=True)
        wlxe.write_text("#!/bin/sh\n")
        if len(built) == 1:
            raise CodeUnavailable("installing wl-xeval: the network went away")
        return wlxe

    config = _config(tmp_path, build_env=build_env)
    with pytest.raises(CodeUnavailable):
        resolve(config)
    resolve(config)
    resolve(config)
    assert len(built) == 2


def test_a_failed_fetch_keeps_the_commits_before_it(tmp_path):
    """Minor 9: an error result names the code it did fetch."""
    import shutil

    config = _config(tmp_path)
    shutil.rmtree(tmp_path / "remotes" / "wl-xcon.git")
    with pytest.raises(CodeUnavailable) as caught:
        resolve(config)
    assert set(caught.value.commits) == {"wl_xeval", "wl_xtasks"}
    assert all(len(sha) == 40 for sha in caught.value.commits.values())
