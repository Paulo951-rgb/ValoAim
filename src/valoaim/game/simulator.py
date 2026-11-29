"""Developer-controlled ``valoaim.game.v2`` simulator.

This is **not** the game. It implements the documented wire contract, keeps
actors in a viewport, applies bounded camera deltas and enforces training/fire
rules so the complete command path can be tested without claiming that a real
game moved or fired.

It is used by the automated tests and by ``python -m valoaim.cli serve-sim``.
"""

from __future__ import annotations

import json
import math
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field, replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlsplit

from valoaim.contracts import BBox, Point
from valoaim.errors import GameProtocolError, GameRefusedError, GameUnavailableError
from valoaim.game.protocol import (
    PROTOCOL,
    PROTOCOL_VERSION,
    SESSION_HEADER,
    AimPayload,
    FireAck,
    FirePayload,
    GameAck,
    GameActor,
    GameCamera,
    GameHello,
    GamePlayer,
    GameState,
    GameTraining,
)


@dataclass
class SimulatedActor:
    actor_id: int
    class_name: str = "yoru"
    team: str = "red"
    is_enemy: bool = True
    is_bot: bool = True
    alive: bool = True
    visible: bool = True
    x: float = 1100.0
    y: float = 540.0
    w: float = 80.0
    h: float = 190.0
    head_offset: float = 0.12
    distance_m: float = 15.0

    def to_game_actor(self, width: int, height: int) -> GameActor:
        left = self.x - self.w / 2.0
        top = self.y - self.h / 2.0
        head = Point(self.x, top + self.head_offset * self.h)
        return GameActor(
            actor_id=self.actor_id,
            class_name=self.class_name,
            team=self.team,
            is_enemy=self.is_enemy,
            is_bot=self.is_bot,
            alive=self.alive,
            visible=self.visible,
            screen_box=BBox(left, top, self.w, self.h),
            head_screen=head,
            head_confidence=1.0 if self.visible else 0.0,
            head_authoritative=True,
            distance_m=self.distance_m,
        )


@dataclass
class SimulatedGame:
    token: str = ""
    width: int = 1920
    height: int = 1080
    fov_h_deg: float = 103.0
    fov_v_deg: float | None = None
    session_id: str = field(default_factory=lambda: uuid.uuid4().hex[:16])
    game_version: str = "sim-2.0"
    game_name: str = "ValoAim protocol simulator"
    protocol_name: str = PROTOCOL
    protocol_version: int = PROTOCOL_VERSION
    training_active: bool = True
    training_authorized: bool = True
    max_deg_per_tick: float = 5.0
    fire_interval_s: float = 0.12
    actors: list[SimulatedActor] = field(default_factory=lambda: [
        SimulatedActor(101, "yoru", "red", True, True, True, True, 1100.0, 540.0, distance_m=14.2),
        SimulatedActor(102, "jett", "blue", False, True, True, True, 700.0, 540.0, distance_m=11.0),
        SimulatedActor(103, "neon", "red", True, True, True, False, 1500.0, 520.0, distance_m=22.0),
    ])
    player: GamePlayer = field(default_factory=lambda: GamePlayer(alive=True, team="blue", can_fire=True, reloading=False, ammo=30))
    seq: int = 0
    last_command_seq: int = 0
    commands: int = 0
    applied: int = 0
    rejected: int = 0
    fire_shots: int = 0
    last_error: str = ""
    events: list[dict[str, Any]] = field(default_factory=list)
    _aim_times: deque[float] = field(default_factory=deque, repr=False)
    _last_shot: float = field(default=0.0, repr=False)
    _reload_until: float = field(default=0.0, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    @property
    def camera(self) -> GameCamera:
        return GameCamera(
            width=self.width,
            height=self.height,
            fov_h_deg=self.fov_h_deg,
            fov_v_deg=self.fov_v_deg,
            crosshair=Point(self.width / 2.0, self.height / 2.0),
        )

    def hello(self) -> GameHello:
        return GameHello(
            protocol=self.protocol_name,
            protocol_version=self.protocol_version,
            game_version=self.game_version,
            session_id=self.session_id,
            server_time=time.time(),
            training_mode=self.training_active,
            training_authorized=self.training_authorized,
            capabilities=(
                "state",
                "aim",
                "fire",
                "head_projection",
                "head_authoritative",
                "visibility",
                "bot_filter",
                "command_envelope",
            ),
            game_name=self.game_name,
            last_command_seq=self.last_command_seq,
        )

    def state(self) -> GameState:
        with self._lock:
            self.seq += 1
            self._advance_reload(time.perf_counter())
            return GameState(
                session_id=self.session_id,
                seq=self.seq,
                timestamp=time.time(),
                camera=self.camera,
                player=self.player,
                training=GameTraining(active=self.training_active, authorized=self.training_authorized),
                actors=tuple(a.to_game_actor(self.width, self.height) for a in self.actors),
                map_name="training_range",
                game_name=self.game_name,
            )

    def _actor(self, actor_id: int | None) -> SimulatedActor | None:
        if actor_id is None:
            return None
        return next((a for a in self.actors if a.actor_id == actor_id), None)

    def _valid_enemy(self, actor_id: int | None) -> SimulatedActor:
        actor = self._actor(actor_id)
        if actor is None:
            raise GameRefusedError("unknown target")
        if not actor.is_bot:
            raise GameRefusedError("target is not a bot")
        if not actor.is_enemy:
            raise GameRefusedError("target is an ally")
        if not actor.alive:
            raise GameRefusedError("target is dead")
        if not actor.visible:
            raise GameRefusedError("target is not visible")
        return actor

    def _accept_command(self, payload: AimPayload | FirePayload) -> None:
        """Validate session, expiry and monotonic sequence before any action."""
        if payload.session_id != self.session_id:
            raise GameProtocolError("unknown session")
        age = time.time() - payload.timestamp
        if age < -0.5 or age > payload.ttl_ms / 1000.0:
            raise GameRefusedError("command expired")
        if payload.command_seq <= self.last_command_seq:
            raise GameRefusedError("duplicate or out-of-order command")
        self.last_command_seq = payload.command_seq

    def _advance_reload(self, now: float) -> None:
        if self.player.reloading and now >= self._reload_until:
            self.player = replace(self.player, reloading=False, ammo=30)

    def apply_aim(self, payload: AimPayload) -> GameAck:
        with self._lock:
            self._accept_command(payload)
            if not self.training_active or not self.training_authorized:
                raise GameRefusedError("aim is only allowed in an authorized training session")
            self._valid_enemy(payload.target_id)
            now = time.perf_counter()
            while self._aim_times and self._aim_times[0] < now - 1.0:
                self._aim_times.popleft()
            if len(self._aim_times) >= 240:
                self.rejected += 1
                raise GameUnavailableError("aim rate limit exceeded")
            self._aim_times.append(now)
            if not (math.isfinite(payload.dx_deg) and math.isfinite(payload.dy_deg)):
                raise GameProtocolError("aim correction must be finite")
            dx = max(-self.max_deg_per_tick, min(self.max_deg_per_tick, payload.dx_deg))
            dy = max(-self.max_deg_per_tick, min(self.max_deg_per_tick, payload.dy_deg))
            fov_v = self.fov_v_deg
            if fov_v is None:
                fov_v = math.degrees(
                    2.0 * math.atan(math.tan(math.radians(self.fov_h_deg) / 2.0) * self.height / self.width)
                )
            px_per_deg_x = self.width / self.fov_h_deg
            px_per_deg_y = self.height / fov_v
            # Protocol convention: +yaw looks right, +pitch looks up.
            # Looking right moves actors left; looking up moves actors down.
            for actor in self.actors:
                actor.x -= dx * px_per_deg_x
                actor.y += dy * px_per_deg_y
                actor.x = max(0.0, min(float(self.width - 1), actor.x))
                actor.y = max(0.0, min(float(self.height - 1), actor.y))
            self.commands += 1
            self.applied += 1
            self.last_error = ""
            self.events.append({"kind": "aim", "dx": dx, "dy": dy, "target": payload.target_id})
            return GameAck(applied=True, reason="ok", seq=payload.command_seq)

    def fire(self, payload: FirePayload) -> FireAck:
        with self._lock:
            self._accept_command(payload)
            if not self.training_authorized or not self.training_active:
                raise GameRefusedError("firing is only allowed in an authorized training session")
            self._valid_enemy(payload.target_id)
            now = time.perf_counter()
            self._advance_reload(now)
            if not self.player.alive:
                raise GameRefusedError("player is dead")
            if not self.player.can_fire:
                raise GameRefusedError("weapon cannot fire")
            if self.player.reloading:
                self.rejected += 1
                return FireAck(fired=False, reason="reloading", shots=self.fire_shots, seq=payload.command_seq)
            if self.player.ammo <= 0:
                self.player = replace(self.player, reloading=True)
                self._reload_until = now + 1.2
                self.rejected += 1
                return FireAck(fired=False, reason="no_ammo", shots=self.fire_shots, seq=payload.command_seq)
            if now - self._last_shot < self.fire_interval_s:
                self.rejected += 1
                return FireAck(fired=False, reason="cooldown", shots=self.fire_shots, seq=payload.command_seq)
            self._last_shot = now
            self.player = replace(self.player, ammo=self.player.ammo - 1)
            self.fire_shots += 1
            if self.player.ammo <= 0:
                self.player = replace(self.player, reloading=True)
                self._reload_until = now + 1.2
            self.events.append({"kind": "fire", "target": payload.target_id, "shots": self.fire_shots})
            return FireAck(fired=True, reason="ok", shots=self.fire_shots, seq=payload.command_seq)

    # --- test controls ---------------------------------------------------
    def set_training(self, active: bool, authorized: bool) -> None:
        with self._lock:
            self.training_active = bool(active)
            self.training_authorized = bool(authorized)

    def set_player(self, **changes: Any) -> None:
        with self._lock:
            self.player = replace(self.player, **changes)

    def set_actor(self, actor_id: int, **changes: Any) -> None:
        with self._lock:
            for index, actor in enumerate(self.actors):
                if actor.actor_id == actor_id:
                    self.actors[index] = replace(actor, **changes)
                    return
            raise KeyError(f"unknown actor {actor_id}")

    def add_actor(self, actor: SimulatedActor) -> None:
        with self._lock:
            self.actors.append(actor)

    def remove_actor(self, actor_id: int) -> None:
        with self._lock:
            self.actors = [a for a in self.actors if a.actor_id != actor_id]

    def new_session(self) -> str:
        with self._lock:
            self.session_id = uuid.uuid4().hex[:16]
            self.last_command_seq = 0
            return self.session_id


def make_handler(game: SimulatedGame):
    class Handler(BaseHTTPRequestHandler):
        server_version = "ValoAimSim/2.0"

        def _send(self, code: int, body: dict) -> None:
            raw = json.dumps(body).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _authorized(self) -> bool:
            if not game.token:
                return True
            return self.headers.get("Authorization") == f"Bearer {game.token}"

        def _session(self) -> str:
            return self.headers.get(SESSION_HEADER, "")

        def _guard(self) -> bool:
            if not self._authorized():
                self._send(401, {"error": "unauthorized"})
                return False
            return True

        def _require_session(self) -> bool:
            if self._session() != game.session_id:
                self._send(409, {"error": "unknown session"})
                return False
            return True

        def do_GET(self) -> None:  # noqa: N802 - stdlib API
            path = urlsplit(self.path).path.rstrip("/")
            if path == "/valoaim/v2/health":
                self._send(200, {"ok": True, "game": game.game_name, "training": game.training_active})
                return
            if not self._guard():
                return
            if path == "/valoaim/v2/hello":
                self._send(200, game.hello().to_dict())
                return
            if path == "/valoaim/v2/state":
                if not self._require_session():
                    return
                self._send(200, game.state().to_dict())
                return
            self._send(404, {"error": "not found"})

        def do_POST(self) -> None:  # noqa: N802 - stdlib API
            path = urlsplit(self.path).path.rstrip("/")
            if not self._guard():
                return
            if not self._require_session():
                return
            length = int(self.headers.get("Content-Length", 0))
            if length <= 0 or length > 64 * 1024:
                self._send(400, {"error": "invalid body length"})
                return
            try:
                raw = json.loads(self.rfile.read(length).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._send(400, {"error": "invalid JSON"})
                return
            try:
                if path == "/valoaim/v2/aim":
                    ack = game.apply_aim(AimPayload.from_dict(raw))
                    self._send(200, {"applied": ack.applied, "reason": ack.reason, "seq": ack.seq})
                    return
                if path == "/valoaim/v2/fire":
                    ack = game.fire(FirePayload.from_dict(raw))
                    self._send(200, {
                        "fired": ack.fired, "reason": ack.reason,
                        "shots": ack.shots, "seq": ack.seq,
                    })
                    return
            except GameUnavailableError as exc:
                self._send(429, {"error": str(exc)})
                return
            except GameRefusedError as exc:
                self._send(403, {"error": str(exc)})
                return
            except GameProtocolError as exc:
                self._send(400, {"error": str(exc)})
                return
            self._send(404, {"error": "not found"})

        def log_message(self, *args: Any) -> None:
            return None

    return Handler


class SimulatorServer:
    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 0,
        *,
        token: str = "",
        game: SimulatedGame | None = None,
    ) -> None:
        self.game = game or SimulatedGame(token=token)
        self.game.token = token
        self._server = ThreadingHTTPServer((host, port), make_handler(self.game))
        self._server.daemon_threads = True
        self._thread: threading.Thread | None = None

    @property
    def port(self) -> int:
        return int(self._server.server_address[1])

    @property
    def url(self) -> str:
        host = self._server.server_address[0]
        return f"http://{host}:{self.port}"

    def start(self) -> "SimulatorServer":
        if self._thread is not None:
            return self
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True, name="valoaim-sim")
        self._thread.start()
        return self

    def stop(self) -> None:
        if self._thread is None:
            self._server.server_close()
            return
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=2.0)
        self._thread = None

    def __enter__(self) -> "SimulatorServer":
        return self.start()

    def __exit__(self, *exc: object) -> None:
        self.stop()
