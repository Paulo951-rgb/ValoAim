import numpy as np
import pytest

from aimlab.contracts import Frame
from aimlab.detection.color_blob import ColorBlobDetector
from aimlab.detection.yolo_onnx import (
    YoloOnnxDetector,
    decode_yolov8,
    nms,
    scale_boxes,
)
from aimlab.errors import DetectionError
from aimlab.sim.scene import Bot, SyntheticScene
from aimlab.sim.scenarios import build_scenario


def _frame(scene):
    return Frame(t_capture=1.0, image=scene.render())


def test_color_blob_single():
    sc = SyntheticScene(width=400, height=300, bots=[Bot(1, 100, 100, 40, 100)])
    det = ColorBlobDetector([0, 120, 90], [12, 255, 255], min_area=50)
    dets = det.detect(_frame(sc))
    assert len(dets) == 1
    assert dets[0].w == pytest.approx(40, abs=3)
    assert dets[0].h == pytest.approx(100, abs=3)
    assert dets[0].conf > 0.9


def test_color_blob_multiple():
    sc = SyntheticScene(width=800, height=400,
                        bots=[Bot(1, 100, 100, 40, 100), Bot(2, 400, 100, 40, 100), Bot(3, 650, 100, 40, 100)])
    dets = ColorBlobDetector([0, 120, 90], [12, 255, 255], min_area=50).detect(_frame(sc))
    assert len(dets) == 3


def test_color_blob_occluded_lower_confidence():
    sc = build_scenario("partial_occlusion")
    dets = ColorBlobDetector([0, 120, 90], [12, 255, 255], min_area=50).detect(_frame(sc.scene))
    assert len(dets) == 1
    assert dets[0].conf < 0.9  # L-shape reduces fill ratio


def test_yolo_decode_basic():
    # one anchor: cx,cy,w,h + 2 class scores
    pred = np.array([[[100, 50, 40, 20, 0.9, 0.1],
                      [300, 50, 20, 20, 0.1, 0.8]]], dtype=float)  # (1, 2, 6)
    xyxy, scores, cls = decode_yolov8(pred, conf_thr=0.5)
    assert xyxy.shape == (2, 4)
    assert xyxy[0].tolist() == pytest.approx([80, 40, 120, 60])
    assert scores.tolist() == pytest.approx([0.9, 0.8])
    assert cls.tolist() == [0, 1]


def test_nms_suppresses_overlap():
    boxes = np.array([[0, 0, 10, 10], [1, 1, 11, 11], [100, 100, 110, 110]], dtype=float)
    scores = np.array([0.9, 0.8, 0.7])
    keep = nms(boxes, scores, iou_thr=0.5)
    assert keep == [0, 2]


def test_scale_boxes_back_to_original():
    boxes = np.array([[10, 20, 30, 40]], dtype=float)
    out = scale_boxes(boxes, ratio=0.5, pad=(10, 20))
    assert out[0].tolist() == pytest.approx([0, 0, 40, 40])


def test_yolo_detector_requires_model_and_runtime():
    with pytest.raises(DetectionError):
        YoloOnnxDetector("", 640, 0.25, 0.5, ["person"]).open()
    # model path set but onnxruntime not installed here -> DetectionError
    with pytest.raises(DetectionError):
        YoloOnnxDetector("model.onnx", 640, 0.25, 0.5, ["person"]).open()
