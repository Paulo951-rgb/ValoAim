import numpy as np
import pytest

from aimlab.contracts import Frame
from aimlab.detection.color_blob import ColorBlobDetector
from aimlab.detection.yolo_onnx import (
    YoloOnnxDetector,
    YoloPoseOnnxDetector,
    clip_boxes,
    decode_yolov8,
    decode_yolov8_pose,
    nms,
    scale_boxes,
    scale_keypoints,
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


def test_yolo_decode_class_filter():
    pred = np.array([[[100, 50, 40, 20, 0.9, 0.1],
                      [300, 50, 20, 20, 0.1, 0.8]]], dtype=float)
    xyxy, scores, cls = decode_yolov8(pred, conf_thr=0.5, class_ids=[0])
    assert len(xyxy) == 1
    assert cls.tolist() == [0]
    assert scores.tolist() == pytest.approx([0.9])


def test_nms_per_class_keeps_same_box_of_other_class():
    boxes = np.array([[0, 0, 10, 10], [0, 0, 10, 10]], dtype=float)
    scores = np.array([0.9, 0.8])
    assert nms(boxes, scores, iou_thr=0.5) == [0]
    assert nms(boxes, scores, iou_thr=0.5, class_ids=[0, 1]) == [0, 1]


def test_nms_rejects_mismatched_class_ids():
    boxes = np.array([[0, 0, 10, 10]], dtype=float)
    with pytest.raises(DetectionError):
        nms(boxes, np.array([0.9]), iou_thr=0.5, class_ids=[0, 1])


def test_clip_boxes_to_frame():
    boxes = np.array([[-5, -5, 10, 10], [120, 70, 140, 90]], dtype=float)
    out = clip_boxes(boxes, width=100, height=50)
    assert out[0].tolist() == pytest.approx([0, 0, 10, 10])
    assert out[1].tolist() == pytest.approx([100, 50, 100, 50])


def test_yolo_rejects_out_of_range_class_id():
    with pytest.raises(DetectionError):
        YoloOnnxDetector("model.onnx", 640, 0.25, 0.5, ["person"], class_ids=[1])


def test_yolo_pose_decode_channel_major():
    pred = np.zeros((56, 2), dtype=float)
    pred[:4, 0] = [100, 50, 40, 20]
    pred[4, 0] = 0.9
    pred[5:, 0] = 1.0
    xyxy, scores, cls, kpts = decode_yolov8_pose(pred, conf_thr=0.5)
    assert xyxy[0].tolist() == pytest.approx([80, 40, 120, 60])
    assert scores.tolist() == pytest.approx([0.9])
    assert cls.tolist() == [0]
    assert kpts.shape == (1, 17, 3)
    assert kpts[0, 0].tolist() == pytest.approx([1.0, 1.0, 1.0])


def test_scale_keypoints_to_original():
    kpts = np.array([[[10.0, 20.0, 0.9]]], dtype=float)
    out = scale_keypoints(kpts, ratio=0.5, pad=(10, 20))
    assert out[0, 0].tolist() == pytest.approx([0.0, 0.0, 0.9])


def test_pose_detector_requires_model():
    with pytest.raises(DetectionError):
        YoloPoseOnnxDetector("", 640, 0.25, 0.5, ["person"]).open()
