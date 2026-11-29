from aimlab.contracts import Frame, TrackState
from aimlab.detection.color_blob import ColorBlobDetector
from aimlab.geometry import iou
from aimlab.sim.scene import Bot, SyntheticScene
from aimlab.tracking.bytetrack import ByteTracker, TrackingParams

HSV_LOW = [0, 120, 90]
HSV_HIGH = [12, 255, 255]


def _map_truth_to_tracks(truth, confirmed):
    used: set[int] = set()
    mapping: dict[int, int] = {}
    for tb in truth:
        best_id = None
        best_iou = 0.5
        for track in confirmed:
            if track.track_id in used:
                continue
            value = iou(
                (track.x, track.y, track.x + track.w, track.y + track.h),
                (tb.x, tb.y, tb.x + tb.w, tb.y + tb.h),
            )
            if value > best_iou:
                best_iou = value
                best_id = track.track_id
        if best_id is None:
            return None
        mapping[tb.bot_id] = best_id
        used.add(best_id)
    return mapping


def test_two_targets_merge_then_separate_keep_ids():
    scene = SyntheticScene(
        width=1200,
        height=720,
        bots=[Bot(1, 300, 300, 56, 130, vx=80.0), Bot(2, 700, 300, 56, 130, vx=-80.0)],
    )
    tracker = ByteTracker(TrackingParams(min_hits=3, max_lost_ms=1000.0, match_iou=0.3, center_gate=0.5))
    detector = ColorBlobDetector(HSV_LOW, HSV_HIGH, min_area=50)
    sequences: dict[int, list[int]] = {1: [], 2: []}
    merged_frames = 0
    for i in range(500):
        t = i / 120.0
        truth = scene.ground_truth()
        detections = detector.detect(Frame(t_capture=t, image=scene.render()))
        tracks = tracker.step(detections, t)
        if len(detections) == 1 and len(truth) == 2:
            merged_frames += 1
        confirmed = [tr for tr in tracks if tr.state == TrackState.CONFIRMED]
        if len(detections) == 2 and len(confirmed) == 2:
            mapping = _map_truth_to_tracks(truth, confirmed)
            if mapping is not None:
                for bot_id, track_id in mapping.items():
                    sequences[bot_id].append(track_id)
        scene.step(1.0 / 120.0)

    assert merged_frames >= 80  # the two blobs really do fuse for ~0.74 s
    for bot_id, ids in sequences.items():
        assert ids, f"bot {bot_id} was never tracked unambiguously"
        assert len(set(ids)) == 1, f"bot {bot_id} changed id: {sorted(set(ids))}"
        assert all(a == b for a, b in zip(ids, ids[1:])), f"bot {bot_id} id switched"
