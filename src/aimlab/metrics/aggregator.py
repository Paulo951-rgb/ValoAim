"""Aggregates latency/rate/resource metrics into a ``MetricsSnapshot``."""

from __future__ import annotations

from aimlab.clock import monotonic_now
from aimlab.contracts import AssistState, MetricsSnapshot, TargetState
from aimlab.metrics.collector import LatencyCollector, RateCounter, ResourceSampler


class PipelineMetrics:
    def __init__(self, window: int = 600, rate_window_s: float = 1.0) -> None:
        self.latency_total = LatencyCollector(window)
        self.latency_capture = LatencyCollector(window)
        self.latency_detect = LatencyCollector(window)
        self.latency_math = LatencyCollector(window)
        self.capture_rate = RateCounter(rate_window_s)
        self.detect_rate = RateCounter(rate_window_s)
        self.resources = ResourceSampler()
        self.dropped_stale = 0
        self.dropped_queue = 0
        self.errors = 0
        self.frames = 0

    def snapshot(
        self,
        target: TargetState | None,
        assist_state: AssistState,
        n_detections: int,
        n_tracks: int,
    ) -> MetricsSnapshot:
        return MetricsSnapshot(
            t=monotonic_now(),
            capture_fps=self.capture_rate.rate(),
            detect_fps=self.detect_rate.rate(),
            latency_total_ms=self.latency_total.stats(),
            latency_capture_ms=self.latency_capture.stats(),
            latency_detect_ms=self.latency_detect.stats(),
            latency_math_ms=self.latency_math.stats(),
            n_detections=n_detections,
            n_tracks=n_tracks,
            target=target,
            assist_state=assist_state,
            resources=self.resources.sample(),
            dropped_stale=self.dropped_stale,
            dropped_queue=self.dropped_queue,
            errors=self.errors,
        )
