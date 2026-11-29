import numpy as np
import pytest

from aimlab.contracts import Track, TrackState
from aimlab.head.estimator import (
    HeadEstimator,
    HeadParams,
    anatomical_head,
    pose_head,
)


def mk_track(tid=1, cx=100.0, cy=200.0, w=40.0, h=80.0, conf=0.9, hits=5):
    return Track(track_id=tid, x=cx - w / 2, y=cy - h / 2, w=w, h=h, conf=conf,
                 state=TrackState.CONFIRMED, t_capture=0.0, age=hits, hits=hits, misses=0)


def test_anatomical_head_position():
    t = mk_track(cx=100, cy=200, w=40, h=80)
    hx, hy = anatomical_head(t, 0.14)
    assert hx == pytest.approx(100.0)
    assert hy == pytest.approx(200 - 40 + 0.14 * 80)  # y + ratio*h


def test_pose_head_weighted_mean():
    kp = {
        "nose": (100.0, 50.0, 1.0),
        "left_eye": (90.0, 45.0, 1.0),
        "right_eye": (110.0, 45.0, 1.0),
    }
    x, y, c = pose_head(kp)
    assert x == pytest.approx(100.0)
    assert y == pytest.approx(46.6667, abs=1e-3)
    assert c == pytest.approx(1.0)


def test_pose_head_needs_two_points():
    assert pose_head({"nose": (1, 1, 1.0)}) is None
    assert pose_head({"nose": (1, 1, 0.0), "left_eye": (2, 2, 0.0)}) is None


def test_estimator_anatomical_sets_head():
    est = HeadEstimator(HeadParams(mode="anatomical", min_conf=0.3, smoothing_alpha=1.0))
    out = est.update(mk_track(conf=0.9))
    assert out.has_head
    assert out.head_conf == pytest.approx(0.9)


def test_estimator_rejects_low_confidence():
    est = HeadEstimator(HeadParams(mode="anatomical", min_conf=0.5, smoothing_alpha=1.0))
    out = est.update(mk_track(conf=0.2))
    assert not out.has_head
    assert out.head_conf == 0.0


def test_pose_mode_falls_back_to_anatomical():
    est = HeadEstimator(HeadParams(mode="pose", min_conf=0.3, smoothing_alpha=1.0))
    t = mk_track(conf=1.0)
    out = est.update(t, keypoints=None)
    assert out.has_head
    assert out.head_conf == pytest.approx(0.5)  # fallback factor


def test_smoothing_reduces_jitter():
    rng = np.random.default_rng(0)
    est = HeadEstimator(HeadParams(mode="anatomical", min_conf=0.1, smoothing_alpha=0.3, smoothing_window=5))
    raw, smooth = [], []
    for i in range(40):
        cx = 100.0 + rng.normal(0, 5.0)
        out = est.update(mk_track(cx=cx, conf=0.9))
        raw.append(cx)
        smooth.append(out.head_x)
    raw_std = float(np.std(raw[20:]))
    smooth_std = float(np.std(smooth[20:]))
    assert smooth_std < raw_std
