"""Deterministic colour-marker backend for the synthetic scene and tests.

This is **not** a character-recognition model. It performs real OpenCV work on the
synthetic scene, which encodes a class in the hue of a rectangle. It exists so the
whole capture → detection → tracking → targeting → assist chain can be exercised
without shipping third-party weights. The UI labels it ``synthetic_demo``.
"""

from __future__ import annotations

import cv2
import numpy as np

from valoaim.contracts import ModelInfo
from valoaim.detection.backend import RawDetection
from valoaim.detection.model_registry import VALORANT_CLASSES
from valoaim.errors import InferenceError


def _hue_ranges() -> dict[str, tuple[tuple[int, int], ...]]:
    return {
        "iso": ((85, 100),),
        "jett": ((100, 125),),
        "neon": ((125, 145),),
        "phoenix": ((10, 25),),
        "raze": ((0, 8), (170, 179)),
        "reyna": ((150, 170),),
        "waylay": ((25, 35),),
        "yoru": ((40, 85),),
    }


class SyntheticColorBackend:
    name = "synthetic_demo"

    def __init__(
        self,
        *,
        confidence_threshold: float = 0.5,
        min_area_px: int = 120,
        confidence_scale: float = 1.0,
    ) -> None:
        self.confidence_threshold = float(confidence_threshold)
        self.min_area_px = int(min_area_px)
        self.confidence_scale = float(confidence_scale)
        self._ranges = _hue_ranges()
        self._class_names = VALORANT_CLASSES

    @property
    def class_names(self) -> tuple[str, ...]:
        return self._class_names

    def load(self) -> ModelInfo:
        return ModelInfo(
            path="<synthetic>",
            backend=self.name,
            device="CPU",
            input_size=0,
            class_names=self._class_names,
            notes="synthetic colour markers — not a trained character model",
        )

    def infer(self, image: np.ndarray) -> list[RawDetection]:
        if image is None or image.size == 0:
            raise InferenceError("synthetic backend received an empty image")
        bgr = image if image.ndim == 3 else cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
        hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
        frame_area = float(bgr.shape[0] * bgr.shape[1])
        results: list[RawDetection] = []
        kernel = np.ones((3, 3), np.uint8)
        for class_id, name in enumerate(self._class_names):
            mask = np.zeros(hsv.shape[:2], dtype=np.uint8)
            for low, high in self._ranges.get(name, ()):
                mask |= cv2.inRange(hsv, (low, 120, 80), (high, 255, 255))
            if not mask.any():
                continue
            mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
            contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            for contour in contours:
                area = float(cv2.contourArea(contour))
                if area < self.min_area_px:
                    continue
                x, y, w, h = cv2.boundingRect(contour)
                confidence = min(0.99, 0.55 + 0.4 * (area / frame_area) ** 0.5)
                confidence = min(0.99, confidence * self.confidence_scale)
                if confidence < self.confidence_threshold:
                    continue
                results.append(
                    RawDetection(
                        bbox_xyxy=(float(x), float(y), float(x + w), float(y + h)),
                        confidence=confidence,
                        class_id=class_id,
                    )
                )
        results.sort(key=lambda d: d.confidence, reverse=True)
        return results

    def class_name(self, class_id: int) -> str:
        if 0 <= class_id < len(self._class_names):
            return self._class_names[class_id]
        return "unknown"

    def close(self) -> None:
        return None
