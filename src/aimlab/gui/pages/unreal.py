"""Unreal bridge page: connect, inspect exact actors, start the native pipeline."""

from __future__ import annotations

from PySide6.QtCore import QThread
from PySide6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from aimlab.gui.controller import AimLabController
from aimlab.gui.pages.base import Page
from aimlab.gui.widgets import Card, StatusBadge
from aimlab.gui.workers import UnrealProbeWorker


class UnrealPage(Page):
    def __init__(self, controller: AimLabController, parent: QWidget | None = None) -> None:
        super().__init__(
            "Unreal Bridge",
            "Native game integration. The game supplies actor identity, team, projection and "
            "head position; AimLab uses exact data instead of guessing from pixels. Commands "
            "are bounded degree deltas and only work in an authorized training session.",
            controller,
            parent,
        )
        self._thread: QThread | None = None
        self._worker: UnrealProbeWorker | None = None

        box = QGroupBox("Bridge configuration")
        form = QFormLayout(box)
        self.endpoint_edit = QLineEdit()
        self.endpoint_edit.setPlaceholderText("http://127.0.0.1:7777")
        form.addRow("Endpoint", self.endpoint_edit)
        self.token_edit = QLineEdit()
        self.token_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.token_edit.setPlaceholderText("shared local token (recommended)")
        form.addRow("Token", self.token_edit)
        self.allow_remote_check = QCheckBox("Allow non-loopback endpoint (not recommended)")
        form.addRow("", self.allow_remote_check)
        self.training_check = QCheckBox("Require training mode")
        form.addRow("", self.training_check)
        self.timeout_spin = QDoubleSpinBox()
        self.timeout_spin.setRange(10.0, 10_000.0)
        self.timeout_spin.setSuffix(" ms")
        form.addRow("HTTP timeout", self.timeout_spin)
        self.max_deg_spin = QDoubleSpinBox()
        self.max_deg_spin.setRange(0.05, 30.0)
        self.max_deg_spin.setDecimals(3)
        self.max_deg_spin.setSuffix(" °/tick")
        form.addRow("Max correction", self.max_deg_spin)
        self.heartbeat_spin = QDoubleSpinBox()
        self.heartbeat_spin.setRange(50.0, 60_000.0)
        self.heartbeat_spin.setSuffix(" ms")
        form.addRow("Heartbeat", self.heartbeat_spin)
        self.body.addWidget(box)

        actions = QHBoxLayout()
        self.save_button = QPushButton("Save bridge settings")
        self.save_button.clicked.connect(self._save)
        self.probe_button = QPushButton("Test connection (read-only)")
        self.probe_button.setObjectName("primary")
        self.probe_button.clicked.connect(self._probe)
        self.start_button = QPushButton("Start native pipeline")
        self.start_button.clicked.connect(self._start_native)
        self.stop_button = QPushButton("Stop")
        self.stop_button.setObjectName("danger")
        self.stop_button.setEnabled(False)
        self.stop_button.clicked.connect(controller.stop)
        self.badge = StatusBadge("not connected", "neutral")
        for widget in (self.save_button, self.probe_button, self.start_button,
                       self.stop_button, self.badge):
            actions.addWidget(widget)
        actions.addStretch(1)
        self.body.addLayout(actions)

        cards = QHBoxLayout()
        self.server_card = Card("Server", "—")
        self.mode_card = Card("Training", "—")
        self.auth_card = Card("Aim authorized", "—")
        self.latency_card = Card("Heartbeat", "—")
        for card in (self.server_card, self.mode_card, self.auth_card, self.latency_card):
            cards.addWidget(card)
        self.body.addLayout(cards)

        self.info_label = QLabel("No connection tested yet. Read-only probe sends no aim command.")
        self.info_label.setObjectName("muted")
        self.info_label.setWordWrap(True)
        self.body.addWidget(self.info_label)

        self.table = QTableWidget(0, 9)
        self.table.setHorizontalHeaderLabels(
            ["Actor", "Class", "Team", "Enemy", "Bot", "Alive", "Visible", "Distance m", "Head (x, y)"]
        )
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setAlternatingRowColors(True)
        self.body.addWidget(self.table, 1)

        controller.run_state_changed.connect(self._on_run_state)
        controller.stats.connect(self._on_stats)
        self._load_from_config()

    def _load_from_config(self) -> None:
        cfg = self.controller.cfg.unreal
        self.endpoint_edit.setText(cfg.endpoint)
        self.token_edit.setText(cfg.auth_token)
        self.allow_remote_check.setChecked(cfg.allow_remote)
        self.training_check.setChecked(cfg.require_training_mode)
        self.timeout_spin.setValue(cfg.timeout_ms)
        self.max_deg_spin.setValue(cfg.max_deg_per_tick)
        self.heartbeat_spin.setValue(cfg.heartbeat_ms)

    def _collect(self):
        cfg = self.controller.cfg.model_copy(deep=True)
        cfg.unreal.endpoint = self.endpoint_edit.text().strip()
        cfg.unreal.auth_token = self.token_edit.text()
        cfg.unreal.allow_remote = self.allow_remote_check.isChecked()
        cfg.unreal.require_training_mode = self.training_check.isChecked()
        cfg.unreal.timeout_ms = float(self.timeout_spin.value())
        cfg.unreal.max_deg_per_tick = float(self.max_deg_spin.value())
        cfg.unreal.heartbeat_ms = float(self.heartbeat_spin.value())
        return cfg

    def _save(self) -> None:
        try:
            cfg = self._collect()
            self.controller.set_config(cfg, save=True)
            self.badge.set_state("saved", "success")
            if not cfg.unreal.auth_token:
                self.info_label.setText(
                    "Saved. The token is empty; the bridge is loopback-only but unauthenticated. "
                    "Set a shared token before a real session."
                )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Invalid bridge configuration", str(exc))

    def _probe(self) -> None:
        if self._thread is not None:
            return
        try:
            cfg = self._collect()
            self.controller.set_config(cfg, save=True)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Invalid bridge configuration", str(exc))
            return
        self.probe_button.setEnabled(False)
        self.badge.set_state("probing…", "warning")
        worker = UnrealProbeWorker(cfg.unreal)
        thread = QThread(self)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(self._on_probe)
        worker.error.connect(self._on_probe_error)
        worker.finished.connect(thread.quit)
        worker.error.connect(thread.quit)
        thread.finished.connect(self._cleanup_thread)
        self._worker = worker
        self._thread = thread
        thread.start()

    def on_close(self) -> None:
        thread = self._thread
        if thread is not None and thread.isRunning():
            thread.quit()
            thread.wait(1000)

    def _cleanup_thread(self) -> None:
        thread = self._thread
        self._thread = None
        self._worker = None
        self.probe_button.setEnabled(True)
        if thread is not None:
            thread.deleteLater()

    def _on_probe(self, result: dict) -> None:
        hello = result["hello"]
        snap = result["snapshot"]
        self.badge.set_state("connected", "success")
        self.server_card.set_value(hello.server_name or "—", f"game {hello.game_version}")
        self.mode_card.set_value("training" if hello.training_mode else "not training",
                                 snap.map_name or "—")
        self.auth_card.set_value("yes" if hello.training_authorized else "read-only")
        self.latency_card.set_value(f"{result['heartbeat_ms']:.1f} ms")
        self.info_label.setText(
            f"Protocol {hello.protocol} v{hello.protocol_version}; "
            f"{snap.camera.width}x{snap.camera.height} @ {snap.camera.fov_h_deg:.1f}° hFOV; "
            f"{len(snap.actors)} actor(s). The probe sent no aim command."
        )
        self.table.setRowCount(len(snap.actors))
        for row, actor in enumerate(snap.actors):
            values = [
                str(actor.actor_id), actor.class_name, actor.team,
                str(actor.is_enemy), str(actor.is_bot), str(actor.alive),
                str(actor.visible),
                "—" if actor.distance_m is None else f"{actor.distance_m:.1f}",
                f"{actor.head_screen[0]:.1f}, {actor.head_screen[1]:.1f}",
            ]
            for col, value in enumerate(values):
                self.table.setItem(row, col, QTableWidgetItem(value))

    def _on_probe_error(self, message: str) -> None:
        self.badge.set_state("error", "danger")
        self.info_label.setText(message)
        QMessageBox.critical(self, "Unreal bridge unavailable", message)

    def _start_native(self) -> None:
        if self.controller.running:
            QMessageBox.warning(self, "Pipeline running", "Stop the current run first.")
            return
        try:
            cfg = self._collect()
            cfg.capture.source = "unreal"
            cfg.detection.backend = "unreal_native"
            cfg.control.backend = "unreal"
            cfg.target.require_enemy = True
            self.controller.set_config(cfg, save=True)
            self.controller.start("unreal", "multi", hold=True)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Cannot start native pipeline", str(exc))

    def _on_run_state(self, running: bool, _message: str) -> None:
        self.start_button.setEnabled(not running)
        self.stop_button.setEnabled(running)
        if running:
            self.badge.set_state("native run", "success")

    def _on_stats(self, _snap, result) -> None:
        if result is None:
            return
        if result.target is not None and result.target.valid:
            self.info_label.setText(
                f"Target #{result.target.track_id} head=({result.target.head_x:.1f}, "
                f"{result.target.head_y:.1f}) conf={result.target.conf:.3f}; "
                f"state={result.assist_state.value}"
            )
