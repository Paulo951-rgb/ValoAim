"""ONNX Runtime detection backend.

Recommended deployment path: export the user's Ultralytics checkpoint once
(``python -m valoaim.cli export-model models/best.pt``) and load ``best.onnx``.
The backend keeps one session in memory, letterboxes every frame, applies
per-class NMS and scales boxes back to the original resolution.
"""

from __future__ import annotations

import time
from pathlib import Path

import numpy as np

from valoaim.contracts import ModelInfo
from valoaim.detection.backend import RawDetection
from valoaim.detection.model_registry import (
    class_name_for,
    read_onnx_names,
    resolve_class_names,
)
from valoaim.detection.postprocess import decode_yolo_boxes, suppress
from valoaim.errors import InferenceError, ModelLoadError
from valoaim.geometry import clip_boxes, letterbox, scale_boxes
from valoaim.system import provider_device_label, select_onnx_providers


class OnnxDetectionBackend:
    name = "onnxruntime"

    def __init__(
        self,
        model_path: str | Path,
        *,
        input_size: int = 640,
        confidence_threshold: float = 0.5,
        iou_threshold: float = 0.5,
        provider_preference: str = "auto",
        intra_op_threads: int = 0,
        class_names: tuple[str, ...] = (),
    ) -> None:
        self.model_path = Path(model_path)
        self.input_size = int(input_size)
        self.confidence_threshold = float(confidence_threshold)
        self.iou_threshold = float(iou_threshold)
        self.provider_preference = provider_preference
        self.intra_op_threads = int(intra_op_threads)
        self._class_names = tuple(class_names)
        self._session = None
        self._input_name = ""
        self._providers: tuple[str, ...] = ()
        self._device = "CPU"
        self._num_classes: int | None = None

    @property
    def class_names(self) -> tuple[str, ...]:
        return self._class_names

    def load(self) -> ModelInfo:
        started = time.perf_counter()
        try:
            import onnxruntime as ort  # type: ignore
        except ImportError as exc:
            raise ModelLoadError(
                "onnxruntime is not installed; install the 'onnx' extra or use a .pt model"
            ) from exc
        if not self.model_path.is_file():
            raise ModelLoadError(f"ONNX model not found: {self.model_path}")
        options = ort.SessionOptions()
        if self.intra_op_threads > 0:
            options.intra_op_num_threads = self.intra_op_threads
        options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        providers = select_onnx_providers(self.provider_preference)
        try:
            self._session = ort.InferenceSession(
                str(self.model_path), sess_options=options, providers=providers
            )
        except Exception as exc:
            raise ModelLoadError(f"cannot load ONNX model {self.model_path.name}: {exc}") from exc

        self._providers = tuple(self._session.get_providers())
        self._device = provider_device_label(self._providers[0]) if self._providers else "CPU"
        input_meta = self._session.get_inputs()[0]
        self._input_name = input_meta.name
        shape = list(input_meta.shape)
        if len(shape) == 4 and isinstance(shape[2], int) and shape[2] > 0:
            if isinstance(shape[3], int) and shape[3] != shape[2]:
                raise ModelLoadError(
                    f"model expects a non-square input {shape[3]}x{shape[2]}; ValoAim uses square letterboxing"
                )
            self.input_size = int(shape[2])

        output_shape = list(self._session.get_outputs()[0].shape)
        if len(output_shape) == 3 and isinstance(output_shape[1], int):
            self._num_classes = int(output_shape[1]) - 4
        if not self._class_names:
            self._class_names = tuple(
                resolve_class_names(self.model_path, "onnx", self._num_classes)
            )
        if not self._class_names:
            self._class_names = tuple(read_onnx_names(self.model_path))
        load_ms = (time.perf_counter() - started) * 1000.0
        return ModelInfo(
            path=str(self.model_path),
            backend=self.name,
            device=self._device,
            input_size=self.input_size,
            class_names=self._class_names,
            providers=self._providers,
            load_ms=load_ms,
            notes=f"{len(self._class_names)} classes",
        )

    def infer(self, image: np.ndarray) -> list[RawDetection]:
        if self._session is None:
            raise InferenceError("ONNX backend used before load()")
        padded, ratio, pad = letterbox(image, self.input_size)
        if padded.ndim == 2:
            padded = np.stack([padded] * 3, axis=-1)
        blob = padded[:, :, ::-1].transpose(2, 0, 1)[None].astype(np.float32) / 255.0
        try:
            prediction = self._session.run(None, {self._input_name: blob})[0]
        except Exception as exc:
            raise InferenceError(f"ONNX inference failed: {exc}") from exc
        boxes, scores, class_ids = decode_yolo_boxes(
            prediction, self.confidence_threshold, self._num_classes
        )
        boxes = clip_boxes(scale_boxes(boxes, ratio, pad), image.shape[1], image.shape[0])
        boxes, scores, class_ids = suppress(boxes, scores, class_ids, self.iou_threshold)
        results: list[RawDetection] = []
        for (x1, y1, x2, y2), score, class_id in zip(boxes, scores, class_ids):
            if x2 - x1 <= 1e-6 or y2 - y1 <= 1e-6:
                continue
            results.append(
                RawDetection(
                    bbox_xyxy=(float(x1), float(y1), float(x2), float(y2)),
                    confidence=float(score),
                    class_id=int(class_id),
                )
            )
        return results

    def class_name(self, class_id: int) -> str:
        return class_name_for(class_id, list(self._class_names))

    def close(self) -> None:
        self._session = None
        self._input_name = ""
