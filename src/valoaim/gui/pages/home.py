"""Home page: one clear answer to 'is it working?'."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from valoaim.app.controller import ApplicationController
from valoaim.contracts import (
    AssistStatus,
    ConnectionState,
    FireStatus,
    MetricsSnapshot,
    RunState,
)
from valoaim.gui import theme
from valoaim.gui.pages.base import Page
from valoaim.gui.widgets import ActivityIndicator, Card, CheckRow, InfoRow, StatTile, StatusPill


class HomePage(Page):
    start_requested = Signal()
    stop_requested = Signal()
    refresh_checks_requested = Signal()

    def __init__(self, controller: ApplicationController, parent: QWidget | None = None) -> None:
        super().__init__(controller, parent)
        self.add_heading("Accueil", "Ouvrez, vérifiez, démarrez. Tout l'état utile est ici.")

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
        for name in ("Capture", "Model", "Game", "Interface"):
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
        self.connection_card = Card()
        conn_title = QLabel("CONNEXION AU JEU")
        conn_title.setObjectName("tileTitle")
        self.connection_card.body.addWidget(conn_title)
        self.row_game = InfoRow("Jeu")
        self.row_training = InfoRow("Camp d'entraînement")
        self.row_model = InfoRow("Modèle")
        self.row_backend = InfoRow("Backend")
        self.row_native = InfoRow("Acteurs natifs")
        for row in (self.row_game, self.row_training, self.row_model, self.row_backend, self.row_native):
            self.connection_card.body.addWidget(row)
        bottom.addWidget(self.connection_card, 1)

        self.safety_card = Card()
        safety_title = QLabel("ASSISTANCE ET TIR")
        safety_title.setObjectName("tileTitle")
        self.safety_card.body.addWidget(safety_title)
        self.row_assist = InfoRow("Assistance")
        self.row_fire = InfoRow("Tir automatique")
        self.row_head = InfoRow("Point de tête")
        self.row_corrections = InfoRow("Corrections")
        self.row_shots = InfoRow("Tirs")
        for row in (self.row_assist, self.row_fire, self.row_head, self.row_corrections, self.row_shots):
            self.safety_card.body.addWidget(row)
        bottom.addWidget(self.safety_card, 1)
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

        game_ok = snapshot.connection in (ConnectionState.CONNECTED, ConnectionState.TRAINING_READY)
        self.row_game.set_value(
            snapshot.game_name or ("connecté" if game_ok else "non connecté"),
            "success" if game_ok else "warning",
        )
        if snapshot.training_active and snapshot.training_authorized:
            self.row_training.set_value("autorisé", "success")
        elif snapshot.training_active:
            self.row_training.set_value("actif, non autorisé", "warning")
        else:
            self.row_training.set_value("inactif", "danger")
        if snapshot.model is not None:
            self.row_model.set_value(
                f"{Path(snapshot.model.path).name} · {len(snapshot.model.class_names)} classes",
                "accent",
            )
            self.row_backend.set_value(f"{snapshot.model.backend} · {snapshot.model.device}")
        else:
            self.row_model.set_value("non chargé", "danger")
            self.row_backend.set_value("—")
        self.row_native.set_value(str(snapshot.native_actors))

        self.row_assist.set_value(self._assist_text(snapshot.assist_status), self._assist_level(snapshot.assist_status))
        self.row_fire.set_value(self._fire_text(snapshot.fire_status), self._fire_level(snapshot.fire_status))
        if snapshot.head_method is not None:
            label = {
                "native": "natif (jeu)",
                "pose": "pose",
                "anatomical": "anatomique (approx.)",
            }.get(snapshot.head_method.value, snapshot.head_method.value)
            self.row_head.set_value(label, "success" if snapshot.head_method.value == "native" else "warning")
        else:
            self.row_head.set_value("indisponible", "danger")
        self.row_corrections.set_value(
            f"{snapshot.session.corrections_applied}/{snapshot.session.corrections_requested}"
        )
        self.row_shots.set_value(str(snapshot.session.shots_fired))

    @staticmethod
    def _assist_text(status: AssistStatus) -> str:
        return {
            AssistStatus.DISABLED: "désactivée",
            AssistStatus.NO_GAME: "jeu absent",
            AssistStatus.NOT_TRAINING: "hors entraînement",
            AssistStatus.NO_TARGET: "aucune cible",
            AssistStatus.TARGET_INVALID: "cible invalide",
            AssistStatus.OUT_OF_RADIUS: "hors rayon",
            AssistStatus.DEADZONE: "centrée",
            AssistStatus.ACTIVE: "active",
        }.get(status, status.value)

    @staticmethod
    def _assist_level(status: AssistStatus) -> str:
        if status is AssistStatus.ACTIVE:
            return "success"
        if status in (AssistStatus.DISABLED, AssistStatus.NO_GAME, AssistStatus.NOT_TRAINING):
            return "warning"
        return ""

    @staticmethod
    def _fire_text(status: FireStatus) -> str:
        return {
            FireStatus.DISABLED: "désactivé",
            FireStatus.NOT_TRAINING: "hors entraînement",
            FireStatus.NO_TARGET: "aucune cible",
            FireStatus.TARGET_INVALID: "cible invalide",
            FireStatus.WEAPON_BLOCKED: "arme bloquée",
            FireStatus.COOLDOWN: "cadence",
            FireStatus.NO_AMMO: "sans munitions",
            FireStatus.READY: "prêt",
        }.get(status, status.value)

    @staticmethod
    def _fire_level(status: FireStatus) -> str:
        if status is FireStatus.READY:
            return "success"
        if status is FireStatus.DISABLED:
            return "warning"
        return ""
