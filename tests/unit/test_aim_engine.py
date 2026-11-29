import math

import pytest

from aimlab.math.aim_engine import (
    AimEngine,
    AimParams,
    compute_error,
    deg_per_px,
    pixels_to_counts,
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
