import math

import pytest

from aimlab.math.aim_engine import (
    AimEngine,
    AimParams,
    compute_error,
    deg_per_px,
    pixels_to_counts,
    pixels_to_counts_axis,
    vertical_fov_deg,
)
from aimlab.math.controllers import ControllerParams, PController


def _engine(counts_per_degree: float) -> AimEngine:
    ctrl = PController(ControllerParams(kp=0.5, deadzone_px=0.0, max_step_px=1e9, max_speed_px_s=1e12))
    return AimEngine(AimParams(fov_h_deg=90.0, counts_per_degree=counts_per_degree), ctrl)


def test_compute_error():
    dx, dy, dist = compute_error(100, 100, 130, 140)
    assert dx == 30 and dy == 40
    assert dist == pytest.approx(50.0)


def test_deg_per_px():
    assert deg_per_px(90.0, 900) == pytest.approx(0.1)
    with pytest.raises(ValueError):
        deg_per_px(90.0, 0)


def test_pixels_to_counts_calibrated_and_not():
    assert pixels_to_counts(50.0, 900, 90.0, 10.0) == pytest.approx(50.0)
    assert pixels_to_counts(50.0, 900, 90.0, 0.0) is None


def test_engine_uncalibrated_has_no_counts():
    eng = _engine(counts_per_degree=0.0)
    r = eng.update(crosshair_x=100, crosshair_y=100, head_x=200, head_y=100,
                   frame_width=900, t_capture=1.0, dt=0.01)
    assert r.calibrated is False
    assert r.counts is None
    assert r.step_px[0] == pytest.approx(50.0)


def test_engine_calibrated_counts():
    eng = _engine(counts_per_degree=10.0)
    r = eng.update(crosshair_x=100, crosshair_y=100, head_x=200, head_y=100,
                   frame_width=900, t_capture=1.0, dt=0.01)
    assert r.calibrated is True
    # deg_per_px=0.1, counts_per_deg=10 -> 1 count/px; step 50px -> 50 counts
    assert r.counts == pytest.approx((50.0, 0.0))


def test_engine_stale_rejects_motion():
    eng = _engine(counts_per_degree=10.0)
    r = eng.update(crosshair_x=100, crosshair_y=100, head_x=200, head_y=100,
                   frame_width=900, t_capture=1.0, dt=0.01, stale=True)
    assert r.correction.stale is True
    assert r.step_px == (0.0, 0.0)
    assert r.counts is None
    assert r.correction.dist == pytest.approx(100.0)


def test_vertical_fov_derived_from_aspect_ratio():
    assert vertical_fov_deg(103.0, 1280, 720) == pytest.approx(70.53, abs=0.01)
    with pytest.raises(ValueError):
        vertical_fov_deg(103.0, 0, 720)


def test_pixels_to_counts_axis():
    assert pixels_to_counts_axis(100.0, 0.05, 30.0) == pytest.approx(150.0)
    assert pixels_to_counts_axis(100.0, 0.05, 0.0) is None


def test_vertical_counts_use_vertical_fov():
    ctrl = PController(ControllerParams(kp=1.0, deadzone_px=0.0, max_step_px=1e9, max_speed_px_s=1e12))
    eng = AimEngine(AimParams(fov_h_deg=103.0, counts_per_degree=30.0), ctrl)
    r = eng.update(crosshair_x=0, crosshair_y=0, head_x=0, head_y=100,
                   frame_width=1280, frame_height=720, t_capture=0.0, dt=0.01)
    expected = 100.0 * (vertical_fov_deg(103.0, 1280, 720) / 720.0) * 30.0
    assert r.counts is not None
    assert r.counts[0] == pytest.approx(0.0)
    assert r.counts[1] == pytest.approx(expected)
    # 16:9 vertical deg/px is ~21.7% larger than horizontal deg/px
    assert expected > 100.0 * (103.0 / 1280.0) * 30.0 * 1.2


def test_explicit_vertical_fov_overrides_aspect_ratio():
    ctrl = PController(ControllerParams(kp=1.0, deadzone_px=0.0, max_step_px=1e9, max_speed_px_s=1e12))
    eng = AimEngine(AimParams(fov_h_deg=103.0, fov_v_deg=70.0, counts_per_degree=30.0), ctrl)
    r = eng.update(crosshair_x=0, crosshair_y=0, head_x=0, head_y=100,
                   frame_width=1280, frame_height=720, t_capture=0.0, dt=0.01)
    assert r.counts is not None
    assert r.counts[1] == pytest.approx(100.0 * (70.0 / 720.0) * 30.0)


def test_prediction_leads_moving_head():
    ctrl = PController(ControllerParams(kp=0.5, deadzone_px=0.0, max_step_px=1e9, max_speed_px_s=1e12))
    eng = AimEngine(AimParams(fov_h_deg=90.0, counts_per_degree=10.0, prediction_ms=100.0), ctrl)
    r = eng.update(
        crosshair_x=100, crosshair_y=100, head_x=100, head_y=100,
        frame_width=900, t_capture=1.0, dt=0.01, head_vx=1000.0, head_vy=0.0,
    )
    assert r.correction.dx == pytest.approx(100.0)
    assert r.step_px[0] == pytest.approx(50.0)


def test_engine_exposes_degree_step_without_calibration():
    eng = _engine(counts_per_degree=0.0)
    result = eng.update(crosshair_x=0, crosshair_y=0, head_x=45, head_y=0,
                        frame_width=90, frame_height=90, t_capture=0.0, dt=0.01)
    assert result.counts is None
    assert result.step_deg is not None
    assert result.step_deg[0] == pytest.approx(45.0 * 0.5)
    assert result.step_deg[1] == 0.0
