"""Target evaluation: one valid enemy head inside the activation radius.

This module knows nothing about the GUI or the game transport. It consumes tracks
that already carry a head estimate and returns an explicit ``TargetState``.
"""

from __future__ import annotations

from dataclasses import dataclass

from valoaim.contracts import Point, TargetState, Track


@dataclass(frozen=True, slots=True)
class TargetConfig:
    activation_radius_px: float = 220.0
    max_distance_m: float = 40.0
    min_head_confidence: float = 0.30
    require_enemy: bool = False
    require_visible: bool = False
    lock_ms: float = 200.0
    switch_margin_px: float = 24.0


class TargetEvaluator:
    def __init__(self, config: TargetConfig | None = None) -> None:
        self.config = config or TargetConfig()
        self._current_id: int | None = None
        self._lock_until: float = 0.0

    def reset(self) -> None:
        self._current_id = None
        self._lock_until = 0.0

    def _reject_reason(self, track: Track, distance: float) -> str | None:
        if not track.confirmed:
            return "not_confirmed"
        if track.head is None:
            return "no_head"
        if track.head.confidence < self.config.min_head_confidence:
            return "head_unreliable"
        if track.alive is False:
            return "dead"
        if self.config.require_visible and track.visible is not True:
            return "not_visible"
        if track.visible is False:
            return "not_visible"
        if track.is_enemy is False:
            return "ally"
        if track.is_bot is False:
            return "not_bot"
        if self.config.require_enemy and track.is_enemy is not True:
            return "team_unknown"
        if track.native_actor_id is not None and track.distance_m is None:
            return "distance_unknown"
        if track.distance_m is not None and track.distance_m > self.config.max_distance_m:
            return "too_far"
        if distance > self.config.activation_radius_px:
            return "out_of_radius"
        return None

    def evaluate(
        self,
        tracks: list[Track],
        crosshair: Point,
        t_capture: float,
    ) -> TargetState:
        candidates: list[tuple[Track, float]] = []
        for track in tracks:
            if track.head is None:
                continue
            distance = crosshair.distance_to(track.head.point)
            if self._reject_reason(track, distance) is not None:
                continue
            candidates.append((track, distance))

        if not candidates:
            reason = "target_lost" if self._current_id is not None else "no_target"
            self._current_id = None
            return TargetState(valid=False, t_capture=t_capture, reason=reason)

        by_id = {track.track_id: (track, distance) for track, distance in candidates}
        chosen: tuple[Track, float] | None = None
        reason = "selected"

        current = by_id.get(self._current_id) if self._current_id is not None else None
        nearest = min(candidates, key=lambda item: item[1])
        if current is not None and t_capture < self._lock_until:
            chosen = current
            reason = "locked"
        elif current is not None:
            # Keep the current target unless another one is clearly closer.
            if nearest[0].track_id != current[0].track_id and nearest[1] + self.config.switch_margin_px < current[1]:
                chosen = nearest
                reason = "switched"
            else:
                chosen = current
                reason = "kept"
        else:
            chosen = nearest
            if self._current_id is not None:
                reason = "switched"

        track, distance = chosen
        assert track.head is not None
        if track.track_id != self._current_id:
            self._current_id = track.track_id
            self._lock_until = t_capture + self.config.lock_ms / 1000.0
        return TargetState(
            valid=True,
            t_capture=t_capture,
            track_id=track.track_id,
            head=track.head,
            distance_px=float(distance),
            distance_m=track.distance_m,
            reason=reason,
            class_name=track.class_name,
            native_actor_id=track.native_actor_id,
            is_bot=track.is_bot,
            visible=track.visible,
        )
