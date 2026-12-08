"""The reader is light (design spec `2026-12-08-nwb-reader-design.md`
section 3): wl-xeval imports it on every job, so it brings in neither the
database nor the NWB writing stack."""

from __future__ import annotations

import subprocess
import sys

HEAVY = {"datajoint", "pynwb", "hdmf", "pandas", "spikeinterface", "numba", "torch"}


def test_the_reader_imports_nothing_heavy():
    probe = ("import sys; import wl_xpreproc.nwb.read; "
             f"print(sorted(m for m in sys.modules if m.split('.')[0] in {sorted(HEAVY)!r}))")
    out = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, check=True)

    assert out.stdout.strip() == "[]"
