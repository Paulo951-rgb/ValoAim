from __future__ import annotations

import math
import threading

import numpy as np
import pytest

from aimlab.config.schema import AppConfig, DetectionConfig
from aimlab.control.unreal import UnrealAimSink
from aimlab.contracts import AimCommand, Frame
from aimlab.detection.unreal_native import UnrealNativeDetector
from aimlab.errors import ControlError, UnrealProtocolError
from aimlab.harness.unreal_sim import make_unreal_server
from aimlab.pipeline import build_pipeline
from aimlab.unreal.client import UnrealLink
from aimlab.unreal.protocol import UnrealActor, UnrealCamera, UnrealSnapshot
from aimlab.unreal.source import UnrealFrameSource


def _server(token: str = "secret"):
    server, state = make_unreal_server(token=token)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, state, thread, f"http://127.0.0.1:{server.server_port}"


def _stop(server, thread):
    server.shutdown()
    server.server_close()
    thread.join(timeout=2)


def test_protocol_rejects_invalid_actor():
    raw = {
        "seq": 1, "game_time": 0.0,
        "camera": {"width": 1920, "height": 1080, "fov_h_deg": 103.0},
        "actors": [{
            "actor_id": 1, "class_name": "bot", "team": "red", "is_enemy": True,
            "is_bot": True, "alive": True, "visible": True,
            "screen_box": [0, 0, 0, 10], "head_screen": [1, 2],
        }],
    }
    with pytest.raises(UnrealProtocolError):
        UnrealSnapshot.from_dict(raw)


def test_link_requires_loopback_and_token():
    with pytest.raises(UnrealProtocolError, match="loopback"):
        UnrealLink("http://192.168.1.2:7777")
    server, state, thread, url = _server("secret")
    try:
        with pytest.raises(Exception):
            UnrealLink(url, auth_token="wrong").connect()
        link = UnrealLink(url, auth_token="secret")
        hello = link.connect()
        assert hello.training_authorized is True
        assert link.state().camera.width == 1920
        link.close()
    finally:
        _stop(server, thread)


def test_native_detector_uses_exact_actor_and_hides_invisible():
    camera = UnrealCamera(100, 100, 90.0)
    snap = UnrealSnapshot(
        seq=1, game_time=0.0, camera=camera,
        actors=(
            UnrealActor(1, "enemy", "red", True, True, True, True, (10, 10, 20, 30), (20, 12)),
            UnrealActor(2, "enemy", "red", True, True, True, False, (40, 10, 20, 30), (50, 12)),
        ),
        training_mode=True, training_authorized=True,
    )
    cfg = AppConfig().unreal
    det = UnrealNativeDetector(cfg)
    frame = Frame(t_capture=1.0, image=__import__("numpy").zeros((100, 100, 3), dtype="uint8"),
                  native_state=snap)
    out = det.detect(frame)
    assert len(out) == 1
    assert out[0].native_head_x == 20
    assert out[0].is_enemy is True
    assert out[0].class_name == "enemy"


def test_unreal_sink_refuses_invalid_target_without_fake_success():
    server, state, thread, url = _server("secret")
    try:
        cfg = AppConfig().unreal
        cfg.endpoint = url
        cfg.auth_token = "secret"
        sink = UnrealAimSink(cfg)
        sink.link.connect()
        cmd = sink.apply(AimCommand(0, 0, 1.0, dx_deg=1.0, dy_deg=0.0, target_id=2))
        assert cmd.applied is False
        assert "enemy" in cmd.note
        with pytest.raises(ControlError):
            sink.apply(AimCommand(0, 0, 1.0))
        sink.close()
    finally:
        _stop(server, thread)


def test_closed_loop_pipeline_moves_native_target_toward_crosshair():
    server, state, thread, url = _server("secret")
    try:
        cfg = AppConfig()
        cfg.capture.source = "unreal"
        cfg.capture.stale_ms = 1000.0
        cfg.detection.backend = "unreal_native"
        cfg.control.backend = "unreal"
        cfg.target.require_enemy = True
        cfg.math.counts_per_degree = 0.0
        cfg.math.fov_h_deg = 103.0
        cfg.unreal.endpoint = url
        cfg.unreal.auth_token = "secret"
        source = UnrealFrameSource(cfg.unreal)
        pipe = build_pipeline(cfg, player_hold_fn=lambda: True)
        pipe.open()
        source.open()
        initial = math.hypot(state.actors[0].x - state.width / 2, state.actors[0].y - state.height / 2)
        commands = applied = 0
        last = None
        for _ in range(60):
            frame = source.read()
            assert frame is not None and frame.native_state is not None
            last = pipe.process_frame(frame)
            if last.command is not None:
                commands += 1
                applied += int(last.command.applied)
        final = math.hypot(state.actors[0].x - state.width / 2, state.actors[0].y - state.height / 2)
        assert commands > 0 and applied > 0
        assert final < initial
        assert last is not None and last.command is not None
        assert last.command.dx_deg is not None
        source.close()
        pipe.close()
    finally:
        _stop(server, thread)


def test_low_confidence_native_head_is_rejected_not_guessed():
    from aimlab.config.schema import HeadConfig
    from aimlab.contracts import Track, TrackState
    from aimlab.head.estimator import HeadEstimator

    cfg = HeadConfig(min_conf=0.5)
    detector = UnrealNativeDetector(DetectionConfig(backend="unreal_native"))
    snap = UnrealSnapshot(
        seq=1, game_time=0.0, camera=UnrealCamera(100, 100, 90.0),
        actors=(UnrealActor(1, "enemy", "red", True, True, True, True,
                            (10, 10, 20, 30), (20, 12), head_confidence=0.1),),
    )
    frame = Frame(t_capture=1.0, image=np.zeros((100, 100, 3), np.uint8),
                  native_state=snap)
    det = detector.detect(frame)[0]
    assert det.native_head_authoritative is True
    track = Track(track_id=1, x=det.x, y=det.y, w=det.w, h=det.h, conf=det.conf,
                  state=TrackState.CONFIRMED, t_capture=1.0,
                  native_head_x=det.native_head_x, native_head_y=det.native_head_y,
                  native_head_conf=det.native_head_conf,
                  native_head_authoritative=True)
    out = HeadEstimator(cfg).update(track)
    assert out.head_x is None and out.head_y is None
    assert out.head_conf == 0.0
