"""Detector factory (config -> Detector)."""

from __future__ import annotations

from aimlab.config.schema import DetectionConfig, PerformanceConfig, UnrealConfig
from aimlab.detection.base import Detector
from aimlab.detection.color_blob import ColorBlobDetector
from aimlab.detection.labels import read_names_file
from aimlab.detection.yolo_onnx import YoloOnnxDetector, YoloPoseOnnxDetector
from aimlab.system import resolve_provider_chain


def make_detector(
    cfg: DetectionConfig,
    performance: PerformanceConfig | None = None,
    unreal: UnrealConfig | None = None,
) -> Detector:
    perf = performance or PerformanceConfig()
    if cfg.backend == "unreal_native":
        if unreal is None:
            raise ValueError("unreal_native detector requires the UnrealConfig section")
        from aimlab.detection.unreal_native import UnrealNativeDetector
        return UnrealNativeDetector(unreal)
    if cfg.backend == "color_blob":
        return ColorBlobDetector(cfg.blob_hsv_low, cfg.blob_hsv_high, cfg.blob_min_area, cfg.conf_threshold)
    names = list(cfg.class_names)
    if not names and cfg.class_names_file:
        names = read_names_file(cfg.class_names_file)
    if cfg.backend == "yolo_onnx":
        return YoloOnnxDetector(cfg.model_path, cfg.input_size, cfg.conf_threshold, cfg.nms_iou,
                                names, cfg.class_ids, resolve_provider_chain(cfg.provider),
                                family=cfg.model_family,
                                intra_op_threads=perf.intra_op_threads,
                                inter_op_threads=perf.inter_op_threads,
                                execution_mode=perf.execution_mode,
                                graph_optimization=perf.graph_optimization)
    if cfg.backend == "yolo_pose_onnx":
        return YoloPoseOnnxDetector(cfg.model_path, cfg.input_size, cfg.conf_threshold, cfg.nms_iou,
                                    names, cfg.class_ids, cfg.keypoint_names,
                                    resolve_provider_chain(cfg.provider),
                                    intra_op_threads=perf.intra_op_threads,
                                    inter_op_threads=perf.inter_op_threads,
                                    execution_mode=perf.execution_mode,
                                    graph_optimization=perf.graph_optimization)
    raise ValueError(f"unknown detection backend {cfg.backend!r}")
