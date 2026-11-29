import numpy as np
import pytest

from aimlab.detection.yolo_onnx import (
    YOLOV2_ANCHORS,
    decode_yolov2,
    decode_yolov5,
    decode_yolov8,
)
from aimlab.errors import DetectionError


def _v2_grid(anchor: int = 0, row: int = 4, col: int = 5, score_logit: float = 4.0):
    grid = np.full((5, 25, 13, 13), -20.0, dtype=np.float32)
    grid[anchor, 0, row, col] = 0.0
    grid[anchor, 1, row, col] = 0.0
    grid[anchor, 2, row, col] = 0.0
    grid[anchor, 3, row, col] = 0.0
    grid[anchor, 4, row, col] = score_logit
    grid[anchor, 5, row, col] = score_logit
    return grid.reshape(1, 125, 13, 13)


def test_decode_yolov2_one_box():
    xyxy, scores, cls = decode_yolov2(_v2_grid(), 0.5, input_size=416.0)
    assert len(scores) == 1
    assert cls[0] == 0
    assert scores[0] > 0.9
    x1, y1, x2, y2 = xyxy[0]
    assert 0 <= x1 < x2 <= 416
    assert 0 <= y1 < y2 <= 416
    # Cell centre is around ((col+0.5)/13)*416, ((row+0.5)/13)*416.
    assert abs((x1 + x2) / 2 - (5.5 / 13) * 416) < 20
    assert abs((y1 + y2) / 2 - (4.5 / 13) * 416) < 20


def test_decode_yolov2_class_filter():
    xyxy, scores, cls = decode_yolov2(_v2_grid(), 0.5, class_ids=[1])
    assert len(scores) == 0


def test_decode_yolov5_objectness():
    arr = np.zeros((1, 2, 7), dtype=np.float32)
    arr[0, 0, :5] = [100, 100, 40, 60, 0.9]
    arr[0, 0, 5] = 0.8
    arr[0, 1, :5] = [200, 200, 20, 20, 0.1]
    arr[0, 1, 5] = 0.99
    xyxy, scores, cls = decode_yolov5(arr, 0.5)
    assert len(scores) == 1
    assert scores[0] == pytest.approx(0.72)
    assert cls[0] == 0
    assert xyxy[0].tolist() == [80.0, 70.0, 120.0, 130.0]


def test_decode_yolov8_rejects_short_channel():
    with pytest.raises(DetectionError):
        decode_yolov8(np.zeros((10, 4)), 0.1)


def test_family_inference_shapes():
    from aimlab.detection.yolo_onnx import YoloOnnxDetector

    detector = YoloOnnxDetector("unused.onnx", 640, 0.3, 0.5, [])
    assert detector._infer_family([1, 84, 8400]) == "yolov8"
    assert detector._infer_family([1, 25200, 85]) == "yolov5"
    assert detector._infer_family([1, 85, 25200]) == "yolov5"
    assert detector._infer_family([1, 125, 13, 13]) == "yolov2"
