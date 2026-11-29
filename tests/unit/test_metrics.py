import pytest

from aimlab.metrics.collector import LatencyCollector, RateCounter, ResourceSampler


def test_latency_percentiles():
    lc = LatencyCollector(window=1000)
    for v in range(1, 101):
        lc.add(float(v))
    s = lc.stats()
    assert s is not None
    assert s.count == 100
    assert s.min == 1.0 and s.max == 100.0
    assert s.p50 == pytest.approx(50.5, abs=1.0)
    assert s.p95 == pytest.approx(95.0, abs=1.5)


def test_latency_empty_is_none():
    assert LatencyCollector().stats() is None


def test_rate_counter():
    rc = RateCounter(window_s=1.0)
    for i in range(11):
        rc.tick(i * 0.1)
    assert rc.rate() == pytest.approx(10.0, abs=0.5)


def test_resource_sampler():
    r = ResourceSampler().sample()
    assert r.cpu_percent >= 0.0
    assert r.ram_mb > 0.0
    assert r.gpu_percent is None and r.vram_mb is None  # no GPU telemetry here
