from __future__ import annotations

from collections import deque

from valoaim.contracts import BBox, HeadEstimate, HeadMethod, Point, Track
from valoaim.targeting.evaluator import TargetConfig, TargetEvaluator


def track(track_id=1, head=(100, 100), conf=0.9, enemy=None, alive=None, visible=None,
          distance=10.0, class_name="yoru", is_bot=None):
    box = BBox(80, 90, 40, 100)
    return Track(
        track_id=track_id, class_id=7, class_name=class_name, confidence=0.9,
        bbox=box, velocity=Point(0, 0), first_seen=0.0, last_seen=0.0,
        age=2, hits=2, missed=0, confirmed=True, history=deque([box], maxlen=4),
        head=HeadEstimate(head[0], head[1], conf, HeadMethod.ANATOMICAL),
        is_enemy=enemy, is_bot=is_bot, alive=alive, visible=visible, distance_m=distance,
        native_actor_id=track_id * 100,
    )


def evaluator(**kwargs):
    base = dict(activation_radius_px=200.0, max_distance_m=40.0, min_head_confidence=0.3,
                require_enemy=False, require_visible=False, lock_ms=200.0, switch_margin_px=10.0)
    base.update(kwargs)
    return TargetEvaluator(TargetConfig(**base))


def test_no_tracks_is_invalid():
    state = evaluator().evaluate([], Point(100, 100), 0.0)
    assert not state.valid
    assert state.reason == "no_target"


def test_nearest_target_selected():
    state = evaluator().evaluate([track(1, (140, 100)), track(2, (105, 100))], Point(100, 100), 0.0)
    assert state.valid
    assert state.track_id == 2
    assert state.native_actor_id == 200
    assert state.distance_px == 5.0


def test_ally_is_excluded():
    state = evaluator().evaluate([track(1, (100, 100), enemy=False)], Point(100, 100), 0.0)
    assert not state.valid


def test_dead_target_is_excluded():
    state = evaluator().evaluate([track(1, (100, 100), alive=False)], Point(100, 100), 0.0)
    assert not state.valid


def test_invisible_target_is_excluded():
    state = evaluator().evaluate([track(1, (100, 100), visible=False)], Point(100, 100), 0.0)
    assert not state.valid


def test_unreliable_head_is_excluded():
    state = evaluator().evaluate([track(1, (100, 100), conf=0.1)], Point(100, 100), 0.0)
    assert not state.valid


def test_native_target_without_distance_is_rejected():
    state = evaluator().evaluate([track(1, (100, 100), distance=None)], Point(100, 100), 0.0)
    assert not state.valid
    assert state.reason == "no_target"


def test_distance_limit_is_enforced():
    state = evaluator().evaluate([track(1, (100, 100), distance=50.0)], Point(100, 100), 0.0)
    assert not state.valid


def test_activation_radius_is_enforced():
    state = evaluator().evaluate([track(1, (400, 100))], Point(100, 100), 0.0)
    assert not state.valid


def test_lock_keeps_current_target_briefly():
    ev = evaluator(lock_ms=200.0, switch_margin_px=1000.0)
    first = ev.evaluate([track(1, (150, 100)), track(2, (100, 100))], Point(100, 100), 0.0)
    assert first.track_id == 2
    locked = ev.evaluate([track(1, (100, 100)), track(2, (150, 100))], Point(100, 100), 0.05)
    assert locked.track_id == 2
    assert locked.reason == "locked"


def test_switch_after_lock_when_clearly_closer():
    ev = evaluator(lock_ms=100.0, switch_margin_px=5.0)
    ev.evaluate([track(1, (150, 100)), track(2, (100, 100))], Point(100, 100), 0.0)
    switched = ev.evaluate([track(1, (100, 100)), track(2, (190, 100))], Point(100, 100), 0.2)
    assert switched.track_id == 1
    assert switched.reason == "switched"


def test_target_lost_invalidates_previous():
    ev = evaluator()
    assert ev.evaluate([track(1, (100, 100))], Point(100, 100), 0.0).valid
    state = ev.evaluate([], Point(100, 100), 0.05)
    assert not state.valid
    assert state.reason == "target_lost"


def test_selected_target_exposes_visibility():
    state = evaluator().evaluate([track(1, (100, 100), visible=True)], Point(100, 100), 0.0)
    assert state.valid
    assert state.visible is True


def test_non_bot_native_target_is_rejected():
    state = evaluator().evaluate([track(1, (100, 100), is_bot=False)], Point(100, 100), 0.0)
    assert not state.valid
