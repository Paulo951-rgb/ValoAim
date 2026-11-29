"""Analysis page: live preview and measured overlay.

Drawing happens in the GUI thread on a copy of the latest frame, throttled by the
controller (20 Hz). It never blocks the detection pipeline.
"""

from __future__ import annotations

from dataclasses import replace

import cv2
import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from valoaim.app.controller import ApplicationController
from valoaim.app.result import Preview
from valoaim.contracts import MetricsSnapshot
from valoaim.gui import theme
from valoaim.gui.pages.base import Page
from valoaim.gui.widgets import Card, InfoRow, StatTile

_CLASS_COLORS = {
    "iso": "#22D3EE",
    "jett": "#60A5FA",
    "neon": "#A78BFA",
    "phoenix": "#FB923C",
    "raze": "#F87171",
    "reyna": "#F472B6",
    "waylay": "#FACC15",
    "yoru": "#4ADE80",
    "unknown": "#94A3B8",
}


class AnalysisPage(Page):
    def __init__(self, controller: ApplicationController, parent: QWidget | None = None) -> None:
        super().__init__(controller, parent)
        self.add_heading("Analyse", "Flux réel, boîtes, identités, pistes et point de tête.")
        self._show_debug = bool(controller.settings.show_debug_overlay)

        bar = QHBoxLayout()
        self.tile_fps = StatTile("Analyse", "—", "images / s")
        self.tile_infer = StatTile("Inférence", "—", "P50")
        self.tile_latency = StatTile("Latence", "—", "P50 total")
        self.tile_det = StatTile("Détections", "—", "dernière image")
        self.tile_tracks = StatTile("Pistes", "—", "actives")
        for tile in (self.tile_fps, self.tile_infer, self.tile_latency, self.tile_det, self.tile_tracks):
            bar.addWidget(tile)
        self.root.addLayout(bar)

        preview_card = Card()
        header = QHBoxLayout()
        title = QLabel("APERÇU")
        title.setObjectName("tileTitle")
        header.addWidget(title)
        header.addStretch(1)
        self.debug_button = QPushButton("Infos debug")
        self.debug_button.setCheckable(True)
        self.debug_button.setChecked(self._show_debug)
        self.debug_button.toggled.connect(self._toggle_debug)
        header.addWidget(self.debug_button)
        preview_card.body.addLayout(header)
        self.image_label = QLabel("Aucun flux — démarrez l'analyse.")
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image_label.setMinimumSize(640, 340)
        self.image_label.setStyleSheet(
            f"background-color: #070B10; border: 1px solid {theme.BORDER}; border-radius: 8px;"
            f"color: {theme.MUTED};"
        )
        preview_card.body.addWidget(self.image_label, 1)
        self.root.addWidget(preview_card, 1)

        detail = QHBoxLayout()
        detail.setSpacing(14)
        target_card = Card()
        target_title = QLabel("CIBLE")
        target_title.setObjectName("tileTitle")
        target_card.body.addWidget(target_title)
        self.row_target = InfoRow("Cible")
        self.row_class = InfoRow("Personnage")
        self.row_distance = InfoRow("Distance viseur")
        self.row_head = InfoRow("Point de tête")
        self.row_visibility = InfoRow("Visibilité")
        self.row_bot = InfoRow("Bot entraînement")
        self.row_reason = InfoRow("Raison")
        for row in (self.row_target, self.row_class, self.row_distance, self.row_head,
                    self.row_visibility, self.row_bot, self.row_reason):
            target_card.body.addWidget(row)
        detail.addWidget(target_card, 1)

        perf_card = Card()
        perf_title = QLabel("PERFORMANCES")
        perf_title.setObjectName("tileTitle")
        perf_card.body.addWidget(perf_title)
        self.row_capture = InfoRow("Capture")
        self.row_detect = InfoRow("Inférence")
        self.row_track = InfoRow("Tracking")
        self.row_age = InfoRow("Âge image")
        self.row_backend = InfoRow("Backend")
        for row in (self.row_capture, self.row_detect, self.row_track, self.row_age, self.row_backend):
            perf_card.body.addWidget(row)
        detail.addWidget(perf_card, 1)
        self.root.addLayout(detail)

        self._last_image: QImage | None = None
        self._last_preview: Preview | None = None

    def _toggle_debug(self, checked: bool) -> None:
        self._show_debug = checked
        settings = replace(self.controller.settings, show_debug_overlay=checked)
        try:
            self.controller.update_settings(settings)
        except Exception:
            pass
        if self._last_image is not None:
            self.image_label.setPixmap(self._render())

    def set_preview(self, preview: Preview | None) -> None:
        if preview is None:
            return
        rgb = cv2.cvtColor(preview.image, cv2.COLOR_BGR2RGB)
        height, width, channels = rgb.shape
        image = QImage(rgb.data, width, height, channels * width, QImage.Format.Format_RGB888).copy()
        self._last_image = image
        self._last_preview = preview
        self.image_label.setText("")
        self.image_label.setPixmap(self._render())

    def _render(self) -> QPixmap:
        assert self._last_image is not None
        preview = self._last_preview
        target_size = self.image_label.size()
        source = self._last_image
        scaled = source.scaled(
            target_size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        pixmap = QPixmap.fromImage(scaled)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        scale_x = scaled.width() / source.width()
        scale_y = scaled.height() / source.height()
        if preview is not None:
            self._draw_overlay(painter, preview, scale_x, scale_y)
        painter.end()
        return pixmap

    def _draw_overlay(self, painter: QPainter, preview: Preview, sx: float, sy: float) -> None:
        result = preview.result
        font = QFont("Inter", 8)
        font.setBold(True)
        painter.setFont(font)
        for track in result.tracks:
            color = QColor(_CLASS_COLORS.get(track.class_name, _CLASS_COLORS["unknown"]))
            box = QRectF(track.bbox.x * sx, track.bbox.y * sy, track.bbox.w * sx, track.bbox.h * sy)
            painter.setPen(QPen(color, 1.6))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(box)
            if not self._show_debug:
                continue
            label = f"{track.class_name} {track.confidence:.2f} #{track.track_id}"
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, 150))
            metrics = painter.fontMetrics()
            text_width = metrics.horizontalAdvance(label) + 6
            painter.drawRect(QRectF(box.x(), max(0.0, box.y() - 15), text_width, 14))
            painter.setPen(QPen(color))
            painter.drawText(QPointF(box.x() + 3, max(11.0, box.y() - 4)), label)
            if track.head is not None:
                hx, hy = track.head.x * sx, track.head.y * sy
                painter.setPen(QPen(QColor("#FFFFFF"), 1.4))
                painter.setBrush(QColor("#FFFFFF"))
                painter.drawEllipse(QPointF(hx, hy), 3.0, 3.0)
        target = result.target
        if target is not None and target.head is not None:
            hx, hy = target.head.x * sx, target.head.y * sy
            cx, cy = result.crosshair.x * sx, result.crosshair.y * sy
            painter.setPen(QPen(QColor(theme.ACCENT), 1.4, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(cx, cy), QPointF(hx, hy))
            painter.setPen(QPen(QColor(theme.ACCENT), 1.6))
            painter.setBrush(QColor(theme.ACCENT))
            painter.drawEllipse(QPointF(hx, hy), 5.0, 5.0)
            if self._show_debug and target.distance_px is not None:
                mid = QPointF((cx + hx) / 2.0, (cy + hy) / 2.0)
                painter.setPen(QPen(QColor(theme.ACCENT)))
                painter.drawText(mid, f"{target.distance_px:.0f} px")
        cross_x, cross_y = result.crosshair.x * sx, result.crosshair.y * sy
        painter.setPen(QPen(QColor("#E6EDF3"), 1.2))
        painter.drawLine(QPointF(cross_x - 7, cross_y), QPointF(cross_x + 7, cross_y))
        painter.drawLine(QPointF(cross_x, cross_y - 7), QPointF(cross_x, cross_y + 7))

    def refresh(self, snapshot: MetricsSnapshot) -> None:
        self.tile_fps.set_value(f"{snapshot.detect_fps:.0f}")
        if snapshot.latency_detect_ms is not None:
            self.tile_infer.set_value(f"{snapshot.latency_detect_ms.p50:.1f} ms")
        else:
            self.tile_infer.set_value("—")
        if snapshot.latency_total_ms is not None:
            self.tile_latency.set_value(f"{snapshot.latency_total_ms.p50:.1f} ms")
        else:
            self.tile_latency.set_value("—")
        self.tile_det.set_value(str(snapshot.n_detections))
        self.tile_tracks.set_value(str(snapshot.n_tracks))
        target = snapshot.target
        if target is not None and target.valid:
            self.row_target.set_value(f"#{target.track_id}", "success")
            self.row_class.set_value(target.class_name or "unknown")
            self.row_distance.set_value(
                f"{target.distance_px:.0f} px" if target.distance_px is not None else "—"
            )
            if target.head is not None:
                method = {
                    "native": "natif (jeu)",
                    "pose": "pose",
                    "anatomical": "anatomique (approx.)",
                }.get(target.head.method.value, target.head.method.value)
                self.row_head.set_value(f"{method} · {target.head.confidence:.2f}")
            if target.visible is True:
                self.row_visibility.set_value("visible", "success")
            elif target.visible is False:
                self.row_visibility.set_value("invisible", "danger")
            else:
                self.row_visibility.set_value("inconnue", "warning")
            if target.is_bot is True:
                self.row_bot.set_value("oui", "success")
            elif target.is_bot is False:
                self.row_bot.set_value("non", "danger")
            else:
                self.row_bot.set_value("inconnu", "warning")
            self.row_reason.set_value(target.reason)
        else:
            self.row_target.set_value("aucune", "warning")
            self.row_class.set_value("—")
            self.row_distance.set_value("—")
            self.row_head.set_value("—")
            self.row_visibility.set_value("—")
            self.row_bot.set_value("—")
            self.row_reason.set_value(target.reason if target is not None else "no_target")
        self.row_capture.set_value(f"{snapshot.capture_fps:.0f} images/s")
        self.row_detect.set_value(
            f"{snapshot.latency_detect_ms.p50:.1f} ms" if snapshot.latency_detect_ms else "—"
        )
        self.row_track.set_value(
            f"{snapshot.latency_track_ms.p50:.1f} ms" if snapshot.latency_track_ms else "—"
        )
        self.row_age.set_value(f"{snapshot.frame_age_ms:.0f} ms")
        self.row_backend.set_value(
            f"{snapshot.model.backend} · {snapshot.model.device}" if snapshot.model else "—"
        )
