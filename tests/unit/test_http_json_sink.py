from __future__ import annotations

import json
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from aimlab.contracts import AimCommand
from aimlab.control.http_json import HttpJsonGameApiSink
from aimlab.errors import ControlError, NotConfiguredError


@contextmanager
def _server(response_body, status=200):
    received = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            received.append(
                {
                    "body": json.loads(self.rfile.read(length).decode("utf-8")),
                    "auth": self.headers.get("Authorization"),
                }
            )
            payload = json.dumps(response_body).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/aim", received
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_posts_clamped_counts_and_requires_explicit_ack():
    with _server({"applied": True, "note": "ok"}) as (url, received):
        sink = HttpJsonGameApiSink(url, max_counts_per_tick=100)
        out = sink.apply(AimCommand(dx_counts=500.0, dy_counts=-20.0, t_capture=12.5))
    assert out.applied is True
    assert out.dx_counts == 100.0
    assert out.dy_counts == -20.0
    assert received[0]["body"]["dx_counts"] == 100.0
    assert received[0]["body"]["t_capture"] == 12.5


def test_server_can_refuse_command():
    with _server({"applied": False, "note": "blocked"}) as (url, _):
        out = HttpJsonGameApiSink(url).apply(AimCommand(1.0, 2.0, 1.0))
    assert out.applied is False
    assert out.note == "blocked"


def test_missing_ack_is_an_error():
    with _server({"ok": True}) as (url, _):
        with pytest.raises(ControlError, match="applied"):
            HttpJsonGameApiSink(url).apply(AimCommand(1.0, 2.0, 1.0))


def test_http_error_is_surfaced():
    with _server({"applied": True}, status=500) as (url, _):
        with pytest.raises(ControlError, match="HTTP 500"):
            HttpJsonGameApiSink(url).apply(AimCommand(1.0, 2.0, 1.0))


def test_empty_endpoint_is_not_configured():
    with pytest.raises(NotConfiguredError):
        HttpJsonGameApiSink("").apply(AimCommand(1.0, 2.0, 1.0))


def test_bearer_token_is_sent_when_configured():
    with _server({"applied": True}) as (url, received):
        HttpJsonGameApiSink(url, auth_token="secret").apply(AimCommand(1.0, 2.0, 1.0))
    assert received[0]["auth"] == "Bearer secret"
