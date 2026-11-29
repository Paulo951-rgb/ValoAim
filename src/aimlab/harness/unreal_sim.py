"""Developer-controlled Unreal bridge simulator for protocol and closed-loop tests.

It is NOT the Unreal game. It implements the documented ``aimlab.unreal.v1`` wire
contract, keeps actors in a small viewport, and applies a bounded camera delta so
the complete command path can be exercised without claiming that a real game moved.
"""

from __future__ import annotations

import json
import math
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from aimlab.unreal.protocol import PROTOCOL, PROTOCOL_VERSION


@dataclass
class SimActor:
    actor_id: int
    name: str
    team: str
    is_enemy: bool
    is_bot: bool
    x: float
    y: float
    w: float = 80.0
    h: float = 180.0
    visible: bool = True
    alive: bool = True
    head_offset: float = 0.12
    distance_m: float = 12.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "actor_id": self.actor_id,
            "class_name": self.name,
            "team": self.team,
            "is_enemy": self.is_enemy,
            "is_bot": self.is_bot,
            "alive": self.alive,
            "visible": self.visible,
            "screen_box": [self.x - self.w / 2, self.y - self.h / 2, self.w, self.h],
            "head_screen": [self.x, self.y - self.h / 2 + self.head_offset * self.h],
            "head_confidence": 1.0 if self.visible else 0.0,
            "distance_m": self.distance_m,
            "position_3d": [self.x / 100.0, self.y / 100.0, 0.0],
            "head_3d": [self.x / 100.0, self.y / 100.0, 1.7],
        }


@dataclass
class SimState:
    width: int = 1920
    height: int = 1080
    fov_h_deg: float = 103.0
    training_mode: bool = True
    training_authorized: bool = True
    token: str = ""
    max_deg_per_tick: float = 5.0
    actors: list[SimActor] = field(default_factory=lambda: [
        SimActor(1, "Bot_Enemy", "red", True, True, 1120.0, 540.0),
        SimActor(2, "Bot_Ally", "blue", False, True, 600.0, 540.0),
        SimActor(3, "Bot_Enemy_Occluded", "red", True, True, 1400.0, 520.0, visible=False),
    ])
    seq: int = 0
    commands: int = 0
    applied: int = 0
    last_error: str = ""
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "seq": self.seq,
                "game_time": self.seq / 120.0,
                "camera": {"width": self.width, "height": self.height,
                           "fov_h_deg": self.fov_h_deg, "fov_v_deg": None},
                "actors": [a.to_dict() for a in self.actors],
                "training_mode": self.training_mode,
                "training_authorized": self.training_authorized,
                "server_name": "aimlab-unreal-sim",
                "map_name": "sim_range",
            }

    def hello(self) -> dict[str, Any]:
        with self._lock:
            return {
                "protocol": PROTOCOL,
                "protocol_version": PROTOCOL_VERSION,
                "game_version": "sim-1.0",
                "training_mode": self.training_mode,
                "training_authorized": self.training_authorized,
                "server_name": "aimlab-unreal-sim",
                "capabilities": ["state", "aim", "health"],
            }

    def apply_aim(self, dx_deg: float, dy_deg: float, target_id: int | None) -> tuple[bool, str]:
        with self._lock:
            self.commands += 1
            if not (math.isfinite(dx_deg) and math.isfinite(dy_deg)):
                self.last_error = "non-finite"
                return False, "non-finite correction"
            if not self.training_authorized:
                self.last_error = "not authorized"
                return False, "training session is read-only"
            if target_id is not None:
                target = next((a for a in self.actors if a.actor_id == target_id), None)
                if target is None or not target.is_enemy or not target.alive:
                    self.last_error = "invalid target"
                    return False, "target is not a live enemy"
            dx = max(-self.max_deg_per_tick, min(self.max_deg_per_tick, dx_deg))
            dy = max(-self.max_deg_per_tick, min(self.max_deg_per_tick, dy_deg))
            px_per_deg_x = self.width / self.fov_h_deg
            fov_v = math.degrees(2.0 * math.atan(math.tan(math.radians(self.fov_h_deg) / 2.0)
                                                  * self.height / self.width))
            px_per_deg_y = self.height / fov_v
            # Positive yaw looks right, so actors shift left on screen; positive
            # pitch looks down, so actors shift up.
            for actor in self.actors:
                actor.x -= dx * px_per_deg_x
                actor.y -= dy * px_per_deg_y
                if not (0.0 <= actor.x <= self.width and 0.0 <= actor.y <= self.height):
                    actor.visible = False
            self.seq += 1
            self.applied += 1
            self.last_error = ""
            return True, f"applied dx={dx:.4f} dy={dy:.4f}"


def make_handler(state: SimState):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, body: dict) -> None:
            raw = json.dumps(body).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _authorized(self) -> bool:
            if not state.token:
                return True
            return self.headers.get("Authorization") == f"Bearer {state.token}"

        def do_GET(self):  # noqa: N802 - stdlib API
            if self.path in ("/aimlab/v1/hello", "/aimlab/v1/hello/"):
                if not self._authorized():
                    self._send(401, {"error": "unauthorized"})
                    return
                self._send(200, state.hello())
                return
            if self.path in ("/aimlab/v1/state", "/aimlab/v1/state/"):
                if not self._authorized():
                    self._send(401, {"error": "unauthorized"})
                    return
                self._send(200, state.snapshot())
                return
            if self.path in ("/aimlab/v1/health", "/aimlab/v1/health/"):
                self._send(200, {"ok": True, "server": "aimlab-unreal-sim"})
                return
            self._send(404, {"error": "not found"})

        def do_POST(self):  # noqa: N802 - stdlib API
            if self.path not in ("/aimlab/v1/aim", "/aimlab/v1/aim/"):
                self._send(404, {"error": "not found"})
                return
            if not self._authorized():
                self._send(401, {"error": "unauthorized"})
                return
            length = int(self.headers.get("Content-Length", 0))
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                dx = float(payload["dx_deg"])
                dy = float(payload["dy_deg"])
                target_id = payload.get("target_id")
                target_id = None if target_id is None else int(target_id)
            except (KeyError, ValueError, TypeError, json.JSONDecodeError):
                self._send(400, {"applied": False, "error": "invalid payload"})
                return
            ok, note = state.apply_aim(dx, dy, target_id)
            self._send(200, {"applied": ok, "note": note, "seq": state.seq})

        def log_message(self, *args):
            pass

    return Handler


def make_unreal_server(
    host: str = "127.0.0.1",
    port: int = 0,
    *,
    token: str = "",
    state: SimState | None = None,
) -> tuple[ThreadingHTTPServer, SimState]:
    state = state or SimState(token=token)
    state.token = token
    server = ThreadingHTTPServer((host, port), make_handler(state))
    return server, state
