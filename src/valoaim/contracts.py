"""Authoritative data contracts for every ValoAim layer.

Conventions (binding for all modules):

Coordinates
    Image coordinates are ``float`` pixels with the origin at the **top-left**,
    x to the right and y downward. A box is ``BBox(x, y, w, h)`` with ``w > 0``
    and ``h > 0``.

Timestamps
    Monotonic seconds from ``time.perf_counter()``. Never wall-clock.

Confidence
    ``[0, 1]``. A value outside the range is a programming error, not data.

Angles
    Degrees. Camera corrections are yaw (x) and pitch (y) deltas.

Ownership
    The game owns actor identity, team, visibility and native head projection.
    Computer vision may propose detections and anatomical heads, but must never
    overwrite an authoritative native value.
"""

from __future__ import annotations

import enum
from collections import deque
from dataclasses import dataclass, field
from typing import Deque

import numpy as np

from valoaim.errors import ValoAimError


def _conf(name: str, value: float) -> float:
    value = float(value)
    if not (0.0 <= value <= 1.0):
        raise ValoAimError(f"{name} must be in [0, 1], got {value!r}")
    return value


def _finite(name: str, value: float) -> float:
    value = float(value)
    if value != value or value in (float("inf"), float("-inf")):
        raise ValoAimError(f"{name} must be finite, got {value!r}")
    return value


@dataclass(frozen=True, slots=True)
class Point:
    x: float
    y: float

    def __post_init__(self) -> None:
        _finite("Point.x", self.x)
        _finite("Point.y", self.y)

    def distance_to(self, other: "Point") -> float:
        return float(np.hypot(self.x - other.x, self.y - other.y))

    def as_tuple(self) -> tuple[float, float]:
        return (self.x, self.y)


@dataclass(frozen=True, slots=True)
class BBox:
    """Axis-aligned box: top-left corner plus size, in pixels."""

    x: float
    y: float
    w: float
    h: float

    def __post_init__(self) -> None:
        for name in ("x", "y", "w", "h"):
            _finite(f"BBox.{name}", getattr(self, name))
        if self.w <= 0.0 or self.h <= 0.0:
            raise ValoAimError(f"BBox must have w,h > 0, got {self.w},{self.h}")

    @property
    def center(self) -> Point:
        return Point(self.x + self.w / 2.0, self.y + self.h / 2.0)

    @property
    def area(self) -> float:
        return self.w * self.h

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def bottom(self) -> float:
        return self.y + self.h

    def as_xyxy(self) -> tuple[float, float, float, float]:
        return (self.x, self.y, self.right, self.bottom)

    def iou(self, other: "BBox") -> float:
        ix1 = max(self.x, other.x)
        iy1 = max(self.y, other.y)
        ix2 = min(self.right, other.right)
        iy2 = min(self.bottom, other.bottom)
        iw = max(0.0, ix2 - ix1)
        ih = max(0.0, iy2 - iy1)
        inter = iw * ih
        if inter <= 0.0:
            return 0.0
        return float(inter / (self.area + other.area - inter))

    def scaled(self, sx: float, sy: float) -> "BBox":
        return BBox(self.x * sx, self.y * sy, self.w * sx, self.h * sy)

    def clipped(self, width: int, height: int) -> "BBox":
        x1 = max(0.0, min(float(width), self.x))
        y1 = max(0.0, min(float(height), self.y))
        x2 = max(0.0, min(float(width), self.right))
        y2 = max(0.0, min(float(height), self.bottom))
        if x2 <= x1 or y2 <= y1:
            raise ValoAimError("BBox does not overlap the frame after clipping")
        return BBox(x1, y1, x2 - x1, y2 - y1)


@dataclass(frozen=True, slots=True)
class Keypoint:
    name: str
    x: float
    y: float
    confidence: float

    def __post_init__(self) -> None:
        _finite("Keypoint.x", self.x)
        _finite("Keypoint.y", self.y)
        _conf("Keypoint.confidence", self.confidence)


@dataclass(frozen=True, slots=True)
class Frame:
    """A captured image and its monotonic capture time."""

    frame_id: int
    t_capture: float
    image: np.ndarray
    source: str = "unknown"
    dt: float | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.image, np.ndarray):
            raise ValoAimError("Frame.image must be a numpy.ndarray")
        if self.image.ndim not in (2, 3) or self.image.size == 0:
            raise ValoAimError(f"Frame.image must be a non-empty 2D/3D array, got {self.image.shape}")
        _finite("Frame.t_capture", self.t_capture)
        if self.dt is not None and self.dt <= 0.0:
            raise ValoAimError(f"Frame.dt must be > 0 when set, got {self.dt!r}")

    @property
    def width(self) -> int:
        return int(self.image.shape[1])

    @property
    def height(self) -> int:
        return int(self.image.shape[0])

    @property
    def size(self) -> tuple[int, int]:
        return (self.width, self.height)


@dataclass(frozen=True, slots=True)
class Detection:
    """One detected character in one frame, in original frame pixels."""

    frame_id: int
    t_capture: float
    class_id: int
    class_name: str
    confidence: float
    bbox: BBox
    keypoints: tuple[Keypoint, ...] = ()
    native_actor_id: int | None = None
    is_enemy: bool | None = None
    is_bot: bool | None = None
    alive: bool | None = None
    visible: bool | None = None
    distance_m: float | None = None
    native_head: HeadEstimate | None = None

    def __post_init__(self) -> None:
        _conf("Detection.confidence", self.confidence)
        if not self.class_name:
            raise ValoAimError("Detection.class_name must not be empty")
        if self.distance_m is not None and self.distance_m < 0.0:
            raise ValoAimError("Detection.distance_m must be >= 0")

    @property
    def center(self) -> Point:
        return self.bbox.center

    @property
    def is_unknown_class(self) -> bool:
        return self.class_name == "unknown"


class HeadMethod(str, enum.Enum):
    NATIVE = "native"
    POSE = "pose"
    ANATOMICAL = "anatomical"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True, slots=True)
class HeadEstimate:
    x: float
    y: float
    confidence: float
    method: HeadMethod
    authoritative: bool = False

    def __post_init__(self) -> None:
        _finite("HeadEstimate.x", self.x)
        _finite("HeadEstimate.y", self.y)
        _conf("HeadEstimate.confidence", self.confidence)
        if self.method is HeadMethod.UNAVAILABLE:
            raise ValoAimError("Use None instead of a HeadEstimate with method=UNAVAILABLE")

    @property
    def point(self) -> Point:
        return Point(self.x, self.y)

    @property
    def is_approximate(self) -> bool:
        return self.method is HeadMethod.ANATOMICAL


@dataclass(slots=True)
class Track:
    """A character tracked across frames. Mutable because it ages every frame."""

    track_id: int
    class_id: int
    class_name: str
    confidence: float
    bbox: BBox
    velocity: Point
    first_seen: float
    last_seen: float
    age: int = 1
    hits: int = 1
    missed: int = 0
    confirmed: bool = False
    history: Deque[BBox] = field(default_factory=lambda: deque(maxlen=12))
    head: HeadEstimate | None = None
    native_actor_id: int | None = None
    is_enemy: bool | None = None
    is_bot: bool | None = None
    alive: bool | None = None
    visible: bool | None = None
    distance_m: float | None = None
    keypoints: tuple[Keypoint, ...] = ()

    def __post_init__(self) -> None:
        _conf("Track.confidence", self.confidence)
        if self.class_name == "":
            raise ValoAimError("Track.class_name must not be empty")
        if not self.history:
            self.history.append(self.bbox)

    @property
    def center(self) -> Point:
        return self.bbox.center

    @property
    def has_head(self) -> bool:
        return self.head is not None


@dataclass(frozen=True, slots=True)
class TargetState:
    """The single target chosen for this frame, or an explicit rejection."""

    valid: bool
    t_capture: float
    track_id: int | None = None
    head: HeadEstimate | None = None
    distance_px: float | None = None
    distance_m: float | None = None
    reason: str = ""
    class_name: str = ""
    native_actor_id: int | None = None
    is_bot: bool | None = None
    visible: bool | None = None

    def __post_init__(self) -> None:
        _finite("TargetState.t_capture", self.t_capture)
        if self.valid and (self.track_id is None or self.head is None):
            raise ValoAimError("A valid TargetState requires track_id and head")

    @property
    def head_point(self) -> Point | None:
        return self.head.point if self.head is not None else None


class AssistStatus(str, enum.Enum):
    DISABLED = "disabled"
    NO_GAME = "no_game"
    NOT_TRAINING = "not_training"
    NO_TARGET = "no_target"
    TARGET_INVALID = "target_invalid"
    OUT_OF_RADIUS = "out_of_radius"
    DEADZONE = "deadzone"
    ACTIVE = "active"


@dataclass(frozen=True, slots=True)
class AssistDecision:
    status: AssistStatus
    t_capture: float
    request: "AimRequest | None" = None
    reason: str = ""
    offset_px: Point | None = None

    @property
    def active(self) -> bool:
        return self.status is AssistStatus.ACTIVE and self.request is not None


@dataclass(frozen=True, slots=True)
class AimRequest:
    target_id: int
    dx_deg: float
    dy_deg: float
    t_capture: float
    confidence: float = 0.0

    def __post_init__(self) -> None:
        _finite("AimRequest.dx_deg", self.dx_deg)
        _finite("AimRequest.dy_deg", self.dy_deg)
        _finite("AimRequest.t_capture", self.t_capture)
        _conf("AimRequest.confidence", self.confidence)


class FireStatus(str, enum.Enum):
    DISABLED = "disabled"
    NOT_TRAINING = "not_training"
    NO_TARGET = "no_target"
    TARGET_INVALID = "target_invalid"
    WEAPON_BLOCKED = "weapon_blocked"
    COOLDOWN = "cooldown"
    NO_AMMO = "no_ammo"
    READY = "ready"


@dataclass(frozen=True, slots=True)
class FireRequest:
    target_id: int
    t_capture: float
    confidence: float = 0.0

    def __post_init__(self) -> None:
        _finite("FireRequest.t_capture", self.t_capture)
        _conf("FireRequest.confidence", self.confidence)


@dataclass(frozen=True, slots=True)
class FireDecision:
    status: FireStatus
    t_capture: float
    request: FireRequest | None = None
    reason: str = ""

    @property
    def should_fire(self) -> bool:
        return self.status is FireStatus.READY and self.request is not None


@dataclass(frozen=True, slots=True)
class SourceInfo:
    name: str
    width: int
    height: int
    fps: float
    is_live: bool
    detail: str = ""


@dataclass(frozen=True, slots=True)
class ModelInfo:
    path: str
    backend: str
    device: str
    input_size: int
    class_names: tuple[str, ...]
    family: str = "yolo11"
    providers: tuple[str, ...] = ()
    load_ms: float = 0.0
    notes: str = ""


@dataclass(frozen=True, slots=True)
class LatencyStats:
    p50: float
    p95: float
    p99: float
    mean: float
    minimum: float
    maximum: float
    count: int


@dataclass(frozen=True, slots=True)
class ResourceUsage:
    cpu_percent: float
    ram_mb: float
    gpu_percent: float | None = None
    vram_mb: float | None = None


class ConnectionState(str, enum.Enum):
    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    TRAINING_READY = "training_ready"
    ERROR = "error"


class RunState(str, enum.Enum):
    IDLE = "idle"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class SessionStats:
    started_at: float
    started_at_utc: str = ""
    duration_s: float = 0.0
    frames: int = 0
    detections: int = 0
    tracks: int = 0
    corrections_requested: int = 0
    corrections_applied: int = 0
    shots_fired: int = 0
    dropped_stale: int = 0
    dropped_queue: int = 0
    errors: int = 0

    def to_dict(self) -> dict[str, float | int | str]:
        return {
            "started_at": self.started_at,
            "started_at_utc": self.started_at_utc,
            "duration_s": round(self.duration_s, 3),
            "frames": self.frames,
            "detections": self.detections,
            "tracks": self.tracks,
            "corrections_requested": self.corrections_requested,
            "corrections_applied": self.corrections_applied,
            "shots_fired": self.shots_fired,
            "dropped_stale": self.dropped_stale,
            "dropped_queue": self.dropped_queue,
            "errors": self.errors,
        }


@dataclass(frozen=True, slots=True)
class MetricsSnapshot:
    """Point-in-time view published to the GUI. Every value is measured."""

    t: float
    run_state: RunState
    connection: ConnectionState
    capture_fps: float
    detect_fps: float
    track_fps: float
    latency_capture_ms: LatencyStats | None
    latency_detect_ms: LatencyStats | None
    latency_track_ms: LatencyStats | None
    latency_total_ms: LatencyStats | None
    n_detections: int
    n_tracks: int
    target: TargetState | None
    assist_status: AssistStatus
    fire_status: FireStatus
    model: ModelInfo | None
    resources: ResourceUsage
    session: SessionStats
    source: SourceInfo | None = None
    frame_age_ms: float = 0.0
    last_error: str = ""
    head_method: HeadMethod | None = None
    native_actors: int = 0
    training_active: bool = False
    training_authorized: bool = False
    game_name: str = ""
