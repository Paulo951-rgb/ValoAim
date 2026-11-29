"""Analysis page: live preview, detections, head markers and crosshair metrics."""

from __future__ import annotations

import math
from dataclasses import replace

import cv2
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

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
        self.add_heading("Analyse", "Flux réel, boîtes, identités, pistes, têtes estimées et viseur.")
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
        target_title = QLabel("CIBLE LA PLUS PROCHE")
        target_title.setObjectName("tileTitle")
        target_card.body.addWidget(target_title)
        self.row_target = InfoRow("Cible")
        self.row_class = InfoRow("Personnage")
        self.row_detection = InfoRow("Confiance détection")
        self.row_head = InfoRow("Tête")
        self.row_head_confidence = InfoRow("Fiabilité tête")
        self.row_distance = InfoRow("Distance viseur")
        self.row_offset = InfoRow("Écart X / Y")
        self.row_angle = InfoRow("Angle de correction")
        self.row_variation = InfoRow("Variation")
        self.row_stability = InfoRow("Stabilité suivi")
        self.row_samples = InfoRow("Échantillons")
        self.row_reason = InfoRow("Raison")
        for row in (
            self.row_target, self.row_class, self.row_detection, self.row_head,
            self.row_head_confidence, self.row_distance, self.row_offset,
            self.row_angle, self.row_variation, self.row_stability,
            self.row_samples, self.row_reason,
        ):
            target_card.body.addWidget(row)
        detail.addWidget(target_card, 1)

        perf_card = Card()
        perf_title = QLabel("PERFORMANCES MESURÉES")
        perf_title.setObjectName("tileTitle")
        perf_card.body.addWidget(perf_title)
        self.row_capture = InfoRow("Capture")
        self.row_detect = InfoRow("Inférence")
        self.row_track = InfoRow("Tracking")
        self.row_head_time = InfoRow("Tête")
        self.row_analysis_time = InfoRow("Analyse viseur")
        self.row_total = InfoRow("Total")
        self.row_age = InfoRow("Âge image")
        self.row_backend = InfoRow("Backend")
        self.row_source = InfoRow("Source")
        for row in (
            self.row_capture, self.row_detect, self.row_track, self.row_head_time,
            self.row_analysis_time, self.row_total, self.row_age,
            self.row_backend, self.row_source,
        ):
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
        nearest_id = result.analysis.track_id
        for track in result.tracks:
            color = QColor(_CLASS_COLORS.get(track.class_name, _CLASS_COLORS["unknown"]))
            box = QRectF(track.bbox.x * sx, track.bbox.y * sy, track.bbox.w * sx, track.bbox.h * sy)
            painter.setPen(QPen(color, 2.0 if track.track_id == nearest_id else 1.4))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(box)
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
                # A ringed diamond is deliberately different from a box corner:
                # this is a geometric estimate, not a keypoint detection.
                painter.setPen(QPen(QColor("#FFD166"), 1.6, Qt.PenStyle.DashLine))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(QPointF(hx, hy), 6.0, 6.0)
                painter.setPen(QPen(QColor("#FFFFFF"), 1.6))
                painter.drawLine(QPointF(hx - 4, hy), QPointF(hx + 4, hy))
                painter.drawLine(QPointF(hx, hy - 4), QPointF(hx, hy + 4))
                if self._show_debug:
                    distance = result.crosshair.distance_to(track.head.point)
                    painter.setPen(QPen(QColor("#FFD166")))
                    painter.drawText(QPointF(hx + 8, hy - 5), f"{distance:.0f} px")

        analysis = result.analysis
        if analysis.head is not None:
            hx, hy = analysis.head.x * sx, analysis.head.y * sy
            cx, cy = result.crosshair.x * sx, result.crosshair.y * sy
            painter.setPen(QPen(QColor(theme.ACCENT), 1.5, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(cx, cy), QPointF(hx, hy))
            painter.setPen(QPen(QColor(theme.ACCENT), 2.0))
            painter.setBrush(QColor(theme.ACCENT))
            painter.drawEllipse(QPointF(hx, hy), 5.0, 5.0)
            if analysis.distance_px is not None:
                mid = QPointF((cx + hx) / 2.0, (cy + hy) / 2.0)
                painter.setPen(QPen(QColor(theme.ACCENT)))
                painter.drawText(mid, f"{analysis.distance_px:.0f} px")

        cross_x, cross_y = result.crosshair.x * sx, result.crosshair.y * sy
        painter.setPen(QPen(QColor("#E6EDF3"), 1.3))
        painter.drawLine(QPointF(cross_x - 9, cross_y), QPointF(cross_x + 9, cross_y))
        painter.drawLine(QPointF(cross_x, cross_y - 9), QPointF(cross_x, cross_y + 9))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(cross_x, cross_y), 13.0, 13.0)

    def refresh(self, snapshot: MetricsSnapshot) -> None:
        self.tile_fps.set_value(f"{snapshot.detect_fps:.0f}")
        self.tile_infer.set_value(
            f"{snapshot.latency_detect_ms.p50:.1f} ms" if snapshot.latency_detect_ms else "—"
        )
        self.tile_latency.set_value(
            f"{snapshot.latency_total_ms.p50:.1f} ms" if snapshot.latency_total_ms else "—"
        )
        self.tile_det.set_value(str(snapshot.n_detections))
        self.tile_tracks.set_value(str(snapshot.n_tracks))

        analysis = snapshot.analysis
        if analysis is not None and analysis.valid:
            self.row_target.set_value(f"#{analysis.track_id}", "success")
            self.row_class.set_value(analysis.class_name or "unknown")
            self.row_detection.set_value(
                f"{analysis.detection_confidence:.2f}"
                if analysis.detection_confidence is not None else "—"
            )
            head = analysis.head
            if head is not None:
                self.row_head.set_value("géométrique (approx.)", "warning")
                self.row_head_confidence.set_value(
                    f"{head.reliability_label} · {head.confidence:.2f}", "warning"
                )
            else:
                self.row_head.set_value("—")
                self.row_head_confidence.set_value("—")
            self.row_distance.set_value(
                f"{analysis.distance_px:.0f} px" if analysis.distance_px is not None else "—"
            )
            if head is not None:
                dx = head.x - analysis.crosshair.x
                dy = head.y - analysis.crosshair.y
                self.row_offset.set_value(f"X {dx:+.0f} px · Y {dy:+.0f} px")
                self.row_angle.set_value(f"{math.degrees(math.atan2(dy, dx)):+.1f}°")
            else:
                self.row_offset.set_value("—")
                self.row_angle.set_value("—")
            self.row_variation.set_value(
                f"{analysis.distance_delta_px_s:+.0f} px/s"
                if analysis.distance_delta_px_s is not None else "—"
            )
            self.row_stability.set_value(
                f"{analysis.stability:.2f}" if analysis.stability is not None else "—"
            )
            self.row_samples.set_value(str(analysis.samples))
            self.row_reason.set_value(analysis.reason)
        else:
            self.row_target.set_value("aucune", "warning")
            self.row_class.set_value("—")
            self.row_detection.set_value("—")
            self.row_offset.set_value("—")
            self.row_angle.set_value("—")
            self.row_head.set_value("—")
            self.row_head_confidence.set_value("—")
            self.row_distance.set_value("—")
            self.row_variation.set_value("—")
            self.row_stability.set_value("—")
            self.row_samples.set_value("—")
            self.row_reason.set_value(analysis.reason if analysis is not None else "no_target")

        capture = f"{snapshot.capture_fps:.0f} images/s"
        if snapshot.latency_capture_ms is not None:
            capture += f" · {snapshot.latency_capture_ms.p50:.1f} ms"
        self.row_capture.set_value(capture)
        self.row_detect.set_value(
            f"{snapshot.latency_detect_ms.p50:.1f} ms" if snapshot.latency_detect_ms else "—"
        )
        self.row_track.set_value(
            f"{snapshot.latency_track_ms.p50:.1f} ms" if snapshot.latency_track_ms else "—"
        )
        self.row_head_time.set_value(
            f"{snapshot.latency_head_ms.p50:.2f} ms" if snapshot.latency_head_ms else "—"
        )
        self.row_analysis_time.set_value(
            f"{snapshot.latency_analysis_ms.p50:.2f} ms" if snapshot.latency_analysis_ms else "—"
        )
        self.row_total.set_value(
            f"{snapshot.latency_total_ms.p50:.1f} ms" if snapshot.latency_total_ms else "—"
        )
        self.row_age.set_value(f"{snapshot.frame_age_ms:.0f} ms")
        self.row_backend.set_value(
            f"{snapshot.model.backend} · {snapshot.model.device}" if snapshot.model else "—"
        )
        self.row_source.set_value(
            f"{snapshot.source.kind} · {snapshot.source.backend}"
            if snapshot.source is not None else "—"
        )
