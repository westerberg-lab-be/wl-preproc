"""Guard test 2 (design spec `2026-12-08-nwb-reader-design.md` section 6):
every frozen layout 1 file still reads as it read when it was frozen, and
still matches layout 1's declaration. A failure here is a reader change:
layout 1's branch is frozen."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

V1 = Path(__file__).resolve().parents[2] / "docs" / "fixtures" / "nwb" / "v1"
CASES = sorted(path.name for path in V1.iterdir() if path.is_dir()) if V1.is_dir() else []


def _nwb(case: str) -> Path:
    (path,) = (V1 / case).glob("*.nwb")
    return path


def _expected(case: str) -> dict:
    return json.loads((V1 / case / "expected.json").read_text())


@pytest.mark.parametrize("case", CASES)
def test_each_frozen_file_reads_as_expected(case):
    from wl_xpreproc.nwb.read import layout_of, read_session
    from wl_xpreproc.nwb.read_layouts.expected import compare, summary

    got, expected = summary(read_session(_nwb(case))), _expected(case)
    everything = {"identity", *got["rows"], *expected["rows"]}

    assert layout_of(_nwb(case)) == 1
    assert compare(expected, got, everything) == []
    assert got == expected


@pytest.mark.parametrize("case", CASES)
def test_each_frozen_file_matches_its_layout(case):
    from wl_xpreproc.nwb.read_layouts.declared import findings, load

    assert findings(_nwb(case), load(1)) == []


def test_the_set_covers_p2():
    """wl-xeval's P2: a demo, a replacement, two montages of one session, and
    a file whose eye was detected."""
    identities = [_expected(case)["identity"] for case in CASES]
    by_activation = {(i["subject"], i["session_datetime"], i["montage_id"], i["activation_id"]) for i in identities}

    assert any(i["demo"] for i in identities)
    assert any(i["supersedes_activation_id"] is not None
               and (i["subject"], i["session_datetime"], i["montage_id"], i["supersedes_activation_id"]) in by_activation
               for i in identities)
    sessions = {}
    for i in identities:
        sessions.setdefault((i["subject"], i["session_datetime"]), set()).add(i["montage_id"])
    assert any(len(montages) > 1 for montages in sessions.values())
    assert any(name.startswith("detections/") for case in CASES for name in _expected(case)["rows"])


def test_every_frozen_file_is_committed():
    """The frozen set is what wl-xeval tests against, so it must be in git,
    not only in a working tree: `.gitignore`'s `*.nwb` once kept every .nwb
    out of the commit while every local run passed (main's CI 48154852358,
    2026-12-08)."""
    import subprocess

    root = V1.parents[3]
    tracked = set(subprocess.run(["git", "-C", str(root), "ls-files", "--", "docs/fixtures/nwb/v1"],
                                 capture_output=True, text=True, check=True).stdout.split())
    on_disk = {str(path.relative_to(root)) for path in V1.rglob("*") if path.is_file()}

    assert CASES
    assert on_disk - tracked == set()
    assert all(any(name.startswith(f"docs/fixtures/nwb/v1/{case}/") and name.endswith(".nwb") for name in tracked)
               for case in CASES)


def test_the_set_is_small():
    total = sum(path.stat().st_size for path in V1.rglob("*") if path.is_file()) if V1.is_dir() else 0

    assert 0 < total < 25 * 1024 * 1024
