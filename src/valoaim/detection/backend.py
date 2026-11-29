"""Backend abstraction for the detection engine."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import numpy as np

from valoaim.contracts import ModelInfo


@dataclass(frozen=True, slots=True)
class RawDetection:
    """A backend result in original frame pixels, before engine-level filtering."""

    bbox_xyxy: tuple[float, float, float, float]
    confidence: float
    class_id: int


class DetectionBackend(Protocol):
    name: str

    def load(self) -> ModelInfo:
        """Load the model and return the *actually used* backend/device."""

    def infer(self, image: np.ndarray) -> list[RawDetection]:
        """Run inference on a BGR image (or gray). Return original-pixel boxes."""

    def close(self) -> None:
        """Release model resources."""

    @property
    def class_names(self) -> tuple[str, ...]:
        """Class names in model order."""
