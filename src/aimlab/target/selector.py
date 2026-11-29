"""Target selection with a configurable score, zone and temporary lock.

Candidates are CONFIRMED tracks that have a head estimate. Selection:

* ``nearest``: smallest crosshair-to-head distance (within ``max_dist_px``).
* ``zone``:    same, but restricted to ``zone_radius_px``.
* ``auto``:    highest weighted score
               ``w_distance*(1 - d/max_dist) + w_confidence*conf + w_stability*stability``.

A temporary lock keeps the current target for ``lock_ms`` after acquisition. Once
the lock expires, a challenger must beat the current target's score by
``switch_margin`` (fraction) to take over — this prevents needless target flapping.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from aimlab.contracts import TargetMode, TargetState, Track, TrackState

_STABILITY_HITS = 10.0


@dataclass(frozen=True, slots=True)
class TargetParams:
    mode: str = "auto"
    zone_radius_px: float = 300.0
    max_dist_px: float = 600.0
    lock_ms: float = 250.0
    w_distance: float = 1.0
    w_confidence: float = 0.5
    w_stability: float = 0.3
    w_visibility: float = 0.3
    max_misses: int = 8
    min_head_conf: float = 0.3
    switch_margin: float = 0.15
    require_enemy: bool = False
    include_classes: tuple[str, ...] = ()
    exclude_classes: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class _Candidate:
    track: Track
    dist: float
    score: float


class TargetSelector:
    def __init__(self, params: TargetParams) -> None:
        self.p = params
        self._current_id: int | None = None
        self._lock_until: float = 0.0
        self._lost = False

    def reset(self) -> None:
        self._current_id = None
        self._lock_until = 0.0
        self._lost = False

    def _score(self, track: Track, dist: float) -> float:
        stability = min(track.hits / _STABILITY_HITS, 1.0)
        visibility = 1.0 - min(track.misses / max(1, self.p.max_misses), 1.0)
        return (
            self.p.w_distance * (1.0 - min(dist / self.p.max_dist_px, 1.0))
            + self.p.w_confidence * track.head_conf
            + self.p.w_stability * stability
            + self.p.w_visibility * visibility
        )

    def select(self, tracks: list[Track], crosshair_x: float, crosshair_y: float, t_capture: float) -> TargetState:
        mode = TargetMode(self.p.mode)
        candidates: list[_Candidate] = []
        for tr in tracks:
            if tr.state != TrackState.CONFIRMED or not tr.has_head:
                continue
            if tr.is_enemy is False:
                continue
            if self.p.require_enemy and tr.is_enemy is not True:
                continue
            if self.p.include_classes and tr.class_name not in self.p.include_classes:
                continue
            if tr.class_name in self.p.exclude_classes:
                continue
            if tr.head_conf < self.p.min_head_conf or tr.misses > self.p.max_misses:
                continue
            assert tr.head_x is not None and tr.head_y is not None
            d = math.hypot(tr.head_x - crosshair_x, tr.head_y - crosshair_y)
            if d > self.p.max_dist_px:
                continue
            if mode == TargetMode.ZONE and d > self.p.zone_radius_px:
                continue
            candidates.append(_Candidate(tr, d, self._score(tr, d)))

        if not candidates:
            # Once a target has been lost, keep reporting "target_lost" until a new
            # target is acquired; otherwise the state machine degrades to
            # "invalid_target" after a single frame and the loss is invisible.
            reason = "target_lost" if (self._current_id is not None or self._lost) else "no_candidates"
            self._current_id = None
            self._lost = True
            return TargetState(mode=mode, t_capture=t_capture, valid=False, reason=reason)

        by_id = {c.track.track_id: c for c in candidates}

        if mode == TargetMode.NEAREST or mode == TargetMode.ZONE:
            best = min(candidates, key=lambda c: c.dist)
        else:
            best = max(candidates, key=lambda c: c.score)

        chosen: _Candidate | None = None
        reason = "selected"

        current = by_id.get(self._current_id) if self._current_id is not None else None
        if current is not None and t_capture < self._lock_until:
            chosen = current
            reason = "locked"
        elif current is not None and mode == TargetMode.AUTO:
            # Lock expired: keep current unless challenger clearly better.
            if best.track.track_id != current.track.track_id and best.score > current.score * (1.0 + self.p.switch_margin):
                chosen = best
                reason = "switched"
            else:
                chosen = current
                reason = "kept"
        else:
            chosen = best
            if current is not None and chosen.track.track_id != current.track.track_id:
                reason = "switched"

        if chosen.track.track_id != self._current_id:
            self._current_id = chosen.track.track_id
            self._lock_until = t_capture + self.p.lock_ms / 1000.0
        self._lost = False

        return TargetState(
            mode=mode,
            t_capture=t_capture,
            track_id=chosen.track.track_id,
            head_x=chosen.track.head_x,
            head_y=chosen.track.head_y,
            conf=chosen.track.head_conf,
            valid=True,
            reason=reason,
        )
