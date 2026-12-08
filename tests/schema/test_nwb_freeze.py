"""The freeze of layout 1's files (design spec
`2026-12-08-nwb-reader-design.md` section 7): skipped unless
`tools/freeze_nwb_fixtures.py` runs it, with `WLXPP_FREEZE_OUT` naming an
empty folder. Builds every case (`frozen_cases.py`) and writes, for each,
the `.nwb`, `expected.json`, `inputs.json` and, for a graft, `inputs/xcon/`."""

from __future__ import annotations

import datetime
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

OUT = os.environ.get("WLXPP_FREEZE_OUT")

pytestmark = pytest.mark.skipif(not OUT, reason="run by tools/freeze_nwb_fixtures.py only")


@pytest.fixture(scope="module")
def daemon_module(dj_conn, prefix):
    from wl_xpreproc import daemon

    daemon.activate_all(prefix=prefix)
    return daemon


def _commit() -> str:
    root = Path(__file__).resolve().parents[2]
    head = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True,
                          check=True).stdout.strip()
    dirty = subprocess.run(["git", "-C", str(root), "status", "--porcelain", "--", "wl_xpreproc", "tests"],
                           capture_output=True, text=True, check=True).stdout.strip()
    return head + ("+uncommitted" if dirty else "")


def test_freeze_every_case(daemon_module, prefix, tmp_path_factory):
    from tests.schema.frozen_cases import CASES, KINDS, XCON_FIXTURES, build_cases
    from wl_xpreproc.nwb.read import read_session
    from wl_xpreproc.nwb.read_layouts.expected import summary

    out = Path(OUT)
    assert out.is_dir() and not any(out.iterdir()), f"{out} must be an empty folder: the frozen set is never edited"
    built = build_cases(daemon_module, prefix, tmp_path_factory, list(CASES),
                        lambda case: XCON_FIXTURES / CASES[case]["source"] / "xcon")
    commit = _commit()
    for case, (result, activation) in built.items():
        assert result.status == "written", (case, result.reason, result.findings)
        folder = out / case
        folder.mkdir()
        nwb = folder / result.path.name
        shutil.copyfile(result.path, nwb)
        session = read_session(nwb)
        (folder / "expected.json").write_text(json.dumps(summary(session), indent=1, sort_keys=True) + "\n")
        spec = CASES[case]
        inputs = {"case": case, "layout": 1, "spec": spec, "about": KINDS[spec["kind"]],
                  "subject": session.identity.subject,
                  "session_datetime": session.identity.session_datetime.isoformat(),
                  "montage_id": session.identity.montage_id, "activation_id": session.identity.activation_id,
                  "supersedes_activation_id": session.identity.supersedes_activation_id,
                  "wl_xpreproc_commit": commit,
                  "frozen_on": datetime.date.today().isoformat()}
        if spec["kind"] == "graft":
            shutil.copytree(XCON_FIXTURES / spec["source"] / "xcon", folder / "inputs" / "xcon")
            inputs["source"] = (f"inputs/xcon, a copy of tests/fixtures/xcon/{spec['source']}/xcon/ "
                                "(its PROVENANCE.md says where wl-xcon wrote it)")
        (folder / "inputs.json").write_text(json.dumps(inputs, indent=1, sort_keys=True) + "\n")
