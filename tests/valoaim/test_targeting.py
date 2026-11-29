from __future__ import annotations

from collections import deque

import pytest

from valoaim.contracts import BBox, HeadEstimate, HeadMethod, Point, Track
from valoaim.targeting.evaluator import CrosshairAnalyzer, CrosshairConfig


def track(track_id=1, head=(100, 100), conf=0.9, head_conf=0.5, confirmed=True,
          hits=3, missed=0, bbox=(80, 90, 40, 100)):
    box = BBox(*bbox)
    return Track(
        track_id=track_id,
        class_id=7,
        class_name="yoru",
        confidence=conf,
        bbox=box,
        velocity=Point(0, 0),
        first_seen=0.0,
        last_seen=0.0,
        age=3,
        hits=hits,
        missed=missed,
        confirmed=confirmed,
        history=deque([box], maxlen=4),
        head=HeadEstimate(head[0], head[1], head_conf, HeadMethod.ANATOMICAL),
    )


def analyzer(**kwargs):
    base = dict(min_head_confidence=0.2, stability_window=10, switch_margin_px=10.0,
                require_confirmed=True, distance_window_s=0.75)
    base.update(kwargs)
    return CrosshairAnalyzer(CrosshairConfig(**base))


def test_no_tracks_is_invalid():
    analysis = analyzer().analyze([], Point(100, 100), 0.0)
    assert not analysis.valid
    assert analysis.reason == "no_target"
    assert analysis.distance_px is None


def test_nearest_head_is_selected():
    analysis = analyzer().analyze(
        [track(1, (140, 100)), track(2, (105, 100))], Point(100, 100), 0.0
    )
    assert analysis.valid
    assert analysis.track_id == 2
    assert analysis.distance_px == pytest.approx(5.0)
    assert analysis.class_name == "yoru"
    assert analysis.detection_confidence == pytest.approx(0.9)


def test_unconfirmed_track_is_excluded_by_default():
    analysis = analyzer().analyze([track(1, confirmed=False)], Point(100, 100), 0.0)
    assert not analysis.valid


def test_unconfirmed_track_can_be_included_explicitly():
    analysis = analyzer(require_confirmed=False).analyze(
        [track(1, confirmed=False)], Point(100, 100), 0.0
    )
    assert analysis.valid


def test_low_head_confidence_is_excluded():
    analysis = analyzer().analyze([track(1, head_conf=0.05)], Point(100, 100), 0.0)
    assert not analysis.valid


def test_switch_margin_keeps_current_target():
    analyzer_instance = analyzer(switch_margin_px=50.0)
    first = analyzer_instance.analyze(
        [track(1, (150, 100)), track(2, (100, 100))], Point(100, 100), 0.0
    )
    assert first.track_id == 2
    kept = analyzer_instance.analyze(
        [track(1, (100, 100)), track(2, (140, 100))], Point(100, 100), 0.05
    )
    assert kept.track_id == 2
    assert kept.reason == "kept"


def test_switch_when_clearly_closer():
    analyzer_instance = analyzer(switch_margin_px=5.0)
    analyzer_instance.analyze(
        [track(1, (150, 100)), track(2, (100, 100))], Point(100, 100), 0.0
    )
    switched = analyzer_instance.analyze(
        [track(1, (100, 100)), track(2, (190, 100))], Point(100, 100), 0.2
    )
    assert switched.track_id == 1
    assert switched.reason == "switched"


def test_target_lost_invalidates_previous():
    analyzer_instance = analyzer()
    assert analyzer_instance.analyze([track(1)], Point(100, 100), 0.0).valid
    lost = analyzer_instance.analyze([], Point(100, 100), 0.05)
    assert not lost.valid
    assert lost.reason == "target_lost"


def test_distance_variation_is_measured():
    analyzer_instance = analyzer(distance_window_s=2.0)
    analyzer_instance.analyze([track(1, (120, 100))], Point(100, 100), 0.0)
    second = analyzer_instance.analyze([track(1, (115, 100))], Point(100, 100), 0.5)
    assert second.distance_delta_px_s == pytest.approx(-10.0)
    third = analyzer_instance.analyze([track(1, (110, 100))], Point(100, 100), 1.0)
    assert third.samples == 3
    assert third.distance_delta_px_s == pytest.approx(-10.0)


def test_stability_is_bounded_and_uses_hit_ratio():
    analyzer_instance = analyzer()
    stable = analyzer_instance.analyze([track(1, hits=10, missed=0)], Point(100, 100), 0.0)
    assert stable.stability is not None
    assert 0.0 <= stable.stability <= 1.0
    unstable = analyzer().analyze([track(1, hits=1, missed=5)], Point(100, 100), 0.0)
    assert unstable.stability is not None
    assert unstable.stability < stable.stability


def test_prune_forgets_old_tracks():
    analyzer_instance = analyzer()
    analyzer_instance.analyze([track(1)], Point(100, 100), 0.0)
    assert 1 in analyzer_instance._head_history
    analyzer_instance.prune(set())
    assert 1 not in analyzer_instance._head_history
