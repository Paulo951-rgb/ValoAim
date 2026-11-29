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

Ownership
    ValoAim is a pure screen-vision observer. It never reads or writes game
    memory, never moves the mouse and never sends a game command.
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

    def __post_init__(self) -> None:
        _conf("Detection.confidence", self.confidence)
        if not self.class_name:
            raise ValoAimError("Detection.class_name must not be empty")

    @property
    def center(self) -> Point:
        return self.bbox.center

    @property
    def is_unknown_class(self) -> bool:
        return self.class_name == "unknown"


class HeadMethod(str, enum.Enum):
    """How the head point was obtained.

    The supplied character model returns bounding boxes only. ValoAim therefore
    reports ``ANATOMICAL`` and never claims a real keypoint detection.
    """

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

    @property
    def reliability_label(self) -> str:
        if self.confidence >= 0.55:
            return "estimation moyenne"
        if self.confidence >= 0.35:
            return "estimation faible"
        return "estimation très faible"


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
class CrosshairAnalysis:
    """Crosshair-to-nearest-head analysis for one frame.

    Every field is a measured value. ``distance_delta_px_s`` is the slope of the
    distance over the recent window; it is ``None`` until two samples exist.
    ``stability`` is a 0..1 score derived from the head jitter and the tracker's
    hit ratio for the selected track.
    """

    crosshair: Point
    t_capture: float
    track_id: int | None = None
    class_name: str = ""
    head: HeadEstimate | None = None
    detection_confidence: float | None = None
    distance_px: float | None = None
    distance_delta_px_s: float | None = None
    stability: float | None = None
    samples: int = 0
    reason: str = ""

    def __post_init__(self) -> None:
        _finite("CrosshairAnalysis.t_capture", self.t_capture)
        if self.distance_px is not None and self.distance_px < 0.0:
            raise ValoAimError("CrosshairAnalysis.distance_px must be >= 0")
        if self.stability is not None:
            _conf("CrosshairAnalysis.stability", self.stability)

    @property
    def valid(self) -> bool:
        return self.track_id is not None and self.head is not None

    @property
    def head_point(self) -> Point | None:
        return self.head.point if self.head is not None else None


@dataclass(frozen=True, slots=True)
class SourceInfo:
    kind: str
    name: str
    width: int
    height: int
    fps: float
    is_live: bool
    backend: str = ""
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
            "dropped_stale": self.dropped_stale,
            "dropped_queue": self.dropped_queue,
            "errors": self.errors,
        }


@dataclass(frozen=True, slots=True)
class MetricsSnapshot:
    """Point-in-time view published to the GUI. Every value is measured."""

    t: float
    run_state: RunState
    capture_fps: float
    detect_fps: float
    track_fps: float
    latency_capture_ms: LatencyStats | None
    latency_detect_ms: LatencyStats | None
    latency_track_ms: LatencyStats | None
    latency_head_ms: LatencyStats | None
    latency_analysis_ms: LatencyStats | None
    latency_total_ms: LatencyStats | None
    n_detections: int
    n_tracks: int
    analysis: CrosshairAnalysis | None
    model: ModelInfo | None
    resources: ResourceUsage
    session: SessionStats
    source: SourceInfo | None = None
    frame_age_ms: float = 0.0
    last_error: str = ""
    head_method: HeadMethod | None = None
