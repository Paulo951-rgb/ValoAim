"""Settings page: seven useful controls, advanced options collapsed."""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from valoaim.app.controller import ApplicationController
from valoaim.contracts import MetricsSnapshot
from valoaim.gui import theme
from valoaim.gui.pages.base import Page
from valoaim.gui.widgets import Card
from valoaim.settings import Settings


class _Row(QWidget):
    def __init__(self, label: str, control: QWidget, description: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("settingRow")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 8)
        layout.setSpacing(3)
        top = QHBoxLayout()
        name = QLabel(label)
        name.setMinimumWidth(230)
        top.addWidget(name)
        top.addWidget(control, 1)
        layout.addLayout(top)
        hint = QLabel(description)
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        hint.setContentsMargins(230, 0, 0, 0)
        layout.addWidget(hint)


class SettingsPage(Page):
    def __init__(self, controller: ApplicationController, parent: QWidget | None = None) -> None:
        super().__init__(controller, parent)
        self.add_heading("Paramètres", "Sept réglages utiles. Les options techniques sont repliées.")
        self._loading = False
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(450)
        self._save_timer.timeout.connect(self._save)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        self.body_layout = QVBoxLayout(body)
        self.body_layout.setContentsMargins(0, 0, 8, 0)
        self.body_layout.setSpacing(12)

        visible = Card()
        title = QLabel("RÉGLAGES PRINCIPAUX")
        title.setObjectName("tileTitle")
        visible.body.addWidget(title)

        self.fps_combo = QComboBox()
        for value in (30, 60, 90, 120):
            self.fps_combo.addItem(f"{value} images/s", value)
        self.fps_combo.currentIndexChanged.connect(self._schedule_save)
        visible.body.addWidget(_Row(
            "Fréquence d'analyse", self.fps_combo,
            "Cadence de la boucle d'analyse. Indépendante des FPS du jeu.",
        ))

        self.conf_slider, self.conf_value = self._slider(5, 95)
        self.conf_slider.valueChanged.connect(self._schedule_save)
        visible.body.addWidget(_Row(
            "Seuil de confiance", self._slider_widget(self.conf_slider, self.conf_value),
            "Sous ce seuil, une détection est ignorée. Plus bas = plus de détections, plus de faux positifs.",
        ))

        self.sens_slider, self.sens_value = self._slider(0, 100)
        self.sens_slider.valueChanged.connect(self._schedule_save)
        visible.body.addWidget(_Row(
            "Sensibilité de l'assistance", self._slider_widget(self.sens_slider, self.sens_value),
            "Amplitude de la correction de caméra demandée au jeu.",
        ))

        self.radius_spin = QSpinBox()
        self.radius_spin.setRange(20, 1000)
        self.radius_spin.setSuffix(" px")
        self.radius_spin.valueChanged.connect(self._schedule_save)
        visible.body.addWidget(_Row(
            "Rayon d'activation", self.radius_spin,
            "Distance maximale entre le viseur et la tête pour que l'assistance agisse.",
        ))

        self.distance_spin = QDoubleSpinBox()
        self.distance_spin.setRange(1.0, 200.0)
        self.distance_spin.setSuffix(" m")
        self.distance_spin.setDecimals(1)
        self.distance_spin.valueChanged.connect(self._schedule_save)
        visible.body.addWidget(_Row(
            "Distance maximale", self.distance_spin,
            "Au-delà, la cible est ignorée. Utilise la distance réelle fournie par le jeu.",
        ))

        self.assist_check = QCheckBox("Activer l'assistance à la visée")
        self.assist_check.toggled.connect(self._schedule_save)
        visible.body.addWidget(_Row(
            "Assistance", self.assist_check,
            "Désactivée par défaut. Le jeu applique la correction via son API native, jamais par la souris.",
        ))

        self.fire_check = QCheckBox("Autoriser le tir automatique en entraînement")
        self.fire_check.toggled.connect(self._schedule_save)
        visible.body.addWidget(_Row(
            "Tir automatique", self.fire_check,
            "Désactivé par défaut. Actif uniquement dans le camp d'entraînement autorisé, via le tir normal du jeu.",
        ))
        self.body_layout.addWidget(visible)

        self.advanced_toggle = QToolButton()
        self.advanced_toggle.setText("▸ Paramètres avancés")
        self.advanced_toggle.setCheckable(True)
        self.advanced_toggle.setStyleSheet("QToolButton { border: 0; color: %s; font-weight: 700; padding: 6px; }" % theme.MUTED)
        self.advanced_toggle.toggled.connect(self._toggle_advanced)
        self.body_layout.addWidget(self.advanced_toggle)

        self.advanced = QGroupBox("Transport, modèle et capture")
        form = QFormLayout(self.advanced)
        form.setSpacing(8)
        self.endpoint_edit = QLineEdit()
        self.endpoint_edit.setPlaceholderText("http://127.0.0.1:7777")
        self.endpoint_edit.editingFinished.connect(self._schedule_save)
        form.addRow("Endpoint du jeu", self.endpoint_edit)
        self.token_edit = QLineEdit()
        self.token_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.token_edit.setPlaceholderText("jeton local (facultatif)")
        self.token_edit.editingFinished.connect(self._schedule_save)
        form.addRow("Jeton local", self.token_edit)
        self.allow_remote_check = QCheckBox("Autoriser un endpoint non local")
        self.allow_remote_check.toggled.connect(self._schedule_save)
        form.addRow("", self.allow_remote_check)

        model_row = QWidget()
        model_layout = QHBoxLayout(model_row)
        model_layout.setContentsMargins(0, 0, 0, 0)
        self.model_edit = QLineEdit()
        self.model_edit.setPlaceholderText("détection automatique dans models/")
        self.model_edit.editingFinished.connect(self._schedule_save)
        browse_model = QPushButton("Parcourir")
        browse_model.clicked.connect(self._browse_model)
        model_layout.addWidget(self.model_edit, 1)
        model_layout.addWidget(browse_model)
        form.addRow("Modèle", model_row)

        self.input_size_combo = QComboBox()
        for value in (320, 416, 512, 640, 768, 960, 1280):
            self.input_size_combo.addItem(str(value), value)
        self.input_size_combo.currentIndexChanged.connect(self._schedule_save)
        form.addRow("Taille d'entrée", self.input_size_combo)

        self.source_combo = QComboBox()
        for value, label in (("auto", "Automatique"), ("synthetic", "Scène synthétique"),
                             ("video", "Vidéo / images"), ("screen", "Écran (Windows)")):
            self.source_combo.addItem(label, value)
        self.source_combo.currentIndexChanged.connect(self._schedule_save)
        form.addRow("Source de capture", self.source_combo)

        video_row = QWidget()
        video_layout = QHBoxLayout(video_row)
        video_layout.setContentsMargins(0, 0, 0, 0)
        self.video_edit = QLineEdit()
        self.video_edit.setPlaceholderText("fichier vidéo ou dossier d'images")
        self.video_edit.editingFinished.connect(self._schedule_save)
        browse_video = QPushButton("Parcourir")
        browse_video.clicked.connect(self._browse_video)
        video_layout.addWidget(self.video_edit, 1)
        video_layout.addWidget(browse_video)
        form.addRow("Vidéo", video_row)

        self.window_edit = QLineEdit()
        self.window_edit.setPlaceholderText("titre de fenêtre (Windows uniquement)")
        self.window_edit.editingFinished.connect(self._schedule_save)
        form.addRow("Fenêtre", self.window_edit)

        self.region_edit = QLineEdit()
        self.region_edit.setPlaceholderText("left,top,right,bottom (vide = écran entier)")
        self.region_edit.editingFinished.connect(self._schedule_save)
        form.addRow("Zone de capture", self.region_edit)

        self.stale_spin = QSpinBox()
        self.stale_spin.setRange(10, 2000)
        self.stale_spin.setSuffix(" ms")
        self.stale_spin.valueChanged.connect(self._schedule_save)
        form.addRow("Âge maximal d'une image", self.stale_spin)

        self.maxdeg_spin = QDoubleSpinBox()
        self.maxdeg_spin.setRange(0.05, 20.0)
        self.maxdeg_spin.setDecimals(2)
        self.maxdeg_spin.setSuffix(" °")
        self.maxdeg_spin.valueChanged.connect(self._schedule_save)
        form.addRow("Correction max / tick", self.maxdeg_spin)

        self.fire_interval_spin = QSpinBox()
        self.fire_interval_spin.setRange(16, 2000)
        self.fire_interval_spin.setSuffix(" ms")
        self.fire_interval_spin.valueChanged.connect(self._schedule_save)
        form.addRow("Cadence de tir", self.fire_interval_spin)

        self.anatomical_check = QCheckBox("Autoriser l'estimation anatomique (approximative)")
        self.anatomical_check.toggled.connect(self._schedule_save)
        form.addRow("", self.anatomical_check)
        self.debug_check = QCheckBox("Afficher les infos de debug dans l'analyse")
        self.debug_check.toggled.connect(self._schedule_save)
        form.addRow("", self.debug_check)
        self.advanced.setVisible(False)
        self.body_layout.addWidget(self.advanced)

        footer = QHBoxLayout()
        self.reset_button = QPushButton("RESTAURER LES PARAMÈTRES PAR DÉFAUT")
        self.reset_button.clicked.connect(self._reset)
        footer.addWidget(self.reset_button)
        footer.addStretch(1)
        self.status = QLabel("")
        self.status.setObjectName("muted")
        footer.addWidget(self.status)
        self.body_layout.addLayout(footer)
        self.body_layout.addStretch(1)
        scroll.setWidget(body)
        self.root.addWidget(scroll, 1)
        self._load()

    @staticmethod
    def _slider(minimum: int, maximum: int) -> tuple[QSlider, QLabel]:
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(minimum, maximum)
        value = QLabel("—")
        value.setFixedWidth(52)
        value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return slider, value

    @staticmethod
    def _slider_widget(slider: QSlider, value: QLabel) -> QWidget:
        widget = QWidget()
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(slider, 1)
        layout.addWidget(value)
        return widget

    def _toggle_advanced(self, checked: bool) -> None:
        self.advanced.setVisible(checked)
        self.advanced_toggle.setText(("▾ " if checked else "▸ ") + "Paramètres avancés")

    def _browse_model(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Modèle de détection", "", "Modèles (*.onnx *.pt)")
        if path:
            self.model_edit.setText(path)
            self._schedule_save()

    def _browse_video(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Vidéo", "", "Vidéos et images (*.mp4 *.avi *.mkv *.png *.jpg *.jpeg)")
        if path:
            self.video_edit.setText(path)
            self._schedule_save()

    def _schedule_save(self, *args) -> None:
        if self._loading:
            return
        self._update_value_labels()
        self.status.setText("modification…")
        self._save_timer.start()

    def _update_value_labels(self) -> None:
        self.conf_value.setText(f"{self.conf_slider.value() / 100:.2f}")
        self.sens_value.setText(f"{self.sens_slider.value() / 100:.2f}")

    def _collect(self) -> Settings:
        current = self.controller.settings
        return replace(
            current,
            analysis_fps=int(self.fps_combo.currentData()),
            confidence_threshold=self.conf_slider.value() / 100.0,
            assist_sensitivity=self.sens_slider.value() / 100.0,
            activation_radius_px=float(self.radius_spin.value()),
            max_distance_m=float(self.distance_spin.value()),
            assist_enabled=self.assist_check.isChecked(),
            auto_fire_enabled=self.fire_check.isChecked(),
            game_endpoint=self.endpoint_edit.text().strip(),
            game_token=self.token_edit.text(),
            allow_remote_game=self.allow_remote_check.isChecked(),
            model_path=self.model_edit.text().strip(),
            input_size=int(self.input_size_combo.currentData()),
            capture_source=str(self.source_combo.currentData()),
            video_path=self.video_edit.text().strip(),
            window_title=self.window_edit.text().strip(),
            capture_region=self._parse_region(self.region_edit.text()),
            stale_ms=float(self.stale_spin.value()),
            max_correction_deg_per_tick=float(self.maxdeg_spin.value()),
            fire_interval_ms=float(self.fire_interval_spin.value()),
            allow_anatomical_head=self.anatomical_check.isChecked(),
            show_debug_overlay=self.debug_check.isChecked(),
        )

    @staticmethod
    def _parse_region(text: str) -> list[int]:
        text = text.strip()
        if not text:
            return []
        parts = [part.strip() for part in text.split(",")]
        if len(parts) != 4:
            raise ValueError("zone attendue : left,top,right,bottom")
        return [int(part) for part in parts]

    def _save(self) -> None:
        try:
            previous = self.controller.settings
            settings = self._collect()
            self.controller.update_settings(settings)
            restart_fields = (
                "capture_source", "video_path", "window_title", "capture_region",
                "model_path", "input_size", "game_endpoint", "game_token",
                "allow_remote_game",
            )
            needs_restart = self.controller.running and any(
                getattr(previous, name) != getattr(settings, name) for name in restart_fields
            )
            self.status.setText(
                "enregistré — redémarrez l'analyse pour appliquer" if needs_restart else "enregistré"
            )
            self.status.setStyleSheet(f"color: {theme.SUCCESS};")
        except Exception as exc:
            self.status.setText(f"invalide : {exc}")
            self.status.setStyleSheet(f"color: {theme.DANGER};")

    def _reset(self) -> None:
        settings = self.controller.reset_settings()
        self._load(settings)
        self.status.setText("valeurs par défaut restaurées")
        self.status.setStyleSheet(f"color: {theme.SUCCESS};")

    def _load(self, settings: Settings | None = None) -> None:
        settings = settings or self.controller.settings
        self._loading = True
        try:
            index = self.fps_combo.findData(int(settings.analysis_fps))
            self.fps_combo.setCurrentIndex(index if index >= 0 else 1)
            self.conf_slider.setValue(int(round(settings.confidence_threshold * 100)))
            self.sens_slider.setValue(int(round(settings.assist_sensitivity * 100)))
            self.radius_spin.setValue(int(settings.activation_radius_px))
            self.distance_spin.setValue(float(settings.max_distance_m))
            self.assist_check.setChecked(settings.assist_enabled)
            self.fire_check.setChecked(settings.auto_fire_enabled)
            self.endpoint_edit.setText(settings.game_endpoint)
            self.token_edit.setText(settings.game_token)
            self.allow_remote_check.setChecked(settings.allow_remote_game)
            self.model_edit.setText(settings.model_path)
            index = self.input_size_combo.findData(int(settings.input_size))
            self.input_size_combo.setCurrentIndex(index if index >= 0 else 3)
            index = self.source_combo.findData(settings.capture_source)
            self.source_combo.setCurrentIndex(index if index >= 0 else 0)
            self.video_edit.setText(settings.video_path)
            self.window_edit.setText(settings.window_title)
            self.region_edit.setText(",".join(str(v) for v in settings.capture_region))
            self.stale_spin.setValue(int(settings.stale_ms))
            self.maxdeg_spin.setValue(float(settings.max_correction_deg_per_tick))
            self.fire_interval_spin.setValue(int(settings.fire_interval_ms))
            self.anatomical_check.setChecked(settings.allow_anatomical_head)
            self.debug_check.setChecked(settings.show_debug_overlay)
            self._update_value_labels()
        finally:
            self._loading = False

    def on_show(self) -> None:
        self._load()

    def refresh(self, snapshot: MetricsSnapshot) -> None:
        return None
