"""Run a blocking callable in a QThread and return its result via a signal."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QObject, Signal, Slot


class FunctionWorker(QObject):
    finished = Signal(object)
    failed = Signal(str)

    def __init__(self, function: Callable[[], object]) -> None:
        super().__init__()
        self._function = function

    @Slot()
    def run(self) -> None:
        try:
            self.finished.emit(self._function())
        except Exception as exc:  # noqa: BLE001 - surfaced in the UI
            self.failed.emit(f"{type(exc).__name__}: {exc}")
