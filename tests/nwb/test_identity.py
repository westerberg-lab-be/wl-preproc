"""The file's own identity record, on plain data (design spec
`2026-12-08-nwb-reader-design.md` section 4)."""

from __future__ import annotations

import dataclasses
import datetime
import json

from tests.nwb.test_describe import SESSION, _gathered

ORDER = ["layout", "identifier", "subject", "session_id", "session_datetime", "rig", "montage_id", "role",
         "activation_id", "supersedes_activation_id", "demo"]


def test_identity_row_carries_every_field():
    from wl_xpreproc.nwb.identity import identity_row

    data = _gathered()
    data = dataclasses.replace(data, session={**SESSION, "rig": None, "supersedes_activation_id": None})
    row = identity_row(data)

    assert list(row) == ORDER
    assert row["layout"] == 1
    assert row["supersedes_activation_id"] == -1
    assert row["demo"] == ""
    assert row["rig"] == ""
    assert row["subject"] == "monk01"
    assert row["identifier"] == SESSION["identifier"]
    assert datetime.datetime.fromisoformat(row["session_datetime"]) == SESSION["session_datetime"]


def test_identity_row_writes_a_demo_as_json():
    from wl_xpreproc.nwb.identity import identity_row

    demo = {"gaze": "simulated", "noise_deg": 0.5, "stand_in_housings": []}
    data = dataclasses.replace(_gathered(), session={**SESSION, "demo": demo, "supersedes_activation_id": 3})
    row = identity_row(data)

    assert json.loads(row["demo"]) == demo
    assert row["supersedes_activation_id"] == 3


def test_a_naive_session_datetime_is_read_as_utc():
    from wl_xpreproc.nwb.identity import identity_row

    naive = SESSION["session_datetime"].replace(tzinfo=None)
    row = identity_row(dataclasses.replace(_gathered(), session={**SESSION, "session_datetime": naive}))

    assert datetime.datetime.fromisoformat(row["session_datetime"]) == SESSION["session_datetime"]
