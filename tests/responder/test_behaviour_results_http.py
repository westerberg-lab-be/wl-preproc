"""`GET /behaviour/results` and one result's files (design spec
`2026-12-07-behaviour-job-design.md` section 7)."""

from __future__ import annotations

from tests.behaviour.helpers import purged  # noqa: F401 -- autouse: planted rows go after each test

import json
import os
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from tests.behaviour.helpers import finished_result, placed_canonical
from tests.responder.test_http import TOKEN, _health_ok, _unused
from wl_xpreproc.responder.handler import make_handler

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16


@pytest.fixture
def serve_behaviour():
    started = []

    def _start(list_fn=_unused, file_fn=_unused):
        handler_cls = make_handler(TOKEN, _health_ok, _unused, behaviour_list_fn=list_fn, behaviour_file_fn=file_fn)
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        started.append(httpd)
        return f"http://127.0.0.1:{httpd.server_address[1]}"

    yield _start
    for httpd in started:
        httpd.shutdown()
        httpd.server_close()


def _get(url: str) -> tuple[int, str, bytes]:
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {TOKEN}"})
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, response.headers["Content-Type"], response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.headers["Content-Type"], error.read()


def _serve_db(serve_behaviour, root, prefix):
    from wl_xpreproc.responder.behaviour import list_results, result_file

    return serve_behaviour(list_fn=lambda since, limit: list_results(since, limit, prefix=prefix),
                           file_fn=lambda result_id, path: result_file(root, result_id, path, prefix=prefix))


def test_the_log_pages_by_cursor(dj_conn, prefix, tmp_path, serve_behaviour):
    from wl_xpreproc.schema import behaviour

    key = placed_canonical("bhvlog1", prefix=prefix, share_root=tmp_path / "share", runs={1: "popout"})
    floor = int(max(list(behaviour.BehaviourResult.to_arrays("result_id")) or [0]))
    ids = [finished_result(key, root=tmp_path, files={"manifest.json": b"{}"}, keys=(f"bhvlog1-{n}",))
           for n in range(3)]
    base = _serve_db(serve_behaviour, tmp_path, prefix)
    status, _type, body = _get(f"{base}/behaviour/results?since={floor}&limit=2")
    page = json.loads(body)
    assert status == 200 and [r["result_id"] for r in page["results"]] == ids[:2] and page["cursor"] == ids[1]
    assert page["results"][0]["idempotency_keys"] == ["bhvlog1-0"]
    assert page["results"][0]["identifier"] == "bhvlog1_2027-01-05_01_m1_a1"
    assert page["results"][0]["files"][0]["path"] == "manifest.json"
    page = json.loads(_get(f"{base}/behaviour/results?since={ids[1]}&limit=2")[2])
    assert [r["result_id"] for r in page["results"]] == ids[2:] and page["cursor"] == ids[2]
    empty = json.loads(_get(f"{base}/behaviour/results?since={ids[2]}")[2])
    assert empty == {"cursor": ids[2], "results": []}


def test_a_listed_json_and_png_are_served_with_their_types(dj_conn, prefix, tmp_path, serve_behaviour):
    key = placed_canonical("bhvlog2", prefix=prefix, share_root=tmp_path / "share", runs={1: "popout"})
    result = finished_result(key, root=tmp_path, files={"manifest.json": b'{"a": 1}',
                                                        "popout/summary/rate.png": PNG})
    base = _serve_db(serve_behaviour, tmp_path, prefix)
    assert _get(f"{base}/behaviour/results/{result}/manifest.json") == (200, "application/json", b'{"a": 1}')
    assert _get(f"{base}/behaviour/results/{result}/popout/summary/rate.png") == (200, "image/png", PNG)


def test_a_path_outside_the_result_is_404(dj_conn, prefix, tmp_path, serve_behaviour):
    """Review Focus 2."""
    import hashlib

    from wl_xpreproc.schema import behaviour

    key = placed_canonical("bhvlog3", prefix=prefix, share_root=tmp_path / "share", runs={1: "popout"})
    result = finished_result(key, root=tmp_path, files={"manifest.json": b"{}"})
    secret = tmp_path / "secret.json"
    secret.write_bytes(b'{"secret": true}')
    os.symlink(secret, tmp_path / "results" / str(result) / "link.json")
    behaviour.BehaviourResult.File.insert1({"result_id": result, "path": "link.json", "n_bytes": 16,
                                            "sha256": hashlib.sha256(secret.read_bytes()).hexdigest()})
    (tmp_path / "results" / str(result) / "unlisted.json").write_bytes(b"{}")
    base = _serve_db(serve_behaviour, tmp_path, prefix)
    for path in ("../secret.json", "%2E%2E/secret.json", "..%2Fsecret.json", "/etc/passwd", "link.json",
                 "unlisted.json", "manifest.json/"):
        status, _type, body = _get(f"{base}/behaviour/results/{result}/{path}")
        assert status == 404, path
        assert b"secret" not in body
    assert _get(f"{base}/behaviour/results/x/manifest.json")[0] == 404


def test_a_refused_file_is_404_with_its_reason(dj_conn, prefix, tmp_path, serve_behaviour):
    key = placed_canonical("bhvlog4", prefix=prefix, share_root=tmp_path / "share", runs={1: "popout"})
    result = finished_result(key, root=tmp_path, files={}, refused=[
        {"path": "popout/big.png", "n_bytes": 3_000_000, "bound": 2_097_152, "reason": "over its bound"}])
    base = _serve_db(serve_behaviour, tmp_path, prefix)
    status, _type, body = _get(f"{base}/behaviour/results/{result}/popout/big.png")
    assert status == 404 and "over its bound" in json.loads(body)["error"]


def test_a_changed_copy_is_500_never_served(dj_conn, prefix, tmp_path, serve_behaviour):
    key = placed_canonical("bhvlog5", prefix=prefix, share_root=tmp_path / "share", runs={1: "popout"})
    result = finished_result(key, root=tmp_path, files={"manifest.json": b'{"a": 1}'})
    (tmp_path / "results" / str(result) / "manifest.json").write_bytes(b'{"a": 2}')
    base = _serve_db(serve_behaviour, tmp_path, prefix)
    status, _type, body = _get(f"{base}/behaviour/results/{result}/manifest.json")
    assert status == 500 and b'"a": 2' not in body


def test_the_behaviour_action_needs_the_root(tmp_path):
    from wl_xpreproc.responder.actions import available_actions

    assert "behaviour" not in [action.name for action in available_actions(behaviour_root=None)]
    assert "behaviour" not in [action.name for action in available_actions(behaviour_root=tmp_path)]
    (tmp_path / "results").mkdir()
    assert "behaviour" in [action.name for action in available_actions(behaviour_root=tmp_path)]
