"""Detection engine: one loaded backend, normalised detections, real timings.

The engine owns filtering and coordinate normalisation so backends stay simple.
It never mixes tracking with detection.
"""

from __future__ import annotations

import time
from typing import Iterable

import numpy as np

from valoaim.contracts import Detection, Frame, ModelInfo
from valoaim.detection.backend import DetectionBackend, RawDetection
from valoaim.detection.model_registry import class_name_for
from valoaim.errors import InferenceError, ModelLoadError
from valoaim.geometry import xyxy_to_bbox


class DetectionEngine:
    def __init__(
        self,
        backend: DetectionBackend,
        *,
        confidence_threshold: float = 0.5,
        class_filter: Iterable[str] | None = None,
    ) -> None:
        self.backend = backend
        self.confidence_threshold = float(confidence_threshold)
        self.class_filter = tuple(class_filter) if class_filter else ()
        self._info: ModelInfo | None = None
        self.frames = 0
        self.detections = 0
        self.errors = 0
        self.last_inference_ms = 0.0
        self.last_frame_size: tuple[int, int] | None = None
        self.resolution_changes = 0

    @property
    def loaded(self) -> bool:
        return self._info is not None

    @property
    def model_info(self) -> ModelInfo | None:
        return self._info

    def load(self) -> ModelInfo:
        info = self.backend.load()
        self._info = info
        self._apply_threshold_to_backend()
        return info

    def _apply_threshold_to_backend(self) -> None:
        if hasattr(self.backend, "confidence_threshold"):
            self.backend.confidence_threshold = self.confidence_threshold  # type: ignore[attr-defined]

    def set_confidence(self, value: float) -> None:
        self.confidence_threshold = float(value)
        self._apply_threshold_to_backend()

    def detect(self, frame: Frame) -> list[Detection]:
        if self._info is None:
            raise ModelLoadError("detection engine used before load()")
        if self.last_frame_size is not None and frame.size != self.last_frame_size:
            self.resolution_changes += 1
        self.last_frame_size = frame.size
        started = time.perf_counter()
        try:
            raw = self.backend.infer(frame.image)
        except InferenceError:
            self.errors += 1
            raise
        except Exception as exc:  # noqa: BLE001 - backend-specific failures become one type
            self.errors += 1
            raise InferenceError(f"detection failed on frame {frame.frame_id}: {exc}") from exc
        self.last_inference_ms = (time.perf_counter() - started) * 1000.0
        self.frames += 1
        out: list[Detection] = []
        for item in raw:
            if item.confidence < self.confidence_threshold:
                continue
            bbox = xyxy_to_bbox(np.asarray(item.bbox_xyxy, dtype=float))
            if bbox is None:
                continue
            try:
                bbox = bbox.clipped(frame.width, frame.height)
            except Exception:
                continue
            name = class_name_for(item.class_id, list(self.backend.class_names))
            if self.class_filter and name not in self.class_filter:
                continue
            out.append(
                Detection(
                    frame_id=frame.frame_id,
                    t_capture=frame.t_capture,
                    class_id=int(item.class_id),
                    class_name=name,
                    confidence=float(item.confidence),
                    bbox=bbox,
                )
            )
        out.sort(key=lambda d: d.confidence, reverse=True)
        self.detections += len(out)
        return out

    def close(self) -> None:
        self.backend.close()
        self._info = None


def engine_from_raw_backend(
    backend: DetectionBackend, confidence_threshold: float
) -> DetectionEngine:
    return DetectionEngine(backend, confidence_threshold=confidence_threshold)
