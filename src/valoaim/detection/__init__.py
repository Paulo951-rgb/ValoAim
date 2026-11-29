"""Detection layer: model discovery, backends and the detection engine."""

from valoaim.detection.engine import DetectionEngine
from valoaim.detection.factory import build_engine, export_onnx
from valoaim.detection.model_registry import VALORANT_CLASSES

__all__ = ["DetectionEngine", "build_engine", "export_onnx", "VALORANT_CLASSES"]
