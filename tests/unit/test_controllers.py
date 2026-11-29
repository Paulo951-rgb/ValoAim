import math

import pytest

from aimlab.contracts import ControllerKind
from aimlab.math.controllers import (
    ControllerParams,
    PIDController,
    PController,
    InterpolationController,
    CurveController,
    make_controller,
)

FREE = ControllerParams(max_step_px=1e9, max_speed_px_s=1e12, deadzone_px=0.0)


def test_p_controller_gain():
    c = PController(ControllerParams(kp=0.5, max_step_px=1e9, max_speed_px_s=1e12, deadzone_px=0.0))
    sx, sy = c.step(100.0, -40.0, dt=0.01)
    assert sx == pytest.approx(50.0)
    assert sy == pytest.approx(-20.0)


def test_deadzone_zeroes_step():
    c = PController(ControllerParams(kp=1.0, deadzone_px=2.0, max_step_px=1e9, max_speed_px_s=1e12))
    assert c.step(1.0, 1.0, dt=0.01) == (0.0, 0.0)


def test_magnitude_clamp():
    c = PController(ControllerParams(kp=2.0, max_step_px=60.0, max_speed_px_s=1e12, deadzone_px=0.0))
    sx, sy = c.step(100.0, 0.0, dt=0.01)
    assert math.hypot(sx, sy) == pytest.approx(60.0)


def test_slew_rate_limits_change():
    c = PController(ControllerParams(kp=0.5, max_step_px=1e9, max_speed_px_s=100.0, deadzone_px=0.0))
    sx, _ = c.step(100.0, 0.0, dt=0.01)  # max_delta = 1 px
    assert sx == pytest.approx(1.0)
    sx2, _ = c.step(100.0, 0.0, dt=0.01)  # +1 px again
    assert sx2 == pytest.approx(2.0)


def test_pid_integral_windup_clamped():
    p = ControllerParams(kp=0.0, ki=1.0, kd=0.0, integral_clamp=5.0, deadzone_px=0.0,
                         max_step_px=1e9, max_speed_px_s=1e12)
    c = PIDController(p)
    for _ in range(100):
        sx, _ = c.step(100.0, 0.0, dt=0.1)
    # integral clamped to 5 -> step = ki * 5 = 5
    assert sx == pytest.approx(5.0)


def test_pid_derivative_opposes_change():
    p = ControllerParams(kp=0.0, ki=0.0, kd=1.0, deadzone_px=0.0, max_step_px=1e9, max_speed_px_s=1e12)
    c = PIDController(p)
    c.step(10.0, 0.0, dt=0.1)  # prev error 10
    sx, _ = c.step(20.0, 0.0, dt=0.1)  # derivative (20-10)/0.1 = 100
    assert sx == pytest.approx(100.0)


def test_interpolation_alpha():
    c = InterpolationController(ControllerParams(kp=10.0, deadzone_px=0.0, max_step_px=1e9, max_speed_px_s=1e12))
    sx, _ = c.step(100.0, 0.0, dt=0.1)
    assert sx == pytest.approx(100.0 * (1 - math.exp(-1.0)))


def test_curve_easing_increases_progress():
    from dataclasses import replace

    base = ControllerParams(kp=10.0, deadzone_px=0.0, max_step_px=1e9, max_speed_px_s=1e12)
    linear = CurveController(replace(base, curve="linear"))
    eased = CurveController(replace(base, curve="ease_out_quad"))
    sl, _ = linear.step(100.0, 0.0, dt=0.1)
    se, _ = eased.step(100.0, 0.0, dt=0.1)
    assert se > sl > 0


def test_make_controller_all_kinds():
    for k in ControllerKind:
        c = make_controller(k, FREE)
        assert c.kind == k


def test_make_controller_unknown():
    with pytest.raises(ValueError):
        make_controller("nope", FREE)


def test_time_based_p_is_frame_rate_independent():
    def remaining(fps: float) -> float:
        c = PController(ControllerParams(
            kp=0.35, deadzone_px=0.0, max_step_px=1e9, max_speed_px_s=1e12,
            time_based=True, reference_fps=120.0,
        ))
        error = 100.0
        steps = int(round(fps))
        for _ in range(steps):
            step, _ = c.step(error, 0.0, dt=1.0 / fps)
            error -= step
        return error

    assert remaining(60.0) == pytest.approx(remaining(144.0), rel=1e-6)


def test_time_based_default_is_off_for_backward_compatibility():
    c = PController(ControllerParams(kp=0.5, deadzone_px=0.0, max_step_px=1e9, max_speed_px_s=1e12))
    sx, _ = c.step(100.0, 0.0, dt=0.01)
    assert sx == pytest.approx(50.0)
