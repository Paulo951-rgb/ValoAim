"""Ultralytics ``.pt`` detection backend.

Loading a checkpoint keeps a PyTorch model in memory. This path is convenient
for development but slower on CPU than ONNX Runtime; the UI reports the actual
device and never claims GPU acceleration unless ``torch.cuda`` sees a device.
"""

from __future__ import annotations

import gc
import time
from pathlib import Path

import numpy as np

from valoaim.contracts import ModelInfo
from valoaim.detection.backend import RawDetection
from valoaim.errors import InferenceError, ModelLoadError
from valoaim.system import torch_device


class UltralyticsBackend:
    name = "ultralytics_pt"

    def __init__(
        self,
        model_path: str | Path,
        *,
        input_size: int = 640,
        confidence_threshold: float = 0.5,
        iou_threshold: float = 0.5,
    ) -> None:
        self.model_path = Path(model_path)
        self.input_size = int(input_size)
        self.confidence_threshold = float(confidence_threshold)
        self.iou_threshold = float(iou_threshold)
        self._model = None
        self._class_names: tuple[str, ...] = ()
        self._device = "CPU"

    @property
    def class_names(self) -> tuple[str, ...]:
        return self._class_names

    def load(self) -> ModelInfo:
        started = time.perf_counter()
        try:
            from ultralytics import YOLO  # type: ignore
        except ImportError as exc:
            raise ModelLoadError(
                "ultralytics/torch are not installed; install the 'pt' extra or export the model to ONNX"
            ) from exc
        if not self.model_path.is_file():
            raise ModelLoadError(f"checkpoint not found: {self.model_path}")
        device, label = torch_device()
        try:
            model = YOLO(str(self.model_path))
        except Exception as exc:
            raise ModelLoadError(f"cannot load checkpoint {self.model_path.name}: {exc}") from exc
        if getattr(model, "task", "detect") != "detect":
            raise ModelLoadError(
                f"checkpoint task is {getattr(model, 'task', '?')!r}; ValoAim needs a detect model"
            )
        names = model.names
        if isinstance(names, dict):
            self._class_names = tuple(str(names[k]) for k in sorted(names, key=lambda x: int(x)))
        elif isinstance(names, (list, tuple)):
            self._class_names = tuple(str(x) for x in names)
        else:
            self._class_names = ()
        self._model = model
        self._device = label
        load_ms = (time.perf_counter() - started) * 1000.0
        return ModelInfo(
            path=str(self.model_path),
            backend=self.name,
            device=label,
            input_size=self.input_size,
            class_names=self._class_names,
            providers=(f"torch:{device}",),
            load_ms=load_ms,
            notes=f"{len(self._class_names)} classes; PyTorch checkpoint",
        )

    def infer(self, image: np.ndarray) -> list[RawDetection]:
        if self._model is None:
            raise InferenceError("Ultralytics backend used before load()")
        device = "0" if self._device.startswith("CUDA") else "cpu"
        try:
            results = self._model.predict(
                image,
                conf=self.confidence_threshold,
                iou=self.iou_threshold,
                imgsz=self.input_size,
                device=device,
                verbose=False,
            )
        except Exception as exc:
            raise InferenceError(f"PyTorch inference failed: {exc}") from exc
        if not results:
            return []
        boxes = results[0].boxes
        if boxes is None or len(boxes) == 0:
            return []
        xyxy = boxes.xyxy.cpu().numpy()
        scores = boxes.conf.cpu().numpy()
        classes = boxes.cls.cpu().numpy().astype(int)
        return [
            RawDetection(
                bbox_xyxy=(float(b[0]), float(b[1]), float(b[2]), float(b[3])),
                confidence=float(s),
                class_id=int(c),
            )
            for b, s, c in zip(xyxy, scores, classes)
        ]

    def class_name(self, class_id: int) -> str:
        if 0 <= class_id < len(self._class_names):
            return self._class_names[class_id]
        return "unknown"

    def close(self) -> None:
        self._model = None
        gc.collect()
        try:
            import torch  # type: ignore

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass
