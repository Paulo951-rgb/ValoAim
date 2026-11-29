"""Frame sources and the bounded latest-wins hand-off used by the runner."""

from __future__ import annotations

import threading
from typing import Protocol

from valoaim.contracts import Frame, SourceInfo


class FrameSource(Protocol):
    def open(self) -> SourceInfo: ...
    def read(self) -> Frame | None: ...
    def close(self) -> None: ...
    @property
    def info(self) -> SourceInfo: ...


class LatestSlot:
    """Thread-safe slot that keeps only the newest frame.

    ``put`` never blocks. When the consumer is late, the previous pending frame is
    discarded and counted. This is the required policy for aim assist: stale
    frames must not accumulate.
    """

    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._frame: Frame | None = None
        self._closed = False
        self._dropped = 0
        self._put_count = 0

    def put(self, frame: Frame) -> None:
        with self._condition:
            if self._closed:
                return
            if self._frame is not None:
                self._dropped += 1
            self._frame = frame
            self._put_count += 1
            self._condition.notify()

    def get(self, timeout_s: float = 0.25) -> Frame | None:
        with self._condition:
            if self._frame is None and not self._closed:
                self._condition.wait(timeout_s)
            frame, self._frame = self._frame, None
            return frame

    def close(self) -> None:
        with self._condition:
            self._closed = True
            self._condition.notify_all()

    @property
    def closed(self) -> bool:
        with self._condition:
            return self._closed

    @property
    def dropped(self) -> int:
        with self._condition:
            return self._dropped

    @property
    def put_count(self) -> int:
        with self._condition:
            return self._put_count
