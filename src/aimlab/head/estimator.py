"""Head position estimation with confidence gating and temporal smoothing.

The head is NOT assumed to be the box centre. Two strategies:

* ``anatomical``: head centre = (box centre x, box top + ratio * box height).
* ``pose``: head centre = confidence-weighted mean of visible face keypoints
  (nose, eyes, ears). Falls back to anatomical (with reduced confidence) when
  too few keypoints are visible.

A per-track history is kept: a median filter over ``smoothing_window`` followed by
an EMA (``smoothing_alpha``) stabilises the estimate. Estimates whose confidence
falls below ``min_conf`` are rejected (head fields left unset).

When one side of a box is clipped by an occluder, the visible box shrinks while
the opposite edge stays put. ``shape_completion`` uses the track's recent full-box
history to restore the missing extent from the stable edge before computing the
anatomical head. This is a temporal heuristic: it assumes a rigid, roughly
axis-aligned target and a temporary occlusion, and is validated only on the
synthetic scene.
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
    shape_completion: bool = True
    shape_tolerance: float = 0.15
    shape_history: int = 5
    shape_conf_factor: float = 0.9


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
        self._shape: dict[int, deque[tuple[float, float, float, float]]] = {}

    def reset(self) -> None:
        self._hist.clear()
        self._ema.clear()
        self._shape.clear()

    def prune(self, active_ids: set[int]) -> None:
        for tid in set(self._hist) | set(self._shape):
            if tid not in active_ids:
                self._hist.pop(tid, None)
                self._ema.pop(tid, None)
                self._shape.pop(tid, None)

    def _complete_shape(
        self, track: Track, hist: deque[tuple[float, float, float, float]]
    ) -> tuple[Track, bool]:
        if not self.p.shape_completion or len(hist) < 3:
            return track, False
        mx = median(h[0] for h in hist)
        my = median(h[1] for h in hist)
        mw = median(h[2] for h in hist)
        mh = median(h[3] for h in hist)
        right, bottom = mx + mw, my + mh
        tol_w = max(2.0, 0.05 * mw)
        tol_h = max(2.0, 0.05 * mh)
        adj = track
        applied = False
        if track.h < (1.0 - self.p.shape_tolerance) * mh:
            top_stable = abs(track.y - my) <= tol_h
            bottom_stable = abs(track.y + track.h - bottom) <= tol_h
            if bottom_stable and not top_stable:
                adj = replace(adj, y=bottom - mh, h=mh)
                applied = True
        if track.w < (1.0 - self.p.shape_tolerance) * mw:
            left_stable = abs(track.x - mx) <= tol_w
            right_stable = abs(track.x + track.w - right) <= tol_w
            if right_stable and not left_stable:
                adj = replace(adj, x=right - mw, w=mw)
                applied = True
            elif left_stable and not right_stable:
                adj = replace(adj, w=mw)
                applied = True
        return adj, applied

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
        # A native game projection is authoritative: never replace it with an
        # anatomical guess. A low-confidence native head is rejected explicitly.
        if track.native_head_x is not None and track.native_head_y is not None:
            if track.native_head_conf >= self.p.min_conf:
                return replace(
                    track,
                    head_x=track.native_head_x,
                    head_y=track.native_head_y,
                    head_conf=track.native_head_conf,
                )
            if track.native_head_authoritative:
                return replace(track, head_x=None, head_y=None, head_conf=0.0)
        shape = self._shape.setdefault(
            track.track_id, deque(maxlen=max(3, self.p.shape_history))
        )
        shaped, completed = self._complete_shape(track, shape)
        rx, ry, rconf = self._raw(shaped, keypoints)
        if completed:
            rconf *= self.p.shape_conf_factor
        if not completed:
            shape.append((track.x, track.y, track.w, track.h))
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
