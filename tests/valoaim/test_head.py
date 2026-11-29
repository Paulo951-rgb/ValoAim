from __future__ import annotations

from collections import deque

import pytest

from valoaim.contracts import BBox, HeadMethod, Point, Track
from valoaim.head.estimator import HeadConfig, HeadEstimator


def track(bbox=None, track_id=1, confidence=0.9):
    box = bbox or BBox(100, 100, 40, 100)
    return Track(
        track_id=track_id,
        class_id=7,
        class_name="yoru",
        confidence=confidence,
        bbox=box,
        velocity=Point(0, 0),
        first_seen=0.0,
        last_seen=0.0,
        age=1,
        hits=2,
        missed=0,
        confirmed=True,
        history=deque([box], maxlen=4),
    )


def test_anatomical_head_is_geometric_and_labelled():
    estimator = HeadEstimator()
    result = estimator.update(track(), (1280, 720))
    assert result.head is not None
    assert result.head.method is HeadMethod.ANATOMICAL
    assert result.head.authoritative is False
    assert result.head.x == pytest.approx(120)
    assert result.head.y == pytest.approx(114)
    assert result.head.confidence < 0.7
    assert "estimation" in result.head.reliability_label


def test_anatomical_can_be_disabled():
    estimator = HeadEstimator(HeadConfig(allow_anatomical=False))
    result = estimator.update(track(), (1280, 720))
    assert result.head is None


def test_small_box_has_lower_head_confidence():
    estimator = HeadEstimator()
    big = estimator.update(track(BBox(100, 100, 40, 100)), (1280, 720))
    estimator.reset()
    small = estimator.update(track(BBox(100, 100, 8, 14)), (1280, 720))
    assert big.head is not None
    assert small.head is not None
    assert small.head.confidence < big.head.confidence


def test_out_of_frame_box_has_no_head():
    estimator = HeadEstimator()
    result = estimator.update(track(BBox(-50, 100, 40, 100)), (1280, 720))
    assert result.head is None


def test_smoothing_reduces_jitter():
    estimator = HeadEstimator(HeadConfig(smoothing_alpha=0.3, smoothing_window=5))
    outputs = []
    for x in (100, 140, 100, 140, 100, 140):
        result = estimator.update(track(BBox(x, 100, 40, 100)), (1280, 720))
        outputs.append(result.head.x)
    assert max(outputs[-3:]) - min(outputs[-3:]) < 20


def test_resolution_change_clears_smoothing():
    estimator = HeadEstimator()
    for _ in range(4):
        estimator.update(track(BBox(100, 100, 40, 100)), (1280, 720))
    result = estimator.update(track(BBox(200, 100, 40, 100)), (640, 360))
    assert result.head is not None
    assert abs(result.head.x - 220) < 1.0


def test_prune_removes_inactive_tracks():
    estimator = HeadEstimator()
    estimator.update(track(track_id=1), (1280, 720))
    assert 1 in estimator._smoothing
    estimator.prune(set())
    assert 1 not in estimator._smoothing
