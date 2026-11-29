"""Multi-object tracker: Kalman prediction + Hungarian IoU association.

Per frame:

1. predict every track;
2. associate high-confidence detections with active tracks (IoU, class-aware);
3. recover fast motion with a centre-distance fallback;
4. associate low-confidence detections with confirmed/lost tracks (occlusion);
5. age unmatched tracks and remove them after the configured grace period;
6. spawn tentative tracks for unmatched high detections; confirm after
   ``min_hits`` consecutive hits.

Ids are never recycled per frame. A lost track that is re-matched keeps its id.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from enum import Enum

import numpy as np
from scipy.optimize import linear_sum_assignment

from valoaim.contracts import BBox, Detection, HeadEstimate, Point, Track
from valoaim.errors import TrackingError
from valoaim.geometry import center_distance_matrix, iou_matrix
from valoaim.tracking.kalman import KalmanBoxFilter


class TrackPhase(str, Enum):
    TENTATIVE = "tentative"
    CONFIRMED = "confirmed"
    LOST = "lost"
    REMOVED = "removed"


@dataclass(frozen=True, slots=True)
class TrackingConfig:
    high_threshold: float = 0.45
    low_threshold: float = 0.10
    match_iou: float = 0.30
    center_gate: float = 1.0
    min_hits: int = 2
    max_missed: int = 30
    max_missed_ms: float | None = 700.0
    kalman_std_weight_position: float = 1.0 / 20.0
    kalman_std_weight_velocity: float = 1.0 / 160.0


@dataclass
class _TrackState:
    track_id: int
    class_id: int
    class_name: str
    confidence: float
    kf: KalmanBoxFilter
    first_seen: float
    last_seen: float
    phase: TrackPhase = TrackPhase.TENTATIVE
    age: int = 1
    hits: int = 1
    missed: int = 0
    history: deque[BBox] = field(default_factory=lambda: deque(maxlen=16))
    last_center: Point | None = None
    velocity_px_s: Point = field(default_factory=lambda: Point(0.0, 0.0))
    native_actor_id: int | None = None
    is_enemy: bool | None = None
    is_bot: bool | None = None
    alive: bool | None = None
    visible: bool | None = None
    distance_m: float | None = None
    native_head: HeadEstimate | None = None
    keypoints: tuple = ()

    def __post_init__(self) -> None:
        self.history.append(self.kf.bbox)
        self.last_center = self.kf.bbox.center

    def _copy_native(self, detection: Detection) -> None:
        self.native_actor_id = detection.native_actor_id
        self.is_enemy = detection.is_enemy
        self.is_bot = detection.is_bot
        self.alive = detection.alive
        self.visible = detection.visible
        self.distance_m = detection.distance_m
        self.native_head = detection.native_head
        self.keypoints = detection.keypoints

    def update(self, detection: Detection, now: float) -> None:
        previous = self.last_center
        previous_t = self.last_seen
        self.kf.update(detection.bbox)
        self.confidence = detection.confidence
        self.class_id = detection.class_id
        self.class_name = detection.class_name
        self.hits += 1
        self.missed = 0
        self.last_seen = now
        self._copy_native(detection)
        self.history.append(detection.bbox)
        center = detection.bbox.center
        if previous is not None and now > previous_t + 1e-6:
            vx = (center.x - previous.x) / (now - previous_t)
            vy = (center.y - previous.y) / (now - previous_t)
            self.velocity_px_s = Point(float(vx), float(vy))
        self.last_center = center

    def miss(self) -> None:
        self.missed += 1
        # Never keep an authoritative identity or team after a lost frame.
        self.native_head = None
        self.native_actor_id = None
        self.is_enemy = None
        self.is_bot = None
        self.alive = None
        self.visible = None
        self.distance_m = None
        self.keypoints = ()
        if self.phase is TrackPhase.CONFIRMED:
            self.phase = TrackPhase.LOST
        elif self.phase is TrackPhase.TENTATIVE:
            self.phase = TrackPhase.REMOVED

    def to_contract(self) -> Track:
        bbox = self.kf.bbox
        return Track(
            track_id=self.track_id,
            class_id=self.class_id,
            class_name=self.class_name,
            confidence=self.confidence,
            bbox=bbox,
            velocity=self.velocity_px_s,
            first_seen=self.first_seen,
            last_seen=self.last_seen,
            age=self.age,
            hits=self.hits,
            missed=self.missed,
            confirmed=self.phase is TrackPhase.CONFIRMED,
            history=deque(self.history, maxlen=self.history.maxlen),
            head=self.native_head,
            native_actor_id=self.native_actor_id,
            is_enemy=self.is_enemy,
            is_bot=self.is_bot,
            alive=self.alive,
            visible=self.visible,
            distance_m=self.distance_m,
            keypoints=self.keypoints,
        )


def _associate(
    tracks: list[_TrackState],
    detections: list[Detection],
    iou_threshold: float,
    center_gate: float,
) -> tuple[list[tuple[int, int]], list[int], list[int]]:
    if not tracks or not detections:
        return [], list(range(len(tracks))), list(range(len(detections)))
    track_boxes = [t.kf.bbox for t in tracks]
    det_boxes = [d.bbox for d in detections]
    ious = iou_matrix(track_boxes, det_boxes)
    cost = 1.0 - ious
    for ti, track in enumerate(tracks):
        for di, detection in enumerate(detections):
            if track.class_id != detection.class_id:
                cost[ti, di] = 1e9
    rows, cols = linear_sum_assignment(cost)
    matches: list[tuple[int, int]] = []
    used_t: set[int] = set()
    used_d: set[int] = set()
    for r, c in zip(rows, cols):
        if ious[r, c] >= iou_threshold and cost[r, c] < 1e8:
            matches.append((int(r), int(c)))
            used_t.add(int(r))
            used_d.add(int(c))
    unmatched_t = [i for i in range(len(tracks)) if i not in used_t]
    unmatched_d = [i for i in range(len(detections)) if i not in used_d]
    if center_gate > 0.0 and unmatched_t and unmatched_d:
        sub_t = [tracks[i] for i in unmatched_t]
        sub_d = [detections[i] for i in unmatched_d]
        distances = center_distance_matrix([t.kf.bbox for t in sub_t], [d.bbox for d in sub_d])
        diag_t = np.array([np.hypot(b.w, b.h) for b in (t.kf.bbox for t in sub_t)])
        diag_d = np.array([np.hypot(b.w, b.h) for b in (d.bbox for d in sub_d)])
        gate = center_gate * np.maximum(diag_t[:, None], diag_d[None, :])
        cost2 = np.where(distances <= gate, distances / np.maximum(gate, 1e-6), 1e9)
        for ti, track in enumerate(sub_t):
            for di, detection in enumerate(sub_d):
                if track.class_id != detection.class_id:
                    cost2[ti, di] = 1e9
        r2, c2 = linear_sum_assignment(cost2)
        for r, c in zip(r2, c2):
            if cost2[r, c] < 1e8:
                matches.append((unmatched_t[int(r)], unmatched_d[int(c)]))
                used_t.add(unmatched_t[int(r)])
                used_d.add(unmatched_d[int(c)])
        unmatched_t = [i for i in range(len(tracks)) if i not in used_t]
        unmatched_d = [i for i in range(len(detections)) if i not in used_d]
    return matches, unmatched_t, unmatched_d


class TargetTracker:
    def __init__(self, config: TrackingConfig | None = None) -> None:
        self.config = config or TrackingConfig()
        self._tracks: list[_TrackState] = []
        self._next_id = 0
        self._last_t: float | None = None
        self._frame_size: tuple[int, int] | None = None

    @property
    def track_count(self) -> int:
        return len(self._tracks)

    def reset(self) -> None:
        self._tracks.clear()
        self._next_id = 0
        self._last_t = None
        self._frame_size = None

    def step(
        self,
        detections: list[Detection],
        t_capture: float,
        frame_size: tuple[int, int] | None = None,
    ) -> list[Track]:
        if self._last_t is not None and t_capture < self._last_t:
            raise TrackingError(f"non-monotonic timestamp {t_capture} < {self._last_t}")
        self._last_t = t_capture

        if frame_size is not None:
            if self._frame_size is not None and frame_size != self._frame_size:
                sx = frame_size[0] / self._frame_size[0]
                sy = frame_size[1] / self._frame_size[1]
                for track in self._tracks:
                    track.kf.rescale(sx, sy)
            self._frame_size = frame_size

        for track in self._tracks:
            track.kf.predict(1.0)
            track.age += 1

        high = [d for d in detections if d.confidence >= self.config.high_threshold]
        low = [
            d for d in detections
            if self.config.low_threshold <= d.confidence < self.config.high_threshold
        ]
        active = [
            t for t in self._tracks
            if t.phase in (TrackPhase.TENTATIVE, TrackPhase.CONFIRMED, TrackPhase.LOST)
        ]
        matched: set[int] = set()

        m1, unmatched_t1, unmatched_d1 = _associate(
            active, high, self.config.match_iou, self.config.center_gate
        )
        for ti, di in m1:
            active[ti].update(high[di], t_capture)
            matched.add(active[ti].track_id)

        remaining = [
            active[i] for i in unmatched_t1
            if active[i].phase in (TrackPhase.CONFIRMED, TrackPhase.LOST)
        ]
        m2, _, _ = _associate(remaining, low, self.config.match_iou, 0.0)
        for ti, di in m2:
            remaining[ti].update(low[di], t_capture)
            matched.add(remaining[ti].track_id)

        for track in self._tracks:
            if track.track_id not in matched and track.phase is not TrackPhase.REMOVED:
                track.miss()

        for di in unmatched_d1:
            self._next_id += 1
            track = _TrackState(
                track_id=self._next_id,
                class_id=high[di].class_id,
                class_name=high[di].class_name,
                confidence=high[di].confidence,
                kf=KalmanBoxFilter(
                    high[di].bbox,
                    self.config.kalman_std_weight_position,
                    self.config.kalman_std_weight_velocity,
                ),
                first_seen=t_capture,
                last_seen=t_capture,
            )
            track._copy_native(high[di])
            self._tracks.append(track)

        for track in self._tracks:
            if track.phase is TrackPhase.TENTATIVE and track.hits >= self.config.min_hits:
                track.phase = TrackPhase.CONFIRMED
            elif track.phase is TrackPhase.LOST and track.missed == 0:
                track.phase = TrackPhase.CONFIRMED

        kept: list[_TrackState] = []
        for track in self._tracks:
            if track.phase is TrackPhase.REMOVED:
                continue
            if track.phase is TrackPhase.LOST and self._expired(track, t_capture):
                continue
            kept.append(track)
        self._tracks = kept
        return [t.to_contract() for t in self._tracks]

    def _expired(self, track: _TrackState, now: float) -> bool:
        if self.config.max_missed_ms is not None:
            return (now - track.last_seen) * 1000.0 > self.config.max_missed_ms
        return track.missed > self.config.max_missed
