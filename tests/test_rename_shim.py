"""The `wl_preproc` alias of `wl_xpreproc`, kept for one release (the
rename of 2026-12-06): it warns, and every module reached through it is the
very `wl_xpreproc` module, never a second copy."""

from __future__ import annotations

import importlib
import subprocess
import sys


def test_the_old_name_warns_and_is_the_same_modules():
    code = """
import warnings
warnings.simplefilter("error", DeprecationWarning)
try:
    import wl_preproc
except DeprecationWarning as warning:
    assert "wl_xpreproc" in str(warning)
else:
    raise SystemExit("no DeprecationWarning")
"""
    subprocess.run([sys.executable, "-c", code], check=True)

    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        old = importlib.import_module("wl_preproc.events.rigruns")
        from wl_preproc.contracts import protocol as old_protocol
    import wl_xpreproc.contracts.protocol as new_protocol
    import wl_xpreproc.events.rigruns as new

    assert old is new and old_protocol is new_protocol
    assert new.__spec__.name == "wl_xpreproc.events.rigruns"
    assert old_protocol.MetadataBundle is new_protocol.MetadataBundle
