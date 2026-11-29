"""YOLO ONNX detector adapters.

Supported families: YOLOv8/YOLO11 boxes, YOLOv8/YOLO11 pose keypoints, YOLOv5 and
the classic YOLOv2 grid. Post-processing is unit-tested, and the end-to-end path is
exercised with real YOLO11n/YOLO11n-pose ONNX files on real images and video in
``tests/integration/test_real_model.py``. GPU providers and Windows capture remain
target-dependent.
"""

from __future__ import annotations

import logging

import numpy as np

from aimlab.contracts import Detection, Frame
from aimlab.detection.base import Detector
from aimlab.detection.labels import resolve_class_names
from aimlab.errors import DetectionError
from aimlab.geometry import iou_matrix
from aimlab.preprocess.ops import letterbox
from aimlab.system import select_providers

_log = logging.getLogger("aimlab.detection.yolo")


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


YOLOV2_ANCHORS = np.array(
    [[0.57273, 0.677385], [1.87446, 2.06253], [3.33843, 5.47434],
     [7.88282, 3.52778], [9.77052, 9.16828]],
    dtype=np.float32,
)


def _sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(x, -60.0, 60.0)))


def _session_options(ort, *, intra_op_threads: int, inter_op_threads: int,
                     execution_mode: str, graph_optimization: str):
    options = ort.SessionOptions()
    if intra_op_threads > 0:
        options.intra_op_num_threads = int(intra_op_threads)
    if inter_op_threads > 0:
        options.inter_op_num_threads = int(inter_op_threads)
    if execution_mode == "parallel":
        options.execution_mode = ort.ExecutionMode.ORT_PARALLEL
    levels = {
        "all": ort.GraphOptimizationLevel.ORT_ENABLE_ALL,
        "basic": ort.GraphOptimizationLevel.ORT_ENABLE_BASIC,
        "extended": ort.GraphOptimizationLevel.ORT_ENABLE_EXTENDED,
        "disabled": ort.GraphOptimizationLevel.ORT_DISABLE_ALL,
    }
    options.graph_optimization_level = levels.get(graph_optimization, levels["all"])
    return options


def decode_yolov2(
    pred: np.ndarray,
    conf_thr: float,
    class_ids: list[int] | None = None,
    anchors: np.ndarray = YOLOV2_ANCHORS,
    input_size: float = 416.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Decode the classic YOLOv2 grid ``(A, 5+nc, gh, gw)`` into input-coordinate boxes.

    The ONNX Model Zoo TinyYOLOv2 export expects raw 0..255 RGB input and emits
    ``(1, 125, 13, 13)``. Coordinates are converted back to 0..input_size pixels so
    the same letterbox scale-back path as YOLOv8 can be used.
    """
    arr = np.asarray(pred, dtype=np.float32)
    if arr.ndim == 4:
        arr = arr[0]
    if arr.ndim != 3:
        raise DetectionError(f"unexpected YOLOv2 output rank {arr.ndim}")
    anchors = np.asarray(anchors, dtype=np.float32)
    n_anchor = anchors.shape[0]
    if arr.shape[0] % n_anchor != 0:
        raise DetectionError(f"YOLOv2 output has {arr.shape[0]} channels, not divisible by {n_anchor} anchors")
    per_anchor = arr.shape[0] // n_anchor
    n_classes = per_anchor - 5
    if n_classes <= 0:
        raise DetectionError("YOLOv2 output has no class channels")
    gh, gw = arr.shape[1], arr.shape[2]
    grid = arr.reshape(n_anchor, per_anchor, gh, gw)
    gy, gx = np.meshgrid(np.arange(gh), np.arange(gw), indexing="ij")
    tx, ty = _sigmoid(grid[:, 0]), _sigmoid(grid[:, 1])
    tw, th = grid[:, 2], grid[:, 3]
    obj = _sigmoid(grid[:, 4])
    x = (tx + gx[None]) / gw
    y = (ty + gy[None]) / gh
    w = np.exp(np.clip(tw, -10.0, 10.0)) * anchors[:, 0, None, None] / gw
    h = np.exp(np.clip(th, -10.0, 10.0)) * anchors[:, 1, None, None] / gh
    probs = _sigmoid(grid[:, 5:])
    cls_ids = probs.argmax(axis=1)
    scores = obj * np.take_along_axis(probs, cls_ids[:, None], axis=1)[:, 0]
    keep = scores >= conf_thr
    if class_ids:
        keep &= np.isin(cls_ids, np.asarray(class_ids, dtype=int))
    x, y, w, h = x[keep], y[keep], w[keep], h[keep]
    scores, cls_ids = scores[keep], cls_ids[keep]
    xyxy = np.stack([x - w / 2.0, y - h / 2.0, x + w / 2.0, y + h / 2.0], axis=1)
    xyxy *= float(input_size)
    return xyxy, scores, cls_ids


def decode_yolov5(
    pred: np.ndarray,
    conf_thr: float,
    class_ids: list[int] | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Decode YOLOv5 ``(N, 5+nc)`` output with an explicit objectness channel."""
    arr = np.asarray(pred, dtype=np.float64)
    if arr.ndim == 3:
        arr = arr[0]
    if arr.ndim != 2 or arr.shape[1] < 6:
        raise DetectionError(f"unexpected YOLOv5 output shape {arr.shape}")
    boxes = arr[:, :4]
    obj = arr[:, 4]
    cls_scores = arr[:, 5:]
    cls_ids = cls_scores.argmax(axis=1)
    scores = obj * cls_scores[np.arange(arr.shape[0]), cls_ids]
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


class YoloOnnxDetector(Detector):
    """Generic YOLO ONNX detector supporting YOLOv8/YOLO11, YOLOv5 and YOLOv2 grids."""

    name = "yolo_onnx"
    validated_here = True
    validated_on_target = False

    def __init__(self, model_path: str, input_size: int, conf_thr: float, iou_thr: float,
                 class_names: list[str], class_ids: list[int] | None = None,
                 providers: list[str] | None = None, family: str = "auto",
                 intra_op_threads: int = 0, inter_op_threads: int = 0,
                 execution_mode: str = "sequential", graph_optimization: str = "all") -> None:
        self.model_path = model_path
        self.input_size = input_size
        self.conf_thr = conf_thr
        self.iou_thr = iou_thr
        self.class_names = list(class_names)
        self.class_ids = list(class_ids or [])
        self.providers = list(providers or [])
        self.family = family
        self._family = family
        self.intra_op_threads = int(intra_op_threads)
        self.inter_op_threads = int(inter_op_threads)
        self.execution_mode = execution_mode
        self.graph_optimization = graph_optimization
        if self.class_ids and self.class_names:
            self._check_class_ids()
        self._session = None
        self._input_name = ""

    def _check_class_ids(self) -> None:
        invalid = [c for c in self.class_ids if c < 0 or c >= len(self.class_names)]
        if invalid:
            raise DetectionError(
                f"class_ids {invalid} out of range for class_names of length {len(self.class_names)}"
            )

    def _apply_static_input_size(self, shape: list) -> None:
        if len(shape) != 4:
            return
        height, width = shape[2], shape[3]
        if isinstance(height, int) and isinstance(width, int) and height > 0 and width > 0:
            if height != width:
                raise DetectionError(f"model expects a non-square input {width}x{height}; AimLab uses square letterboxing")
            if self.input_size != height:
                _log.warning("model has a fixed %dx%d input; overriding input_size=%d", height, width, self.input_size)
                self.input_size = int(height)

    def _infer_family(self, output_shape: list) -> str:
        if self.family != "auto":
            return self.family
        if len(output_shape) == 4:
            return "yolov2"
        if len(output_shape) == 3:
            # A 85-channel COCO output is YOLOv5 (4 box + objectness + 80 classes).
            # Custom YOLOv5 exports are ambiguous by shape; set family explicitly.
            if 85 in output_shape[1:3]:
                return "yolov5"
        return "yolov8"

    def open(self) -> None:
        if not self.model_path:
            raise DetectionError("YoloOnnxDetector: model_path is empty")
        try:
            import onnxruntime as ort  # type: ignore
        except ImportError as exc:  # pragma: no cover - depends on environment
            raise DetectionError("onnxruntime is not installed; cannot run YOLO backend") from exc
        try:
            providers = self.providers or select_providers() or ort.get_available_providers()
            options = _session_options(
                ort, intra_op_threads=self.intra_op_threads,
                inter_op_threads=self.inter_op_threads,
                execution_mode=self.execution_mode,
                graph_optimization=self.graph_optimization,
            )
            self._session = ort.InferenceSession(self.model_path, sess_options=options, providers=providers)
            input_meta = self._session.get_inputs()[0]
            self._input_name = input_meta.name
            self._apply_static_input_size(list(input_meta.shape))
            self._family = self._infer_family(list(self._session.get_outputs()[0].shape))
        except Exception as exc:  # pragma: no cover - depends on model
            raise DetectionError(f"failed to load ONNX model {self.model_path}: {exc}") from exc
        n_classes = None
        shape = list(self._session.get_outputs()[0].shape)
        if self._family == "yolov2" and len(shape) == 4 and isinstance(shape[1], int):
            n_classes = shape[1] // 5 - 5
        elif len(shape) == 3:
            dims = [d for d in shape[1:3] if isinstance(d, int)]
            if dims:
                channels = min(dims)
                n_classes = channels - (5 if self._family == "yolov5" else 4)
        self.class_names = resolve_class_names(self.model_path, self.class_names, n_classes)
        if self.class_ids and self.class_names:
            self._check_class_ids()

    def close(self) -> None:
        self._session = None
        self._input_name = ""

    def _class_name(self, class_id: int) -> str:
        return self.class_names[class_id] if 0 <= class_id < len(self.class_names) else f"class_{class_id}"

    def detect(self, frame: Frame) -> list[Detection]:
        if self._session is None:
            raise DetectionError("YoloOnnxDetector.detect called before open()")
        img, ratio, pad = letterbox(frame.image, self.input_size)
        rgb = img[:, :, ::-1]
        if self._family == "yolov2":
            blob = rgb.transpose(2, 0, 1)[None].astype(np.float32)
        else:
            blob = rgb.transpose(2, 0, 1)[None].astype(np.float32) / 255.0
        pred = self._session.run(None, {self._input_name: blob})[0]
        if self._family == "yolov2":
            xyxy, scores, cls_ids = decode_yolov2(
                pred, self.conf_thr, self.class_ids, input_size=float(self.input_size)
            )
        elif self._family == "yolov5":
            arr = pred[0] if pred.ndim == 3 else pred
            if arr.shape[0] < arr.shape[1]:
                arr = arr.T
            xyxy, scores, cls_ids = decode_yolov5(arr, self.conf_thr, self.class_ids)
        else:
            arr = pred[0] if pred.ndim == 3 else pred
            if arr.shape[0] < arr.shape[1]:
                arr = arr.T
            xyxy, scores, cls_ids = decode_yolov8(arr, self.conf_thr, self.class_ids)
        xyxy = clip_boxes(scale_boxes(xyxy, ratio, pad), frame.width, frame.height)
        keep = nms(xyxy, scores, self.iou_thr, cls_ids)
        dets: list[Detection] = []
        for j, i in enumerate(keep):
            x1, y1, x2, y2 = xyxy[i]
            w, h = x2 - x1, y2 - y1
            if w <= 0 or h <= 0:
                continue
            dets.append(Detection(
                x=float(x1), y=float(y1), w=float(w), h=float(h),
                conf=float(scores[i]), temp_id=j, t_capture=frame.t_capture,
                class_name=self._class_name(int(cls_ids[i])),
            ))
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
    """YOLOv8/YOLO11-pose ONNX adapter. Head keypoints feed ``HeadEstimator(mode='pose')``."""

    name = "yolo_pose_onnx"
    validated_here = True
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
        intra_op_threads: int = 0, inter_op_threads: int = 0,
        execution_mode: str = "sequential", graph_optimization: str = "all",
    ) -> None:
        self.model_path = model_path
        self.input_size = input_size
        self.conf_thr = conf_thr
        self.iou_thr = iou_thr
        self.class_names = list(class_names)
        self.class_ids = list(class_ids or [])
        self.keypoint_names = list(keypoint_names or COCO_POSE_NAMES)
        self.providers = list(providers or [])
        self.intra_op_threads = int(intra_op_threads)
        self.inter_op_threads = int(inter_op_threads)
        self.execution_mode = execution_mode
        self.graph_optimization = graph_optimization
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
            options = _session_options(
                ort, intra_op_threads=self.intra_op_threads,
                inter_op_threads=self.inter_op_threads,
                execution_mode=self.execution_mode,
                graph_optimization=self.graph_optimization,
            )
            self._session = ort.InferenceSession(self.model_path, sess_options=options, providers=providers)
            input_meta = self._session.get_inputs()[0]
            self._input_name = input_meta.name
            shape = list(input_meta.shape)
            if len(shape) == 4 and isinstance(shape[2], int) and shape[2] > 0:
                if self.input_size != shape[2]:
                    _log.warning("pose model has a fixed %dx%d input; overriding input_size=%d",
                                 shape[2], shape[3], self.input_size)
                    self.input_size = int(shape[2])
            self.class_names = self.class_names or ["person"]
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
            cid = int(_cls[i]) if len(_cls) else 0
            cname = self.class_names[cid] if 0 <= cid < len(self.class_names) else f"class_{cid}"
            dets.append(
                Detection(
                    x=float(x1),
                    y=float(y1),
                    w=float(w),
                    h=float(h),
                    conf=float(scores[i]),
                    temp_id=j,
                    t_capture=frame.t_capture,
                    class_name=cname,
                    keypoints=points,
                )
            )
        return dets
