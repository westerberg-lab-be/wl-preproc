import json
import subprocess
import sys

from wl_xpreproc.cli.main import EXPORTED_MODELS, export_schemas, main


def test_exports_one_file_per_model(tmp_path):
    written = export_schemas(tmp_path)
    assert {p.name for p in written} == {f"{name}.json" for name in EXPORTED_MODELS}


def test_exported_files_are_valid_json_schema(tmp_path):
    for path in export_schemas(tmp_path):
        schema = json.loads(path.read_text(encoding="utf-8"))
        assert "properties" in schema
        assert schema["title"]


def test_sidecar_schema_is_exported_for_the_camera_project(tmp_path):
    export_schemas(tmp_path)
    schema = json.loads((tmp_path / "behavior_camera_sidecar.json").read_text())
    assert "video_files" in schema["properties"]


def test_job_request_schema_is_exported_for_wl_works(tmp_path):
    export_schemas(tmp_path)
    schema = json.loads((tmp_path / "job_request.json").read_text())
    assert "idempotency_key" in schema["properties"]


def test_positions_request_schema_is_exported_for_wl_works(tmp_path):
    export_schemas(tmp_path)
    schema = json.loads((tmp_path / "positions_request.json").read_text())
    assert "positions_seq" in schema["properties"]
    fields = schema["$defs"]["ProbePosition"]["properties"]
    for name in (
        "serial",
        "insertion_number",
        "inserted_at",
        "ended_at",
        "end_kind",
        "inserted_after_run",
        "ended_after_run",
    ):
        assert name in fields


def test_the_reopening_fields_are_exported_for_wl_works(tmp_path):
    export_schemas(tmp_path)
    request = (tmp_path / "positions_request.json").read_text()
    assert '"reopen"' in request and '"reason"' in request
    listing = (tmp_path / "session_listing.json").read_text()
    for name in ("retired_montages", "retired_groups", "reopens", "activation_ids", "edge", "reopening"):
        assert f'"{name}"' in listing
    assert '"superseded_by_positions_seq"' in (tmp_path / "nwb_listing.json").read_text()


def test_syncbox_header_schema_comes_from_wl_sync(tmp_path):
    """The sync box owns its log format; we re-export it so wl.works has one
    place to fetch every contract."""
    export_schemas(tmp_path)
    schema = json.loads((tmp_path / "syncbox_log_header.json").read_text())
    assert "gpio_map" in schema["properties"]


def test_export_is_deterministic(tmp_path):
    """Committed schemas must not churn between runs, or every export shows a diff."""
    first = (tmp_path / "a")
    second = (tmp_path / "b")
    export_schemas(first)
    export_schemas(second)
    for name in EXPORTED_MODELS:
        assert (first / f"{name}.json").read_text() == (second / f"{name}.json").read_text()


def test_cli_writes_to_requested_directory(tmp_path):
    assert main(["schemas", "export", "--out", str(tmp_path)]) == 0
    assert (tmp_path / "session_manifest.json").exists()


def test_cli_unknown_command_returns_nonzero():
    assert main(["nonsense"]) != 0


def test_module_is_runnable_with_dash_m(tmp_path):
    """Calling main() directly does not prove the entry point works. Without a
    __main__ guard, `python -m` imports the module and exits silently having
    done nothing."""
    result = subprocess.run(
        [sys.executable, "-m", "wl_xpreproc.cli.main", "schemas", "export", "--out", str(tmp_path)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "session_manifest.json").exists()


def test_job_request_schema_carries_trajectory_id_for_wl_works(tmp_path):
    """The whole point of typing the payload: `docs/schemas/job_request.json`
    is what wl.works' 18b contract tests build their fake against, so a field
    that exists only on the Python model is a field the other implementer
    cannot see."""
    export_schemas(tmp_path)
    schema = json.loads((tmp_path / "job_request.json").read_text())
    trajectory = schema["$defs"]["ProbeEntry"]["properties"]["trajectory_id"]
    assert {"maxLength": 64, "type": "string"} in trajectory["anyOf"]  # varchar(64)
    assert {"type": "null"} in trajectory["anyOf"]  # a penetration may have none
    assert trajectory["default"] is None
    assert "trajectory_id" not in schema["$defs"]["ProbeEntry"]["required"]


def test_job_request_schema_carries_the_montage_bounds(tmp_path):
    """A constraint enforced only in `responder/jobs.py` is invisible outside
    this repository. These belong in the published artifact."""
    export_schemas(tmp_path)
    schema = json.loads((tmp_path / "job_request.json").read_text())
    boundary = schema["$defs"]["MontageBoundary"]
    assert boundary["properties"]["montage_id"]["maximum"] == 127  # tinyint
    assert boundary["additionalProperties"] is False


def test_the_nwb_description_schema_is_exported_for_wl_works(tmp_path):
    """wl.works' dataset builder selects on it (design spec
    `2026-09-29-nwb-publishing-design.md` section 2)."""
    export_schemas(tmp_path)
    schema = json.loads((tmp_path / "nwb_description.json").read_text())
    assert schema["properties"]["schema_version"]["const"] == 3
    assert {"Run", "RunBlock", "Condition", "Checksums"} <= set(schema["$defs"]) and "Block" not in schema["$defs"]
    # Version 2: each probe has a defined shape (design spec
    # `2026-09-30-nwb-probes-design.md` section 3.2).
    probe = schema["$defs"]["ProbeInfo"]
    assert set(probe["required"]) == {"serial", "probe_type", "insertion_number", "trajectory_id", "n_electrodes",
                                      "target", "assignment", "area_from"}
    assert set(probe["properties"]["area_from"]["enum"]) == {"assignment", "target", "unknown"}
    # Within version 3, true angle's polar series (design spec
    # `2026-10-30-true-angle-saccades-design.md` section 8), defaulted so a
    # description recorded before it still reads.
    eye = schema["$defs"]["EyeData"]
    assert "gaze_polar" in eye["properties"] and "gaze_polar" not in eye["required"]


def test_job_request_schema_carries_the_aim_and_the_assignment(tmp_path):
    """wl.works builds its fake against the exported file (design spec
    `2026-09-30-nwb-probes-design.md` section 4)."""
    export_schemas(tmp_path)
    schema = json.loads((tmp_path / "job_request.json").read_text())
    probe = schema["$defs"]["ProbeEntry"]
    assert {"target", "area_assignment"} <= set(probe["properties"]) and "target" not in probe["required"]
    target = schema["$defs"]["InsertionTarget"]
    assert set(target["required"]) == {"area", "atlas", "atlas_level"}
    assignment = schema["$defs"]["InsertionAreaAssignment"]
    assert set(assignment["properties"]["source"]["enum"]) == {
        "histology", "functional_mapping", "waveform_depth", "structural_imaging", "at_rig", "other"}


def test_the_committed_syncbox_header_is_the_one_wl_sync_writes_today(tmp_path):
    """The box's logs since 2026-08-17 carry four header fields the wl-sync
    pinned until 2026-10-22 did not know, so it could not read them
    (`HANDOVER-wl-sync.md`, 2026-10-19). The committed export is the installed
    wl-sync's, and that wl-sync knows them."""
    from pathlib import Path

    committed = Path(__file__).resolve().parents[2] / "docs" / "schemas" / "syncbox_log_header.json"
    export_schemas(tmp_path)
    exported = json.loads((tmp_path / "syncbox_log_header.json").read_text())
    assert json.loads(committed.read_text()) == exported
    assert {"segment_index", "ordering", "clock_trusted", "clock_reason"} <= set(exported["properties"])


def test_the_committed_syncbox_header_names_each_segments_process_delay_and_clocks(tmp_path):
    """The box's headers since 2026-10-30 name the process that wrote the
    segment, the measured barcode delay and the clocks its ticks count, which
    the wl-sync pinned until then refused (design spec
    `2026-11-04-syncbox-header-design.md` section 1)."""
    from pathlib import Path

    committed = Path(__file__).resolve().parents[2] / "docs" / "schemas" / "syncbox_log_header.json"
    export_schemas(tmp_path)
    exported = json.loads((tmp_path / "syncbox_log_header.json").read_text())
    assert json.loads(committed.read_text()) == exported
    assert {"process_uuid", "barcode_delay_us", "timebase"} <= set(exported["properties"])


def test_the_paradigm_fields_are_exported_and_committed_for_wl_works(tmp_path):
    """The paradigms piece: `session_listing.json` names each listed run's
    paradigm and config, and the committed copy wl.works reads is current."""
    from pathlib import Path

    export_schemas(tmp_path)
    listing = (tmp_path / "session_listing.json").read_text()
    for name in ("task_file", "paradigm_home", "paradigm_also_in", "config_version", "config_settings",
                 "config_changed_at_start", "config_changed_at_end", "paradigm_versions", "part_versions"):
        assert f'"{name}"' in listing
    committed = Path(__file__).resolve().parents[2] / "docs" / "schemas" / "session_listing.json"
    assert committed.read_text() == listing


def test_the_ethics_fields_are_exported_and_committed_for_wl_works(tmp_path):
    from pathlib import Path

    export_schemas(tmp_path)
    committed = Path(__file__).resolve().parents[2] / "docs" / "schemas"
    for name in ("job_request.json", "nwb_description.json"):
        text = (tmp_path / name).read_text()
        assert '"ethics_approval"' in text and '"nts_identifier"' in text
        assert (committed / name).read_text() == text


def test_the_demo_is_exported_and_committed_for_wl_works(tmp_path):
    from pathlib import Path

    export_schemas(tmp_path)
    committed = Path(__file__).resolve().parents[2] / "docs" / "schemas"
    text = (tmp_path / "session_listing.json").read_text()
    assert '"stand_in_housings"' in text and (committed / "session_listing.json").read_text() == text
