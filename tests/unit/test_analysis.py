import pytest

from aimlab.math.analysis import simulate_step_response
from aimlab.math.controllers import (
    ControllerParams,
    PIDController,
    PController,
)


def test_p_controller_converges_without_overshoot():
    p = ControllerParams(kp=0.5, deadzone_px=0.0, max_step_px=1e9, max_speed_px_s=1e12)
    m = simulate_step_response(PController(p), initial_error_px=100.0, dt=0.01, max_ticks=400)
    assert m.converged is True
    assert m.overshoot_px == pytest.approx(0.0, abs=1e-6)
    assert m.final_error_px < 1.0
    assert m.settle_time_s is not None and m.settle_time_s > 0


def test_pid_overshoots_with_integral():
    p = ControllerParams(kp=0.4, ki=8.0, kd=0.0, integral_clamp=50.0, deadzone_px=0.0,
                         max_step_px=1e9, max_speed_px_s=1e12)
    m = simulate_step_response(PIDController(p), initial_error_px=100.0, dt=0.01, max_ticks=800)
    assert m.overshoot_px > 0.0


def test_zero_error_is_already_converged():
    p = ControllerParams(kp=0.5, deadzone_px=0.0, max_step_px=1e9, max_speed_px_s=1e12)
    m = simulate_step_response(PController(p), initial_error_px=0.0, dt=0.01)
    assert m.final_error_px == 0.0
    assert m.converged is True
