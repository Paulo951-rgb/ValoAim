"""Per-frame result published by the application controller."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from valoaim.contracts import (
    CrosshairAnalysis,
    Detection,
    HeadMethod,
    ModelInfo,
    Point,
    Track,
)


@dataclass(frozen=True, slots=True)
class ProcessResult:
    frame_id: int
    t_capture: float
    detections: tuple[Detection, ...]
    tracks: tuple[Track, ...]
    analysis: CrosshairAnalysis
    crosshair: Point
    detect_ms: float
    track_ms: float
    head_ms: float
    analysis_ms: float
    total_ms: float
    model: ModelInfo | None = None
    error: str = ""

    @property
    def head_method(self) -> HeadMethod | None:
        if self.analysis.head is not None:
            return self.analysis.head.method
        return None


@dataclass(frozen=True, slots=True)
class Preview:
    image: np.ndarray
    result: ProcessResult
