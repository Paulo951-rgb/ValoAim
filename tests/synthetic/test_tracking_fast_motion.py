from aimlab.contracts import Frame, TrackState
from aimlab.detection.color_blob import ColorBlobDetector
from aimlab.sim.scene import Bot, SyntheticScene
from aimlab.tracking.bytetrack import ByteTracker, TrackingParams

HSV_LOW = [0, 120, 90]
HSV_HIGH = [12, 255, 255]


def _run(scene: SyntheticScene, tracker: ByteTracker, fps: float, frames: int):
    detector = ColorBlobDetector(HSV_LOW, HSV_HIGH, min_area=50)
    confirmed_frames = 0
    ids: set[int] = set()
    for i in range(frames):
        t = i / fps
        tracks = tracker.step(detector.detect(Frame(t_capture=t, image=scene.render())), t)
        confirmed = [tr for tr in tracks if tr.state == TrackState.CONFIRMED]
        if confirmed:
            confirmed_frames += 1
            ids.add(confirmed[0].track_id)
        scene.step(1.0 / fps)
    return confirmed_frames, ids


def test_fast_target_at_30fps_keeps_one_id():
    scene = SyntheticScene(width=1600, height=720, bots=[Bot(1, 700, 300, 56, 130, vx=800.0)])
    tracker = ByteTracker(TrackingParams(min_hits=3, max_lost=30, match_iou=0.3, center_gate=0.5))
    confirmed, ids = _run(scene, tracker, fps=30.0, frames=60)
    assert len(ids) == 1
    assert confirmed >= 55


def test_fast_direction_reversal_at_30fps_keeps_one_id():
    scene = SyntheticScene(width=1600, height=720, bots=[Bot(1, 700, 300, 56, 130, vx=800.0)])
    tracker = ByteTracker(TrackingParams(min_hits=3, max_lost=30, match_iou=0.3, center_gate=0.5))
    bot = scene.bots[0]
    confirmed_frames = 0
    ids: set[int] = set()
    detector = ColorBlobDetector(HSV_LOW, HSV_HIGH, min_area=50)
    for i in range(60):
        if i > 0 and i % 10 == 0:
            bot.vx = -bot.vx
        t = i / 30.0
        tracks = tracker.step(detector.detect(Frame(t_capture=t, image=scene.render())), t)
        confirmed = [tr for tr in tracks if tr.state == TrackState.CONFIRMED]
        if confirmed:
            confirmed_frames += 1
            ids.add(confirmed[0].track_id)
        scene.step(1.0 / 30.0)
    assert len(ids) == 1
    assert confirmed_frames >= 55
