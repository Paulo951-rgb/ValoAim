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


def _run_constant_velocity(trk, vx_px_s: float, fps: float = 30.0, frames: int = 60):
    x = 700.0
    confirmed_frames = 0
    ids: set[int] = set()
    for i in range(frames):
        t = i / fps
        tracks = trk.step([det(x, 300, w=56.0, h=130.0, t=t)], t_capture=t)
        confirmed = [tr for tr in tracks if tr.state == TrackState.CONFIRMED]
        if confirmed:
            confirmed_frames += 1
            ids.add(confirmed[0].track_id)
        x += vx_px_s / fps
    return confirmed_frames, ids


def test_fast_motion_at_30fps_keeps_one_id_with_center_gate():
    trk = ByteTracker(TrackingParams(min_hits=3, max_lost=30, match_iou=0.3, center_gate=0.5))
    confirmed, ids = _run_constant_velocity(trk, vx_px_s=960.0)
    assert len(ids) == 1
    assert confirmed >= 55


def test_center_gate_zero_fragments_fast_motion():
    trk = ByteTracker(TrackingParams(min_hits=3, max_lost=30, match_iou=0.3, center_gate=0.0))
    confirmed, ids = _run_constant_velocity(trk, vx_px_s=960.0)
    assert confirmed < 55 or len(ids) > 1


def test_direction_reversal_at_30fps_keeps_one_id():
    trk = ByteTracker(TrackingParams(min_hits=3, max_lost=30, match_iou=0.3, center_gate=0.5))
    x = 700.0
    step = 32.0
    ids: set[int] = set()
    for i in range(60):
        t = i / 30.0
        tracks = trk.step([det(x, 300, w=56.0, h=130.0, t=t)], t_capture=t)
        confirmed = [tr for tr in tracks if tr.state == TrackState.CONFIRMED]
        if confirmed:
            ids.add(confirmed[0].track_id)
        x += step if (i // 10) % 2 == 0 else -step
    assert len(ids) == 1


def test_resolution_change_rescales_tracks_and_keeps_id():
    trk = ByteTracker(TrackingParams(min_hits=3, max_lost_ms=1000.0))
    tid = None
    for i in range(10):
        tracks = trk.step([det(500 + i, 250, t=i / 120.0, w=56, h=130)],
                          t_capture=i / 120.0, frame_size=(1280, 720))
        tid = tracks[0].track_id
    scaled = trk.step([det(375 + i * 0.75, 187.5, t=10 / 120.0, w=42, h=97.5)],
                      t_capture=10 / 120.0, frame_size=(960, 540))
    assert scaled[0].track_id == tid
    assert scaled[0].state == TrackState.CONFIRMED


def test_max_lost_ms_survives_same_gap_at_any_fps():
    for fps in (30.0, 120.0):
        trk = ByteTracker(TrackingParams(min_hits=3, max_lost_ms=200.0))
        t = 0.0
        for _ in range(5):
            tracks = trk.step([det(300, 200, t=t)], t_capture=t)
            t += 1.0 / fps
        tid = tracks[0].track_id
        t += 0.15
        tracks = trk.step([det(300, 200, t=t)], t_capture=t)
        assert tracks[0].track_id == tid
        assert tracks[0].state == TrackState.CONFIRMED


def test_max_lost_ms_removes_after_grace_period():
    for fps in (30.0, 120.0):
        trk = ByteTracker(TrackingParams(min_hits=3, max_lost=1, max_lost_ms=200.0))
        t = 0.0
        for _ in range(5):
            tracks = trk.step([det(300, 200, t=t)], t_capture=t)
            t += 1.0 / fps
        tid = tracks[0].track_id
        t += 0.3
        tracks = trk.step([], t_capture=t)
        assert all(tr.track_id != tid for tr in tracks)
        tracks = trk.step([det(300, 200, t=t + 1.0 / fps)], t_capture=t + 1.0 / fps)
        assert tracks[0].track_id != tid


def test_center_gate_does_not_match_distant_detection():
    trk = ByteTracker(TrackingParams(min_hits=3, max_lost=30, match_iou=0.3, center_gate=0.5))
    for i in range(5):
        tracks = trk.step([det(100, 200, t=i * 0.01)], t_capture=i * 0.01)
    first_id = tracks[0].track_id
    # 300 px away is far beyond 0.5 * box diagonal (~45 px); the old track must not
    # absorb the new detection, so a fresh id is confirmed at the new position.
    for i in range(5, 10):
        tracks = trk.step([det(400, 200, t=i * 0.01)], t_capture=i * 0.01)
    confirmed = [t for t in tracks if t.state == TrackState.CONFIRMED]
    assert len(confirmed) == 1
    assert confirmed[0].track_id != first_id
