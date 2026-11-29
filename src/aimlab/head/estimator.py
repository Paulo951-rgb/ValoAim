"""Head position estimation with confidence gating and temporal smoothing.

The head is NOT assumed to be the box centre. Two strategies:

* ``anatomical``: head centre = (box centre x, box top + ratio * box height).
* ``pose``: head centre = confidence-weighted mean of visible face keypoints
  (nose, eyes, ears). Falls back to anatomical (with reduced confidence) when
  too few keypoints are visible.

A per-track history is kept: a median filter over ``smoothing_window`` followed by
an EMA (``smoothing_alpha``) stabilises the estimate. Estimates whose confidence
falls below ``min_conf`` are rejected (head fields left unset).
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, replace
from statistics import median

from aimlab.contracts import Track

POSE_POINTS = ("nose", "left_eye", "right_eye", "left_ear", "right_ear")
_FALLBACK_CONF_FACTOR = 0.5


@dataclass(frozen=True, slots=True)
class HeadParams:
    mode: str = "anatomical"
    anatomical_ratio: float = 0.14
    min_conf: float = 0.3
    smoothing_alpha: float = 0.5
    smoothing_window: int = 5


def anatomical_head(track: Track, ratio: float) -> tuple[float, float]:
    return track.cx, track.y + ratio * track.h


def pose_head(keypoints: dict[str, tuple[float, float, float]]) -> tuple[float, float, float] | None:
    """Return (x, y, conf) from visible face keypoints, or None if too few."""
    used = [(kx, ky, kc) for name in POSE_POINTS if (kp := keypoints.get(name)) is not None
            for kx, ky, kc in [kp] if kc > 0.0]
    if len(used) < 2:
        return None
    wsum = sum(kc for _, _, kc in used)
    if wsum <= 0:
        return None
    x = sum(kx * kc for kx, _, kc in used) / wsum
    y = sum(ky * kc for _, ky, kc in used) / wsum
    conf = wsum / len(used)
    return x, y, conf


class HeadEstimator:
    def __init__(self, params: HeadParams) -> None:
        self.p = params
        self._hist: dict[int, deque[tuple[float, float, float]]] = {}
        self._ema: dict[int, tuple[float, float]] = {}

    def reset(self) -> None:
        self._hist.clear()
        self._ema.clear()

    def prune(self, active_ids: set[int]) -> None:
        for tid in list(self._hist):
            if tid not in active_ids:
                self._hist.pop(tid, None)
                self._ema.pop(tid, None)

    def _raw(self, track: Track, keypoints: dict[str, tuple[float, float, float]] | None) -> tuple[float, float, float]:
        if self.p.mode == "pose":
            ph = pose_head(keypoints) if keypoints is not None else None
            if ph is not None:
                return ph
            hx, hy = anatomical_head(track, self.p.anatomical_ratio)
            return hx, hy, track.conf * _FALLBACK_CONF_FACTOR
        hx, hy = anatomical_head(track, self.p.anatomical_ratio)
        return hx, hy, track.conf

    def update(self, track: Track, keypoints: dict[str, tuple[float, float, float]] | None = None) -> Track:
        rx, ry, rconf = self._raw(track, keypoints)
        if rconf < self.p.min_conf:
            return replace(track, head_x=None, head_y=None, head_conf=0.0)

        hist = self._hist.setdefault(track.track_id, deque(maxlen=self.p.smoothing_window))
        hist.append((rx, ry, rconf))
        mx = median(h[0] for h in hist)
        my = median(h[1] for h in hist)

        prev = self._ema.get(track.track_id)
        if prev is None:
            sx, sy = mx, my
        else:
            a = self.p.smoothing_alpha
            sx = a * mx + (1 - a) * prev[0]
            sy = a * my + (1 - a) * prev[1]
        self._ema[track.track_id] = (sx, sy)

        conf = sum(h[2] for h in hist) / len(hist)
        if conf < self.p.min_conf:
            return replace(track, head_x=None, head_y=None, head_conf=0.0)
        return replace(track, head_x=sx, head_y=sy, head_conf=min(1.0, conf))
