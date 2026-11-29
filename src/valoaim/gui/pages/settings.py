"""Settings page: screen/window source, model, resolution and capture rate."""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from valoaim.app.controller import ApplicationController
from valoaim.capture.targets import list_screens, list_windows
from valoaim.contracts import MetricsSnapshot
from valoaim.gui import theme
from valoaim.gui.pages.base import Page
from valoaim.gui.widgets import Card
from valoaim.settings import Settings

_TITLE_ROLE = Qt.ItemDataRole.UserRole + 1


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
        self.add_heading(
            "Paramètres",
            "Choisissez la source réelle, le modèle et la cadence. Aucune connexion au jeu n'est nécessaire.",
        )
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

        source_card = Card()
        source_title = QLabel("SOURCE VIDÉO")
        source_title.setObjectName("tileTitle")
        source_card.body.addWidget(source_title)

        self.source_combo = QComboBox()
        for value, label in (
            ("auto", "Automatique (écran sous Windows)"),
            ("screen", "Écran"),
            ("window", "Fenêtre"),
            ("video", "Vidéo / images"),
            ("synthetic", "Scène synthétique (démonstration)"),
        ):
            self.source_combo.addItem(label, value)
        self.source_combo.currentIndexChanged.connect(self._on_source_changed)
        source_card.body.addWidget(_Row(
            "Type de source", self.source_combo,
            "Écran ou fenêtre utilise une vraie capture Windows (WGC prioritaire).",
        ))

        self.source_stack = QStackedWidget()
        self.source_stack.addWidget(self._build_screen_page())
        self.source_stack.addWidget(self._build_window_page())
        self.source_stack.addWidget(self._build_video_page())
        self.source_stack.addWidget(self._build_synthetic_page())
        source_card.body.addWidget(self.source_stack)

        self.backend_combo = QComboBox()
        for value, label in (
            ("auto", "Automatique (WGC → DXGI → GDI)"),
            ("wgc", "Windows Graphics Capture"),
            ("dxgi", "DXGI Desktop Duplication (écran)"),
            ("gdi", "GDI PrintWindow / BitBlt (repli)"),
        ):
            self.backend_combo.addItem(label, value)
        self.backend_combo.currentIndexChanged.connect(self._schedule_save)
        source_card.body.addWidget(_Row(
            "Backend de capture", self.backend_combo,
            "WGC est prioritaire. DXGI ne capture que les écrans ; GDI sert de repli.",
        ))
        self.body_layout.addWidget(source_card)

        model_card = Card()
        model_title = QLabel("MODÈLE ET INFÉRENCE")
        model_title.setObjectName("tileTitle")
        model_card.body.addWidget(model_title)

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
        model_card.body.addWidget(_Row(
            "Fichier de modèle", model_row,
            "Modèle YOLO11s à 8 classes (iso, jett, neon, phoenix, raze, reyna, waylay, yoru).",
        ))

        self.input_size_combo = QComboBox()
        for value in (320, 416, 512, 640, 768, 960, 1280):
            self.input_size_combo.addItem(str(value), value)
        self.input_size_combo.currentIndexChanged.connect(self._schedule_save)
        model_card.body.addWidget(_Row(
            "Résolution de traitement", self.input_size_combo,
            "Taille d'entrée du réseau. 640 est un bon compromis CPU.",
        ))

        self.conf_slider, self.conf_value = self._slider(5, 95)
        self.conf_slider.valueChanged.connect(self._schedule_save)
        model_card.body.addWidget(_Row(
            "Seuil de confiance", self._slider_widget(self.conf_slider, self.conf_value),
            "Sous ce seuil, une détection est ignorée.",
        ))

        self.provider_combo = QComboBox()
        for value, label in (
            ("auto", "Automatique (DirectML si disponible)"),
            ("cpu", "CPU"),
            ("dml", "DirectML (GPU AMD/Intel)"),
        ):
            self.provider_combo.addItem(label, value)
        self.provider_combo.currentIndexChanged.connect(self._schedule_save)
        model_card.body.addWidget(_Row(
            "Fournisseur ONNX", self.provider_combo,
            "DirectML n'est annoncé que si onnxruntime-directml est réellement installé.",
        ))
        self.body_layout.addWidget(model_card)

        analysis_card = Card()
        analysis_title = QLabel("ANALYSE ET VISEUR")
        analysis_title.setObjectName("tileTitle")
        analysis_card.body.addWidget(analysis_title)

        self.fps_combo = QComboBox()
        for value in (15, 30, 60, 90, 120):
            self.fps_combo.addItem(f"{value} images/s", value)
        self.fps_combo.currentIndexChanged.connect(self._schedule_save)
        analysis_card.body.addWidget(_Row(
            "Fréquence de capture", self.fps_combo,
            "Cadence demandée à la boucle de capture.",
        ))

        self.crosshair_x_spin = QDoubleSpinBox()
        self.crosshair_x_spin.setRange(-4000.0, 4000.0)
        self.crosshair_x_spin.setDecimals(1)
        self.crosshair_x_spin.setSuffix(" px")
        self.crosshair_x_spin.valueChanged.connect(self._schedule_save)
        analysis_card.body.addWidget(_Row(
            "Décalage viseur X", self.crosshair_x_spin,
            "Décalage horizontal depuis le centre de l'image (0 = centre).",
        ))

        self.crosshair_y_spin = QDoubleSpinBox()
        self.crosshair_y_spin.setRange(-4000.0, 4000.0)
        self.crosshair_y_spin.setDecimals(1)
        self.crosshair_y_spin.setSuffix(" px")
        self.crosshair_y_spin.valueChanged.connect(self._schedule_save)
        analysis_card.body.addWidget(_Row(
            "Décalage viseur Y", self.crosshair_y_spin,
            "Décalage vertical depuis le centre de l'image (0 = centre).",
        ))

        self.anatomical_check = QCheckBox("Afficher l'estimation géométrique de la tête")
        self.anatomical_check.toggled.connect(self._schedule_save)
        analysis_card.body.addWidget(_Row(
            "Tête estimée", self.anatomical_check,
            "Le modèle ne fournit pas de points anatomiques : la tête est une estimation signalée comme telle.",
        ))

        self.debug_check = QCheckBox("Afficher les informations de debug dans l'analyse")
        self.debug_check.toggled.connect(self._schedule_save)
        analysis_card.body.addWidget(_Row(
            "Détails dans l'aperçu", self.debug_check,
            "Affiche les identifiants, confiances et distances sur chaque piste.",
        ))
        self.body_layout.addWidget(analysis_card)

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

        self._saved_window_handle = self.controller.settings.window_handle
        self._saved_window_title = self.controller.settings.window_title
        self._load()

    # --- source sub-pages ------------------------------------------------
    def _build_screen_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        row = QWidget()
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        self.monitor_combo = QComboBox()
        self.monitor_combo.currentIndexChanged.connect(self._on_monitor_changed)
        self.refresh_screens_button = QPushButton("Actualiser")
        self.refresh_screens_button.clicked.connect(self._refresh_screens)
        row_layout.addWidget(self.monitor_combo, 1)
        row_layout.addWidget(self.refresh_screens_button)
        layout.addWidget(_Row(
            "Écran à observer", row,
            "Chaque écran affiche ses dimensions. La sélection est enregistrée par index.",
        ))
        self.screen_status = QLabel("")
        self.screen_status.setObjectName("muted")
        self.screen_status.setWordWrap(True)
        layout.addWidget(self.screen_status)
        return page

    def _build_window_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        row = QWidget()
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        self.window_combo = QComboBox()
        self.window_combo.currentIndexChanged.connect(self._on_window_changed)
        self.refresh_windows_button = QPushButton("Actualiser")
        self.refresh_windows_button.clicked.connect(self._refresh_windows)
        row_layout.addWidget(self.window_combo, 1)
        row_layout.addWidget(self.refresh_windows_button)
        layout.addWidget(_Row(
            "Fenêtre à observer", row,
            "Nom, processus et dimensions. Chrome, Spotify, un jeu ou toute autre fenêtre.",
        ))
        self.window_status = QLabel("")
        self.window_status.setObjectName("muted")
        self.window_status.setWordWrap(True)
        layout.addWidget(self.window_status)
        return page

    def _build_video_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        row = QWidget()
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        self.video_edit = QLineEdit()
        self.video_edit.setPlaceholderText("fichier vidéo ou dossier d'images")
        self.video_edit.editingFinished.connect(self._schedule_save)
        browse_video = QPushButton("Parcourir")
        browse_video.clicked.connect(self._browse_video)
        row_layout.addWidget(self.video_edit, 1)
        row_layout.addWidget(browse_video)
        layout.addWidget(_Row(
            "Vidéo ou dossier", row,
            "Source de rejeu pour tester le modèle hors capture temps réel.",
        ))
        return page

    def _build_synthetic_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        self.scenario_combo = QComboBox()
        for value in ("demo", "static", "crossing", "occlusion", "disappear", "false_positive"):
            self.scenario_combo.addItem(value, value)
        self.scenario_combo.currentIndexChanged.connect(self._schedule_save)
        layout.addWidget(_Row(
            "Scénario synthétique", self.scenario_combo,
            "Démonstration explicitement synthétique : ce n'est pas une capture réelle.",
        ))
        return page

    # --- refresh lists ---------------------------------------------------
    def _refresh_screens(self) -> None:
        was_loading = self._loading
        self._loading = True
        try:
            self.monitor_combo.clear()
            screens = list_screens()
            if not screens:
                self.monitor_combo.addItem("Aucun écran détecté (Windows requis)", None)
                self.screen_status.setText(
                    "La liste des écrans est fournie par l'API Windows ; aucune entrée n'est inventée."
                )
                self.screen_status.setStyleSheet(f"color: {theme.WARNING};")
                return
            selected = int(self.controller.settings.monitor_index)
            for screen in screens:
                self.monitor_combo.addItem(screen.label, screen.index)
            index = self.monitor_combo.findData(selected)
            self.monitor_combo.setCurrentIndex(index if index >= 0 else 0)
            self.screen_status.setText(f"{len(screens)} écran(s) détecté(s).")
            self.screen_status.setStyleSheet(f"color: {theme.SUCCESS};")
        finally:
            self._loading = was_loading

    def _refresh_windows(self) -> None:
        was_loading = self._loading
        self._loading = True
        try:
            self.window_combo.clear()
            windows = list_windows()
            self.window_combo.addItem("— Sélectionner une fenêtre —", 0)
            self.window_combo.setItemData(0, "", _TITLE_ROLE)
            for window in windows:
                self.window_combo.addItem(window.label, window.handle)
                index = self.window_combo.count() - 1
                self.window_combo.setItemData(index, window.title, _TITLE_ROLE)
            saved = int(self.controller.settings.window_handle)
            index = self.window_combo.findData(saved) if saved else -1
            if saved and index < 0:
                self.window_combo.addItem(f"Fenêtre fermée (handle {saved})", saved)
                index = self.window_combo.count() - 1
                self.window_combo.setItemData(
                    index, self.controller.settings.window_title, _TITLE_ROLE
                )
                self.window_status.setText(
                    "La fenêtre enregistrée n'est plus ouverte. Actualisez ou choisissez une autre fenêtre."
                )
                self.window_status.setStyleSheet(f"color: {theme.WARNING};")
            elif index >= 0:
                self.window_status.setText(f"{len(windows)} fenêtre(s) détectée(s).")
                self.window_status.setStyleSheet(f"color: {theme.SUCCESS};")
            else:
                self.window_status.setText(
                    f"{len(windows)} fenêtre(s) détectée(s). Choisissez une fenêtre."
                    if windows else
                    "Aucune fenêtre détectée (Windows requis) ; aucune entrée n'est inventée."
                )
                self.window_status.setStyleSheet(
                    f"color: {theme.SUCCESS};" if windows else f"color: {theme.WARNING};"
                )
            self.window_combo.setCurrentIndex(max(0, index))
        finally:
            self._loading = was_loading

    # --- handlers --------------------------------------------------------
    def _on_source_changed(self, *args) -> None:
        self._update_source_stack()
        if self.source_combo.currentData() == "screen":
            self._refresh_screens()
        elif self.source_combo.currentData() == "window":
            self._refresh_windows()
        self._schedule_save()

    def _update_source_stack(self) -> None:
        mapping = {"auto": 0, "screen": 0, "window": 1, "video": 2, "synthetic": 3}
        self.source_stack.setCurrentIndex(mapping.get(str(self.source_combo.currentData()), 0))

    def _on_monitor_changed(self, *args) -> None:
        if self._loading:
            return
        self._schedule_save()

    def _on_window_changed(self, *args) -> None:
        if self._loading:
            return
        handle = self.window_combo.currentData()
        title = self.window_combo.currentData(_TITLE_ROLE) or ""
        if isinstance(handle, int) and handle > 0:
            self._saved_window_handle = handle
            self._saved_window_title = str(title)
            self.window_status.setText(f"Sélection : {title}")
            self.window_status.setStyleSheet(f"color: {theme.SUCCESS};")
        self._schedule_save()

    def _browse_model(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Modèle de détection", "", "Modèles (*.onnx *.pt)")
        if path:
            self.model_edit.setText(path)
            self._schedule_save()

    def _browse_video(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Vidéo", "", "Vidéos et images (*.mp4 *.avi *.mkv *.png *.jpg *.jpeg)"
        )
        if path:
            self.video_edit.setText(path)
            self._schedule_save()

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

    def _schedule_save(self, *args) -> None:
        if self._loading:
            return
        self.conf_value.setText(f"{self.conf_slider.value() / 100:.2f}")
        self.status.setText("modification…")
        self._save_timer.start()

    def _collect(self) -> Settings:
        current = self.controller.settings
        monitor = self.monitor_combo.currentData()
        handle = self.window_combo.currentData()
        title = self.window_combo.currentData(_TITLE_ROLE)
        return replace(
            current,
            capture_source=str(self.source_combo.currentData()),
            monitor_index=int(monitor) if isinstance(monitor, int) and monitor > 0 else current.monitor_index,
            window_handle=int(handle) if isinstance(handle, int) and handle > 0 else 0,
            window_title=str(title or ""),
            video_path=self.video_edit.text().strip(),
            scenario=str(self.scenario_combo.currentData()),
            capture_backend=str(self.backend_combo.currentData()),
            model_path=self.model_edit.text().strip(),
            input_size=int(self.input_size_combo.currentData()),
            confidence_threshold=self.conf_slider.value() / 100.0,
            onnx_provider=str(self.provider_combo.currentData()),
            analysis_fps=int(self.fps_combo.currentData()),
            crosshair_offset_x=float(self.crosshair_x_spin.value()),
            crosshair_offset_y=float(self.crosshair_y_spin.value()),
            allow_anatomical_head=self.anatomical_check.isChecked(),
            show_debug_overlay=self.debug_check.isChecked(),
        )

    def _save(self) -> None:
        try:
            previous = self.controller.settings
            settings = self._collect()
            self.controller.update_settings(settings)
            restart_fields = (
                "capture_source", "monitor_index", "window_handle", "window_title",
                "video_path", "scenario", "capture_backend", "model_path",
                "input_size", "onnx_provider",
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
        self._saved_window_handle = settings.window_handle
        self._saved_window_title = settings.window_title
        self._load(settings)
        self._refresh_screens()
        self._refresh_windows()
        self.status.setText("valeurs par défaut restaurées")
        self.status.setStyleSheet(f"color: {theme.SUCCESS};")

    def _load(self, settings: Settings | None = None) -> None:
        settings = settings or self.controller.settings
        self._loading = True
        try:
            index = self.source_combo.findData(settings.capture_source)
            self.source_combo.setCurrentIndex(index if index >= 0 else 0)
            index = self.backend_combo.findData(settings.capture_backend)
            self.backend_combo.setCurrentIndex(index if index >= 0 else 0)
            self.model_edit.setText(settings.model_path)
            index = self.input_size_combo.findData(int(settings.input_size))
            self.input_size_combo.setCurrentIndex(index if index >= 0 else 3)
            self.conf_slider.setValue(int(round(settings.confidence_threshold * 100)))
            self.conf_value.setText(f"{settings.confidence_threshold:.2f}")
            index = self.provider_combo.findData(settings.onnx_provider)
            self.provider_combo.setCurrentIndex(index if index >= 0 else 0)
            index = self.fps_combo.findData(int(settings.analysis_fps))
            self.fps_combo.setCurrentIndex(index if index >= 0 else 2)
            self.crosshair_x_spin.setValue(float(settings.crosshair_offset_x))
            self.crosshair_y_spin.setValue(float(settings.crosshair_offset_y))
            self.anatomical_check.setChecked(settings.allow_anatomical_head)
            self.debug_check.setChecked(settings.show_debug_overlay)
            self.video_edit.setText(settings.video_path)
            index = self.scenario_combo.findData(settings.scenario)
            self.scenario_combo.setCurrentIndex(index if index >= 0 else 0)
            self._saved_window_handle = settings.window_handle
            self._saved_window_title = settings.window_title
        finally:
            self._loading = False
        self._update_source_stack()

    def on_show(self) -> None:
        self._load()
        self._refresh_screens()
        self._refresh_windows()

    def refresh(self, snapshot: MetricsSnapshot) -> None:
        return None
