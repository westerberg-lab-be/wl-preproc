"""`POST /jobs` dispatches on `domain` (design spec
`2026-12-07-behaviour-job-design.md` section 3.1), over real HTTP with a
stand-in `accept_fn`."""

from __future__ import annotations

import json

from tests.responder.test_http import TOKEN, _health_ok, _request, _valid_job_payload, start_server  # noqa: F401
from wl_xpreproc.contracts.protocol import BehaviourRequest, JobRequest

_BEHAVIOUR = {
    "domain": "behaviour", "idempotency_key": "bhv-http-1", "task": "popout", "run_numbers": [1],
    "activation": {"subject": "s", "session_datetime": "2027-01-05T10:00:00", "montage_id": 1, "activation_id": 2},
}


def _recording(answer: dict):
    seen = []

    def accept_fn(request):
        seen.append(request)
        return answer

    return seen, accept_fn


def test_a_behaviour_request_is_answered_with_its_job(start_server):
    seen, accept_fn = _recording({"job": 7, "accepted": True})
    base = start_server(TOKEN, _health_ok, accept_fn)
    status, body = _request(f"{base}/jobs", method="POST", token=TOKEN, body=_BEHAVIOUR)
    assert status == 200
    assert json.loads(body) == {"job": 7, "accepted": True}
    assert isinstance(seen[0], BehaviourRequest)


def test_a_behaviour_request_with_metadata_is_422(start_server):
    seen, accept_fn = _recording({"job": 7, "accepted": True})
    base = start_server(TOKEN, _health_ok, accept_fn)
    body = {**_BEHAVIOUR, "metadata": {"experimenter": "someone"}}
    status, _ = _request(f"{base}/jobs", method="POST", token=TOKEN, body=body)
    assert status == 422
    assert seen == []


def test_an_unknown_domain_is_422_naming_the_domains(start_server):
    seen, accept_fn = _recording({})
    base = start_server(TOKEN, _health_ok, accept_fn)
    status, body = _request(f"{base}/jobs", method="POST", token=TOKEN, body={**_valid_job_payload(), "domain": "x"})
    assert status == 422
    assert json.loads(body) == {
        "error": "unknown domain 'x'; the domains are atlas, behaviour, calibration, export, neural"}
    assert seen == []


def test_neural_requests_answer_as_before(start_server):
    seen, accept_fn = _recording({"subject": "htprobe"})
    base = start_server(TOKEN, _health_ok, accept_fn)
    status, body = _request(f"{base}/jobs", method="POST", token=TOKEN, body=_valid_job_payload())
    assert status == 200
    assert json.loads(body) == {"activation": {"subject": "htprobe"}, "accepted": True}
    assert isinstance(seen[0], JobRequest)


def test_the_server_routes_a_behaviour_request_and_translates_key_reuse(monkeypatch):
    import pytest

    from wl_xpreproc.behaviour import accept as accept_module
    from wl_xpreproc.responder import server
    from wl_xpreproc.responder.handler import ConflictError
    from wl_xpreproc.schema.request import KeyReuseError

    request = BehaviourRequest.model_validate(_BEHAVIOUR)
    monkeypatch.setattr(accept_module, "accept_behaviour", lambda req, prefix: {"job": 3, "accepted": True})
    assert server._translate_accept_errors(request, prefix="p_") == {"job": 3, "accepted": True}

    def reused(req, prefix):
        raise KeyReuseError("reused")

    monkeypatch.setattr(accept_module, "accept_behaviour", reused)
    with pytest.raises(ConflictError):
        server._translate_accept_errors(request, prefix="p_")
