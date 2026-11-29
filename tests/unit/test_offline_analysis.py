import json
from pathlib import Path

import cv2
import numpy as np

from aimlab.analysis import FrameAnnotator, analyze_path
from aimlab.config.schema import AppConfig
from aimlab.contracts import AssistState, Detection, Frame, Track, TrackState
from aimlab.pipeline import ProcessResult


def _cfg() -> AppConfig:
    cfg = AppConfig()
    cfg.detection.backend = "color_blob"
    cfg.detection.blob_hsv_low = [0, 120, 90]
    cfg.detection.blob_hsv_high = [12, 255, 255]
    cfg.detection.blob_min_area = 20
    cfg.tracking.min_hits = 1
    return cfg


def test_analyze_image_writes_report_and_annotation(tmp_path: Path):
    img = np.zeros((240, 320, 3), dtype=np.uint8)
    cv2.rectangle(img, (120, 80), (160, 180), (0, 0, 255), -1)
    src = tmp_path / "frame.jpg"
    cv2.imwrite(str(src), img)
    out = tmp_path / "out"
    report = analyze_path(src, _cfg(), out)
    assert report.frames == 1
    assert report.total_detections >= 1
    assert Path(report.annotated_output).is_file()
    data = json.loads((out / "report.json").read_text())
    assert data["frames"] == 1
    assert data["per_frame"][0]["detections"]


def test_analyze_video_tracks_and_writes_video(tmp_path: Path):
    src = tmp_path / "clip.avi"
    writer = cv2.VideoWriter(str(src), cv2.VideoWriter_fourcc(*"MJPG"), 20.0, (320, 240))
    for i in range(12):
        img = np.zeros((240, 320, 3), dtype=np.uint8)
        x = 40 + i * 10
        cv2.rectangle(img, (x, 80), (x + 40, 180), (0, 0, 255), -1)
        writer.write(img)
    writer.release()
    out = tmp_path / "out"
    report = analyze_path(src, _cfg(), out, max_frames=8)
    assert report.frames == 8
    assert report.total_detections >= 8
    assert report.unique_track_ids >= 1
    assert Path(report.annotated_output).is_file()
    assert (out / "report.json").is_file()


def test_frame_annotator_draws_without_mutating_input():
    img = np.zeros((120, 160, 3), dtype=np.uint8)
    frame = Frame(t_capture=0.0, image=img, seq=0, source="test", dt=None)
    det = Detection(10, 10, 20, 40, 0.9, 0, 0.0, class_name="person")
    tr = Track(1, 10, 10, 20, 40, 0.9, TrackState.CONFIRMED, 0.0, class_name="person")
    result = ProcessResult(0.0, False, (det,), (tr,), None, AssistState.INACTIVE,
                           None, None, 0, 0, 0, 0)
    out = FrameAnnotator().render(frame, result)
    assert out.shape == img.shape
    assert not np.array_equal(out, img)
    assert np.count_nonzero(img) == 0
