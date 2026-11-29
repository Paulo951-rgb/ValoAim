"""Versioned local protocol between AimLab and an Unreal Engine test build.

The game is the authority for actor identity, team, 3D position and projection.
AimLab never invents those fields: an actor without a projected box or head is
reported as unusable instead of being guessed from a fake bounding box.

Wire format is JSON over HTTP/1.1 on loopback by default::

    GET  /aimlab/v1/hello   -> capabilities and authorization
    GET  /aimlab/v1/state   -> camera + actors for one game tick
    POST /aimlab/v1/aim     -> bounded camera delta in degrees
    GET  /aimlab/v1/health  -> liveness (no actor data)

All coordinates are pixels in the game's rendered viewport, origin top-left.
Angles are degrees. ``t_capture`` is AimLab's monotonic timestamp; the game must
not compare it directly to its own clock without an explicit synchronization.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from aimlab.errors import UnrealProtocolError

PROTOCOL = "aimlab.unreal.v1"
PROTOCOL_VERSION = 1


def _number(value: Any, name: str, *, minimum: float | None = None) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError) as exc:
        raise UnrealProtocolError(f"{name} must be a number") from exc
    if out != out or out in (float("inf"), float("-inf")):
        raise UnrealProtocolError(f"{name} must be finite")
    if minimum is not None and out < minimum:
        raise UnrealProtocolError(f"{name} must be >= {minimum}")
    return out


def _boolean(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise UnrealProtocolError(f"{name} must be a boolean")
    return value


def _integer(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise UnrealProtocolError(f"{name} must be an integer")
    return value


def _pair(value: Any, name: str) -> tuple[float, float]:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise UnrealProtocolError(f"{name} must be [x, y]")
    return _number(value[0], f"{name}[0]"), _number(value[1], f"{name}[1]")


def _box(value: Any, name: str) -> tuple[float, float, float, float]:
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        raise UnrealProtocolError(f"{name} must be [x, y, w, h]")
    x, y, w, h = (_number(v, f"{name}[{i}]") for i, v in enumerate(value))
    if w <= 0 or h <= 0:
        raise UnrealProtocolError(f"{name} must have positive width and height")
    return x, y, w, h


@dataclass(frozen=True, slots=True)
class UnrealCamera:
    width: int
    height: int
    fov_h_deg: float
    fov_v_deg: float | None = None

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "UnrealCamera":
        if not isinstance(raw, dict):
            raise UnrealProtocolError("camera must be an object")
        return cls(
            width=_integer(raw.get("width"), "camera.width"),
            height=_integer(raw.get("height"), "camera.height"),
            fov_h_deg=_number(raw.get("fov_h_deg"), "camera.fov_h_deg", minimum=1.0),
            fov_v_deg=None if raw.get("fov_v_deg") is None else _number(
                raw.get("fov_v_deg"), "camera.fov_v_deg", minimum=1.0
            ),
        )

    def __post_init__(self) -> None:
        if self.width <= 0 or self.height <= 0:
            raise UnrealProtocolError("camera width and height must be positive")


@dataclass(frozen=True, slots=True)
class UnrealActor:
    actor_id: int
    class_name: str
    team: str
    is_enemy: bool
    is_bot: bool
    alive: bool
    visible: bool
    screen_box: tuple[float, float, float, float]
    head_screen: tuple[float, float]
    head_confidence: float = 1.0
    distance_m: float | None = None
    position_3d: tuple[float, float, float] | None = None
    head_3d: tuple[float, float, float] | None = None

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "UnrealActor":
        if not isinstance(raw, dict):
            raise UnrealProtocolError("actor must be an object")
        pos = raw.get("position_3d")
        head = raw.get("head_3d")
        if pos is not None and (not isinstance(pos, (list, tuple)) or len(pos) != 3):
            raise UnrealProtocolError("actor.position_3d must be [x, y, z]")
        if head is not None and (not isinstance(head, (list, tuple)) or len(head) != 3):
            raise UnrealProtocolError("actor.head_3d must be [x, y, z]")
        return cls(
            actor_id=_integer(raw.get("actor_id"), "actor.actor_id"),
            class_name=str(raw.get("class_name", "")),
            team=str(raw.get("team", "")),
            is_enemy=_boolean(raw.get("is_enemy"), "actor.is_enemy"),
            is_bot=_boolean(raw.get("is_bot"), "actor.is_bot"),
            alive=_boolean(raw.get("alive"), "actor.alive"),
            visible=_boolean(raw.get("visible"), "actor.visible"),
            screen_box=_box(raw.get("screen_box"), "actor.screen_box"),
            head_screen=_pair(raw.get("head_screen"), "actor.head_screen"),
            head_confidence=_number(raw.get("head_confidence", 1.0), "actor.head_confidence"),
            distance_m=None if raw.get("distance_m") is None else _number(
                raw.get("distance_m"), "actor.distance_m", minimum=0.0
            ),
            position_3d=None if pos is None else tuple(_number(v, "position_3d") for v in pos),
            head_3d=None if head is None else tuple(_number(v, "head_3d") for v in head),
        )

    def __post_init__(self) -> None:
        if not (0.0 <= self.head_confidence <= 1.0):
            raise UnrealProtocolError("actor.head_confidence must be in [0, 1]")
        if self.head_confidence > 0.0:
            if self.head_screen[0] < 0 or self.head_screen[1] < 0:
                raise UnrealProtocolError("actor.head_screen must be inside the viewport")


@dataclass(frozen=True, slots=True)
class UnrealSnapshot:
    seq: int
    game_time: float
    camera: UnrealCamera
    actors: tuple[UnrealActor, ...] = field(default_factory=tuple)
    training_mode: bool = False
    training_authorized: bool = False
    server_name: str = ""
    map_name: str = ""

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "UnrealSnapshot":
        if not isinstance(raw, dict):
            raise UnrealProtocolError("state must be an object")
        actors = raw.get("actors", [])
        if not isinstance(actors, list):
            raise UnrealProtocolError("state.actors must be a list")
        return cls(
            seq=_integer(raw.get("seq"), "state.seq"),
            game_time=_number(raw.get("game_time"), "state.game_time"),
            camera=UnrealCamera.from_dict(raw.get("camera")),
            actors=tuple(UnrealActor.from_dict(a) for a in actors),
            training_mode=_boolean(raw.get("training_mode", False), "state.training_mode"),
            training_authorized=_boolean(
                raw.get("training_authorized", False), "state.training_authorized"
            ),
            server_name=str(raw.get("server_name", "")),
            map_name=str(raw.get("map_name", "")),
        )


@dataclass(frozen=True, slots=True)
class UnrealHello:
    protocol: str
    protocol_version: int
    game_version: str
    training_mode: bool
    training_authorized: bool
    server_name: str = ""
    capabilities: tuple[str, ...] = ()

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "UnrealHello":
        if not isinstance(raw, dict):
            raise UnrealProtocolError("hello must be an object")
        caps = raw.get("capabilities", [])
        if not isinstance(caps, list):
            raise UnrealProtocolError("hello.capabilities must be a list")
        return cls(
            protocol=str(raw.get("protocol", "")),
            protocol_version=_integer(raw.get("protocol_version"), "hello.protocol_version"),
            game_version=str(raw.get("game_version", "")),
            training_mode=_boolean(raw.get("training_mode", False), "hello.training_mode"),
            training_authorized=_boolean(
                raw.get("training_authorized", False), "hello.training_authorized"
            ),
            server_name=str(raw.get("server_name", "")),
            capabilities=tuple(str(c) for c in caps),
        )


@dataclass(frozen=True, slots=True)
class UnrealAck:
    applied: bool
    note: str = ""
    seq: int | None = None

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "UnrealAck":
        if not isinstance(raw, dict) or not isinstance(raw.get("applied"), bool):
            raise UnrealProtocolError("ack must contain a boolean 'applied'")
        seq = raw.get("seq")
        return cls(
            applied=bool(raw["applied"]),
            note=str(raw.get("note", "")),
            seq=None if seq is None else _integer(seq, "ack.seq"),
        )
