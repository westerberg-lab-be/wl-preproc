"""Each file states its own request's ethics approval and NTS identifier
(design spec `2026-12-03-ethics-approval-design.md` goals 2-4). Subject and
date checked unclaimed across `tests/` on 2026-12-03; the date is in the
PAST, since `nwbinspector` calls a future `session_start_time` critical."""

from __future__ import annotations

import pytest

from tests.schema.test_nwb_probes import _canonical, _position_each_probe
from tests.schema.test_spikeglx_restart import _session as _restart_session


@pytest.fixture(scope="module")
def daemon_module(dj_conn, prefix):
    from wl_xpreproc import daemon

    daemon.activate_all(prefix=prefix)
    return daemon


@pytest.fixture(scope="module")
def built(daemon_module, prefix, tmp_path_factory):
    """A canonical whose request sends both fields, and a derivative over run
    1 whose request sends neither."""
    from wl_xpreproc.nwb.build import build

    _recipe, key = _restart_session(tmp_path_factory, None, runs=True, subject="ethnwb1", session_id="2025-07-09_01")
    daemon_module.run_once(prefix=prefix)
    _position_each_probe(daemon_module, prefix, key)
    canonical = _canonical(daemon_module, prefix, key, "ethnwb1-k1", [],
                           metadata_extra={"ethics_approval": "ECD-2026-114", "nts_identifier": "NTS-BE-123456"})
    derivative = _canonical(daemon_module, prefix, key, "ethnwb1-k2", [], run_numbers=[1])
    return (build(canonical, tmp_path_factory.mktemp("nwb-ethics-canonical")),
            build(derivative, tmp_path_factory.mktemp("nwb-ethics-derivative")))


def _protocol(result):
    from pynwb import NWBHDF5IO

    assert result.status == "written", (result.reason, result.findings)
    with NWBHDF5IO(str(result.path), "r") as handle:
        return handle.read().protocol


def test_the_canonical_file_states_its_ethics_approval(built):
    canonical, _derivative = built
    assert _protocol(canonical) == "ECD ECD-2026-114; NTS NTS-BE-123456"
    assert (canonical.description["identity"]["ethics_approval"],
            canonical.description["identity"]["nts_identifier"]) == ("ECD-2026-114", "NTS-BE-123456")


def test_a_file_built_from_a_request_without_them_states_none(built):
    _canonical_built, derivative = built
    assert _protocol(derivative) is None
    assert (derivative.description["identity"]["ethics_approval"],
            derivative.description["identity"]["nts_identifier"]) == (None, None)
