"""Capture page: choose a real frame source and start/stop the pipeline."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QThread
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QWidget,
)

from aimlab.capture.windows_enum import list_windows
from aimlab.gui.controller import AimLabController
from aimlab.gui.pages.base import Page
from aimlab.gui.widgets import PathEdit, StatusBadge, VideoPreview
from aimlab.gui.workers import AnalysisWorker
from aimlab.sim.scenarios import list_scenarios


class CapturePage(Page):
    def __init__(self, controller: AimLabController, parent: QWidget | None = None) -> None:
        super().__init__("Capture", "Real frames from the synthetic test scene or a recorded replay. Windows-only backends are explicit and blocked until validated.", controller, parent)

        form_box = QGroupBox("Source")
        form = QFormLayout(form_box)
        self.source_combo = QComboBox()
        for label, value in (
            ("Synthetic test scene (validated here)", "synthetic"),
            ("Replay images/video (validated here)", "replay"),
            ("Windows Graphics Capture (not validated)", "wgc"),
            ("DXGI Desktop Duplication (not validated)", "dxgi"),
        ):
            self.source_combo.addItem(label, value)
        form.addRow("Backend", self.source_combo)
        self.scenario_combo = QComboBox()
        self.scenario_combo.addItems(list_scenarios())
        self.scenario_combo.setCurrentText("multi")
        form.addRow("Scenario", self.scenario_combo)
        self.replay_edit = PathEdit("file", "Video or image (*.mp4 *.avi *.mkv *.png *.jpg *.jpeg *.bmp);;All files (*)")
        form.addRow("Replay path", self.replay_edit)
        self.window_edit = QLineEdit()
        self.window_edit.setPlaceholderText("Exact window title (Windows capture only)")
        form.addRow("Window title", self.window_edit)
        self.window_combo = QComboBox()
        self.window_combo.setMinimumWidth(260)
        self.window_combo.addItem("No window list (Windows only)", "")
        form.addRow("Detected windows", self.window_combo)
        window_actions = QHBoxLayout()
        self.refresh_windows_button = QPushButton("Refresh windows")
        self.refresh_windows_button.clicked.connect(self._refresh_windows)
        window_actions.addWidget(self.refresh_windows_button)
        window_actions.addStretch(1)
        form.addRow("", window_actions)
        self.region_edit = QLineEdit()
        self.region_edit.setPlaceholderText("Optional crop: left,top,right,bottom (empty = full frame)")
        form.addRow("Capture region", self.region_edit)
        self.fps_spin = QDoubleSpinBox()
        self.fps_spin.setRange(1.0, 1000.0)
        self.fps_spin.setDecimals(1)
        self.fps_spin.setValue(120.0)
        self.fps_spin.setSuffix(" FPS")
        form.addRow("Target FPS", self.fps_spin)
        self.loop_check = QCheckBox("Loop replay")
        self.loop_check.setChecked(True)
        form.addRow("", self.loop_check)
        self.body.addWidget(form_box)

        actions = QHBoxLayout()
        self.start_button = QPushButton("Start capture")
        self.start_button.setObjectName("primary")
        self.start_button.clicked.connect(self._start)
        self.stop_button = QPushButton("Stop")
        self.stop_button.setObjectName("danger")
        self.stop_button.setEnabled(False)
        self.stop_button.clicked.connect(controller.stop)
        self.status_badge = StatusBadge("not started", "neutral")
        self.analyze_button = QPushButton("Analyze file → report")
        self.analyze_button.clicked.connect(self._analyze)
        actions.addWidget(self.start_button)
        actions.addWidget(self.stop_button)
        actions.addWidget(self.analyze_button)
        actions.addWidget(self.status_badge)
        actions.addStretch(1)
        self.body.addLayout(actions)

        info_box = QGroupBox("Negotiated source")
        info_layout = QFormLayout(info_box)
        self.info_labels: dict[str, QLabel] = {}
        for key, label in (("name", "Backend"), ("resolution", "Resolution"),
                           ("fps", "Reported FPS"), ("live", "Live"),
                           ("here", "Validated here"), ("target", "Validated on target")):
            value = QLabel("—")
            info_layout.addRow(label, value)
            self.info_labels[key] = value
        self.body.addWidget(info_box)
        self.hint = QLabel()
        self.hint.setObjectName("warning")
        self.hint.setWordWrap(True)
        self.body.addWidget(self.hint)
        self.preview = VideoPreview()
        self.body.addWidget(self.preview, 1)

        self.source_combo.currentIndexChanged.connect(self._update_hint)
        self.window_combo.currentIndexChanged.connect(self._select_window)
        self._refresh_windows()
        self._update_hint()
        controller.preview.connect(self.preview.set_frame)
        controller.run_state_changed.connect(self._on_run_state)
        controller.source_info.connect(self._on_info)
        controller.error.connect(self._on_error)

    def _source(self) -> str:
        return str(self.source_combo.currentData())

    def _update_hint(self) -> None:
        source = self._source()
        synthetic = source == "synthetic"
        replay = source == "replay"
        self.scenario_combo.setEnabled(synthetic)
        self.replay_edit.setEnabled(replay)
        self.window_edit.setEnabled(source in ("wgc", "dxgi"))
        self.window_combo.setEnabled(source in ("wgc", "dxgi"))
        self.refresh_windows_button.setEnabled(source in ("wgc", "dxgi"))
        self.region_edit.setEnabled(source in ("wgc", "dxgi"))
        if source == "synthetic":
            self.hint.setText("Validated here: the synthetic scene renders real pixels and the pipeline processes them.")
            self.hint.setObjectName("success")
        elif source == "replay":
            self.hint.setText("Validated here: replay decodes real image files or video. No game process is touched.")
            self.hint.setObjectName("success")
        else:
            self.hint.setText(
                "Not validated: this backend requires Windows 11 and the game window. Starting it here "
                "raises an explicit NotValidatedOnTargetError; no fake frames are produced."
            )
            self.hint.setObjectName("danger")
        self.hint.style().unpolish(self.hint)
        self.hint.style().polish(self.hint)

    def _refresh_windows(self) -> None:
        current = self.window_edit.text().strip()
        self.window_combo.blockSignals(True)
        self.window_combo.clear()
        windows = list_windows()
        if windows:
            for window in windows:
                self.window_combo.addItem(
                    f"{window.title}  ({window.width}x{window.height})", window.title
                )
            if current:
                index = self.window_combo.findData(current)
                if index >= 0:
                    self.window_combo.setCurrentIndex(index)
        else:
            self.window_combo.addItem("No visible windows (Windows only)", "")
        self.window_combo.blockSignals(False)

    def _select_window(self, _index: int) -> None:
        title = str(self.window_combo.currentData() or "")
        if title:
            self.window_edit.setText(title)

    def _parse_region(self) -> list[int]:
        text = self.region_edit.text().strip()
        if not text:
            return []
        try:
            values = [int(x.strip()) for x in text.replace(";", ",").split(",") if x.strip()]
        except ValueError as exc:
            raise ValueError("Capture region must be four integers: left,top,right,bottom") from exc
        if len(values) != 4 or values[2] <= values[0] or values[3] <= values[1]:
            raise ValueError("Capture region must be left,top,right,bottom with right>left and bottom>top")
        return values

    def _start(self) -> None:
        source = self._source()
        if source == "replay" and not self.replay_edit.path():
            QMessageBox.warning(self, "Replay path missing", "Choose a video file or an image directory.")
            return
        if source in ("wgc", "dxgi") and not self.window_edit.text().strip():
            QMessageBox.warning(self, "Window title missing",
                                "Windows capture needs the exact title of the authorised game window.")
            return
        cfg = self.controller.cfg.model_copy(deep=True)
        cfg.capture.target_fps = float(self.fps_spin.value())
        cfg.capture.loop = self.loop_check.isChecked()
        cfg.capture.window_title = self.window_edit.text().strip()
        cfg.capture.replay_path = self.replay_edit.path()
        try:
            cfg.capture.capture_region = self._parse_region()
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid capture region", str(exc))
            return
        self.controller.set_config(cfg, save=False)
        try:
            self.controller.start(source, self.scenario_combo.currentText(),
                                  replay_path=self.replay_edit.path(),
                                  hold=True)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Cannot start capture", str(exc))

    def _analyze(self) -> None:
        path = self.replay_edit.path()
        if not path:
            QMessageBox.warning(self, "No input", "Choose a video, image or image directory in Replay path.")
            return
        if self.controller.running:
            QMessageBox.warning(self, "Run active", "Stop the live run before starting an offline analysis.")
            return
        stem = Path(path).stem or "input"
        out_dir = str(Path("artifacts") / f"analyze-{stem}")
        self.analyze_button.setEnabled(False)
        self.status_badge.set_state("analyzing…", "info")
        worker = AnalysisWorker(self.controller.cfg, path, out_dir)
        thread = QThread(self)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(self._analysis_finished)
        worker.error.connect(self._analysis_error)
        worker.finished.connect(thread.quit)
        worker.error.connect(thread.quit)
        thread.finished.connect(thread.deleteLater)
        self._analysis_thread = thread
        self._analysis_worker = worker
        thread.start()

    def _analysis_finished(self, report) -> None:
        self.analyze_button.setEnabled(True)
        self.status_badge.set_state("analysis done", "success")
        QMessageBox.information(
            self, "Analysis complete",
            f"Frames: {report.frames}\nDetections: {report.total_detections}\n"
            f"Tracks: {report.unique_track_ids}\nP50: {report.latency_p50_ms:.2f} ms\n"
            f"Report: {Path(report.annotated_output).parent / 'report.json' if report.annotated_output else 'n/a'}"
        )

    def _analysis_error(self, message: str) -> None:
        self.analyze_button.setEnabled(True)
        self.status_badge.set_state("analysis error", "danger")
        QMessageBox.critical(self, "Analysis failed", message)

    def _on_run_state(self, running: bool, message: str) -> None:
        self.start_button.setEnabled(not running)
        self.stop_button.setEnabled(running)
        self.status_badge.set_state("running" if running else "stopped",
                                    "success" if running else "neutral")
        self.status_badge.setToolTip(message)

    def _on_info(self, info) -> None:
        self.info_labels["name"].setText(info.name)
        self.info_labels["resolution"].setText(f"{info.width} × {info.height}")
        self.info_labels["fps"].setText(f"{info.fps:.1f}")
        self.info_labels["live"].setText(str(info.is_live))
        self.info_labels["here"].setText(str(info.validated_here))
        self.info_labels["target"].setText(str(info.validated_on_target))

    def _on_error(self, message: str) -> None:
        self.status_badge.set_state("error", "danger")
        self.status_badge.setToolTip(message)
        QMessageBox.critical(self, "Capture error", message)
