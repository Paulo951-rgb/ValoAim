"""YOLO output decoding and post-processing."""

from __future__ import annotations

import numpy as np

from valoaim.errors import InferenceError
from valoaim.geometry import nms_per_class


def decode_yolo_boxes(
    prediction: np.ndarray,
    confidence_threshold: float,
    num_classes: int | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Decode a YOLOv8/YOLO11 export into ``(xyxy, scores, class_ids)``.

    Accepts ``(1, 4+nc, N)`` (Ultralytics default) and ``(1, N, 4+nc)``.
    Coordinates are in model-input pixels; the caller scales them back.
    """
    arr = np.asarray(prediction, dtype=np.float32)
    if arr.ndim == 3:
        if arr.shape[0] != 1:
            raise InferenceError(f"expected batch size 1, got {arr.shape[0]}")
        arr = arr[0]
    if arr.ndim != 2:
        raise InferenceError(f"unexpected YOLO output rank {arr.ndim}")

    # Ultralytics emits channel-major (4+nc, N). Detect and transpose.
    if num_classes is not None and arr.shape[0] == 4 + num_classes:
        arr = arr.T
    elif num_classes is not None and arr.shape[1] == 4 + num_classes:
        pass
    elif arr.shape[0] < arr.shape[1] and arr.shape[0] <= 4 + 512:
        # Heuristic for custom exports with more anchors than channels.
        arr = arr.T
    if arr.shape[1] < 5:
        raise InferenceError(f"YOLO output has too few channels: {arr.shape}")

    boxes = arr[:, :4]
    class_scores = arr[:, 4:]
    class_ids = class_scores.argmax(axis=1)
    scores = class_scores[np.arange(arr.shape[0]), class_ids]
    keep = scores >= float(confidence_threshold)
    boxes, scores, class_ids = boxes[keep], scores[keep], class_ids[keep]
    xyxy = np.empty_like(boxes)
    xyxy[:, 0] = boxes[:, 0] - boxes[:, 2] / 2.0
    xyxy[:, 1] = boxes[:, 1] - boxes[:, 3] / 2.0
    xyxy[:, 2] = boxes[:, 0] + boxes[:, 2] / 2.0
    xyxy[:, 3] = boxes[:, 1] + boxes[:, 3] / 2.0
    return xyxy, scores, class_ids.astype(int)


def suppress(
    boxes_xyxy: np.ndarray,
    scores: np.ndarray,
    class_ids: np.ndarray,
    iou_threshold: float = 0.5,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    if boxes_xyxy.size == 0:
        return boxes_xyxy, scores, class_ids
    keep = nms_per_class(boxes_xyxy, scores, class_ids, iou_threshold)
    return boxes_xyxy[keep], scores[keep], class_ids[keep]
