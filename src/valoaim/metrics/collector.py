"""Real measurements only.

GPU/VRAM are ``None`` when no telemetry source exists. Latencies come from
``time.perf_counter()`` differences; no value is estimated or fabricated.
"""

from __future__ import annotations

import csv
import json
import threading
import time
from collections import deque
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import psutil

from valoaim.contracts import (
    AssistStatus,
    ConnectionState,
    FireStatus,
    LatencyStats,
    MetricsSnapshot,
    ModelInfo,
    ResourceUsage,
    RunState,
    SessionStats,
    SourceInfo,
    TargetState,
)


class LatencyWindow:
    def __init__(self, maxlen: int = 600) -> None:
        self._samples: deque[float] = deque(maxlen=maxlen)

    def add(self, ms: float) -> None:
        if ms >= 0.0 and np.isfinite(ms):
            self._samples.append(float(ms))

    def reset(self) -> None:
        self._samples.clear()

    def stats(self) -> LatencyStats | None:
        if not self._samples:
            return None
        arr = np.fromiter(self._samples, dtype=float)
        return LatencyStats(
            p50=float(np.percentile(arr, 50)),
            p95=float(np.percentile(arr, 95)),
            p99=float(np.percentile(arr, 99)),
            mean=float(arr.mean()),
            minimum=float(arr.min()),
            maximum=float(arr.max()),
            count=int(arr.size),
        )


class RateCounter:
    def __init__(self, window_s: float = 1.0) -> None:
        self.window_s = float(window_s)
        self._times: deque[float] = deque()

    def tick(self, t: float | None = None) -> None:
        now = time.perf_counter() if t is None else float(t)
        self._times.append(now)
        while self._times and self._times[0] < now - self.window_s:
            self._times.popleft()

    def rate(self) -> float:
        if len(self._times) < 2:
            return 0.0
        span = self._times[-1] - self._times[0]
        return (len(self._times) - 1) / span if span > 0.0 else 0.0

    def reset(self) -> None:
        self._times.clear()


class _GpuSampler:
    def __init__(self) -> None:
        self._handle = None
        self._nvml = None
        try:
            import pynvml  # type: ignore

            pynvml.nvmlInit()
            self._nvml = pynvml
            self._handle = pynvml.nvmlDeviceGetHandleByIndex(0)
        except Exception:
            self._nvml = None
            self._handle = None

    def sample(self) -> tuple[float | None, float | None]:
        if self._nvml is None or self._handle is None:
            return None, None
        try:
            util = self._nvml.nvmlDeviceGetUtilizationRates(self._handle)
            memory = self._nvml.nvmlDeviceGetMemoryInfo(self._handle)
            return float(util.gpu), float(memory.used) / (1024 * 1024)
        except Exception:
            return None, None


class ResourceSampler:
    def __init__(self) -> None:
        self._process = psutil.Process()
        self._gpu = _GpuSampler()
        psutil.cpu_percent(interval=None)

    def sample(self) -> ResourceUsage:
        gpu, vram = self._gpu.sample()
        return ResourceUsage(
            cpu_percent=float(psutil.cpu_percent(interval=None)),
            ram_mb=float(self._process.memory_info().rss / (1024 * 1024)),
            gpu_percent=gpu,
            vram_mb=vram,
        )


class MetricsCollector:
    def __init__(self, window: int = 600) -> None:
        self.started_at = time.perf_counter()
        self.started_at_utc = datetime.now(timezone.utc).isoformat()
        self.capture_latency = LatencyWindow(window)
        self.detect_latency = LatencyWindow(window)
        self.track_latency = LatencyWindow(window)
        self.total_latency = LatencyWindow(window)
        self.capture_rate = RateCounter()
        self.detect_rate = RateCounter()
        self.track_rate = RateCounter()
        self.resources = ResourceSampler()
        self.frames = 0
        self.detections = 0
        self.tracks = 0
        self.corrections_requested = 0
        self.corrections_applied = 0
        self.shots_fired = 0
        self.dropped_stale = 0
        self.dropped_queue = 0
        self.errors = 0
        self.last_frame_age_ms = 0.0
        self.last_detections = 0
        self._lock = threading.RLock()

    def reset(self) -> None:
        with self._lock:
            self._reset_locked()

    def _reset_locked(self) -> None:
        self.started_at = time.perf_counter()
        self.started_at_utc = datetime.now(timezone.utc).isoformat()
        for window in (self.capture_latency, self.detect_latency, self.track_latency, self.total_latency):
            window.reset()
        for counter in (self.capture_rate, self.detect_rate, self.track_rate):
            counter.reset()
        self.frames = self.detections = self.tracks = 0
        self.corrections_requested = self.corrections_applied = self.shots_fired = 0
        self.dropped_stale = self.dropped_queue = self.errors = 0
        self.last_frame_age_ms = 0.0
        self.last_detections = 0

    def record_frame(
        self,
        *,
        t_capture: float,
        detect_ms: float,
        track_ms: float,
        total_ms: float,
        n_detections: int,
        n_tracks: int,
        t_now: float | None = None,
    ) -> None:
        now = time.perf_counter() if t_now is None else float(t_now)
        with self._lock:
            self.capture_latency.add((now - t_capture) * 1000.0)
            self.detect_latency.add(detect_ms)
            self.track_latency.add(track_ms)
            self.total_latency.add(total_ms)
            self.capture_rate.tick(t_capture)
            self.detect_rate.tick(now)
            self.track_rate.tick(now)
            self.frames += 1
            self.detections += int(n_detections)
            self.last_detections = int(n_detections)
            self.tracks = int(n_tracks)
            self.last_frame_age_ms = (now - t_capture) * 1000.0

    def session_stats(self) -> SessionStats:
        with self._lock:
            return self._session_stats_locked()

    def _session_stats_locked(self) -> SessionStats:
        return SessionStats(
            started_at=self.started_at,
            started_at_utc=self.started_at_utc,
            duration_s=time.perf_counter() - self.started_at,
            frames=self.frames,
            detections=self.detections,
            tracks=self.tracks,
            corrections_requested=self.corrections_requested,
            corrections_applied=self.corrections_applied,
            shots_fired=self.shots_fired,
            dropped_stale=self.dropped_stale,
            dropped_queue=self.dropped_queue,
            errors=self.errors,
        )

    def snapshot(
        self,
        *,
        run_state: RunState,
        connection: ConnectionState,
        target: TargetState | None,
        assist_status: AssistStatus,
        fire_status: FireStatus,
        model: ModelInfo | None,
        source: SourceInfo | None,
        last_error: str = "",
        head_method=None,
        native_actors: int = 0,
        training_active: bool = False,
        training_authorized: bool = False,
        game_name: str = "",
    ) -> MetricsSnapshot:
        with self._lock:
            return self._snapshot_locked(
                run_state=run_state,
                connection=connection,
                target=target,
                assist_status=assist_status,
                fire_status=fire_status,
                model=model,
                source=source,
                last_error=last_error,
                head_method=head_method,
                native_actors=native_actors,
                training_active=training_active,
                training_authorized=training_authorized,
                game_name=game_name,
            )

    def _snapshot_locked(
        self,
        *,
        run_state: RunState,
        connection: ConnectionState,
        target: TargetState | None,
        assist_status: AssistStatus,
        fire_status: FireStatus,
        model: ModelInfo | None,
        source: SourceInfo | None,
        last_error: str = "",
        head_method=None,
        native_actors: int = 0,
        training_active: bool = False,
        training_authorized: bool = False,
        game_name: str = "",
    ) -> MetricsSnapshot:
        return MetricsSnapshot(
            t=time.perf_counter(),
            run_state=run_state,
            connection=connection,
            capture_fps=self.capture_rate.rate(),
            detect_fps=self.detect_rate.rate(),
            track_fps=self.track_rate.rate(),
            latency_capture_ms=self.capture_latency.stats(),
            latency_detect_ms=self.detect_latency.stats(),
            latency_track_ms=self.track_latency.stats(),
            latency_total_ms=self.total_latency.stats(),
            n_detections=self.last_detections,
            n_tracks=self.tracks,
            target=target,
            assist_status=assist_status,
            fire_status=fire_status,
            model=model,
            resources=self.resources.sample(),
            session=self._session_stats_locked(),
            source=source,
            frame_age_ms=self.last_frame_age_ms,
            last_error=last_error,
            head_method=head_method,
            native_actors=native_actors,
            training_active=training_active,
            training_authorized=training_authorized,
            game_name=game_name,
        )

    def export_json(self, path: str | Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            payload = {
                "session": self._session_stats_locked().to_dict(),
                "latency_ms": {
                    name: (asdict(stats) if (stats := window.stats()) is not None else None)
                    for name, window in (
                        ("capture", self.capture_latency),
                        ("detect", self.detect_latency),
                        ("track", self.track_latency),
                        ("total", self.total_latency),
                    )
                },
                "fps": {
                    "capture": self.capture_rate.rate(),
                    "detect": self.detect_rate.rate(),
                    "track": self.track_rate.rate(),
                },
                "resources": asdict(self.resources.sample()),
            }
        target.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return target

    def export_csv(self, path: str | Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            stats = self._session_stats_locked()
        with target.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(stats.to_dict()))
            writer.writeheader()
            writer.writerow(stats.to_dict())
        return target
