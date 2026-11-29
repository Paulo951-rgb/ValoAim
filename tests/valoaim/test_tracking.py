from __future__ import annotations

import pytest

from valoaim.contracts import BBox, Detection, HeadEstimate, HeadMethod
from valoaim.errors import TrackingError
from valoaim.tracking.tracker import TargetTracker, TrackingConfig


def det(class_name: str, class_id: int, x: float, y: float, w: float = 40.0, h: float = 100.0, conf: float = 0.9) -> Detection:
    return Detection(frame_id=0, t_capture=0.0, class_id=class_id, class_name=class_name, confidence=conf, bbox=BBox(x, y, w, h))


def tracker(**kwargs) -> TargetTracker:
    base = dict(high_threshold=0.4, low_threshold=0.1, match_iou=0.2, center_gate=1.0, min_hits=2, max_missed_ms=700.0)
    base.update(kwargs)
    return TargetTracker(TrackingConfig(**base))


def test_id_is_stable_across_motion():
    t = tracker()
    t.step([det("yoru", 7, 100, 100)], 0.00)
    tracks = t.step([det("yoru", 7, 110, 100)], 0.02)
    assert [x.track_id for x in tracks] == [1]
    assert tracks[0].confirmed
    tracks = t.step([det("yoru", 7, 120, 100)], 0.04)
    assert [x.track_id for x in tracks] == [1]


def test_crossing_targets_keep_identity():
    t = tracker()
    t.step([det("yoru", 7, 100, 100), det("jett", 1, 400, 100)], 0.00)
    t.step([det("yoru", 7, 160, 100), det("jett", 1, 340, 100)], 0.02)
    t.step([det("yoru", 7, 220, 100), det("jett", 1, 280, 100)], 0.04)
    tracks = t.step([det("yoru", 7, 280, 100), det("jett", 1, 220, 100)], 0.06)
    by_class = {x.class_name: x.track_id for x in tracks}
    assert by_class == {"yoru": 1, "jett": 2}


def test_occlusion_keeps_id_on_reappearance():
    t = tracker()
    t.step([det("yoru", 7, 100, 100)], 0.00)
    t.step([det("yoru", 7, 110, 100)], 0.02)
    for i in range(4):
        tracks = t.step([], 0.04 + i * 0.02)
        assert [x.track_id for x in tracks] == [1]
        assert not tracks[0].confirmed
    tracks = t.step([det("yoru", 7, 115, 100)], 0.14)
    assert [x.track_id for x in tracks] == [1]
    assert tracks[0].confirmed


def test_disappearance_removes_track_after_grace():
    t = tracker(max_missed_ms=100.0)
    t.step([det("yoru", 7, 100, 100)], 0.00)
    t.step([det("yoru", 7, 110, 100)], 0.02)
    assert t.step([], 0.10) != []
    assert t.step([], 0.20) == []


def test_single_false_positive_is_not_confirmed_and_is_removed():
    t = tracker()
    tracks = t.step([det("yoru", 7, 100, 100)], 0.00)
    assert len(tracks) == 1 and not tracks[0].confirmed
    assert t.step([], 0.02) == []


def test_low_confidence_does_not_spawn_track():
    t = tracker()
    tracks = t.step([det("yoru", 7, 100, 100, conf=0.2)], 0.00)
    assert tracks == []


def test_non_monotonic_timestamp_raises():
    t = tracker()
    t.step([], 1.0)
    with pytest.raises(TrackingError):
        t.step([], 0.5)


def test_resolution_change_rescales_prediction():
    t = tracker()
    t.step([det("yoru", 7, 200, 200)], 0.00, frame_size=(1280, 720))
    t.step([det("yoru", 7, 210, 200)], 0.02, frame_size=(1280, 720))
    tracks = t.step([det("yoru", 7, 105, 100)], 0.04, frame_size=(640, 360))
    assert [x.track_id for x in tracks] == [1]
    assert tracks[0].bbox.w < 40


def test_reset_clears_ids():
    t = tracker()
    t.step([det("yoru", 7, 100, 100)], 0.00)
    t.reset()
    tracks = t.step([det("yoru", 7, 100, 100)], 0.10)
    assert [x.track_id for x in tracks] == [1]


def test_missed_track_drops_stale_native_head():
    t = tracker()
    native = Detection(
        frame_id=0, t_capture=0.0, class_id=7, class_name="yoru", confidence=0.9,
        bbox=BBox(100, 100, 40, 100), native_actor_id=42, is_enemy=True,
        alive=True, visible=True, native_head=HeadEstimate(120, 110, 1.0, HeadMethod.NATIVE, True),
    )
    t.step([native], 0.00)
    tracks = t.step([native], 0.02)
    assert tracks[0].head is not None
    tracks = t.step([], 0.04)
    assert tracks[0].head is None
    assert tracks[0].native_actor_id is None
    assert tracks[0].is_enemy is None
    assert tracks[0].alive is None
    assert tracks[0].visible is None
    assert tracks[0].distance_m is None
    assert not tracks[0].confirmed
