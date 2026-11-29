"""Capture source abstraction.

A ``FrameSource`` yields ``Frame`` objects with monotonic capture timestamps. It is
the single seam where synthetic, replay and (future) real Windows capture plug in.

Backends that cannot run in the current environment must raise
``NotValidatedOnTargetError`` from ``open()`` instead of returning fake frames.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from aimlab.contracts import Frame


@dataclass(frozen=True, slots=True)
class SourceInfo:
    name: str
    width: int
    height: int
    fps: float
    is_live: bool
    validated_here: bool
    validated_on_target: bool


class FrameSource(ABC):
    """Base class for every capture backend."""

    info: SourceInfo

    @abstractmethod
    def open(self) -> None:
        """Acquire resources. Raise CaptureUnavailableError on failure."""

    @abstractmethod
    def read(self) -> Frame | None:
        """Return the next frame, or None when the source is exhausted."""

    def close(self) -> None:
        """Release resources. Idempotent."""

    def __enter__(self) -> "FrameSource":
        self.open()
        return self

    def __exit__(self, *exc) -> None:
        self.close()
