"""Latency, rate and resource metrics — real measurements only.

GPU/VRAM are reported as ``None`` when no GPU telemetry source is available (the
honest value); they are never fabricated.
"""

from __future__ import annotations

from collections import deque

import numpy as np
import psutil

from aimlab.contracts import LatencyStats, ResourceUsage
from aimlab.metrics.gpu import NvmlSampler


class LatencyCollector:
    def __init__(self, window: int = 600) -> None:
        self._samples: deque[float] = deque(maxlen=window)

    def add(self, ms: float) -> None:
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
            min=float(arr.min()),
            max=float(arr.max()),
            count=int(arr.size),
        )


class RateCounter:
    def __init__(self, window_s: float = 1.0) -> None:
        self.window_s = window_s
        self._times: deque[float] = deque()

    def tick(self, t: float) -> None:
        self._times.append(t)
        while self._times and self._times[0] < t - self.window_s:
            self._times.popleft()

    def rate(self) -> float:
        if len(self._times) < 2:
            return 0.0
        span = self._times[-1] - self._times[0]
        return (len(self._times) - 1) / span if span > 0 else 0.0


class ResourceSampler:
    def __init__(self, gpu_sampler: NvmlSampler | None = None) -> None:
        self._proc = psutil.Process()
        self._gpu = gpu_sampler if gpu_sampler is not None else NvmlSampler()
        psutil.cpu_percent(interval=None)  # prime the counter

    def sample(self) -> ResourceUsage:
        cpu = psutil.cpu_percent(interval=None)
        ram_mb = self._proc.memory_info().rss / (1024 * 1024)
        gpu, vram = self._gpu.sample()
        return ResourceUsage(cpu_percent=cpu, ram_mb=ram_mb, gpu_percent=gpu, vram_mb=vram)
