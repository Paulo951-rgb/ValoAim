"""Per-frame result published by the application controller."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from valoaim.contracts import (
    AssistDecision,
    Detection,
    FireDecision,
    HeadMethod,
    ModelInfo,
    Point,
    TargetState,
    Track,
)
from valoaim.game.protocol import GameState


@dataclass(frozen=True, slots=True)
class ProcessResult:
    frame_id: int
    t_capture: float
    detections: tuple[Detection, ...]
    tracks: tuple[Track, ...]
    target: TargetState | None
    assist: AssistDecision
    fire: FireDecision
    crosshair: Point
    detect_ms: float
    track_ms: float
    total_ms: float
    model: ModelInfo | None = None
    game: GameState | None = None
    error: str = ""

    @property
    def head_method(self) -> HeadMethod | None:
        if self.target is not None and self.target.head is not None:
            return self.target.head.method
        return None


@dataclass(frozen=True, slots=True)
class Preview:
    image: np.ndarray
    result: ProcessResult
