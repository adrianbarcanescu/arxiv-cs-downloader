import datetime
import http.client
import json
import threading

import pytest

from arxivdl.app import App
from arxivdl.config import load_config
from arxivdl.server import make_server
from test_app import write_config
from test_queue_db import STATE, make_entry

DAY = datetime.datetime(2026, 12, 7, 10, 0)
TOKENS = {}


@pytest.fixture
def running(tmp_path, built):
    config_path = write_config(tmp_path, per_category_limit=1)
    app = App(
        config_path,
        now=lambda: DAY,
        dll_path=built["dll"],
        notify=lambda title, message: None,
    )
    queue = app.open_queue()
    queue.record_page("cs.GL", [make_entry("a", day=2), make_entry("b", day=1)], STATE, True, 1)
    queue.close()
    server = make_server(app, port=0)
    thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
    thread.start()
    TOKENS[server.server_address[1]] = server.token
    yield app, server.server_address[1], config_path
    server.shutdown()
    server.server_close()


def request(port, method, path, body=None, headers=None, host=None):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    all_headers = {"Host": host or f"127.0.0.1:{port}"}
    if body is not None:
        all_headers.update(
            {
                "Content-Type": "application/json",
                "X-Arxivdl": TOKENS[port],
                "Origin": f"http://127.0.0.1:{port}",
            }
        )
    all_headers.update(headers or {})
    payload = None if body is None else json.dumps(body)
    connection.request(method, path, body=payload, headers=all_headers)
    response = connection.getresponse()
    data = response.read()
    connection.close()
    return response, data


def test_index_page(running):
    _, port, _ = running
    response, data = request(port, "GET", "/")
    assert response.status == 200
    assert response.getheader("Content-Type").startswith("text/html")
    assert b"arxiv-cs-downloader" in data
    assert TOKENS[port].encode() in data
    assert b"__ARXIVDL_TOKEN__" not in data
    assert response.getheader("X-Content-Type-Options") == "nosniff"
    assert "default-src 'self'" in response.getheader("Content-Security-Policy")


@pytest.mark.parametrize("path", ["/ui/app.js", "/ui/style.css"])
def test_static_assets(running, path):
    _, port, _ = running
    assert request(port, "GET", path)[0].status == 200


@pytest.mark.parametrize("path", ["/ui/../config.json", "/config.json", "/ui/x.js", "/api/nope"])
def test_unknown_paths_404(running, path):
    _, port, _ = running
    assert request(port, "GET", path)[0].status == 404


def test_status(running):
    _, port, _ = running
    response, data = request(port, "GET", "/api/status")
    status = json.loads(data)
    assert response.status == 200
    assert status["mode"] == "day"
    assert status["allowed"] is False
    assert status["cap"] == 1
    assert status["categories"][0]["code"] == "cs.GL"
    assert status["categories"][0]["name"] == "General Literature"
    assert status["categories"][0]["pending"] == 1
    assert status["estimate"]["pdfs"] == 1
    assert status["blocked"] is None
    assert status["worker_alive"] is False


def test_foreign_host_rejected(running):
    _, port, _ = running
    assert request(port, "GET", "/api/status", host="evil.example:80")[0].status == 403


def test_post_requires_custom_header(running):
    _, port, _ = running
    response, _ = request(port, "POST", "/api/approve", body={}, headers={"X-Arxivdl": ""})
    assert response.status == 403


def test_post_rejects_foreign_origin(running):
    _, port, _ = running
    response, _ = request(
        port, "POST", "/api/approve", body={}, headers={"Origin": "http://evil.example"}
    )
    assert response.status == 403


def test_approve_and_pause(running):
    _, port, _ = running
    response, data = request(port, "POST", "/api/approve", body={})
    assert response.status == 200
    status = json.loads(data)
    assert status["allowed"] is True
    assert status["remaining_seconds"] == 3600
    status = json.loads(request(port, "POST", "/api/pause", body={})[1])
    assert status["allowed"] is False


def test_continuous_until_pause(running):
    _, port, _ = running
    status = json.loads(request(port, "POST", "/api/continuous", body={})[1])
    assert status["allowed"] is True and status["continuous"] is True
    assert status["awaiting_approval"] is False
    status = json.loads(request(port, "POST", "/api/pause", body={})[1])
    assert status["allowed"] is False and status["continuous"] is False


def test_set_limit_updates_config_and_queue(running):
    app, port, config_path = running
    response, data = request(port, "POST", "/api/limit", body={"value": 2})
    assert response.status == 200
    assert json.loads(data)["cap"] == 2
    assert load_config(config_path).per_category_limit == 2
    assert app.config.per_category_limit == 2
    assert json.loads(data)["categories"][0]["pending"] == 2


@pytest.mark.parametrize("value", [0, -1, "5", None, 1.5])
def test_set_limit_rejects_invalid(running, value):
    _, port, config_path = running
    response, _ = request(port, "POST", "/api/limit", body={"value": value})
    assert response.status == 400
    assert load_config(config_path).per_category_limit == 1


def test_clear_block_and_retry_failed(running):
    app, port, _ = running
    queue = app.open_queue()
    queue.set_setting("blocked", {"reason": "HTTP 403", "at": "x"})
    queue.mark_failed("a", "HTTP 404")
    queue.close()
    status = json.loads(request(port, "GET", "/api/status")[1])
    assert status["blocked"]["reason"] == "HTTP 403"
    assert status["categories"][0]["failed"] == 1
    status = json.loads(request(port, "POST", "/api/clear-block", body={})[1])
    assert status["blocked"] is None
    status = json.loads(request(port, "POST", "/api/retry-failed", body={})[1])
    assert status["categories"][0]["failed"] == 0


def test_invalid_json_is_400(running):
    _, port, _ = running
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    connection.request(
        "POST",
        "/api/limit",
        body="{",
        headers={
            "Host": f"127.0.0.1:{port}",
            "Content-Type": "application/json",
            "X-Arxivdl": TOKENS[port],
        },
    )
    assert connection.getresponse().status == 400
    connection.close()


def test_post_with_old_static_header_rejected(running):
    _, port, _ = running
    response, _ = request(port, "POST", "/api/approve", body={}, headers={"X-Arxivdl": "1"})
    assert response.status == 403


def test_stalled_client_times_out(running):
    import socket

    from arxivdl.server import Handler

    assert Handler.timeout == 10
    _, port, _ = running
    with socket.create_connection(("127.0.0.1", port), timeout=15) as stalled:
        stalled.sendall(b"GET /api/status HTTP/1.1\r\n")
        assert request(port, "GET", "/api/status")[0].status == 200
