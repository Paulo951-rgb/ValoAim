"""Detector abstraction."""

from __future__ import annotations

from abc import ABC, abstractmethod

from aimlab.contracts import Detection, Frame


class Detector(ABC):
    name: str = "base"
    validated_here: bool = False
    validated_on_target: bool = False

    @abstractmethod
    def detect(self, frame: Frame) -> list[Detection]:
        """Return detections for one frame (coordinates in original frame pixels)."""

    def open(self) -> None:
        """Load model / allocate resources."""

    def close(self) -> None:
        """Release resources."""
