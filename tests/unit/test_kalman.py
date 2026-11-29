import pytest

from aimlab.geometry import iou, iou_matrix, xyxy_to_xywh, xywh_to_xyxy
from aimlab.tracking.kalman import KalmanBoxFilter


def test_geometry_helpers():
    assert xywh_to_xyxy(10, 20, 30, 40) == (10, 20, 40, 60)
    assert xyxy_to_xywh(10, 20, 40, 60) == (10, 20, 30, 40)
    assert iou((0, 0, 10, 10), (0, 0, 10, 10)) == pytest.approx(1.0)
    assert iou((0, 0, 10, 10), (100, 100, 110, 110)) == 0.0
    m = iou_matrix([(0, 0, 10, 10)], [(0, 0, 10, 10), (5, 5, 15, 15)])
    assert m.shape == (1, 2)
    assert m[0, 0] == pytest.approx(1.0)


def test_kalman_init_state_matches_box():
    kf = KalmanBoxFilter((10, 20, 40, 80))
    x, y, w, h = kf.state_xywh()
    assert (x, y, w, h) == pytest.approx((10, 20, 40, 80))


def test_kalman_update_same_box_is_stable():
    kf = KalmanBoxFilter((10, 20, 40, 80))
    for _ in range(10):
        kf.update((10, 20, 40, 80))
    x, y, w, h = kf.state_xywh()
    assert x == pytest.approx(10, abs=1.0)
    assert y == pytest.approx(20, abs=1.0)
    assert w == pytest.approx(40, abs=1.5)
    assert h == pytest.approx(80, abs=1.5)


def test_kalman_rescale_matches_resolution_change():
    kf = KalmanBoxFilter((10, 20, 40, 80))
    kf.rescale(0.5, 0.25)
    x, y, w, h = kf.state_xywh()
    assert (x, y, w, h) == pytest.approx((10, 5, 10, 20))
    assert kf.cov.shape == (8, 8)


def test_kalman_learns_velocity_and_extrapolates():
    kf = KalmanBoxFilter((10, 20, 40, 80))
    x = 10.0
    for _ in range(25):
        x += 5.0
        kf.predict(1.0)  # real loop predicts every frame before updating
        kf.update((x, 20, 40, 80))
    before = kf.state_xywh()[0]
    kf.predict(1.0)
    after = kf.state_xywh()[0]
    assert after - before == pytest.approx(5.0, abs=1.5)
