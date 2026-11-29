"""Real ONNX inference tests against local assets.

These tests are skipped unless the assets are present. They never download data.
Set ``AIMLAB_REAL_MODEL`` / ``AIMLAB_REAL_POSE`` / ``AIMLAB_REAL_IMAGE`` /
``AIMLAB_REAL_VIDEO`` to override the default ``/tmp`` paths.
"""

from __future__ import annotations

import os
from pathlib import Path

import cv2
import pytest

from aimlab.analysis import analyze_path
from aimlab.config.schema import AppConfig
from aimlab.contracts import Frame
from aimlab.detection.yolo_onnx import YoloOnnxDetector, YoloPoseOnnxDetector

pytest.importorskip("onnxruntime")
pytestmark = pytest.mark.integration

MODEL = Path(os.environ.get("AIMLAB_REAL_MODEL", "/tmp/yolo11n.onnx"))
POSE = Path(os.environ.get("AIMLAB_REAL_POSE", "/tmp/yolo11n-pose.onnx"))
IMAGE = Path(os.environ.get("AIMLAB_REAL_IMAGE", "/tmp/bus.jpg"))
VIDEO = Path(os.environ.get("AIMLAB_REAL_VIDEO", "/tmp/vtest.avi"))
V2 = Path(os.environ.get("AIMLAB_REAL_V2", "/tmp/tinyyolov2.onnx"))


def _require(*paths: Path) -> None:
    missing = [str(p) for p in paths if not p.is_file()]
    if missing:
        pytest.skip("real assets missing: " + ", ".join(missing))


def test_real_yolo11_image_detection():
    _require(MODEL, IMAGE)
    image = cv2.imread(str(IMAGE))
    detector = YoloOnnxDetector(str(MODEL), 640, 0.35, 0.5, [], [],
                                ["CPUExecutionProvider"])
    detector.open()
    try:
        dets = detector.detect(Frame(t_capture=0.0, image=image, seq=0, source="test", dt=None))
    finally:
        detector.close()
    assert len(dets) >= 3
    names = {d.class_name for d in dets}
    assert "person" in names
    assert "bus" in names
    assert all(d.conf >= 0.35 for d in dets)
    assert all(d.w > 0 and d.h > 0 for d in dets)


def test_real_yolo11_pose_keypoints():
    _require(POSE, IMAGE)
    image = cv2.imread(str(IMAGE))
    detector = YoloPoseOnnxDetector(str(POSE), 640, 0.35, 0.5, [], [],
                                    providers=["CPUExecutionProvider"])
    detector.open()
    try:
        dets = detector.detect(Frame(t_capture=0.0, image=image, seq=0, source="test", dt=None))
    finally:
        detector.close()
    assert dets
    assert all(len(d.keypoints) == 17 for d in dets)
    assert any(kp[0] == "nose" and kp[3] > 0.5 for d in dets for kp in d.keypoints)


def test_real_yolov2_image_detection():
    _require(V2, IMAGE)
    image = cv2.imread(str(IMAGE))
    detector = YoloOnnxDetector(str(V2), 640, 0.20, 0.5, [], [],
                                ["CPUExecutionProvider"], family="auto")
    detector.open()
    try:
        dets = detector.detect(Frame(t_capture=0.0, image=image, seq=0, source="test", dt=None))
    finally:
        detector.close()
    assert detector.input_size == 416
    assert len(dets) >= 2
    assert {d.class_name for d in dets} & {"bus", "person"}


def test_pose_analysis_produces_head_points(tmp_path: Path):
    _require(POSE, IMAGE)
    cfg = AppConfig()
    cfg.detection.backend = "yolo_pose_onnx"
    cfg.detection.model_path = str(POSE)
    cfg.detection.conf_threshold = 0.35
    cfg.head.mode = "pose"
    cfg.tracking.min_hits = 1
    report = analyze_path(IMAGE, cfg, tmp_path)
    tracks = report.per_frame[0].tracks
    assert tracks
    assert any(t["head"] is not None and t["head"]["conf"] > 0 for t in tracks)


def test_real_video_analysis_and_tracking(tmp_path: Path):
    _require(MODEL, VIDEO)
    cfg = AppConfig()
    cfg.detection.backend = "yolo_onnx"
    cfg.detection.model_path = str(MODEL)
    cfg.detection.class_ids = [0]  # person
    cfg.detection.conf_threshold = 0.30
    cfg.tracking.min_hits = 1
    report = analyze_path(VIDEO, cfg, tmp_path, max_frames=30)
    assert report.frames == 30
    assert report.total_detections > 0
    assert report.unique_track_ids > 0
    assert report.latency_p50_ms > 0
    assert report.detect_p50_ms > 0
    assert Path(report.annotated_output).is_file()
    assert (tmp_path / "report.json").is_file()
