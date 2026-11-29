from __future__ import annotations

from aimlab.metrics.gpu import NvmlSampler


class _Util:
    gpu = 42


class _Mem:
    used = 2 * 1024 * 1024


class _FakeNvml:
    def __init__(self) -> None:
        self.shutdown = False

    def nvmlInit(self) -> None:
        pass

    def nvmlDeviceGetHandleByIndex(self, index):
        return "gpu0"

    def nvmlDeviceGetUtilizationRates(self, handle):
        return _Util()

    def nvmlDeviceGetMemoryInfo(self, handle):
        return _Mem()

    def nvmlShutdown(self) -> None:
        self.shutdown = True


def test_nvml_sampler_reports_real_values():
    module = _FakeNvml()
    sampler = NvmlSampler(module)
    gpu, vram = sampler.sample(min_interval_s=0)
    assert gpu == 42.0
    assert vram == 2.0
    sampler.close()
    assert module.shutdown is True


def test_nvml_sampler_without_telemetry_is_none():
    sampler = NvmlSampler(module=None)
    if sampler.available:
        return
    assert sampler.sample() == (None, None)
