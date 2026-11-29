from __future__ import annotations

import json

from valoaim.contracts import RunState
from valoaim.metrics.collector import LatencyWindow, MetricsCollector, RateCounter


def test_latency_percentiles():
    window = LatencyWindow()
    for value in range(1, 101):
        window.add(float(value))
    stats = window.stats()
    assert stats is not None
    assert stats.count == 100
    assert stats.minimum == 1.0
    assert stats.maximum == 100.0
    assert 49 <= stats.p50 <= 51
    assert 94 <= stats.p95 <= 96
    assert 98 <= stats.p99 <= 100


def test_latency_ignores_invalid_samples():
    window = LatencyWindow()
    window.add(-1.0)
    window.add(float("nan"))
    window.add(5.0)
    stats = window.stats()
    assert stats is not None
    assert stats.count == 1


def test_rate_counter():
    counter = RateCounter(window_s=10.0)
    for i in range(11):
        counter.tick(i * 0.1)
    assert 9.5 <= counter.rate() <= 10.5


def test_collector_snapshot_and_export(tmp_path):
    collector = MetricsCollector()
    for i in range(10):
        collector.record_frame(
            t_capture=0.0,
            detect_ms=10.0 + i,
            track_ms=1.0,
            head_ms=0.2,
            analysis_ms=0.1,
            total_ms=12.0,
            n_detections=2,
            n_tracks=2,
            t_now=0.1,
        )
    snapshot = collector.snapshot(
        run_state=RunState.RUNNING,
        analysis=None,
        model=None,
        source=None,
    )
    assert snapshot.n_detections == 2
    assert snapshot.n_tracks == 2
    assert snapshot.latency_detect_ms is not None
    assert snapshot.latency_head_ms is not None
    assert snapshot.latency_analysis_ms is not None
    assert snapshot.resources.ram_mb > 0
    path = collector.export_json(tmp_path / "m.json")
    payload = json.loads(path.read_text())
    assert payload["session"]["frames"] == 10
    assert payload["session"]["started_at_utc"].endswith("+00:00")
    assert payload["latency_ms"]["detect"]["count"] == 10
    assert payload["latency_ms"]["head"]["count"] == 10
    assert payload["latency_ms"]["analysis"]["count"] == 10
    csv_path = collector.export_csv(tmp_path / "m.csv")
    assert csv_path.read_text().startswith("started_at,")
    assert "corrections" not in payload["session"]
    assert "shots_fired" not in payload["session"]
