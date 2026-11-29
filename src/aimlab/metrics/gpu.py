"""Optional GPU telemetry (NVIDIA NVML).

No value is fabricated. When NVML is absent, the GPU is AMD/Intel, or the driver
refuses access, both fields stay ``None`` and the UI says "no telemetry". The sampler
is cached to avoid querying the driver on every metrics tick.
"""

from __future__ import annotations

import time
from typing import Any


class NvmlSampler:
    def __init__(self, module: Any | None = None) -> None:
        self._nvml = module
        self._handle = None
        self._last_t = 0.0
        self._last: tuple[float | None, float | None] = (None, None)
        if module is None:
            try:
                import pynvml  # type: ignore
            except ImportError:
                self._nvml = None
            else:
                self._nvml = pynvml
        if self._nvml is not None:
            try:
                self._nvml.nvmlInit()
                self._handle = self._nvml.nvmlDeviceGetHandleByIndex(0)
            except Exception:
                self._nvml = None
                self._handle = None

    @property
    def available(self) -> bool:
        return self._nvml is not None and self._handle is not None

    def sample(self, min_interval_s: float = 1.0) -> tuple[float | None, float | None]:
        if not self.available:
            return None, None
        now = time.monotonic()
        if now - self._last_t < min_interval_s:
            return self._last
        self._last_t = now
        try:
            util = self._nvml.nvmlDeviceGetUtilizationRates(self._handle)
            mem = self._nvml.nvmlDeviceGetMemoryInfo(self._handle)
            self._last = (float(util.gpu), float(mem.used) / (1024 * 1024))
        except Exception:
            self._last = (None, None)
        return self._last

    def close(self) -> None:
        if self._nvml is not None:
            try:
                self._nvml.nvmlShutdown()
            except Exception:
                pass
        self._nvml = None
        self._handle = None
