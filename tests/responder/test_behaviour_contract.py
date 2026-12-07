"""The behaviour request and its results log as contracts (design spec
`2026-12-07-behaviour-job-design.md` sections 3.1 and 7)."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from wl_xpreproc.cli.main import export_schemas
from wl_xpreproc.contracts.protocol import BehaviourRequest, BehaviourResults

_REPO = Path(__file__).resolve().parents[2]

_BODY = {
    "domain": "behaviour",
    "idempotency_key": "k",
    "task": "popout",
    "activation": {"subject": "s", "session_datetime": "2027-01-05T10:00:00", "montage_id": 1, "activation_id": 2},
    "run_numbers": [1, 2],
}


def test_a_behaviour_request_has_no_metadata():
    assert BehaviourRequest.model_validate(_BODY).task == "popout"
    with pytest.raises(ValidationError):
        BehaviourRequest.model_validate({**_BODY, "metadata": {"experimenter": "x"}})
    with pytest.raises(ValidationError):
        BehaviourRequest.model_validate({**_BODY, "run_numbers": []})
    with pytest.raises(ValidationError):
        BehaviourRequest.model_validate({**_BODY, "run_numbers": [0]})
    with pytest.raises(ValidationError):
        BehaviourRequest.model_validate({**_BODY, "domain": "neural"})
    with pytest.raises(ValidationError):
        BehaviourRequest.model_validate({**_BODY, "task": ""})


def test_job_request_json_is_unchanged(tmp_path):
    export_schemas(tmp_path)
    assert (tmp_path / "job_request.json").read_bytes() == (_REPO / "docs/schemas/job_request.json").read_bytes()


def test_the_two_behaviour_schemas_are_exported(tmp_path):
    export_schemas(tmp_path)
    request = json.loads((tmp_path / "behaviour_request.json").read_text())
    assert "metadata" not in request["properties"]
    results = json.loads((tmp_path / "behaviour_results.json").read_text())
    entry = results["$defs"]["BehaviourResultEntry"]["properties"]
    assert entry["outcome"]["enum"] == ["ok", "not_analysed", "error"]
    assert entry["tree"]["enum"] == ["live", "side"]
    for name in ("result_id", "job_id", "idempotency_keys", "commits", "files", "refused"):
        assert name in entry


def test_the_committed_behaviour_schemas_match_the_models(tmp_path):
    export_schemas(tmp_path)
    for name in ("behaviour_request.json", "behaviour_results.json"):
        assert (tmp_path / name).read_bytes() == (_REPO / "docs/schemas" / name).read_bytes()


def test_a_results_page_validates():
    page = {"cursor": 3, "results": [{
        "result_id": 3, "job_id": 1, "origin": "auto", "idempotency_keys": [],
        "activation": _BODY["activation"], "identifier": "s_2027-01-05_01_m1_a2", "task": None,
        "run_numbers": None, "tree": "live", "outcome": "error", "status": None, "reason": "why",
        "commits": {"wl_xeval": None, "wl_xtasks": None, "wl_xcon": None, "wl_xpreproc": "abc"},
        "started_at": None, "finished_at": "2027-01-05T11:00:00", "files": [], "refused": []}]}
    assert BehaviourResults.model_validate(page).results[0].outcome == "error"
