"""Aim sink abstraction — where corrections are delivered."""

from __future__ import annotations

from abc import ABC, abstractmethod

from aimlab.contracts import AimCommand


class AimSink(ABC):
    name: str = "base"
    supports_degrees: bool = False
    validated_here: bool = False
    validated_on_target: bool = False

    @abstractmethod
    def apply(self, command: AimCommand) -> AimCommand:
        """Deliver one aim command; return the command with ``applied``/``note`` set."""

    def close(self) -> None:
        """Release resources."""
