"""Detector factory (config -> Detector)."""

from __future__ import annotations

from aimlab.config.schema import DetectionConfig
from aimlab.detection.base import Detector
from aimlab.detection.color_blob import ColorBlobDetector
from aimlab.detection.yolo_onnx import YoloOnnxDetector, YoloPoseOnnxDetector
from aimlab.system import resolve_provider_chain


def make_detector(cfg: DetectionConfig) -> Detector:
    if cfg.backend == "color_blob":
        return ColorBlobDetector(cfg.blob_hsv_low, cfg.blob_hsv_high, cfg.blob_min_area, cfg.conf_threshold)
    if cfg.backend == "yolo_onnx":
        return YoloOnnxDetector(cfg.model_path, cfg.input_size, cfg.conf_threshold, cfg.nms_iou,
                                cfg.class_names, cfg.class_ids, resolve_provider_chain(cfg.provider))
    if cfg.backend == "yolo_pose_onnx":
        return YoloPoseOnnxDetector(cfg.model_path, cfg.input_size, cfg.conf_threshold, cfg.nms_iou,
                                    cfg.class_names, cfg.class_ids, cfg.keypoint_names,
                                    resolve_provider_chain(cfg.provider))
    raise ValueError(f"unknown detection backend {cfg.backend!r}")
