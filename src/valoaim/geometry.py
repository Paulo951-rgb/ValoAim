"""Geometry and image-shape helpers shared by detection and tracking."""

from __future__ import annotations

import cv2
import numpy as np

from valoaim.contracts import BBox


def iou_matrix(boxes_a: list[BBox], boxes_b: list[BBox]) -> np.ndarray:
    if not boxes_a or not boxes_b:
        return np.zeros((len(boxes_a), len(boxes_b)), dtype=float)
    a = np.array([b.as_xyxy() for b in boxes_a], dtype=float)
    b = np.array([b.as_xyxy() for b in boxes_b], dtype=float)
    ix1 = np.maximum(a[:, None, 0], b[None, :, 0])
    iy1 = np.maximum(a[:, None, 1], b[None, :, 1])
    ix2 = np.minimum(a[:, None, 2], b[None, :, 2])
    iy2 = np.minimum(a[:, None, 3], b[None, :, 3])
    inter = np.maximum(0.0, ix2 - ix1) * np.maximum(0.0, iy2 - iy1)
    area_a = (a[:, 2] - a[:, 0]) * (a[:, 3] - a[:, 1])
    area_b = (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1])
    union = area_a[:, None] + area_b[None, :] - inter
    return np.divide(inter, union, out=np.zeros_like(inter), where=union > 0.0)


def center_distance_matrix(boxes_a: list[BBox], boxes_b: list[BBox]) -> np.ndarray:
    if not boxes_a or not boxes_b:
        return np.zeros((len(boxes_a), len(boxes_b)), dtype=float)
    a = np.array([[b.center.x, b.center.y] for b in boxes_a], dtype=float)
    b = np.array([[b.center.x, b.center.y] for b in boxes_b], dtype=float)
    return np.linalg.norm(a[:, None, :] - b[None, :, :], axis=2)


def letterbox(image: np.ndarray, size: int, color: int = 114) -> tuple[np.ndarray, float, tuple[int, int]]:
    """Resize preserving aspect ratio and pad to ``size`` × ``size``.

    Returns the padded image, the applied scale and the (x, y) padding offset.
    """
    height, width = image.shape[:2]
    if height <= 0 or width <= 0:
        raise ValueError("letterbox received an empty image")
    ratio = min(size / height, size / width)
    new_w = int(round(width * ratio))
    new_h = int(round(height * ratio))
    resized = cv2.resize(image, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
    pad_x = (size - new_w) // 2
    pad_y = (size - new_h) // 2
    canvas = np.full((size, size, 3) if image.ndim == 3 else (size, size), color, dtype=image.dtype)
    canvas[pad_y : pad_y + new_h, pad_x : pad_x + new_w] = resized
    return canvas, ratio, (pad_x, pad_y)


def scale_boxes(
    boxes_xyxy: np.ndarray, ratio: float, pad: tuple[int, int]
) -> np.ndarray:
    """Map boxes from letterboxed input coordinates back to the source image."""
    out = np.asarray(boxes_xyxy, dtype=float).copy()
    out[:, [0, 2]] = (out[:, [0, 2]] - pad[0]) / ratio
    out[:, [1, 3]] = (out[:, [1, 3]] - pad[1]) / ratio
    return out


def clip_boxes(boxes_xyxy: np.ndarray, width: int, height: int) -> np.ndarray:
    out = np.asarray(boxes_xyxy, dtype=float).copy()
    out[:, [0, 2]] = np.clip(out[:, [0, 2]], 0.0, float(width))
    out[:, [1, 3]] = np.clip(out[:, [1, 3]], 0.0, float(height))
    return out


def xyxy_to_bbox(xyxy: np.ndarray) -> BBox | None:
    x1, y1, x2, y2 = (float(v) for v in xyxy)
    w, h = x2 - x1, y2 - y1
    if w <= 1e-6 or h <= 1e-6:
        return None
    return BBox(x1, y1, w, h)


def nms_per_class(
    boxes_xyxy: np.ndarray,
    scores: np.ndarray,
    class_ids: np.ndarray,
    iou_threshold: float,
) -> list[int]:
    """Greedy NMS inside each class; returns indices sorted by descending score."""
    keep: list[int] = []
    scores = np.asarray(scores, dtype=float)
    class_ids = np.asarray(class_ids, dtype=int)
    for class_id in np.unique(class_ids):
        idx = np.where(class_ids == class_id)[0]
        order = idx[np.argsort(scores[idx])[::-1]]
        while order.size:
            current = int(order[0])
            keep.append(current)
            if order.size == 1:
                break
            rest = order[1:]
            ious = _ious_one_to_many(boxes_xyxy[current], boxes_xyxy[rest])
            order = rest[ious <= iou_threshold]
    keep.sort(key=lambda i: float(scores[i]), reverse=True)
    return keep


def _ious_one_to_many(box: np.ndarray, boxes: np.ndarray) -> np.ndarray:
    x1, y1, x2, y2 = box
    ix1 = np.maximum(x1, boxes[:, 0])
    iy1 = np.maximum(y1, boxes[:, 1])
    ix2 = np.minimum(x2, boxes[:, 2])
    iy2 = np.minimum(y2, boxes[:, 3])
    inter = np.maximum(0.0, ix2 - ix1) * np.maximum(0.0, iy2 - iy1)
    area = (x2 - x1) * (y2 - y1)
    areas = (boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1])
    union = area + areas - inter
    return np.divide(inter, union, out=np.zeros_like(inter), where=union > 0.0)
