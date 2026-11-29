"""Minimal HTTP aim-command harness for transport validation.

This is **not** the test game and does not pretend to be one. It is a local,
developer-controlled endpoint that accepts the documented ``http_json`` contract and
moves a synthetic crosshair so the full command path can be tested without an
unverified input API. The official ``game_api`` backend remains separate.
"""

from __future__ import annotations

import json
import math
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


@dataclass
class HarnessState:
    x: float = 640.0
    y: float = 360.0
    commands: int = 0
    applied: int = 0
    history: list[dict] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def apply(self, dx: float, dy: float, t_capture: float, command_id: str = "") -> dict:
        with self._lock:
            self.x += dx
            self.y += dy
            self.commands += 1
            self.applied += 1
            entry = {"dx": dx, "dy": dy, "x": self.x, "y": self.y, "t_capture": t_capture}
            self.history.append(entry)
            if len(self.history) > 1000:
                self.history = self.history[-1000:]
            return {"applied": True, "x": self.x, "y": self.y, "command_id": command_id}

    def reset(self) -> None:
        with self._lock:
            self.x = 640.0
            self.y = 360.0
            self.commands = 0
            self.applied = 0
            self.history.clear()

    def snapshot(self) -> dict:
        with self._lock:
            return {"x": self.x, "y": self.y, "commands": self.commands, "applied": self.applied}


def make_handler(state: HarnessState):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, body: dict) -> None:
            raw = json.dumps(body).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_POST(self):  # noqa: N802 - stdlib API
            if self.path == "/reset":
                state.reset()
                self._send(200, {"ok": True})
                return
            if self.path != "/aim":
                self._send(404, {"applied": False, "error": "not found"})
                return
            length = int(self.headers.get("Content-Length", 0))
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                dx, dy = float(payload["dx_counts"]), float(payload["dy_counts"])
                t_capture = float(payload.get("t_capture", 0.0))
            except (KeyError, ValueError, TypeError, json.JSONDecodeError):
                self._send(400, {"applied": False, "error": "invalid payload"})
                return
            if not (math.isfinite(dx) and math.isfinite(dy)):
                self._send(400, {"applied": False, "error": "non-finite counts"})
                return
            self._send(200, state.apply(dx, dy, t_capture, str(payload.get("command_id", ""))))

        def do_GET(self):  # noqa: N802 - stdlib API
            if self.path in ("/state", "/health"):
                self._send(200, state.snapshot())
            else:
                self._send(404, {"error": "not found"})

        def log_message(self, *args):
            pass

    return Handler


def make_server(host: str = "127.0.0.1", port: int = 0) -> tuple[ThreadingHTTPServer, HarnessState]:
    state = HarnessState()
    server = ThreadingHTTPServer((host, port), make_handler(state))
    return server, state
