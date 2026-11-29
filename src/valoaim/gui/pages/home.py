"""Home page: one clear answer to 'is the vision pipeline working?'."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from valoaim.app.controller import ApplicationController
from valoaim.contracts import MetricsSnapshot, RunState
from valoaim.gui import theme
from valoaim.gui.pages.base import Page
from valoaim.gui.widgets import ActivityIndicator, Card, CheckRow, InfoRow, StatTile, StatusPill


class HomePage(Page):
    start_requested = Signal()
    stop_requested = Signal()
    refresh_checks_requested = Signal()

    def __init__(self, controller: ApplicationController, parent: QWidget | None = None) -> None:
        super().__init__(controller, parent)
        self.add_heading(
            "Accueil",
            "Vision externe : capture Windows, détection des agents, suivi et analyse du viseur.",
        )

        top = QHBoxLayout()
        top.setSpacing(14)
        self.state_card = Card()
        state_layout = QVBoxLayout()
        state_layout.setSpacing(10)
        header = QHBoxLayout()
        self.indicator = ActivityIndicator()
        self.state_label = QLabel("INACTIF")
        self.state_label.setObjectName("bigState")
        header.addWidget(self.indicator)
        header.addWidget(self.state_label)
        header.addStretch(1)
        self.run_pill = StatusPill("arrêté", "neutral")
        header.addWidget(self.run_pill)
        state_layout.addLayout(header)
        self.state_hint = QLabel("L'analyse n'est pas démarrée.")
        self.state_hint.setObjectName("muted")
        self.state_hint.setWordWrap(True)
        state_layout.addWidget(self.state_hint)
        self.start_button = QPushButton("DÉMARRER")
        self.start_button.setObjectName("primary")
        self.start_button.setMinimumHeight(52)
        self.start_button.clicked.connect(self._toggle)
        state_layout.addWidget(self.start_button)
        self.error_label = QLabel("")
        self.error_label.setObjectName("danger")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        state_layout.addWidget(self.error_label)
        self.state_card.body.addLayout(state_layout)
        top.addWidget(self.state_card, 3)

        self.checks_card = Card()
        checks_title = QLabel("VÉRIFICATIONS AUTOMATIQUES")
        checks_title.setObjectName("tileTitle")
        self.checks_card.body.addWidget(checks_title)
        self.check_rows: dict[str, CheckRow] = {}
        for name in ("Capture", "Model", "Provider", "Interface"):
            row = CheckRow(name, None, "en attente…")
            self.check_rows[name] = row
            self.checks_card.body.addWidget(row)
        self.refresh_button = QPushButton("Revérifier")
        self.refresh_button.clicked.connect(self.refresh_checks_requested.emit)
        self.checks_card.body.addWidget(self.refresh_button)
        top.addWidget(self.checks_card, 2)
        self.root.addLayout(top)

        tiles = QHBoxLayout()
        tiles.setSpacing(12)
        self.tile_fps = StatTile("Analyse", "—", "images / s")
        self.tile_latency = StatTile("Latence", "—", "P50 bout en bout")
        self.tile_det = StatTile("Détections", "—", "sur la dernière image")
        self.tile_tracks = StatTile("Pistes", "—", "identifiants suivis")
        for tile in (self.tile_fps, self.tile_latency, self.tile_det, self.tile_tracks):
            tiles.addWidget(tile)
        self.root.addLayout(tiles)

        bottom = QHBoxLayout()
        bottom.setSpacing(14)
        self.source_card = Card()
        source_title = QLabel("SOURCE ET CAPTURE")
        source_title.setObjectName("tileTitle")
        self.source_card.body.addWidget(source_title)
        self.row_source = InfoRow("Source")
        self.row_capture = InfoRow("État capture")
        self.row_resolution = InfoRow("Résolution")
        self.row_capture_fps = InfoRow("FPS capture")
        self.row_age = InfoRow("Âge image")
        for row in (
            self.row_source, self.row_capture, self.row_resolution,
            self.row_capture_fps, self.row_age,
        ):
            self.source_card.body.addWidget(row)
        bottom.addWidget(self.source_card, 1)

        self.model_card = Card()
        model_title = QLabel("MODÈLE ET MATÉRIEL")
        model_title.setObjectName("tileTitle")
        self.model_card.body.addWidget(model_title)
        self.row_model = InfoRow("Modèle")
        self.row_backend = InfoRow("Backend")
        self.row_device = InfoRow("Périphérique")
        self.row_classes = InfoRow("Classes")
        self.row_resources = InfoRow("CPU / RAM")
        for row in (
            self.row_model, self.row_backend, self.row_device,
            self.row_classes, self.row_resources,
        ):
            self.model_card.body.addWidget(row)
        bottom.addWidget(self.model_card, 1)

        self.analysis_card = Card()
        analysis_title = QLabel("ANALYSE VISEUR")
        analysis_title.setObjectName("tileTitle")
        self.analysis_card.body.addWidget(analysis_title)
        self.row_nearest = InfoRow("Cible la plus proche")
        self.row_distance = InfoRow("Distance")
        self.row_variation = InfoRow("Variation")
        self.row_stability = InfoRow("Stabilité")
        self.row_head = InfoRow("Tête")
        for row in (
            self.row_nearest, self.row_distance, self.row_variation,
            self.row_stability, self.row_head,
        ):
            self.analysis_card.body.addWidget(row)
        bottom.addWidget(self.analysis_card, 1)
        self.root.addLayout(bottom)
        self.root.addStretch(1)

        self._last_state: RunState | None = None
        self._busy = False

    def set_checks(self, checks: list[dict[str, object]]) -> None:
        for item in checks:
            name = str(item.get("name", ""))
            if name in self.check_rows:
                self.check_rows[name].set_state(bool(item.get("ok")), str(item.get("detail", "")))

    def set_busy(self, busy: bool, text: str = "DÉMARRAGE…") -> None:
        self._busy = busy
        self.start_button.setEnabled(not busy)
        if busy:
            self.start_button.setText(text)
            self.state_label.setText("DÉMARRAGE")
            self.state_label.setStyleSheet(f"color: {theme.WARNING};")

    def _toggle(self) -> None:
        if self.controller.running:
            self.stop_requested.emit()
        else:
            self.start_requested.emit()

    def _update_button(self, running: bool) -> None:
        self.start_button.setEnabled(not self._busy)
        if running:
            self.start_button.setText("ARRÊTER")
            self.start_button.setObjectName("stop")
        else:
            self.start_button.setText("DÉMARRER")
            self.start_button.setObjectName("primary")
        self.start_button.setStyleSheet("")
        self.start_button.style().unpolish(self.start_button)
        self.start_button.style().polish(self.start_button)

    def refresh(self, snapshot: MetricsSnapshot) -> None:
        running = snapshot.run_state in (RunState.RUNNING, RunState.STARTING)
        if snapshot.run_state is not self._last_state:
            self._last_state = snapshot.run_state
            self._update_button(running)
            self.indicator.set_active(running)
        if snapshot.run_state is RunState.ERROR:
            self.state_label.setText("ERREUR")
            self.state_label.setStyleSheet(f"color: {theme.DANGER};")
            self.run_pill.set_state("erreur", "danger")
            self.state_hint.setText(snapshot.last_error or "Une erreur est survenue.")
            self.error_label.setText(snapshot.last_error)
            self.error_label.setVisible(bool(snapshot.last_error))
        elif running:
            self.state_label.setText("ACTIF")
            self.state_label.setStyleSheet(f"color: {theme.SUCCESS};")
            self.run_pill.set_state("en cours", "success")
            self.state_hint.setText(
                f"{snapshot.source.name if snapshot.source else 'flux'} · "
                f"{snapshot.capture_fps:.0f} images/s capturées · {snapshot.frame_age_ms:.0f} ms d'âge"
            )
            self.error_label.hide()
        else:
            self.state_label.setText("INACTIF")
            self.state_label.setStyleSheet(f"color: {theme.MUTED};")
            self.run_pill.set_state("arrêté", "neutral")
            self.state_hint.setText("L'analyse n'est pas démarrée.")
            self.error_label.hide()

        self.tile_fps.set_value(f"{snapshot.detect_fps:.0f}", f"{snapshot.capture_fps:.0f} capturées / s")
        if snapshot.latency_total_ms is not None:
            self.tile_latency.set_value(
                f"{snapshot.latency_total_ms.p50:.1f} ms",
                f"P95 {snapshot.latency_total_ms.p95:.1f} · P99 {snapshot.latency_total_ms.p99:.1f}",
            )
        else:
            self.tile_latency.set_value("—", "P50 bout en bout")
        self.tile_det.set_value(str(snapshot.n_detections), "sur la dernière image")
        self.tile_tracks.set_value(str(snapshot.n_tracks), "identifiants suivis")

        source = snapshot.source
        if source is not None:
            self.row_source.set_value(f"{source.kind} · {source.detail}", "accent")
            self.row_capture.set_value(source.backend or "—")
            self.row_resolution.set_value(f"{source.width}×{source.height}")
            self.row_capture_fps.set_value(f"{snapshot.capture_fps:.0f} images/s")
        else:
            self.row_source.set_value("non ouverte", "warning")
            self.row_capture.set_value("—")
            self.row_resolution.set_value("—")
            self.row_capture_fps.set_value("—")
        self.row_age.set_value(f"{snapshot.frame_age_ms:.0f} ms")

        if snapshot.model is not None:
            self.row_model.set_value(
                f"{Path(snapshot.model.path).name} · {len(snapshot.model.class_names)} classes",
                "accent",
            )
            self.row_backend.set_value(snapshot.model.backend)
            self.row_device.set_value(snapshot.model.device)
            self.row_classes.set_value(", ".join(snapshot.model.class_names))
        else:
            self.row_model.set_value("non chargé", "danger")
            self.row_backend.set_value("—")
            self.row_device.set_value("—")
            self.row_classes.set_value("—")
        self.row_resources.set_value(
            f"{snapshot.resources.cpu_percent:.0f} % · {snapshot.resources.ram_mb:.0f} Mo"
        )

        analysis = snapshot.analysis
        if analysis is not None and analysis.valid:
            self.row_nearest.set_value(f"#{analysis.track_id} · {analysis.class_name}", "success")
            self.row_distance.set_value(
                f"{analysis.distance_px:.0f} px" if analysis.distance_px is not None else "—"
            )
            if analysis.distance_delta_px_s is None:
                self.row_variation.set_value("—")
            else:
                self.row_variation.set_value(f"{analysis.distance_delta_px_s:+.0f} px/s")
            self.row_stability.set_value(
                f"{analysis.stability:.2f}" if analysis.stability is not None else "—"
            )
            head = analysis.head
            if head is not None:
                self.row_head.set_value(
                    f"{head.reliability_label} · {head.confidence:.2f}", "warning"
                )
        else:
            self.row_nearest.set_value("aucune", "warning")
            self.row_distance.set_value("—")
            self.row_variation.set_value("—")
            self.row_stability.set_value("—")
            self.row_head.set_value("—")
