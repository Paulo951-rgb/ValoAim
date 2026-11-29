"""Head estimation with an explicit method and confidence.

Priority is strict:

1. ``native``: the game projects the head itself. Authoritative; a low-confidence
   native value is rejected, never replaced by a geometric guess.
2. ``pose``: face keypoints from a pose model, if one is loaded.
3. ``anatomical``: box centre x, top + ratio × height. This is an approximation
   and is labelled as such everywhere.

The 8-class character model provides boxes only, so without native data the
method is ``anatomical``. The UI displays that method next to the distance.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from statistics import median

from valoaim.contracts import HeadEstimate, HeadMethod, Keypoint, Track

_POSE_POINTS = ("nose", "left_eye", "right_eye", "left_ear", "right_ear")


@dataclass(frozen=True, slots=True)
class HeadConfig:
    anatomical_ratio: float = 0.14
    min_confidence: float = 0.30
    smoothing_alpha: float = 0.45
    smoothing_window: int = 5
    allow_anatomical: bool = True
    allow_pose: bool = True


@dataclass
class _SmoothingState:
    method: HeadMethod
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

        native_present = track.head is not None and track.head.method is HeadMethod.NATIVE
        estimate = self._native(track, frame_size)
        if estimate is None and native_present:
            # The game is authoritative: an invalid native head is reported as
            # unavailable rather than replaced by a geometric guess.
            track.head = None
            return track
        if estimate is None:
            estimate = self._pose(track, frame_size)
        if estimate is None:
            estimate = self._anatomical(track, frame_size)
        if estimate is None:
            track.head = None
            return track
        track.head = self._smooth(track.track_id, estimate)
        return track

    def _in_frame(self, x: float, y: float, frame_size: tuple[int, int]) -> bool:
        width, height = frame_size
        return 0.0 <= x < float(width) and 0.0 <= y < float(height)

    def _native(self, track: Track, frame_size: tuple[int, int]) -> HeadEstimate | None:
        native = track.head
        if native is None or native.method is HeadMethod.UNAVAILABLE:
            return None
        if not self._in_frame(native.x, native.y, frame_size):
            return None
        if native.confidence < self.config.min_confidence:
            # Authoritative native data stays authoritative: no fallback guess.
            return None
        # A non-authoritative game projection is still preferred over a CV
        # anatomical guess, but it keeps its approximate label.
        return native

    def _pose(self, track: Track, frame_size: tuple[int, int]) -> HeadEstimate | None:
        if not self.config.allow_pose or not track.keypoints:
            return None
        used: list[Keypoint] = [
            kp for kp in track.keypoints
            if kp.name in _POSE_POINTS and kp.confidence > 0.0
        ]
        if len(used) < 2:
            return None
        weight = sum(kp.confidence for kp in used)
        if weight <= 0.0:
            return None
        x = sum(kp.x * kp.confidence for kp in used) / weight
        y = sum(kp.y * kp.confidence for kp in used) / weight
        confidence = weight / len(used)
        if not self._in_frame(x, y, frame_size) or confidence < self.config.min_confidence:
            return None
        return HeadEstimate(x=float(x), y=float(y), confidence=float(confidence), method=HeadMethod.POSE)

    def _anatomical(self, track: Track, frame_size: tuple[int, int]) -> HeadEstimate | None:
        if not self.config.allow_anatomical:
            return None
        x = track.bbox.center.x
        y = track.bbox.y + self.config.anatomical_ratio * track.bbox.h
        if not self._in_frame(x, y, frame_size):
            return None
        confidence = min(0.60, 0.35 + 0.30 * track.confidence)
        if confidence < self.config.min_confidence:
            return None
        return HeadEstimate(
            x=float(x), y=float(y), confidence=float(confidence), method=HeadMethod.ANATOMICAL
        )

    def _smooth(self, track_id: int, estimate: HeadEstimate) -> HeadEstimate:
        state = self._smoothing.get(track_id)
        if state is None or state.method is not estimate.method:
            state = _SmoothingState(
                method=estimate.method,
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
            authoritative=estimate.authoritative,
        )
