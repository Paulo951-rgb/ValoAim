from __future__ import annotations

import pytest

from dataclasses import replace

from valoaim.assist.controller import AssistConfig, AssistController
from valoaim.contracts import AssistStatus, HeadEstimate, HeadMethod, Point, TargetState
from valoaim.game.protocol import GameCamera, GameTraining

CAMERA = GameCamera(width=1920, height=1080, fov_h_deg=103.0, fov_v_deg=70.0, crosshair=Point(960.0, 540.0))


def target(head=(1060.0, 490.0), conf=0.9, valid=True, distance=10.0, is_bot=None):
    return TargetState(
        valid=valid, t_capture=0.0, track_id=1,
        head=HeadEstimate(head[0], head[1], conf, HeadMethod.NATIVE, True),
        distance_px=((head[0] - 960) ** 2 + (head[1] - 540) ** 2) ** 0.5,
        distance_m=distance, reason="selected", class_name="yoru", native_actor_id=101,
        is_bot=is_bot,
    )


def controller(**kwargs):
    base = dict(enabled=True, gain=0.55, deadzone_px=1.0, max_step_deg=1.5,
                max_speed_deg_s=1000.0, smoothing_tau_s=0.05, activation_radius_px=300.0)
    base.update(kwargs)
    return AssistController(AssistConfig(**base))


def update(ctrl, tgt=None, t=0.0, dt=0.01, enabled=None, training=None, connected=True,
           camera=CAMERA, frame_size=None):
    return ctrl.update(
        target=tgt if tgt is not None else target(),
        crosshair=Point(960.0, 540.0), camera=camera,
        training=training if training is not None else GameTraining(active=True, authorized=True),
        game_connected=connected, t_capture=t, dt=dt, enabled=enabled,
        frame_size=frame_size,
    )


def test_disabled_produces_no_request():
    decision = update(controller(), enabled=False)
    assert decision.status is AssistStatus.DISABLED
    assert decision.request is None


def test_no_game_produces_no_request():
    decision = update(controller(), connected=False)
    assert decision.status is AssistStatus.NO_GAME
    assert decision.request is None


def test_training_required():
    decision = update(controller(), training=GameTraining(active=False, authorized=False))
    assert decision.status is AssistStatus.NOT_TRAINING
    assert decision.request is None
    decision = update(controller(), training=GameTraining(active=True, authorized=False))
    assert decision.status is AssistStatus.NOT_TRAINING


def test_invalid_target_produces_no_request():
    decision = update(controller(), tgt=TargetState(valid=False, t_capture=0.0, reason="target_lost"))
    assert decision.status is AssistStatus.TARGET_INVALID
    assert decision.request is None


def test_missing_native_actor_id_produces_no_request():
    decision = update(controller(), tgt=replace(target(), native_actor_id=None))
    assert decision.status is AssistStatus.TARGET_INVALID
    assert decision.reason == "native_actor_id_missing"
    assert decision.request is None


def test_invisible_target_produces_no_request():
    decision = update(controller(), tgt=replace(target(), visible=False))
    assert decision.status is AssistStatus.TARGET_INVALID
    assert decision.reason == "not_visible"
    assert decision.request is None


def test_out_of_radius_produces_no_request():
    decision = update(controller(activation_radius_px=50.0))
    assert decision.status is AssistStatus.OUT_OF_RADIUS
    assert decision.request is None


def test_deadzone_produces_no_request():
    decision = update(controller(), tgt=target(head=(960.4, 540.2)))
    assert decision.status is AssistStatus.DEADZONE
    assert decision.request is None


def test_active_request_has_correct_signs_and_bounds():
    decision = update(controller(max_step_deg=0.5))
    assert decision.status is AssistStatus.ACTIVE
    assert decision.request is not None
    assert 0 < decision.request.dx_deg <= 0.5
    assert 0 < decision.request.dy_deg <= 0.5
    assert decision.request.target_id == 101


def test_correction_is_bounded_for_huge_offset():
    decision = update(controller(max_step_deg=0.25, activation_radius_px=2000.0), tgt=target(head=(1800.0, 900.0)))
    assert decision.request is not None
    assert abs(decision.request.dx_deg) <= 0.25
    assert abs(decision.request.dy_deg) <= 0.25


def test_progressive_convergence_without_overshoot():
    ctrl = controller(max_step_deg=10.0)
    desired_dx = (100.0 * (103.0 / 1920.0)) * 0.55
    values = []
    for i in range(12):
        decision = update(ctrl, t=i * 0.02, dt=0.02)
        assert decision.request is not None
        values.append(decision.request.dx_deg)
    assert values[0] < values[-1]
    assert max(values) <= desired_dx + 1e-6
    assert all(v > 0 for v in values)


def test_larger_dt_moves_faster():
    ctrl = controller()
    small = update(ctrl, t=0.0, dt=0.005).request.dx_deg
    ctrl.reset()
    large = update(ctrl, t=0.0, dt=0.05).request.dx_deg
    assert large > small


def test_loss_of_target_resets_progress():
    ctrl = controller()
    first = update(ctrl, t=0.0, dt=0.01).request.dx_deg
    for i in range(5):
        update(ctrl, t=0.02 + i * 0.02, dt=0.02)
    invalid = update(ctrl, tgt=TargetState(valid=False, t_capture=0.0, reason="target_lost"), t=0.15)
    assert invalid.status is AssistStatus.TARGET_INVALID
    after = update(ctrl, t=0.16, dt=0.01).request.dx_deg
    assert abs(after - first) < 0.05 * first


def test_request_counter_only_counts_active_requests():
    ctrl = controller()
    assert ctrl.corrections_requested == 0
    update(ctrl, enabled=False)
    assert ctrl.corrections_requested == 0
    update(ctrl)
    assert ctrl.corrections_requested == 1


def test_native_target_without_distance_is_invalid():
    decision = update(controller(), tgt=replace(target(), distance_m=None))
    assert decision.status is AssistStatus.TARGET_INVALID
    assert decision.reason == "distance_unknown"


def test_frame_size_scales_degrees_per_pixel():
    ctrl = controller(gain=1.0, max_step_deg=10.0, max_speed_deg_s=1000.0)
    decision = update(ctrl, frame_size=(960, 540))
    assert decision.request is not None
    assert decision.request.dx_deg == pytest.approx(100.0 * (103.0 / 960.0) * 0.18, rel=0.05)


def test_non_bot_target_is_invalid():
    decision = update(controller(), tgt=target(is_bot=False))
    assert decision.status is AssistStatus.TARGET_INVALID
    assert decision.reason == "not_bot"
