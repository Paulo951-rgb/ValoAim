"""Crosshair analysis: nearest head, distance variation and tracking stability.

This module is a pure observer. It never produces a mouse movement or a game
command; it only measures what the latest tracks show relative to the crosshair.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from statistics import median

from valoaim.contracts import CrosshairAnalysis, Point, Track


@dataclass(frozen=True, slots=True)
class CrosshairConfig:
    min_head_confidence: float = 0.20
    stability_window: int = 30
    switch_margin_px: float = 24.0
    require_confirmed: bool = True
    distance_window_s: float = 0.75


class CrosshairAnalyzer:
    def __init__(self, config: CrosshairConfig | None = None) -> None:
        self.config = config or CrosshairConfig()
        self._current_id: int | None = None
        self._head_history: dict[int, deque[Point]] = {}
        self._distance_history: dict[int, deque[tuple[float, float]]] = {}

    def reset(self) -> None:
        self._current_id = None
        self._head_history.clear()
        self._distance_history.clear()

    def prune(self, active_ids: set[int]) -> None:
        for track_id in list(self._head_history):
            if track_id not in active_ids:
                self._head_history.pop(track_id, None)
                self._distance_history.pop(track_id, None)

    def _eligible(self, track: Track) -> bool:
        if track.head is None:
            return False
        if track.head.confidence < self.config.min_head_confidence:
            return False
        if self.config.require_confirmed and not track.confirmed:
            return False
        return True

    def _stability(self, track: Track) -> float | None:
        history = self._head_history.get(track.track_id)
        if not history:
            return None
        samples = len(history)
        if samples < 2:
            position_stability = 0.5
        else:
            mx = median(point.x for point in history)
            my = median(point.y for point in history)
            mean_dev = sum(((point.x - mx) ** 2 + (point.y - my) ** 2) ** 0.5 for point in history) / samples
            diagonal = max(1.0, (track.bbox.w ** 2 + track.bbox.h ** 2) ** 0.5)
            jitter_ratio = mean_dev / (0.5 * diagonal)
            position_stability = max(0.0, min(1.0, 1.0 - 2.0 * jitter_ratio))
        denominator = max(1, track.hits + track.missed)
        hit_ratio = max(0.0, min(1.0, track.hits / denominator))
        return 0.6 * position_stability + 0.4 * hit_ratio

    def _distance_delta(self, track_id: int, distance: float, t_capture: float) -> tuple[float | None, int]:
        history = self._distance_history.setdefault(track_id, deque(maxlen=120))
        history.append((t_capture, distance))
        cutoff = t_capture - self.config.distance_window_s
        while len(history) > 2 and history[0][0] < cutoff:
            history.popleft()
        samples = len(history)
        if samples < 2:
            return None, samples
        first_t, first_d = history[0]
        last_t, last_d = history[-1]
        span = last_t - first_t
        if span <= 1e-6:
            return None, samples
        return (last_d - first_d) / span, samples

    def analyze(
        self,
        tracks: list[Track],
        crosshair: Point,
        t_capture: float,
    ) -> CrosshairAnalysis:
        active_ids = {track.track_id for track in tracks}
        self.prune(active_ids)
        candidates: list[tuple[Track, float]] = []
        for track in tracks:
            if track.head is None:
                continue
            self._head_history.setdefault(
                track.track_id, deque(maxlen=self.config.stability_window)
            ).append(track.head.point)
            if not self._eligible(track):
                continue
            candidates.append((track, crosshair.distance_to(track.head.point)))

        if not candidates:
            reason = "target_lost" if self._current_id is not None else "no_target"
            self._current_id = None
            return CrosshairAnalysis(crosshair=crosshair, t_capture=t_capture, reason=reason)

        by_id = {track.track_id: (track, distance) for track, distance in candidates}
        nearest = min(candidates, key=lambda item: item[1])
        current = by_id.get(self._current_id) if self._current_id is not None else None
        if current is None:
            chosen = nearest
            reason = "selected"
        elif nearest[0].track_id != current[0].track_id and (
            nearest[1] + self.config.switch_margin_px < current[1]
        ):
            chosen = nearest
            reason = "switched"
        else:
            chosen = current
            reason = "kept"

        track, distance = chosen
        assert track.head is not None
        self._current_id = track.track_id
        delta, samples = self._distance_delta(track.track_id, distance, t_capture)
        return CrosshairAnalysis(
            crosshair=crosshair,
            t_capture=t_capture,
            track_id=track.track_id,
            class_name=track.class_name,
            head=track.head,
            detection_confidence=track.confidence,
            distance_px=float(distance),
            distance_delta_px_s=delta,
            stability=self._stability(track),
            samples=samples,
            reason=reason,
        )
