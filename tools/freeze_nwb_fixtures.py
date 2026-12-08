"""Freeze layout 1's test files for wl-xeval (design spec
`docs/superpowers/specs/2026-12-08-nwb-reader-design.md` section 7).

    python tools/freeze_nwb_fixtures.py [OUT]

Builds every case in `tests/schema/frozen_cases.py` on a test database (the
suite's MySQL container, so Docker must run) and writes each one's `.nwb`,
`expected.json`, `inputs.json` and, for a graft, `inputs/xcon/` under OUT
(default `docs/fixtures/nwb/v1`). It refuses an OUT that holds anything: a
published set is never edited, and a later layout freezes into `v<n>/`
beside it."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out", nargs="?", type=Path, default=ROOT / "docs" / "fixtures" / "nwb" / "v1")
    args = parser.parse_args(argv)
    out = args.out.resolve()
    if out.exists() and any(out.iterdir()):
        parser.error(f"{out} holds files: a frozen set is never edited; freeze into an empty folder")
    out.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "WLXPP_FREEZE_OUT": str(out), "PYTHONPATH": str(ROOT)}
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                           "tests/schema/test_nwb_freeze.py"], cwd=ROOT, env=env)
    if done.returncode != 0:
        print(f"the freeze failed; {out} may hold a partial set: empty it before freezing again", file=sys.stderr)
    return done.returncode


if __name__ == "__main__":
    sys.exit(main())
