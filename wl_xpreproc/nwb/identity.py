"""The file's own identity record (design spec `2026-12-08-nwb-reader-design.md`
section 4): its layout number, and what the description's `identity` and
`demo` say, inside the file itself. The full description cannot go in: its
checksums and validation findings are computed from the written file."""

from __future__ import annotations

import datetime
import json

from hdmf.common import DynamicTable
from pynwb import NWBFile

from wl_xpreproc.nwb.columns import column
from wl_xpreproc.nwb.layout import IDENTITY_MODULE, IDENTITY_TABLE, LAYOUT

_UTC = datetime.timezone.utc

# Each field, in the table's column order, with its column's description.
_FIELDS = (
    ("layout", "The file's layout number: how the reader reads it."),
    ("identifier", "The file's identifier, as /identifier."),
    ("subject", "The subject's id."),
    ("session_id", "The session's id, as the rig named its folder."),
    ("session_datetime", "The session's instant, ISO 8601 in UTC: the database's key, with subject and montage."),
    ("rig", "The rig the session ran on ('' if not recorded)."),
    ("montage_id", "The montage this file covers."),
    ("role", "canonical or derivative."),
    ("activation_id", "The activation this file was built for, numbered within (subject, session_datetime, "
                      "montage_id)."),
    ("supersedes_activation_id", "The activation this file replaces in the same montage (-1 for none)."),
    ("demo", "The demo marking as JSON ('' for a session that is not a demo)."),
    ("built_at", "When the file was built, ISO 8601 in UTC."),
    ("pipeline_commit", "The wl-xpreproc commit that built it ('' if not a git checkout)."),
)


def _utc(value: datetime.datetime) -> str:
    """`value` as ISO 8601 in UTC; a naive value is the database's, in UTC."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=_UTC)
    return value.astimezone(_UTC).isoformat()


def identity_row(data, built_at: datetime.datetime, commit: str | None) -> dict:
    """The record's one row, from `gather.Gathered` and the build, the same
    values `describe()` writes in `identity`, `demo`, `built_at` and
    `pipeline`."""
    session = data.session
    replaced = session.get("supersedes_activation_id")
    demo = session.get("demo")
    return {
        "layout": LAYOUT,
        "identifier": session["identifier"],
        "subject": session["subject"]["subject_id"],
        "session_id": session["session_id"],
        "session_datetime": _utc(session["session_datetime"]),
        "rig": session.get("rig") or "",
        "montage_id": str(session["montage_id"]),
        "role": session["role"],
        "activation_id": int(session["activation_id"]),
        "supersedes_activation_id": -1 if replaced is None else int(replaced),
        "demo": "" if demo is None else json.dumps(demo, sort_keys=True, separators=(",", ":")),
        "built_at": _utc(built_at),
        "pipeline_commit": commit or "",
    }


def add_file_identity(nwb: NWBFile, row: dict) -> None:
    """`/processing/wl_xpreproc/file_identity`: one row, in `_FIELDS`' order."""
    module = nwb.create_processing_module(
        name=IDENTITY_MODULE, description="What wl-xpreproc says this file is: its layout number and identity.")
    module.add(DynamicTable(name=IDENTITY_TABLE, description="The file's layout number and identity, one row.",
                            columns=[column(name, text, [row[name]]) for name, text in _FIELDS]))
