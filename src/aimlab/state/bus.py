"""Thread-safe state transport primitives.

``LatestSlot`` implements latest-wins semantics: putting a new value overwrites any
unconsumed value and increments a drop counter. This is the bounded, non-blocking
hand-off used between the capture thread and the processing thread.
"""

from __future__ import annotations

import threading
from typing import Generic, TypeVar

T = TypeVar("T")


class LatestSlot(Generic[T]):
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._value: T | None = None
        self._has_value = False
        self._dropped = 0

    def put(self, value: T) -> None:
        with self._lock:
            if self._has_value:
                self._dropped += 1
            self._value = value
            self._has_value = True

    def get(self) -> T | None:
        """Return the latest value and clear the slot (None if empty)."""
        with self._lock:
            if not self._has_value:
                return None
            v = self._value
            self._value = None
            self._has_value = False
            return v

    def peek(self) -> T | None:
        with self._lock:
            return self._value if self._has_value else None

    @property
    def dropped(self) -> int:
        with self._lock:
            return self._dropped


class SnapshotBus(Generic[T]):
    """Holds the most recent snapshot for UI/log readers (never blocks writers)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._value: T | None = None

    def publish(self, value: T) -> None:
        with self._lock:
            self._value = value

    def latest(self) -> T | None:
        with self._lock:
            return self._value
