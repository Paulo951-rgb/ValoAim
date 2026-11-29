"""Versioned local protocol between ValoAim and the game: ``valoaim.game.v2``.

The game is the authority for actor identity, team, visibility, head projection,
weapon state and training mode. ValoAim validates every field before use and
refuses to act on incomplete or inconsistent data.

Transport: JSON over HTTP/1.1, loopback by default. Auth: bearer token. Every
request after ``hello`` carries ``X-ValoAim-Session``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from valoaim.contracts import BBox, Point
from valoaim.errors import GameProtocolError

PROTOCOL = "valoaim.game.v2"
PROTOCOL_VERSION = 2
SESSION_HEADER = "X-ValoAim-Session"
MIN_COMMAND_TTL_MS = 1.0
MAX_COMMAND_TTL_MS = 2000.0
MAX_COMMAND_DEGREES = 45.0


def _number(value: Any, name: str, *, minimum: float | None = None) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError) as exc:
        raise GameProtocolError(f"{name} must be a number") from exc
    if out != out or out in (float("inf"), float("-inf")):
        raise GameProtocolError(f"{name} must be finite")
    if minimum is not None and out < minimum:
        raise GameProtocolError(f"{name} must be >= {minimum}")
    return out


def _integer(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise GameProtocolError(f"{name} must be an integer")
    return value


def _boolean(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise GameProtocolError(f"{name} must be a boolean")
    return value


def _string(value: Any, name: str) -> str:
    if not isinstance(value, str):
        raise GameProtocolError(f"{name} must be a string")
    return value


def _pair(value: Any, name: str) -> Point:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise GameProtocolError(f"{name} must be [x, y]")
    return Point(_number(value[0], f"{name}[0]"), _number(value[1], f"{name}[1]"))


def _box(value: Any, name: str) -> BBox:
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        raise GameProtocolError(f"{name} must be [x, y, w, h]")
    x, y, w, h = (_number(v, f"{name}[{i}]") for i, v in enumerate(value))
    if w <= 0.0 or h <= 0.0:
        raise GameProtocolError(f"{name} must have positive width and height")
    return BBox(x, y, w, h)


def _vec3(value: Any, name: str) -> tuple[float, float, float]:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise GameProtocolError(f"{name} must be [x, y, z]")
    return tuple(_number(v, f"{name}[{i}]") for i, v in enumerate(value))  # type: ignore[return-value]


def _validate_command_envelope(
    session_id: str, command_seq: int, timestamp: float, ttl_ms: float, target_id: int
) -> None:
    if not isinstance(session_id, str) or not session_id:
        raise GameProtocolError("command.session_id must be a non-empty string")
    if not isinstance(command_seq, int) or isinstance(command_seq, bool) or command_seq < 1:
        raise GameProtocolError("command.command_seq must be an integer >= 1")
    _number(timestamp, "command.timestamp", minimum=0.0)
    ttl = _number(ttl_ms, "command.ttl_ms", minimum=MIN_COMMAND_TTL_MS)
    if ttl > MAX_COMMAND_TTL_MS:
        raise GameProtocolError(f"command.ttl_ms must be <= {MAX_COMMAND_TTL_MS:g}")
    if not isinstance(target_id, int) or isinstance(target_id, bool) or target_id < 0:
        raise GameProtocolError("command.target_id must be an integer >= 0")


def _validate_degrees(value: float, name: str) -> None:
    number = _number(value, name)
    if abs(number) > MAX_COMMAND_DEGREES:
        raise GameProtocolError(f"{name} must be within +/-{MAX_COMMAND_DEGREES:g} degrees")


@dataclass(frozen=True, slots=True)
class GameCamera:
    width: int
    height: int
    fov_h_deg: float
    fov_v_deg: float | None
    crosshair: Point

    def __post_init__(self) -> None:
        if self.width <= 0 or self.height <= 0:
            raise GameProtocolError("camera width and height must be positive")
        if not (1.0 <= self.fov_h_deg <= 179.0):
            raise GameProtocolError("camera.fov_h_deg must be in (1, 179)")
        if self.fov_v_deg is not None and not (1.0 <= self.fov_v_deg <= 179.0):
            raise GameProtocolError("camera.fov_v_deg must be in (1, 179)")
        if not (0.0 <= self.crosshair.x < self.width and 0.0 <= self.crosshair.y < self.height):
            raise GameProtocolError("camera.crosshair must be inside the viewport")

    @classmethod
    def from_dict(cls, raw: Any) -> "GameCamera":
        if not isinstance(raw, dict):
            raise GameProtocolError("camera must be an object")
        fov_v = raw.get("fov_v_deg")
        return cls(
            width=_integer(raw.get("width"), "camera.width"),
            height=_integer(raw.get("height"), "camera.height"),
            fov_h_deg=_number(raw.get("fov_h_deg"), "camera.fov_h_deg", minimum=1.0),
            fov_v_deg=None if fov_v is None else _number(fov_v, "camera.fov_v_deg", minimum=1.0),
            crosshair=_pair(raw.get("crosshair"), "camera.crosshair"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "width": self.width,
            "height": self.height,
            "fov_h_deg": self.fov_h_deg,
            "fov_v_deg": self.fov_v_deg,
            "crosshair": [self.crosshair.x, self.crosshair.y],
        }


@dataclass(frozen=True, slots=True)
class GamePlayer:
    alive: bool = True
    team: str = ""
    can_fire: bool = True
    reloading: bool = False
    ammo: int = 30

    def __post_init__(self) -> None:
        if self.ammo < 0:
            raise GameProtocolError("player.ammo must be >= 0")

    @classmethod
    def from_dict(cls, raw: Any) -> "GamePlayer":
        if not isinstance(raw, dict):
            raise GameProtocolError("player must be an object")
        missing = [key for key in ("alive", "team", "can_fire", "reloading", "ammo") if key not in raw]
        if missing:
            raise GameProtocolError(f"player is missing required fields: {', '.join(missing)}")
        return cls(
            alive=_boolean(raw.get("alive", True), "player.alive"),
            team=_string(raw.get("team", ""), "player.team"),
            can_fire=_boolean(raw.get("can_fire", True), "player.can_fire"),
            reloading=_boolean(raw.get("reloading", False), "player.reloading"),
            ammo=_integer(raw.get("ammo", 30), "player.ammo"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "alive": self.alive,
            "team": self.team,
            "can_fire": self.can_fire,
            "reloading": self.reloading,
            "ammo": self.ammo,
        }


@dataclass(frozen=True, slots=True)
class GameTraining:
    active: bool = False
    authorized: bool = False

    @classmethod
    def from_dict(cls, raw: Any) -> "GameTraining":
        if not isinstance(raw, dict):
            raise GameProtocolError("training must be an object")
        return cls(
            active=_boolean(raw.get("active"), "training.active"),
            authorized=_boolean(raw.get("authorized"), "training.authorized"),
        )

    def to_dict(self) -> dict[str, bool]:
        return {"active": self.active, "authorized": self.authorized}


@dataclass(frozen=True, slots=True)
class GameActor:
    actor_id: int
    class_name: str
    team: str
    is_enemy: bool
    is_bot: bool
    alive: bool
    visible: bool
    screen_box: BBox
    head_screen: Point
    head_confidence: float = 1.0
    head_authoritative: bool = False
    distance_m: float | None = None
    position_3d: tuple[float, float, float] | None = None
    head_3d: tuple[float, float, float] | None = None

    def __post_init__(self) -> None:
        if self.actor_id < 0:
            raise GameProtocolError("actor.actor_id must be >= 0")
        if not (0.0 <= self.head_confidence <= 1.0):
            raise GameProtocolError("actor.head_confidence must be in [0, 1]")
        if self.distance_m is not None and self.distance_m < 0.0:
            raise GameProtocolError("actor.distance_m must be >= 0")

    @classmethod
    def from_dict(cls, raw: Any) -> "GameActor":
        if not isinstance(raw, dict):
            raise GameProtocolError("actor must be an object")
        pos = raw.get("position_3d")
        head = raw.get("head_3d")
        return cls(
            actor_id=_integer(raw.get("actor_id"), "actor.actor_id"),
            class_name=_string(raw.get("class_name", ""), "actor.class_name"),
            team=_string(raw.get("team", ""), "actor.team"),
            is_enemy=_boolean(raw.get("is_enemy"), "actor.is_enemy"),
            is_bot=_boolean(raw.get("is_bot"), "actor.is_bot"),
            alive=_boolean(raw.get("alive"), "actor.alive"),
            visible=_boolean(raw.get("visible"), "actor.visible"),
            screen_box=_box(raw.get("screen_box"), "actor.screen_box"),
            head_screen=_pair(raw.get("head_screen"), "actor.head_screen"),
            head_confidence=_number(raw.get("head_confidence", 1.0), "actor.head_confidence"),
            head_authoritative=_boolean(
                raw.get("head_authoritative", False), "actor.head_authoritative"
            ),
            distance_m=None if raw.get("distance_m") is None else _number(
                raw.get("distance_m"), "actor.distance_m", minimum=0.0
            ),
            position_3d=None if pos is None else _vec3(pos, "actor.position_3d"),
            head_3d=None if head is None else _vec3(head, "actor.head_3d"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "actor_id": self.actor_id,
            "class_name": self.class_name,
            "team": self.team,
            "is_enemy": self.is_enemy,
            "is_bot": self.is_bot,
            "alive": self.alive,
            "visible": self.visible,
            "screen_box": [self.screen_box.x, self.screen_box.y, self.screen_box.w, self.screen_box.h],
            "head_screen": [self.head_screen.x, self.head_screen.y],
            "head_confidence": self.head_confidence,
            "head_authoritative": self.head_authoritative,
            "distance_m": self.distance_m,
            "position_3d": list(self.position_3d) if self.position_3d else None,
            "head_3d": list(self.head_3d) if self.head_3d else None,
        }


@dataclass(frozen=True, slots=True)
class GameState:
    session_id: str
    seq: int
    timestamp: float
    camera: GameCamera
    player: GamePlayer
    training: GameTraining
    actors: tuple[GameActor, ...] = ()
    map_name: str = ""
    game_name: str = ""

    def __post_init__(self) -> None:
        if not self.session_id:
            raise GameProtocolError("state.session_id must not be empty")
        if self.seq < 0:
            raise GameProtocolError("state.seq must be >= 0")
        _number(self.timestamp, "state.timestamp", minimum=0.0)
        actor_ids: set[int] = set()
        for actor in self.actors:
            if actor.actor_id in actor_ids:
                raise GameProtocolError(f"duplicate actor_id {actor.actor_id}")
            actor_ids.add(actor.actor_id)
            if actor.head_confidence > 0.0 and not (
                0.0 <= actor.head_screen.x < self.camera.width
                and 0.0 <= actor.head_screen.y < self.camera.height
            ):
                raise GameProtocolError(
                    f"actor {actor.actor_id} head is outside the viewport"
                )

    @classmethod
    def from_dict(cls, raw: Any) -> "GameState":
        if not isinstance(raw, dict):
            raise GameProtocolError("state must be an object")
        actors = raw.get("actors", [])
        if not isinstance(actors, list):
            raise GameProtocolError("state.actors must be a list")
        return cls(
            session_id=_string(raw.get("session_id"), "state.session_id"),
            seq=_integer(raw.get("seq"), "state.seq"),
            timestamp=_number(raw.get("timestamp"), "state.timestamp", minimum=0.0),
            camera=GameCamera.from_dict(raw.get("camera")),
            player=GamePlayer.from_dict(raw.get("player")),
            training=GameTraining.from_dict(raw.get("training")),
            actors=tuple(GameActor.from_dict(actor) for actor in actors),
            map_name=_string(raw.get("map_name", ""), "state.map_name"),
            game_name=_string(raw.get("game_name", ""), "state.game_name"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "seq": self.seq,
            "timestamp": self.timestamp,
            "camera": self.camera.to_dict(),
            "player": self.player.to_dict(),
            "training": self.training.to_dict(),
            "actors": [actor.to_dict() for actor in self.actors],
            "map_name": self.map_name,
            "game_name": self.game_name,
        }


@dataclass(frozen=True, slots=True)
class GameHello:
    protocol: str
    protocol_version: int
    game_version: str
    session_id: str
    server_time: float
    training_mode: bool
    training_authorized: bool
    capabilities: tuple[str, ...] = ()
    game_name: str = ""
    last_command_seq: int = 0

    def __post_init__(self) -> None:
        if not self.protocol:
            raise GameProtocolError("hello.protocol must not be empty")
        if self.protocol_version < 1:
            raise GameProtocolError("hello.protocol_version must be >= 1")
        if not self.session_id:
            raise GameProtocolError("hello.session_id must not be empty")
        if self.last_command_seq < 0:
            raise GameProtocolError("hello.last_command_seq must be >= 0")

    @classmethod
    def from_dict(cls, raw: Any) -> "GameHello":
        if not isinstance(raw, dict):
            raise GameProtocolError("hello must be an object")
        capabilities = raw.get("capabilities", [])
        if not isinstance(capabilities, list):
            raise GameProtocolError("hello.capabilities must be a list")
        return cls(
            protocol=_string(raw.get("protocol"), "hello.protocol"),
            protocol_version=_integer(raw.get("protocol_version"), "hello.protocol_version"),
            game_version=_string(raw.get("game_version", ""), "hello.game_version"),
            session_id=_string(raw.get("session_id"), "hello.session_id"),
            server_time=_number(raw.get("server_time", 0.0), "hello.server_time", minimum=0.0),
            training_mode=_boolean(raw.get("training_mode"), "hello.training_mode"),
            training_authorized=_boolean(raw.get("training_authorized"), "hello.training_authorized"),
            capabilities=tuple(str(c) for c in capabilities),
            game_name=_string(raw.get("game_name", ""), "hello.game_name"),
            last_command_seq=_integer(raw.get("last_command_seq", 0), "hello.last_command_seq"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "protocol": self.protocol,
            "protocol_version": self.protocol_version,
            "game_version": self.game_version,
            "session_id": self.session_id,
            "server_time": self.server_time,
            "training_mode": self.training_mode,
            "training_authorized": self.training_authorized,
            "capabilities": list(self.capabilities),
            "game_name": self.game_name,
            "last_command_seq": self.last_command_seq,
        }


@dataclass(frozen=True, slots=True)
class GameAck:
    applied: bool
    reason: str = "ok"
    seq: int | None = None

    @classmethod
    def from_dict(cls, raw: Any) -> "GameAck":
        if not isinstance(raw, dict) or not isinstance(raw.get("applied"), bool):
            raise GameProtocolError("ack must contain a boolean 'applied'")
        seq = raw.get("seq")
        return cls(
            applied=bool(raw["applied"]),
            reason=_string(raw.get("reason", ""), "ack.reason"),
            seq=None if seq is None else _integer(seq, "ack.seq"),
        )


@dataclass(frozen=True, slots=True)
class FireAck:
    fired: bool
    reason: str = "ok"
    shots: int = 0
    seq: int | None = None

    @classmethod
    def from_dict(cls, raw: Any) -> "FireAck":
        if not isinstance(raw, dict) or not isinstance(raw.get("fired"), bool):
            raise GameProtocolError("fire ack must contain a boolean 'fired'")
        seq = raw.get("seq")
        shots = _integer(raw.get("shots", 0), "fire.shots")
        if shots < 0:
            raise GameProtocolError("fire.shots must be >= 0")
        return cls(
            fired=bool(raw["fired"]),
            reason=_string(raw.get("reason", ""), "fire.reason"),
            shots=shots,
            seq=None if seq is None else _integer(seq, "fire.seq"),
        )


@dataclass(frozen=True, slots=True)
class AimPayload:
    """One ordered aim command.

    ``timestamp`` is a wall-clock epoch second (``time.time()``) and ``ttl_ms``
    bounds how long the game may accept it. ``command_seq`` is monotonic per
    client session; the game refuses duplicates and out-of-order commands.
    """

    session_id: str
    command_seq: int
    timestamp: float
    ttl_ms: float
    target_id: int
    dx_deg: float
    dy_deg: float

    def __post_init__(self) -> None:
        _validate_command_envelope(
            self.session_id, self.command_seq, self.timestamp, self.ttl_ms, self.target_id
        )
        _validate_degrees(self.dx_deg, "aim.dx_deg")
        _validate_degrees(self.dy_deg, "aim.dy_deg")

    @classmethod
    def from_dict(cls, raw: Any) -> "AimPayload":
        if not isinstance(raw, dict):
            raise GameProtocolError("aim payload must be an object")
        return cls(
            session_id=_string(raw.get("session_id", ""), "aim.session_id"),
            command_seq=_integer(raw.get("command_seq"), "aim.command_seq"),
            timestamp=_number(raw.get("timestamp"), "aim.timestamp", minimum=0.0),
            ttl_ms=_number(raw.get("ttl_ms"), "aim.ttl_ms"),
            target_id=_integer(raw.get("target_id"), "aim.target_id"),
            dx_deg=_number(raw.get("dx_deg"), "aim.dx_deg"),
            dy_deg=_number(raw.get("dy_deg"), "aim.dy_deg"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "command_seq": self.command_seq,
            "timestamp": self.timestamp,
            "ttl_ms": self.ttl_ms,
            "target_id": self.target_id,
            "dx_deg": self.dx_deg,
            "dy_deg": self.dy_deg,
        }


@dataclass(frozen=True, slots=True)
class FirePayload:
    """One ordered training-fire command."""

    session_id: str
    command_seq: int
    timestamp: float
    ttl_ms: float
    target_id: int

    def __post_init__(self) -> None:
        _validate_command_envelope(
            self.session_id, self.command_seq, self.timestamp, self.ttl_ms, self.target_id
        )

    @classmethod
    def from_dict(cls, raw: Any) -> "FirePayload":
        if not isinstance(raw, dict):
            raise GameProtocolError("fire payload must be an object")
        return cls(
            session_id=_string(raw.get("session_id", ""), "fire.session_id"),
            command_seq=_integer(raw.get("command_seq"), "fire.command_seq"),
            timestamp=_number(raw.get("timestamp"), "fire.timestamp", minimum=0.0),
            ttl_ms=_number(raw.get("ttl_ms"), "fire.ttl_ms"),
            target_id=_integer(raw.get("target_id"), "fire.target_id"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "command_seq": self.command_seq,
            "timestamp": self.timestamp,
            "ttl_ms": self.ttl_ms,
            "target_id": self.target_id,
        }
