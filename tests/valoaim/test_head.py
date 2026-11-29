from __future__ import annotations

from collections import deque

import pytest

from valoaim.contracts import BBox, HeadEstimate, HeadMethod, Keypoint, Point, Track
from valoaim.head.estimator import HeadConfig, HeadEstimator


def track(head=None, keypoints=(), bbox=None, track_id=1):
    box = bbox or BBox(100, 100, 40, 100)
    return Track(
        track_id=track_id, class_id=7, class_name="yoru", confidence=0.9,
        bbox=box, velocity=Point(0, 0), first_seen=0.0, last_seen=0.0,
        age=1, hits=2, missed=0, confirmed=True, history=deque([box], maxlen=4),
        head=head, keypoints=keypoints,
    )


def test_native_head_is_authoritative():
    est = HeadEstimator()
    result = est.update(track(head=HeadEstimate(120, 110, 0.95, HeadMethod.NATIVE, True)), (1280, 720))
    assert result.head is not None
    assert result.head.method is HeadMethod.NATIVE
    assert result.head.authoritative
    assert abs(result.head.x - 120) < 1e-6
    assert abs(result.head.y - 110) < 1e-6


def test_missing_native_falls_back_to_anatomical():
    est = HeadEstimator()
    result = est.update(track(), (1280, 720))
    assert result.head is not None
    assert result.head.method is HeadMethod.ANATOMICAL
    assert not result.head.authoritative
    assert abs(result.head.x - 120) < 1e-6
    assert abs(result.head.y - (100 + 0.14 * 100)) < 1e-6
    assert result.head.confidence < 0.7


def test_low_confidence_native_is_rejected_without_guessing():
    est = HeadEstimator()
    result = est.update(track(head=HeadEstimate(120, 110, 0.1, HeadMethod.NATIVE, True)), (1280, 720))
    assert result.head is None


def test_native_outside_image_is_rejected():
    est = HeadEstimator()
    result = est.update(track(head=HeadEstimate(-5, 110, 0.95, HeadMethod.NATIVE, True)), (1280, 720))
    assert result.head is None


def test_pose_keypoints_are_used():
    est = HeadEstimator()
    keypoints = (
        Keypoint("nose", 120, 105, 0.9),
        Keypoint("left_eye", 115, 100, 0.8),
        Keypoint("right_eye", 125, 100, 0.8),
    )
    result = est.update(track(keypoints=keypoints), (1280, 720))
    assert result.head is not None
    assert result.head.method is HeadMethod.POSE
    assert 115 <= result.head.x <= 125
    assert 100 <= result.head.y <= 105


def test_anatomical_can_be_disabled():
    est = HeadEstimator(HeadConfig(allow_anatomical=False))
    result = est.update(track(), (1280, 720))
    assert result.head is None


def test_smoothing_reduces_jitter():
    est = HeadEstimator(HeadConfig(smoothing_alpha=0.3, smoothing_window=5))
    outputs = []
    for x in (100, 140, 100, 140, 100, 140):
        result = est.update(track(head=HeadEstimate(x, 110, 0.95, HeadMethod.NATIVE, True)), (1280, 720))
        outputs.append(result.head.x)
    assert max(outputs[-3:]) - min(outputs[-3:]) < 20


def test_resolution_change_clears_smoothing():
    est = HeadEstimator()
    for _ in range(4):
        est.update(track(head=HeadEstimate(100, 110, 0.95, HeadMethod.NATIVE, True)), (1280, 720))
    result = est.update(track(head=HeadEstimate(200, 110, 0.95, HeadMethod.NATIVE, True)), (640, 360))
    assert result.head is not None
    assert abs(result.head.x - 200) < 1.0


def test_non_authoritative_native_head_is_used_before_anatomical_guess():
    from valoaim.contracts import BBox, HeadEstimate, HeadMethod, Track
    from valoaim.head.estimator import HeadConfig, HeadEstimator

    track = Track(
        track_id=1, class_id=0, class_name="jett", confidence=0.9,
        bbox=BBox(10, 10, 20, 40), velocity=Point(0, 0),
        first_seen=0.0, last_seen=0.0,
        head=HeadEstimate(20.0, 12.0, 0.7, HeadMethod.ANATOMICAL, authoritative=False),
    )
    estimator = HeadEstimator(HeadConfig(allow_anatomical=False))
    estimator.update(track, (100, 100))
    assert track.head is not None
    assert track.head.method is HeadMethod.ANATOMICAL
    assert track.head.x == pytest.approx(20.0)
    assert track.head.authoritative is False


def test_authoritative_native_head_with_zero_confidence_does_not_fall_back():
    from valoaim.contracts import HeadMethod, Track
    from valoaim.head.estimator import HeadConfig, HeadEstimator

    track = Track(
        track_id=1, class_id=0, class_name="jett", confidence=0.9,
        bbox=BBox(10, 10, 20, 40), velocity=Point(0, 0),
        first_seen=0.0, last_seen=0.0,
        head=HeadEstimate(20.0, 12.0, 0.0, HeadMethod.NATIVE, authoritative=True),
    )
    estimator = HeadEstimator(HeadConfig(allow_anatomical=True))
    estimator.update(track, (100, 100))
    assert track.head is None
