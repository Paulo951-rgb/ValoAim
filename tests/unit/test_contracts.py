import numpy as np
import pytest

from aimlab.contracts import (
    Detection,
    Frame,
    TargetState,
    TargetMode,
    Track,
    TrackState,
)
from aimlab.errors import ContractError


def test_frame_geometry():
    img = np.zeros((720, 1280, 3), dtype=np.uint8)
    f = Frame(t_capture=1.0, image=img)
    assert f.height == 720 and f.width == 1280


def test_frame_rejects_empty():
    with pytest.raises(ContractError):
        Frame(t_capture=1.0, image=np.zeros((0, 0, 3), dtype=np.uint8))


def test_frame_rejects_non_array():
    with pytest.raises(ContractError):
        Frame(t_capture=1.0, image="not an image")  # type: ignore[arg-type]


def test_frame_optional_dt_must_be_positive():
    img = np.zeros((10, 10, 3), dtype=np.uint8)
    assert Frame(t_capture=1.0, image=img).dt is None
    assert Frame(t_capture=1.0, image=img, dt=1.0 / 120.0).dt == pytest.approx(1.0 / 120.0)
    with pytest.raises(ContractError):
        Frame(t_capture=1.0, image=img, dt=0.0)
    with pytest.raises(ContractError):
        Frame(t_capture=1.0, image=img, dt=-0.1)


def test_detection_center_and_xyxy():
    d = Detection(x=10, y=20, w=100, h=50, conf=0.9, temp_id=1, t_capture=0.0)
    assert d.cx == pytest.approx(60.0)
    assert d.cy == pytest.approx(45.0)
    assert d.as_xyxy() == pytest.approx((10, 20, 110, 70))
    assert d.area == pytest.approx(5000.0)


def test_detection_rejects_bad_box_and_conf():
    with pytest.raises(ContractError):
        Detection(x=0, y=0, w=0, h=10, conf=0.5, temp_id=1, t_capture=0.0)
    with pytest.raises(ContractError):
        Detection(x=0, y=0, w=10, h=10, conf=1.5, temp_id=1, t_capture=0.0)


def test_track_head_consistency():
    with pytest.raises(ContractError):
        Track(track_id=1, x=0, y=0, w=10, h=10, conf=0.5, state=TrackState.CONFIRMED,
              t_capture=0.0, head_x=5.0, head_y=None)


def test_target_state_valid_requires_track():
    with pytest.raises(ContractError):
        TargetState(mode=TargetMode.AUTO, t_capture=0.0, valid=True)
    ts = TargetState(mode=TargetMode.AUTO, t_capture=0.0, track_id=3, head_x=1.0, head_y=2.0,
                     conf=0.8, valid=True)
    assert ts.valid and ts.track_id == 3
