"""YOLO ONNX detector adapter.

The pure post-processing (``decode_yolov8``, ``nms``, ``scale_boxes``) is real and
unit-tested here. The end-to-end inference path (model load + ONNX Runtime session)
is NOT validated in this environment: it needs a model file, the onnxruntime
package and (for GPU providers) the Windows target. ``validated_here`` is False.
"""

from __future__ import annotations

import numpy as np

from aimlab.contracts import Detection, Frame
from aimlab.detection.base import Detector
from aimlab.errors import DetectionError
from aimlab.geometry import iou_matrix
from aimlab.preprocess.ops import letterbox
from aimlab.system import select_providers


def decode_yolov8(
    pred: np.ndarray,
    conf_thr: float,
    class_ids: list[int] | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Decode raw YOLOv8 output into (xyxy, scores, class_ids) in input coords.

    Expects anchor-major shape ``(N, 4+nc)`` or ``(1, N, 4+nc)``. Callers that
    receive channel-major output ``(1, 4+nc, N)`` must transpose first. When
    ``class_ids`` is given, only those classes are kept (e.g. ``[0]`` for person).
    """
    arr = np.asarray(pred, dtype=float)
    if arr.ndim == 3:
        arr = arr[0]
    if arr.ndim != 2:
        raise DetectionError(f"unexpected YOLO output rank {arr.ndim}")
    if arr.shape[1] < 5:
        raise DetectionError(f"YOLO output has too few channels: {arr.shape}")
    boxes = arr[:, :4]
    cls_scores = arr[:, 4:]
    cls_ids = cls_scores.argmax(axis=1)
    scores = cls_scores[np.arange(arr.shape[0]), cls_ids]
    keep = scores >= conf_thr
    if class_ids:
        keep &= np.isin(cls_ids, np.asarray(class_ids, dtype=int))
    boxes, scores, cls_ids = boxes[keep], scores[keep], cls_ids[keep]
    xyxy = np.empty_like(boxes)
    xyxy[:, 0] = boxes[:, 0] - boxes[:, 2] / 2.0
    xyxy[:, 1] = boxes[:, 1] - boxes[:, 3] / 2.0
    xyxy[:, 2] = boxes[:, 0] + boxes[:, 2] / 2.0
    xyxy[:, 3] = boxes[:, 1] + boxes[:, 3] / 2.0
    return xyxy, scores, cls_ids


def _nms_single_class(boxes: np.ndarray, scores: np.ndarray, iou_thr: float) -> list[int]:
    order = scores.argsort()[::-1]
    keep: list[int] = []
    while order.size > 0:
        i = int(order[0])
        keep.append(i)
        if order.size == 1:
            break
        rest = order[1:]
        ious = iou_matrix(boxes[i : i + 1], boxes[rest])[0]
        order = rest[ious <= iou_thr]
    return keep


def nms(
    boxes: np.ndarray,
    scores: np.ndarray,
    iou_thr: float,
    class_ids: np.ndarray | list[int] | None = None,
) -> list[int]:
    """Greedy non-maximum suppression; returns kept indices.

    With ``class_ids``, suppression is per class (a person box never suppresses a
    different class); without it, suppression is class-agnostic.
    """
    boxes = np.asarray(boxes, dtype=float).reshape(-1, 4)
    scores = np.asarray(scores, dtype=float).reshape(-1)
    if class_ids is None:
        return _nms_single_class(boxes, scores, iou_thr)
    cls = np.asarray(class_ids).reshape(-1)
    if cls.size != scores.size:
        raise DetectionError("nms: class_ids and scores must have the same length")
    keep: list[int] = []
    for c in np.unique(cls):
        idx = np.where(cls == c)[0]
        local = _nms_single_class(boxes[idx], scores[idx], iou_thr)
        keep.extend(int(idx[i]) for i in local)
    keep.sort(key=lambda i: float(scores[i]), reverse=True)
    return keep


def scale_boxes(boxes: np.ndarray, ratio: float, pad: tuple[int, int]) -> np.ndarray:
    """Map boxes from letterboxed input coords back to original image coords."""
    b = np.asarray(boxes, dtype=float).copy()
    b[:, [0, 2]] = (b[:, [0, 2]] - pad[0]) / ratio
    b[:, [1, 3]] = (b[:, [1, 3]] - pad[1]) / ratio
    return b


def clip_boxes(boxes: np.ndarray, width: int, height: int) -> np.ndarray:
    """Clip xyxy boxes to the frame; boxes fully outside become zero-area."""
    b = np.asarray(boxes, dtype=float).copy()
    b[:, [0, 2]] = np.clip(b[:, [0, 2]], 0.0, float(width))
    b[:, [1, 3]] = np.clip(b[:, [1, 3]], 0.0, float(height))
    return b


class YoloOnnxDetector(Detector):
    name = "yolo_onnx"
    validated_here = False
    validated_on_target = False

    def __init__(self, model_path: str, input_size: int, conf_thr: float, iou_thr: float,
                 class_names: list[str], class_ids: list[int] | None = None,
                 providers: list[str] | None = None) -> None:
        self.model_path = model_path
        self.input_size = input_size
        self.conf_thr = conf_thr
        self.iou_thr = iou_thr
        self.class_names = class_names
        self.class_ids = list(class_ids or [])
        self.providers = list(providers or [])
        if self.class_ids and self.class_names:
            invalid = [c for c in self.class_ids if c < 0 or c >= len(self.class_names)]
            if invalid:
                raise DetectionError(
                    f"class_ids {invalid} out of range for class_names of length {len(self.class_names)}"
                )
        self._session = None
        self._input_name = ""

    def open(self) -> None:
        if not self.model_path:
            raise DetectionError("YoloOnnxDetector: model_path is empty")
        try:
            import onnxruntime as ort  # type: ignore
        except ImportError as exc:  # pragma: no cover - depends on environment
            raise DetectionError("onnxruntime is not installed; cannot run YOLO backend") from exc
        try:
            providers = self.providers or select_providers() or ort.get_available_providers()
            self._session = ort.InferenceSession(self.model_path, providers=providers)
            self._input_name = self._session.get_inputs()[0].name
        except Exception as exc:  # pragma: no cover - depends on model
            raise DetectionError(f"failed to load ONNX model {self.model_path}: {exc}") from exc

    def close(self) -> None:
        self._session = None
        self._input_name = ""

    def detect(self, frame: Frame) -> list[Detection]:
        if self._session is None:
            raise DetectionError("YoloOnnxDetector.detect called before open()")
        img, ratio, pad = letterbox(frame.image, self.input_size)
        blob = img[:, :, ::-1].transpose(2, 0, 1)[None].astype(np.float32) / 255.0
        pred = self._session.run(None, {self._input_name: blob})[0]
        if pred.ndim == 3:
            pred = pred[0]
        if pred.shape[0] < pred.shape[1]:  # channel-major (4+nc, N) -> (N, 4+nc)
            pred = pred.T
        xyxy, scores, cls_ids = decode_yolov8(pred, self.conf_thr, self.class_ids)
        xyxy = clip_boxes(scale_boxes(xyxy, ratio, pad), frame.width, frame.height)
        keep = nms(xyxy, scores, self.iou_thr, cls_ids)
        dets: list[Detection] = []
        for j, i in enumerate(keep):
            x1, y1, x2, y2 = xyxy[i]
            w, h = x2 - x1, y2 - y1
            if w <= 0 or h <= 0:
                continue
            dets.append(Detection(x=float(x1), y=float(y1), w=float(w), h=float(h),
                                  conf=float(scores[i]), temp_id=j, t_capture=frame.t_capture))
        return dets


COCO_POSE_NAMES = [
    "nose", "left_eye", "right_eye", "left_ear", "right_ear",
    "left_shoulder", "right_shoulder", "left_elbow", "right_elbow",
    "left_wrist", "right_wrist", "left_hip", "right_hip",
    "left_knee", "right_knee", "left_ankle", "right_ankle",
]


def decode_yolov8_pose(
    pred: np.ndarray,
    conf_thr: float,
    class_ids: list[int] | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Decode YOLOv8-pose output into boxes, scores, class ids and keypoints.

    Returns ``(xyxy, scores, class_ids, keypoints)`` where ``keypoints`` has shape
    ``(N, K, 3)`` = (x, y, confidence) in model input coordinates. The adapter
    supports the standard single-class YOLOv8-pose layout ``4 + 1 + 3*K``.
    """
    arr = np.asarray(pred, dtype=float)
    if arr.ndim == 3:
        arr = arr[0]
    if arr.ndim != 2:
        raise DetectionError(f"unexpected YOLO pose output rank {arr.ndim}")
    if (arr.shape[1] < 8 or (arr.shape[1] - 5) % 3 != 0) and (arr.shape[0] - 5) % 3 == 0:
        arr = arr.T
    if arr.shape[1] < 8 or (arr.shape[1] - 5) % 3 != 0:
        raise DetectionError(f"unexpected YOLO pose channel count: {arr.shape}")
    n_kpts = (arr.shape[1] - 5) // 3
    boxes = arr[:, :4]
    scores = arr[:, 4]
    kpts = arr[:, 5:].reshape(arr.shape[0], n_kpts, 3)
    cls_ids = np.zeros(arr.shape[0], dtype=int)
    keep = scores >= conf_thr
    if class_ids:
        keep &= np.isin(cls_ids, np.asarray(class_ids, dtype=int))
    boxes, scores, cls_ids, kpts = boxes[keep], scores[keep], cls_ids[keep], kpts[keep]
    xyxy = np.empty_like(boxes)
    xyxy[:, 0] = boxes[:, 0] - boxes[:, 2] / 2.0
    xyxy[:, 1] = boxes[:, 1] - boxes[:, 3] / 2.0
    xyxy[:, 2] = boxes[:, 0] + boxes[:, 2] / 2.0
    xyxy[:, 3] = boxes[:, 1] + boxes[:, 3] / 2.0
    return xyxy, scores, cls_ids, kpts


def scale_keypoints(kpts: np.ndarray, ratio: float, pad: tuple[int, int]) -> np.ndarray:
    """Map pose keypoints from letterboxed input coordinates to original pixels."""
    out = np.asarray(kpts, dtype=float).copy()
    if out.size == 0:
        return out
    out[:, :, 0] = (out[:, :, 0] - pad[0]) / ratio
    out[:, :, 1] = (out[:, :, 1] - pad[1]) / ratio
    return out


class YoloPoseOnnxDetector(Detector):
    """YOLOv8-pose ONNX adapter. Head keypoints feed ``HeadEstimator(mode='pose')``."""

    name = "yolo_pose_onnx"
    validated_here = False
    validated_on_target = False

    def __init__(
        self,
        model_path: str,
        input_size: int,
        conf_thr: float,
        iou_thr: float,
        class_names: list[str],
        class_ids: list[int] | None = None,
        keypoint_names: list[str] | None = None,
        providers: list[str] | None = None,
    ) -> None:
        self.model_path = model_path
        self.input_size = input_size
        self.conf_thr = conf_thr
        self.iou_thr = iou_thr
        self.class_names = class_names
        self.class_ids = list(class_ids or [])
        self.keypoint_names = list(keypoint_names or COCO_POSE_NAMES)
        self.providers = list(providers or [])
        self._session = None
        self._input_name = ""

    def open(self) -> None:
        if not self.model_path:
            raise DetectionError("YoloPoseOnnxDetector: model_path is empty")
        try:
            import onnxruntime as ort  # type: ignore
        except ImportError as exc:  # pragma: no cover - depends on environment
            raise DetectionError("onnxruntime is not installed; cannot run pose backend") from exc
        try:
            providers = self.providers or select_providers() or ort.get_available_providers()
            self._session = ort.InferenceSession(self.model_path, providers=providers)
            self._input_name = self._session.get_inputs()[0].name
        except Exception as exc:  # pragma: no cover - depends on model
            raise DetectionError(f"failed to load ONNX pose model {self.model_path}: {exc}") from exc

    def close(self) -> None:
        self._session = None
        self._input_name = ""

    def detect(self, frame: Frame) -> list[Detection]:
        if self._session is None:
            raise DetectionError("YoloPoseOnnxDetector.detect called before open()")
        img, ratio, pad = letterbox(frame.image, self.input_size)
        blob = img[:, :, ::-1].transpose(2, 0, 1)[None].astype(np.float32) / 255.0
        pred = self._session.run(None, {self._input_name: blob})[0]
        xyxy, scores, _cls, kpts = decode_yolov8_pose(pred, self.conf_thr, self.class_ids)
        xyxy = clip_boxes(scale_boxes(xyxy, ratio, pad), frame.width, frame.height)
        kpts = scale_keypoints(kpts, ratio, pad)
        if kpts.size:
            kpts[:, :, 0] = np.clip(kpts[:, :, 0], 0.0, float(frame.width))
            kpts[:, :, 1] = np.clip(kpts[:, :, 1], 0.0, float(frame.height))
        keep = nms(xyxy, scores, self.iou_thr, _cls)
        dets: list[Detection] = []
        for j, i in enumerate(keep):
            x1, y1, x2, y2 = xyxy[i]
            w, h = x2 - x1, y2 - y1
            if w <= 0 or h <= 0:
                continue
            points = tuple(
                (
                    self.keypoint_names[k] if k < len(self.keypoint_names) else f"kp{k}",
                    float(kpts[i, k, 0]),
                    float(kpts[i, k, 1]),
                    float(kpts[i, k, 2]),
                )
                for k in range(kpts.shape[1])
            )
            dets.append(
                Detection(
                    x=float(x1),
                    y=float(y1),
                    w=float(w),
                    h=float(h),
                    conf=float(scores[i]),
                    temp_id=j,
                    t_capture=frame.t_capture,
                    keypoints=points,
                )
            )
        return dets
