"""GUI controller: owns configuration and the live pipeline thread."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QObject, QThread, Signal

from aimlab.config.loader import ensure_default_config, load_config, save_config
from aimlab.config.schema import AppConfig
from aimlab.contracts import Frame, MetricsSnapshot
from aimlab.control.activation import make_activation
from aimlab.pipeline import ProcessResult
from aimlab.diagnostics import build_diagnostic_report
from aimlab.gui.workers import RunWorker

_log = logging.getLogger("aimlab.gui.controller")


class AimLabController(QObject):
    preview = Signal(object, object)          # Frame, ProcessResult
    stats = Signal(object, object)            # MetricsSnapshot, ProcessResult | None
    source_info = Signal(object)              # SourceInfo
    error = Signal(str)
    run_state_changed = Signal(bool, str)     # running, message

    def __init__(self, config_path: str | Path | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.config_path: Path | None = Path(config_path) if config_path else None
        if self.config_path is not None:
            self.cfg = ensure_default_config(self.config_path)
        else:
            self.cfg = AppConfig()
        self.latest_snapshot: MetricsSnapshot | None = None
        self.latest_result: ProcessResult | None = None
        self.latest_frame: Frame | None = None
        self.latest_source_info = None
        self.last_error: str | None = None
        self._worker: RunWorker | None = None
        self._thread: QThread | None = None
        self._running = False
        self._finished_message = ""

    @property
    def running(self) -> bool:
        return self._running

    def set_config(self, cfg: AppConfig, *, save: bool = True) -> Path | None:
        """Replace the in-memory config and optionally persist it atomically."""
        self.cfg = cfg.model_copy(deep=True)
        if save and self.config_path is not None:
            return save_config(self.cfg, self.config_path, backup=True)
        return None

    def reload_config(self) -> AppConfig:
        if self.config_path is None:
            raise RuntimeError("No config path configured")
        self.cfg = load_config(self.config_path)
        return self.cfg

    def start(
        self,
        source_name: str,
        scenario_name: str = "multi",
        replay_path: str = "",
        hold: bool = True,
        max_frames: int | None = None,
    ) -> None:
        if self._running:
            raise RuntimeError("A run is already active")
        worker = RunWorker(
            self.cfg,
            source_name=source_name,
            scenario_name=scenario_name,
            replay_path=replay_path,
            hold=hold,
            max_frames=max_frames,
            activation=make_activation(self.cfg.control.activation_key),
        )
        thread = QThread(self)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.preview.connect(self._on_preview)
        worker.stats.connect(self._on_stats)
        worker.info_ready.connect(self._on_info)
        worker.error.connect(self._on_error)
        worker.run_finished.connect(self._on_run_finished)
        worker.run_finished.connect(thread.quit)
        thread.finished.connect(self._on_thread_finished)
        self._worker = worker
        self._thread = thread
        self._running = True
        self.last_error = None
        self.run_state_changed.emit(True, f"starting {source_name}")
        thread.start()

    def stop(self) -> None:
        if self._worker is not None:
            self._worker.request_stop()
        if self._thread is not None:
            self._thread.quit()
            if not self._thread.wait(5000):
                _log.warning("worker thread did not stop within 5 s")

    def set_hold(self, hold: bool) -> None:
        if self._worker is not None:
            self._worker.set_hold(hold)

    def _on_preview(self, frame: Frame, result: ProcessResult) -> None:
        self.latest_frame = frame
        self.latest_result = result
        self.preview.emit(frame, result)

    def _on_stats(self, snapshot: MetricsSnapshot, result: ProcessResult | None) -> None:
        self.latest_snapshot = snapshot
        if result is not None:
            self.latest_result = result
        self.stats.emit(snapshot, result)

    def _on_info(self, info) -> None:
        self.latest_source_info = info
        self.source_info.emit(info)

    def _on_error(self, message: str) -> None:
        self.last_error = message
        _log.error("worker error: %s", message)
        self.error.emit(message)

    def _on_run_finished(self, processed: int) -> None:
        self._finished_message = f"finished ({processed} frames)"
        if self._thread is not None:
            self._thread.quit()

    def _on_thread_finished(self) -> None:
        thread = self._thread
        self._thread = None
        self._worker = None
        self._running = False
        if thread is not None:
            thread.deleteLater()
        self.run_state_changed.emit(False, self._finished_message or "stopped")

    def diagnostic_report(self) -> dict:
        return build_diagnostic_report(
            self.cfg,
            config_path=self.config_path,
            latest_snapshot=self.latest_snapshot,
            errors=[self.last_error] if self.last_error else [],
            run_state="running" if self._running else "idle",
        )
