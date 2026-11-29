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


def _full_box(est, frames=5):
    out = None
    for _ in range(frames):
        out = est.update(mk_track(cx=428, cy=365, w=56, h=130, conf=0.97))
    return out


def _est(**kwargs):
    params = dict(mode="anatomical", min_conf=0.3, smoothing_alpha=1.0, smoothing_window=1)
    params.update(kwargs)
    return HeadEstimator(HeadParams(**params))


def test_shape_completion_recovers_top_occlusion():
    est = _est()
    _full_box(est)
    occluded = est.update(mk_track(cx=428.5, cy=382, w=57, h=98, conf=0.97))
    assert occluded.head_y == pytest.approx(318.2, abs=1.0)
    assert occluded.head_x == pytest.approx(428.5, abs=1.0)
    assert occluded.head_conf == pytest.approx(0.97 * 0.9, abs=1e-6)


def test_shape_completion_recovers_side_occlusion():
    for occluded_x, occluded_w in ((415.0, 42.0), (400.0, 42.0)):
        est = _est()
        _full_box(est)
        out = est.update(mk_track(cx=occluded_x + occluded_w / 2, cy=365, w=occluded_w, h=130, conf=0.97))
        assert out.head_x == pytest.approx(428.0, abs=1.0)


def test_shape_completion_ignores_uniform_scale_change():
    est = _est()
    _full_box(est)
    scaled = est.update(mk_track(cx=342.4, cy=292, w=44.8, h=104, conf=0.97))
    assert scaled.head_y == pytest.approx(240.0 + 0.14 * 104, abs=1.0)
    assert scaled.head_conf == pytest.approx(0.97, abs=1e-6)


def test_shape_completion_disabled_keeps_bias():
    est = _est(shape_completion=False)
    _full_box(est)
    out = est.update(mk_track(cx=428.5, cy=382, w=57, h=98, conf=0.97))
    assert out.head_y == pytest.approx(333.0 + 0.14 * 98, abs=1.0)


def test_shape_completion_needs_history():
    est = _est()
    out = est.update(mk_track(cx=428.5, cy=382, w=57, h=98, conf=0.97))
    assert out.head_y == pytest.approx(333.0 + 0.14 * 98, abs=1.0)


def test_native_head_is_authoritative_and_not_smoothed():
    from aimlab.contracts import Track, TrackState
    from aimlab.head.estimator import HeadEstimator, HeadParams

    track = Track(
        track_id=1, x=100, y=100, w=40, h=80, conf=0.9,
        state=TrackState.CONFIRMED, t_capture=0.0, age=5, hits=5, misses=0,
        native_head_x=123.0, native_head_y=77.0, native_head_conf=0.95,
    )
    out = HeadEstimator(HeadParams(mode="anatomical", min_conf=0.3)).update(track)
    assert out.head_x == 123.0
    assert out.head_y == 77.0
    assert out.head_conf == 0.95


def test_low_confidence_native_head_falls_back_to_cv():
    from aimlab.contracts import Track, TrackState
    from aimlab.head.estimator import HeadEstimator, HeadParams

    track = Track(
        track_id=1, x=100, y=100, w=40, h=80, conf=0.9,
        state=TrackState.CONFIRMED, t_capture=0.0, age=5, hits=5, misses=0,
        native_head_x=123.0, native_head_y=77.0, native_head_conf=0.1,
    )
    out = HeadEstimator(HeadParams(mode="anatomical", min_conf=0.3)).update(track)
    assert out.has_head
    assert out.head_x != 123.0
