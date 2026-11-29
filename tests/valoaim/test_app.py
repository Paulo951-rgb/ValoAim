from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from valoaim.app.controller import ApplicationController
from valoaim.contracts import RunState, ConnectionState, SourceInfo
from valoaim.errors import CaptureError
from valoaim.game import SimulatedActor, SimulatedGame, SimulatorServer
from valoaim.settings import Settings, SettingsStore


@pytest.fixture(autouse=True)
def _isolate_model_search(tmp_path, monkeypatch):
    import valoaim.detection.factory as factory

    monkeypatch.setattr(factory, "model_search_dirs", lambda extra=None: [tmp_path])


def settings(tmp_path: Path, **kwargs) -> Settings:
    base = dict(
        capture_source="synthetic",
        model_path="",
        analysis_fps=120,
        game_endpoint="",
        assist_enabled=False,
        auto_fire_enabled=False,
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
    controller = ApplicationController(settings(tmp_path), max_frames=60, scenario="static")
    try:
        assert controller.start()
        assert wait_until(lambda: controller.frames_processed >= 20)
        snapshot = controller.snapshot()
        assert snapshot.run_state is RunState.RUNNING
        assert snapshot.n_detections >= 2
        assert snapshot.n_tracks >= 2
        assert snapshot.latency_total_ms is not None
        assert snapshot.detect_fps > 0
        assert snapshot.model is not None and snapshot.model.backend == "synthetic_demo"
        assert controller.errors == []
    finally:
        controller.stop()
    assert controller.state is RunState.IDLE
    assert controller.frames_processed >= 20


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


def test_capture_runtime_error_sets_error(tmp_path, monkeypatch):
    import valoaim.app.controller as controller_module

    class FailingSource:
        info = SourceInfo("failing", 640, 360, 60.0, True, "test")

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
    finally:
        controller.stop()


def test_invalid_game_client_fails_start_cleanly(tmp_path, monkeypatch):
    from valoaim.errors import GameProtocolError

    controller = ApplicationController(settings(tmp_path), max_frames=10)
    monkeypatch.setattr(
        controller,
        "_make_game_client",
        lambda: (_ for _ in ()).throw(GameProtocolError("bad endpoint")),
    )
    assert not controller.start()
    assert controller.state is RunState.ERROR
    assert "game" in controller.last_error.lower()
    controller.stop()


def test_game_disconnect_invalidates_native_state(tmp_path):
    game = SimulatedGame(width=1280, height=720)
    game.actors = [
        SimulatedActor(101, "yoru", "red", True, True, True, True, 323.0, 472.0, w=46, h=104),
        SimulatedActor(102, "jett", "blue", False, True, True, True, 843.0, 352.0, w=46, h=104),
    ]
    server = SimulatorServer(game=game).start()
    controller = ApplicationController(
        settings(tmp_path, game_endpoint=server.url), max_frames=1000, scenario="static"
    )
    try:
        assert controller.start()
        assert wait_until(lambda: controller.latest_snapshot is not None
                          and controller.latest_snapshot.connection is ConnectionState.TRAINING_READY)
        assert controller.snapshot().native_actors == 2
        server.stop()
        assert wait_until(lambda: controller.snapshot().connection is ConnectionState.ERROR, timeout=3.0)
        snapshot = controller.snapshot()
        assert snapshot.native_actors == 0
        assert not snapshot.training_active
        # Any remaining target is CV-only, never the stale native actor.
        assert snapshot.target is None or snapshot.target.native_actor_id is None
    finally:
        controller.stop()
        try:
            server.stop()
        except Exception:
            pass


def test_training_fire_sends_shots_through_game(tmp_path):
    game = SimulatedGame(width=1280, height=720)
    game.actors = [
        SimulatedActor(101, "yoru", "red", True, True, True, True, 323.0, 472.0, w=46, h=104, distance_m=10.0),
        SimulatedActor(102, "jett", "blue", False, True, True, True, 843.0, 352.0, w=46, h=104, distance_m=10.0),
    ]
    server = SimulatorServer(game=game).start()
    controller = ApplicationController(
        settings(tmp_path, game_endpoint=server.url, auto_fire_enabled=True, fire_interval_ms=100, activation_radius_px=700),
        max_frames=1000, scenario="static",
    )
    try:
        assert controller.start()
        assert wait_until(lambda: controller.snapshot().session.shots_fired >= 2, timeout=3.0)
        assert game.fire_shots >= 2
        assert controller.snapshot().session.shots_fired == game.fire_shots
    finally:
        controller.stop()
        server.stop()


def test_no_fire_when_training_not_authorized(tmp_path):
    game = SimulatedGame(width=1280, height=720)
    game.actors = [
        SimulatedActor(101, "yoru", "red", True, True, True, True, 323.0, 472.0, w=46, h=104, distance_m=10.0),
    ]
    game.set_training(True, False)
    server = SimulatorServer(game=game).start()
    controller = ApplicationController(
        settings(tmp_path, game_endpoint=server.url, auto_fire_enabled=True),
        max_frames=1000, scenario="static",
    )
    try:
        assert controller.start()
        time.sleep(0.8)
        assert controller.snapshot().session.shots_fired == 0
        assert game.fire_shots == 0
    finally:
        controller.stop()
        server.stop()


def test_settings_persist_between_instances(tmp_path):
    path = tmp_path / "settings.json"
    store = SettingsStore(path)
    custom = settings(tmp_path, confidence_threshold=0.66, assist_enabled=True, analysis_fps=90)
    store.save(custom)
    loaded = SettingsStore(path).load()
    assert loaded.confidence_threshold == 0.66
    assert loaded.assist_enabled
    assert loaded.analysis_fps == 90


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
