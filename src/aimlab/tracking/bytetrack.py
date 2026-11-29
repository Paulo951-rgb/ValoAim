"""ByteTrack-style multi-object tracker.

Per frame:
  1. predict all tracks (Kalman, per-frame dt = 1);
  2. first association: active tracks vs high-score detections (IoU + Hungarian);
     unmatched pairs get a second chance by centre distance (``center_gate``), which
     keeps ids through fast motion and abrupt direction changes where the constant-
     velocity prediction lags behind the detection;
  3. second association: still-unmatched confirmed/lost tracks vs low-score
     detections (this is what lets a track survive partial occlusion);
  4. unmatched tracks age (-> LOST, then REMOVED after ``max_lost`` frames or
     ``max_lost_ms`` milliseconds, whichever policy is configured);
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
    center_gate: float = 0.5
    max_lost: int = 30
    max_lost_ms: float | None = None
    min_hits: int = 3
    kalman_std_weight_position: float = 1.0 / 20.0
    kalman_std_weight_velocity: float = 1.0 / 160.0


def _associate(
    tracks: list["_BTrack"],
    dets: list[Detection],
    iou_thr: float,
    center_gate: float = 0.0,
):
    """Associate tracks and detections by IoU, then by centre distance.

    ``center_gate`` is the maximum centre distance for the fallback pass, expressed
    as a fraction of the larger box diagonal. It recovers associations when the
    Kalman prediction lags a fast target or points the wrong way after a reversal.
    """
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

    if center_gate > 0.0 and unmatched_t and unmatched_d:
        tc = np.array([[(tboxes[i, 0] + tboxes[i, 2]) / 2.0, (tboxes[i, 1] + tboxes[i, 3]) / 2.0]
                       for i in unmatched_t])
        dc = np.array([[(dboxes[j, 0] + dboxes[j, 2]) / 2.0, (dboxes[j, 1] + dboxes[j, 3]) / 2.0]
                       for j in unmatched_d])
        tdiag = np.array([np.hypot(tboxes[i, 2] - tboxes[i, 0], tboxes[i, 3] - tboxes[i, 1])
                          for i in unmatched_t])
        ddiag = np.array([np.hypot(dboxes[j, 2] - dboxes[j, 0], dboxes[j, 3] - dboxes[j, 1])
                          for j in unmatched_d])
        dist = np.linalg.norm(tc[:, None, :] - dc[None, :, :], axis=2)
        gate = center_gate * np.maximum(tdiag[:, None], ddiag[None, :])
        cost = np.where(dist <= gate, dist / np.maximum(gate, 1e-6), 1e9)
        r2, c2 = linear_sum_assignment(cost)
        for r, c in zip(r2, c2):
            if cost[r, c] < 1e9:
                matches.append((unmatched_t[int(r)], unmatched_d[int(c)]))
                used_t.add(unmatched_t[int(r)])
                used_d.add(unmatched_d[int(c)])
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
        self.class_name = det.class_name
        self.keypoints = det.keypoints
        self.is_enemy = det.is_enemy
        self.native_head_x = det.native_head_x
        self.native_head_y = det.native_head_y
        self.native_head_conf = det.native_head_conf
        self.native_head_authoritative = det.native_head_authoritative

    def predict(self) -> None:
        self.kf.predict(1.0)
        self.age += 1

    def update(self, det: Detection, t_capture: float) -> None:
        self.kf.update((det.x, det.y, det.w, det.h))
        self.hits += 1
        self.misses = 0
        self.conf = det.conf
        self.t_capture = t_capture
        self.class_name = det.class_name
        self.keypoints = det.keypoints
        self.is_enemy = det.is_enemy
        self.native_head_x = det.native_head_x
        self.native_head_y = det.native_head_y
        self.native_head_conf = det.native_head_conf
        self.native_head_authoritative = det.native_head_authoritative
        if self.state == TrackState.TENTATIVE and self.hits >= self.p.min_hits:
            self.state = TrackState.CONFIRMED
        elif self.state == TrackState.LOST:
            self.state = TrackState.CONFIRMED

    def miss(self, t_capture: float) -> None:
        self.misses += 1
        if self.state == TrackState.TENTATIVE:
            self.state = TrackState.REMOVED
            return
        if self.p.max_lost_ms is not None:
            expired = (t_capture - self.t_capture) * 1000.0 > self.p.max_lost_ms
        else:
            expired = self.misses > self.p.max_lost
        self.state = TrackState.REMOVED if expired else TrackState.LOST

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
            class_name=self.class_name,
            keypoints=self.keypoints,
            is_enemy=self.is_enemy,
            native_head_x=self.native_head_x,
            native_head_y=self.native_head_y,
            native_head_conf=self.native_head_conf,
            native_head_authoritative=self.native_head_authoritative,
        )


class ByteTracker:
    def __init__(self, params: TrackingParams) -> None:
        self.p = params
        self.tracks: list[_BTrack] = []
        self._next_id = 0
        self._last_t: float | None = None
        self._frame_size: tuple[int, int] | None = None

    def reset(self) -> None:
        self.tracks.clear()
        self._next_id = 0
        self._last_t = None
        self._frame_size = None

    def step(
        self,
        detections: list[Detection],
        t_capture: float,
        frame_size: tuple[int, int] | None = None,
        camera_motion: tuple[float, float] | None = None,
    ) -> list[Track]:
        if self._last_t is not None and t_capture < self._last_t:
            raise TrackingError(f"non-monotonic timestamp: {t_capture} < {self._last_t}")
        self._last_t = t_capture

        if frame_size is not None:
            if self._frame_size is not None and frame_size != self._frame_size:
                sx = frame_size[0] / self._frame_size[0]
                sy = frame_size[1] / self._frame_size[1]
                for tr in self.tracks:
                    tr.kf.rescale(sx, sy)
            self._frame_size = frame_size

        for tr in self.tracks:
            tr.predict()
        if camera_motion is not None:
            dx, dy = camera_motion
            if dx or dy:
                for tr in self.tracks:
                    tr.kf.translate(dx, dy)

        high = [d for d in detections if d.conf >= self.p.high_thresh]
        low = [d for d in detections if self.p.low_thresh <= d.conf < self.p.high_thresh]

        active = [tr for tr in self.tracks if tr.state in (TrackState.CONFIRMED, TrackState.TENTATIVE, TrackState.LOST)]
        matched_ids: set[int] = set()

        m1, ut1, uh1 = _associate(active, high, self.p.match_iou, self.p.center_gate)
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
                tr.miss(t_capture)

        for di in uh1:
            self._next_id += 1
            self.tracks.append(_BTrack(self._next_id, high[di], self.p, t_capture))

        self.tracks = [tr for tr in self.tracks if tr.state != TrackState.REMOVED]
        return [tr.to_contract() for tr in self.tracks]
