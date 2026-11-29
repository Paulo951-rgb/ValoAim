"""Authoritative data contracts shared by every module.

Conventions (binding for all modules — do not deviate):

Coordinates
    Image pixel coordinates are ``float`` with origin at the **top-left**, x to the
    right, y downward. A bounding box is ``(x, y, w, h)`` = top-left corner + size,
    all in pixels, with ``w > 0`` and ``h > 0``.

Timestamps
    ``t_capture`` is the monotonic capture time (``time.perf_counter()`` seconds) of
    the frame that produced the datum. Never wall-clock. Latencies are differences
    of ``t_capture`` / monotonic now.

Confidence
    ``conf`` and ``head_conf`` are floats in ``[0, 1]``.

Angles
    Degrees.

Movement commands
    ``AimCommand`` carries raw mouse *counts* for mouse sinks and/or bounded camera
    *degrees* for a native game bridge. Rounding/clamping is the sink's
    responsibility; a sink that cannot use a field must refuse rather than guess.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field

import numpy as np

from aimlab.errors import ContractError


class TrackState(str, enum.Enum):
    TENTATIVE = "tentative"
    CONFIRMED = "confirmed"
    LOST = "lost"
    REMOVED = "removed"


class AssistState(str, enum.Enum):
    INACTIVE = "inactive"
    AVAILABLE = "available"
    ACTIVE = "active"
    INVALID_TARGET = "invalid_target"
    TARGET_LOST = "target_lost"


class TargetMode(str, enum.Enum):
    NEAREST = "nearest"
    AUTO = "auto"
    ZONE = "zone"


class ControllerKind(str, enum.Enum):
    P = "p"
    PID = "pid"
    INTERPOLATION = "interpolation"
    CURVE = "curve"


def _check_conf(name: str, value: float) -> None:
    if not (0.0 <= value <= 1.0):
        raise ContractError(f"{name} must be in [0, 1], got {value!r}")


@dataclass(frozen=True, slots=True)
class Frame:
    """A captured image with its monotonic capture timestamp.

    ``dt`` is the nominal frame interval (seconds) when the source knows it
    (synthetic/replay). It lets controllers use the simulated frame rate instead of
    the machine-dependent generation time. ``None`` means "derive from timestamps".
    """

    t_capture: float
    image: np.ndarray
    seq: int = 0
    source: str = "unknown"
    dt: float | None = None
    # Optional native state attached by a game bridge (e.g. UnrealSnapshot).
    # Detectors that understand it can use exact 3D/projected data without OCR.
    native_state: object | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.image, np.ndarray):
            raise ContractError("Frame.image must be a numpy.ndarray")
        if self.image.ndim not in (2, 3):
            raise ContractError(f"Frame.image must be 2D or 3D, got shape {self.image.shape}")
        if self.image.size == 0:
            raise ContractError("Frame.image is empty")
        if self.dt is not None and self.dt <= 0.0:
            raise ContractError(f"Frame.dt must be > 0 when set, got {self.dt!r}")

    @property
    def height(self) -> int:
        return int(self.image.shape[0])

    @property
    def width(self) -> int:
        return int(self.image.shape[1])


@dataclass(frozen=True, slots=True)
class Detection:
    """A single detected opponent in one frame."""

    x: float
    y: float
    w: float
    h: float
    conf: float
    temp_id: int
    t_capture: float
    # Optional class label and pose keypoints: (name, x, y, confidence) in frame pixels.
    class_name: str = ""
    keypoints: tuple[tuple[str, float, float, float], ...] = ()
    # None = team unknown (never assume an unknown CV detection is an enemy).
    is_enemy: bool | None = None
    # Native game-provided head projection; higher trust than an anatomical guess.
    native_head_x: float | None = None
    native_head_y: float | None = None
    native_head_conf: float = 0.0
    # True when the game owns the head estimate: a low-confidence value must be
    # rejected, never replaced by an anatomical guess.
    native_head_authoritative: bool = False

    def __post_init__(self) -> None:
        if self.w <= 0 or self.h <= 0:
            raise ContractError(f"Detection box must have w,h > 0, got {self.w},{self.h}")
        _check_conf("Detection.conf", self.conf)
        _check_conf("Detection.native_head_conf", self.native_head_conf)
        if (self.native_head_x is None) != (self.native_head_y is None):
            raise ContractError("Detection native head x/y must both be set or both None")

    @property
    def cx(self) -> float:
        return self.x + self.w / 2.0

    @property
    def cy(self) -> float:
        return self.y + self.h / 2.0

    @property
    def area(self) -> float:
        return self.w * self.h

    def as_xyxy(self) -> tuple[float, float, float, float]:
        return (self.x, self.y, self.x + self.w, self.y + self.h)


@dataclass(frozen=True, slots=True)
class Track:
    """A tracked opponent across frames, with an optional head estimate."""

    track_id: int
    x: float
    y: float
    w: float
    h: float
    conf: float
    state: TrackState
    t_capture: float
    age: int = 0
    hits: int = 0
    misses: int = 0
    head_x: float | None = None
    head_y: float | None = None
    head_conf: float = 0.0
    class_name: str = ""
    keypoints: tuple[tuple[str, float, float, float], ...] = ()
    is_enemy: bool | None = None
    native_head_x: float | None = None
    native_head_y: float | None = None
    native_head_conf: float = 0.0
    native_head_authoritative: bool = False

    def __post_init__(self) -> None:
        _check_conf("Track.conf", self.conf)
        _check_conf("Track.native_head_conf", self.native_head_conf)
        if (self.native_head_x is None) != (self.native_head_y is None):
            raise ContractError("Track native head x/y must both be set or both None")
        _check_conf("Track.head_conf", self.head_conf)
        if (self.head_x is None) != (self.head_y is None):
            raise ContractError("Track head_x and head_y must both be set or both None")

    @property
    def cx(self) -> float:
        return self.x + self.w / 2.0

    @property
    def cy(self) -> float:
        return self.y + self.h / 2.0

    @property
    def has_head(self) -> bool:
        return self.head_x is not None and self.head_y is not None


@dataclass(frozen=True, slots=True)
class TargetState:
    """The currently selected target (or none) for one frame."""

    mode: TargetMode
    t_capture: float
    track_id: int | None = None
    head_x: float | None = None
    head_y: float | None = None
    conf: float = 0.0
    valid: bool = False
    reason: str = ""

    def __post_init__(self) -> None:
        _check_conf("TargetState.conf", self.conf)
        if self.valid and self.track_id is None:
            raise ContractError("A valid TargetState requires a track_id")


@dataclass(frozen=True, slots=True)
class AimCorrection:
    """Raw aim error and the requested correction, in pixels, for one frame."""

    dx: float
    dy: float
    dist: float
    t_capture: float
    controller: ControllerKind
    stale: bool = False


@dataclass(frozen=True, slots=True)
class AimCommand:
    """A correction handed to an aim sink (mouse counts and/or native degrees)."""

    dx_counts: float
    dy_counts: float
    t_capture: float
    applied: bool = False
    note: str = ""
    # Native game-bridge command in degrees; optional so existing sinks keep working.
    dx_deg: float | None = None
    dy_deg: float | None = None
    target_id: int | None = None


@dataclass(frozen=True, slots=True)
class LatencyStats:
    """Distribution of a latency series, in milliseconds."""

    p50: float
    p95: float
    p99: float
    mean: float
    min: float
    max: float
    count: int


@dataclass(frozen=True, slots=True)
class ResourceUsage:
    cpu_percent: float
    ram_mb: float
    gpu_percent: float | None = None
    vram_mb: float | None = None


@dataclass(frozen=True, slots=True)
class MetricsSnapshot:
    """A point-in-time view of the pipeline published to UI / logs."""

    t: float
    capture_fps: float
    detect_fps: float
    latency_total_ms: LatencyStats | None
    latency_capture_ms: LatencyStats | None
    latency_detect_ms: LatencyStats | None
    latency_math_ms: LatencyStats | None
    n_detections: int
    n_tracks: int
    target: TargetState | None
    assist_state: AssistState
    resources: ResourceUsage
    dropped_stale: int = 0
    dropped_queue: int = 0
    errors: int = 0
    extra: dict[str, float] = field(default_factory=dict)
