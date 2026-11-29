import pytest

from aimlab.contracts import Detection, TrackState
from aimlab.errors import TrackingError
from aimlab.tracking.bytetrack import ByteTracker, TrackingParams

P = TrackingParams(min_hits=3, max_lost=30, match_iou=0.3)


def det(cx, cy, conf=0.9, w=40.0, h=80.0, t=0.0):
    return Detection(x=cx - w / 2, y=cy - h / 2, w=w, h=h, conf=conf, temp_id=0, t_capture=t)


def test_single_target_keeps_id_and_confirms():
    trk = ByteTracker(P)
    ids = set()
    for i in range(10):
        tracks = trk.step([det(100 + 2 * i, 200, t=i * 0.01)], t_capture=i * 0.01)
        ids.update(t.track_id for t in tracks)
    confirmed = [t for t in tracks if t.state == TrackState.CONFIRMED]
    assert len(confirmed) == 1
    assert ids == {confirmed[0].track_id}


def test_two_separated_targets_get_two_ids():
    trk = ByteTracker(P)
    for i in range(10):
        tracks = trk.step(
            [det(100 + i, 200, t=i * 0.01), det(500 + i, 200, t=i * 0.01)],
            t_capture=i * 0.01,
        )
    confirmed = [t for t in tracks if t.state == TrackState.CONFIRMED]
    assert len(confirmed) == 2
    assert len({t.track_id for t in confirmed}) == 2


def test_occlusion_reappearance_same_id():
    trk = ByteTracker(P)
    tid = None
    for i in range(5):
        tracks = trk.step([det(300, 200, t=i * 0.01)], t_capture=i * 0.01)
        tid = tracks[0].track_id
    # absent for 5 frames
    for i in range(5, 10):
        tracks = trk.step([], t_capture=i * 0.01)
    # reappears at the same place
    for i in range(10, 15):
        tracks = trk.step([det(300, 200, t=i * 0.01)], t_capture=i * 0.01)
    confirmed = [t for t in tracks if t.state == TrackState.CONFIRMED]
    assert len(confirmed) == 1
    assert confirmed[0].track_id == tid


def test_low_score_keeps_track_alive():
    trk = ByteTracker(P)
    tid = None
    for i in range(5):
        tracks = trk.step([det(200, 200, conf=0.9, t=i * 0.01)], t_capture=i * 0.01)
        tid = tracks[0].track_id
    # low-score detection: should associate via second pass, not create a new id
    tracks = trk.step([det(200, 200, conf=0.2, t=5 * 0.01)], t_capture=5 * 0.01)
    assert len(tracks) == 1
    assert tracks[0].track_id == tid
    assert tracks[0].state == TrackState.CONFIRMED


def test_long_disappearance_removes_and_new_id():
    trk = ByteTracker(P)
    tid = None
    for i in range(5):
        tracks = trk.step([det(400, 200, t=i * 0.01)], t_capture=i * 0.01)
        tid = tracks[0].track_id
    for i in range(5, 45):  # 40 frames > max_lost(30)
        tracks = trk.step([], t_capture=i * 0.01)
    assert all(t.track_id != tid for t in tracks)
    tracks = trk.step([det(400, 200, t=45 * 0.01)], t_capture=45 * 0.01)
    assert tracks[0].track_id != tid


def test_non_monotonic_timestamp_raises():
    trk = ByteTracker(P)
    trk.step([det(100, 100, t=1.0)], t_capture=1.0)
    with pytest.raises(TrackingError):
        trk.step([det(100, 100, t=0.5)], t_capture=0.5)
