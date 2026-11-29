"""Honest head localisation from a character bounding box.

The supplied YOLO model returns boxes only. It does not output face keypoints,
so ValoAim must not pretend to detect anatomical points. This module computes a
geometric estimate (box centre x, top + ratio x height) and labels it as an
approximation everywhere. Confidence reflects both the detection confidence and
the box size, and is capped below 1.0 on purpose.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from statistics import median

from valoaim.contracts import HeadEstimate, HeadMethod, Track


@dataclass(frozen=True, slots=True)
class HeadConfig:
    anatomical_ratio: float = 0.14
    min_confidence: float = 0.20
    smoothing_alpha: float = 0.45
    smoothing_window: int = 5
    allow_anatomical: bool = True
    max_confidence: float = 0.65


@dataclass
class _SmoothingState:
    samples: deque[tuple[float, float, float]] = field(default_factory=lambda: deque(maxlen=5))
    ema: tuple[float, float] | None = None


class HeadEstimator:
    def __init__(self, config: HeadConfig | None = None) -> None:
        self.config = config or HeadConfig()
        self._smoothing: dict[int, _SmoothingState] = {}
        self._frame_size: tuple[int, int] | None = None

    def reset(self) -> None:
        self._smoothing.clear()
        self._frame_size = None

    def prune(self, active_ids: set[int]) -> None:
        for track_id in list(self._smoothing):
            if track_id not in active_ids:
                self._smoothing.pop(track_id, None)

    def update(self, track: Track, frame_size: tuple[int, int]) -> Track:
        if self._frame_size is not None and frame_size != self._frame_size:
            self._smoothing.clear()
        self._frame_size = frame_size
        estimate = self._anatomical(track, frame_size)
        if estimate is None:
            track.head = None
            return track
        track.head = self._smooth(track.track_id, estimate)
        return track

    def _in_frame(self, x: float, y: float, frame_size: tuple[int, int]) -> bool:
        width, height = frame_size
        return 0.0 <= x < float(width) and 0.0 <= y < float(height)

    def _anatomical(self, track: Track, frame_size: tuple[int, int]) -> HeadEstimate | None:
        if not self.config.allow_anatomical:
            return None
        x = track.bbox.center.x
        y = track.bbox.y + self.config.anatomical_ratio * track.bbox.h
        if not self._in_frame(x, y, frame_size):
            return None
        size_factor = max(0.0, min(1.0, (track.bbox.h - 12.0) / 90.0))
        confidence = (0.30 + 0.30 * track.confidence) * (0.45 + 0.55 * size_factor)
        confidence = min(self.config.max_confidence, confidence)
        if confidence < self.config.min_confidence:
            return None
        return HeadEstimate(
            x=float(x),
            y=float(y),
            confidence=float(confidence),
            method=HeadMethod.ANATOMICAL,
            authoritative=False,
        )

    def _smooth(self, track_id: int, estimate: HeadEstimate) -> HeadEstimate:
        state = self._smoothing.get(track_id)
        if state is None:
            state = _SmoothingState(
                samples=deque(maxlen=self.config.smoothing_window),
            )
            self._smoothing[track_id] = state
        state.samples.append((estimate.x, estimate.y, estimate.confidence))
        mx = median(sample[0] for sample in state.samples)
        my = median(sample[1] for sample in state.samples)
        if state.ema is None:
            sx, sy = mx, my
        else:
            alpha = self.config.smoothing_alpha
            sx = alpha * mx + (1.0 - alpha) * state.ema[0]
            sy = alpha * my + (1.0 - alpha) * state.ema[1]
        state.ema = (sx, sy)
        confidence = sum(sample[2] for sample in state.samples) / len(state.samples)
        return HeadEstimate(
            x=float(sx),
            y=float(sy),
            confidence=float(min(1.0, confidence)),
            method=estimate.method,
            authoritative=False,
        )
