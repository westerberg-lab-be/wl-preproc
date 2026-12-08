"""The code a behaviour job runs (design spec `2026-12-07-behaviour-job-design.md`
section 5.2).

Each job fetches the branch (`main`) of wl-xeval, wl-xtasks and wl-xcon into
clones this host keeps under `<root>/clones/`, and checks out what it fetched.
A fetch that fails is `CodeUnavailable`: the old clone is never used in its
place, because a result must say which code made it. wl-xeval runs in its own
environment under `<root>/envs/`, one per (wl-xeval commit, wl-xpreproc
commit), built once by `uv` and reused; it holds wl-xpreproc at this host's own
commit, the reader that reads every file this host has written."""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from wl_xpreproc.nwb.publish import Share

_REPOSITORIES = ("wl-xeval", "wl-xtasks", "wl-xcon")
# Where wl-xcon keeps the lab's bibliography (its `docs/references/library.bib`
# on `main`), passed to `wlxe` as `--library` so a report's citation keys are
# checked.
_LIBRARY = Path("docs/references/library.bib")
# Written into an environment once its build finished.
_BUILT = ".wl-xpreproc-built"


class CodeUnavailable(Exception):
    """A repository could not be fetched, the installed wl-xpreproc is not a
    clean commit, or the environment could not be built: the message names
    which, with git's or uv's own words. `commits` holds those fetched
    before it, keyed as `Code.commits` is, for the error result (minor 9)."""

    def __init__(self, message: str, commits: dict[str, str] | None = None) -> None:
        super().__init__(message)
        self.commits = dict(commits or {})


def _default_source() -> Path:
    import wl_xpreproc

    return Path(wl_xpreproc.__file__).resolve().parents[1]


def _default_remotes() -> dict[str, str]:
    return {name: f"https://github.com/westerberg-lab-be/{name}.git" for name in _REPOSITORIES}


def _run(argv: list[str], *, what: str, cwd: Path | None = None) -> str:
    try:
        return subprocess.run(argv, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()
    except (subprocess.CalledProcessError, OSError) as exc:
        detail = getattr(exc, "stderr", None) or str(exc)
        raise CodeUnavailable(f"{what}: {detail.strip()}") from exc


def uv_env(env: Path, xeval: Path, source: Path) -> Path:
    """An environment at `env` holding the wl-xeval checkout `xeval` and the
    wl-xpreproc source `source`, built by `uv`. Returns its `wlxe`."""
    _run(["uv", "venv", str(env)], what=f"building the environment {env.name}")
    _run(["uv", "pip", "install", "--python", str(env / "bin" / "python"), str(xeval), str(source)],
         what=f"installing wl-xeval and wl-xpreproc into {env.name}")
    return env / "bin" / "wlxe"


@dataclass(frozen=True)
class BehaviourConfig:
    """Everything the behaviour stage is given: its root (`reports/`,
    `side/`, `results/`, `clones/`, `envs/`), where the three repositories
    are fetched from and which branch, `wlxe`'s time limit, this host's
    wl-xpreproc source, the two NWB shares a file may be placed on, and how
    an environment is built."""

    root: Path
    remotes: dict[str, str] = field(default_factory=_default_remotes)
    branch: str = "main"
    timeout_s: float = 1800.0
    xpreproc_source: Path = field(default_factory=_default_source)
    slow: Share | None = None
    fast: Share | None = None
    build_env: Callable[[Path, Path, Path], Path] = uv_env


@dataclass(frozen=True)
class Code:
    """What one job runs: `wlxe`, the wl-xtasks checkout, wl-xcon's
    bibliography, the four commits a result names, and the wl-xeval checkout,
    whose `docs/schemas/` state the bounds a frozen file must keep."""

    wlxe: Path
    xtasks: Path
    library: Path
    commits: dict[str, str | None]
    xeval: Path | None = None


def fetch(config: BehaviourConfig, name: str) -> tuple[Path, str]:
    """The clone of `name` at what `config.branch` is on its remote now, and
    that commit. The clone is made once; each call fetches and checks out
    `FETCH_HEAD`, detached."""
    clone = Path(config.root) / "clones" / name
    if not (clone / ".git").is_dir():
        clone.parent.mkdir(parents=True, exist_ok=True)
        _run(["git", "clone", "--quiet", config.remotes[name], str(clone)], what=f"cloning {name}")
    _run(["git", "fetch", "--quiet", config.remotes[name], config.branch], what=f"fetching {name}", cwd=clone)
    _run(["git", "checkout", "--quiet", "--detach", "FETCH_HEAD"], what=f"checking out {name}", cwd=clone)
    return clone, _run(["git", "rev-parse", "HEAD"], what=f"reading {name}'s commit", cwd=clone)


def xpreproc_commit(source: Path) -> str:
    """This host's wl-xpreproc commit, or `CodeUnavailable` when its tree has
    uncommitted changes: a result must say which code made it."""
    if _run(["git", "status", "--porcelain"], what="reading wl-xpreproc's state", cwd=source):
        raise CodeUnavailable(f"the installed wl-xpreproc at {source} has uncommitted changes, so no commit says "
                              "which code would read the file")
    return _run(["git", "rev-parse", "HEAD"], what="reading wl-xpreproc's commit", cwd=source)


def resolve(config: BehaviourConfig) -> Code:
    """Fetch the three repositories and build, or reuse, the environment for
    (wl-xeval, wl-xpreproc). Raises `CodeUnavailable`, carrying the commits
    fetched before the failure."""
    checkouts: dict[str, tuple[Path, str]] = {}
    commits: dict[str, str] = {}
    try:
        for name in _REPOSITORIES:
            checkouts[name] = fetch(config, name)
            commits[name.replace("-", "_")] = checkouts[name][1]
        xpreproc = xpreproc_commit(Path(config.xpreproc_source))
        commits["wl_xpreproc"] = xpreproc
        return _code(config, checkouts, xpreproc)
    except CodeUnavailable as exc:
        raise CodeUnavailable(str(exc), commits=commits) from exc


def _code(config: BehaviourConfig, checkouts: dict[str, tuple[Path, str]], xpreproc: str) -> Code:
    """The environment for the fetched checkouts, built or reused."""
    xeval_clone, xeval = checkouts["wl-xeval"]
    env = Path(config.root) / "envs" / f"{xeval[:12]}-{xpreproc[:12]}"
    wlxe = env / "bin" / "wlxe"
    built = env / _BUILT
    if not (built.exists() and wlxe.exists()):
        # Built only once its build finished: a failed or interrupted one is
        # removed and built again, never reused (the final review's I3). A
        # venv is built where it stays, since its scripts name their path.
        shutil.rmtree(env, ignore_errors=True)
        wlxe = config.build_env(env, xeval_clone, Path(config.xpreproc_source))
        built.write_text(f"wl-xeval {xeval}\nwl-xpreproc {xpreproc}\n")
    return Code(wlxe=wlxe, xtasks=checkouts["wl-xtasks"][0], library=checkouts["wl-xcon"][0] / _LIBRARY,
                xeval=xeval_clone,
                commits={"wl_xeval": xeval, "wl_xtasks": checkouts["wl-xtasks"][1],
                         "wl_xcon": checkouts["wl-xcon"][1], "wl_xpreproc": xpreproc})
