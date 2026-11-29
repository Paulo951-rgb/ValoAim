from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace

from valoaim.app.controller import ApplicationController
from valoaim.contracts import RunState, SourceInfo
from valoaim.errors import CaptureError
from valoaim.settings import Settings, SettingsStore


def settings(tmp_path: Path, **kwargs) -> Settings:
    base = dict(
        capture_source="synthetic",
        model_path="",
        analysis_fps=120,
    )
    base.update(kwargs)
    return Settings(**base)


def wait_until(predicate, timeout=3.0):
    deadline = time.perf_counter() + timeout
    while time.perf_counter() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def test_synthetic_pipeline_runs_and_stops(tmp_path):
    controller = ApplicationController(
        settings(tmp_path), max_frames=60, scenario="static"
    )
    try:
        assert controller.start()
        assert wait_until(lambda: controller.frames_processed >= 20)
        snapshot = controller.snapshot()
        assert snapshot.run_state is RunState.RUNNING
        assert snapshot.n_detections >= 2
        assert snapshot.n_tracks >= 2
        assert snapshot.latency_total_ms is not None
        assert snapshot.latency_head_ms is not None
        assert snapshot.latency_analysis_ms is not None
        assert snapshot.detect_fps > 0
        assert snapshot.model is not None and snapshot.model.backend == "synthetic_demo"
        assert snapshot.source is not None and snapshot.source.kind == "synthetic"
        assert controller.errors == []
    finally:
        controller.stop()
    assert controller.state is RunState.IDLE
    assert controller.frames_processed >= 20


def test_analysis_reports_distance_and_stability(tmp_path):
    controller = ApplicationController(
        settings(tmp_path), max_frames=200, scenario="static"
    )
    try:
        assert controller.start()
        assert wait_until(
            lambda: controller.snapshot().analysis is not None
            and controller.snapshot().analysis.valid,
            timeout=4.0,
        )
        analysis = controller.snapshot().analysis
        assert analysis is not None
        assert analysis.valid
        assert analysis.distance_px is not None
        assert analysis.stability is not None
        assert 0.0 <= analysis.stability <= 1.0
        assert analysis.head is not None
        assert analysis.head.method.value == "anatomical"
    finally:
        controller.stop()


def test_missing_model_without_fallback_fails_explicitly(tmp_path):
    controller = ApplicationController(
        settings(tmp_path, model_path=str(tmp_path / "missing.onnx")),
        max_frames=10,
        allow_synthetic_fallback=False,
    )
    assert not controller.start()
    assert controller.state is RunState.ERROR
    assert "model" in controller.last_error.lower()
    controller.stop()


def test_capture_runtime_error_sets_error_without_crashing(tmp_path, monkeypatch):
    import valoaim.app.controller as controller_module

    class FailingSource:
        info = SourceInfo("screen", "failing", 640, 360, 60.0, True, "gdi", "test")

        def open(self):
            return self.info

        def read(self):
            raise CaptureError("simulated capture failure")

        def close(self):
            pass

    monkeypatch.setattr(controller_module, "build_source", lambda *args, **kwargs: FailingSource())
    controller = ApplicationController(settings(tmp_path), allow_synthetic_fallback=True)
    try:
        assert controller.start()
        assert wait_until(lambda: controller.state is RunState.ERROR)
        assert "capture" in controller.last_error.lower()
        assert controller.latest_snapshot is not None
    finally:
        controller.stop()
    assert controller.state is RunState.IDLE


def test_component_report_has_no_game_check(tmp_path):
    controller = ApplicationController(settings(tmp_path), allow_synthetic_fallback=True)
    names = [item["name"] for item in controller.component_report()]
    assert names == ["Capture", "Model", "Provider", "Interface"]
    assert "Game" not in names


def test_settings_persist_between_instances(tmp_path):
    path = tmp_path / "settings.json"
    store = SettingsStore(path)
    custom = settings(
        tmp_path,
        confidence_threshold=0.66,
        analysis_fps=90,
        crosshair_offset_x=12.0,
        onnx_provider="cpu",
    )
    store.save(custom)
    loaded = SettingsStore(path).load()
    assert loaded.confidence_threshold == 0.66
    assert loaded.analysis_fps == 90
    assert loaded.crosshair_offset_x == 12.0
    assert loaded.onnx_provider == "cpu"


def test_export_stats(tmp_path):
    controller = ApplicationController(settings(tmp_path), max_frames=20, scenario="static")
    try:
        assert controller.start()
        assert wait_until(lambda: controller.frames_processed >= 5)
    finally:
        controller.stop()
    target = tmp_path / "stats.json"
    assert controller.export_stats(target) == target
    payload = json.loads(target.read_text())
    assert payload["session"]["frames"] >= 5


def test_stop_during_start_does_not_leave_running(tmp_path, monkeypatch):
    import valoaim.app.controller as controller_module

    started = threading.Event()
    release = threading.Event()

    class SlowEngine:
        def load(self):
            started.set()
            release.wait(2.0)
            return SimpleNamespace(
                path="slow", backend="cpu", device="cpu", class_names=("yoru",)
            )

        def close(self):
            return None

        def set_confidence(self, value):
            return None

    monkeypatch.setattr(controller_module, "build_engine", lambda *a, **k: SlowEngine())
    controller = ApplicationController(settings(tmp_path), max_frames=10)
    thread = threading.Thread(target=controller.start, daemon=True)
    thread.start()
    assert started.wait(2.0)
    controller.stop()
    release.set()
    thread.join(timeout=2.0)
    assert not thread.is_alive()
    assert controller.state is RunState.IDLE
    assert not controller.running
