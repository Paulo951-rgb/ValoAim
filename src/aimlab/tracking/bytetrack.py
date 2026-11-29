"""ByteTrack-style multi-object tracker.

Per frame:
  1. predict all tracks (Kalman, per-frame dt = 1);
  2. first association: active tracks vs high-score detections (IoU + Hungarian);
  3. second association: still-unmatched confirmed/lost tracks vs low-score
     detections (this is what lets a track survive partial occlusion);
  4. unmatched tracks age (-> LOST, then REMOVED after ``max_lost``);
  5. unmatched high-score detections spawn tentative tracks;
  6. a tentative track becomes CONFIRMED after ``min_hits`` consecutive hits.

A LOST track that is re-matched returns to CONFIRMED, preserving its id.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.optimize import linear_sum_assignment

from aimlab.contracts import Detection, Track, TrackState
from aimlab.errors import TrackingError
from aimlab.geometry import iou_matrix
from aimlab.tracking.kalman import KalmanBoxFilter


@dataclass(frozen=True, slots=True)
class TrackingParams:
    high_thresh: float = 0.5
    low_thresh: float = 0.1
    match_iou: float = 0.3
    max_lost: int = 30
    min_hits: int = 3
    kalman_std_weight_position: float = 1.0 / 20.0
    kalman_std_weight_velocity: float = 1.0 / 160.0


def _associate(tracks: list["_BTrack"], dets: list[Detection], iou_thr: float):
    if not tracks or not dets:
        return [], list(range(len(tracks))), list(range(len(dets)))
    tboxes = np.array([t.kf.state_xyxy() for t in tracks], dtype=float)
    dboxes = np.array([d.as_xyxy() for d in dets], dtype=float)
    ious = iou_matrix(tboxes, dboxes)
    rows, cols = linear_sum_assignment(1.0 - ious)
    matches: list[tuple[int, int]] = []
    used_t: set[int] = set()
    used_d: set[int] = set()
    for r, c in zip(rows, cols):
        if ious[r, c] >= iou_thr:
            matches.append((int(r), int(c)))
            used_t.add(int(r))
            used_d.add(int(c))
    unmatched_t = [i for i in range(len(tracks)) if i not in used_t]
    unmatched_d = [i for i in range(len(dets)) if i not in used_d]
    return matches, unmatched_t, unmatched_d


class _BTrack:
    def __init__(self, track_id: int, det: Detection, params: TrackingParams, t_capture: float) -> None:
        self.track_id = track_id
        self.p = params
        self.kf = KalmanBoxFilter(
            (det.x, det.y, det.w, det.h),
            params.kalman_std_weight_position,
            params.kalman_std_weight_velocity,
        )
        self.state = TrackState.TENTATIVE
        self.hits = 1
        self.misses = 0
        self.age = 1
        self.conf = det.conf
        self.t_capture = t_capture

    def predict(self) -> None:
        self.kf.predict(1.0)
        self.age += 1

    def update(self, det: Detection, t_capture: float) -> None:
        self.kf.update((det.x, det.y, det.w, det.h))
        self.hits += 1
        self.misses = 0
        self.conf = det.conf
        self.t_capture = t_capture
        if self.state == TrackState.TENTATIVE and self.hits >= self.p.min_hits:
            self.state = TrackState.CONFIRMED
        elif self.state == TrackState.LOST:
            self.state = TrackState.CONFIRMED

    def miss(self) -> None:
        self.misses += 1
        if self.state == TrackState.TENTATIVE:
            self.state = TrackState.REMOVED
        elif self.misses > self.p.max_lost:
            self.state = TrackState.REMOVED
        else:
            self.state = TrackState.LOST

    def to_contract(self) -> Track:
        x, y, w, h = self.kf.state_xywh()
        return Track(
            track_id=self.track_id,
            x=x,
            y=y,
            w=w,
            h=h,
            conf=self.conf,
            state=self.state,
            t_capture=self.t_capture,
            age=self.age,
            hits=self.hits,
            misses=self.misses,
        )


class ByteTracker:
    def __init__(self, params: TrackingParams) -> None:
        self.p = params
        self.tracks: list[_BTrack] = []
        self._next_id = 0
        self._last_t: float | None = None

    def reset(self) -> None:
        self.tracks.clear()
        self._next_id = 0
        self._last_t = None

    def step(self, detections: list[Detection], t_capture: float) -> list[Track]:
        if self._last_t is not None and t_capture < self._last_t:
            raise TrackingError(f"non-monotonic timestamp: {t_capture} < {self._last_t}")
        self._last_t = t_capture

        for tr in self.tracks:
            tr.predict()

        high = [d for d in detections if d.conf >= self.p.high_thresh]
        low = [d for d in detections if self.p.low_thresh <= d.conf < self.p.high_thresh]

        active = [tr for tr in self.tracks if tr.state in (TrackState.CONFIRMED, TrackState.TENTATIVE, TrackState.LOST)]
        matched_ids: set[int] = set()

        m1, ut1, uh1 = _associate(active, high, self.p.match_iou)
        for ti, di in m1:
            active[ti].update(high[di], t_capture)
            matched_ids.add(active[ti].track_id)

        remaining = [active[i] for i in ut1 if active[i].state in (TrackState.CONFIRMED, TrackState.LOST)]
        m2, _ut2, _uh2 = _associate(remaining, low, self.p.match_iou)
        for ti, di in m2:
            remaining[ti].update(low[di], t_capture)
            matched_ids.add(remaining[ti].track_id)

        for tr in self.tracks:
            if tr.track_id not in matched_ids and tr.state != TrackState.REMOVED:
                tr.miss()

        for di in uh1:
            self._next_id += 1
            self.tracks.append(_BTrack(self._next_id, high[di], self.p, t_capture))

        self.tracks = [tr for tr in self.tracks if tr.state != TrackState.REMOVED]
        return [tr.to_contract() for tr in self.tracks]
