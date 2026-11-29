"""Reusable widgets: metric cards, status badges, live preview and plots."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from aimlab.contracts import Frame, TrackState
from aimlab.pipeline import ProcessResult
from aimlab.gui.theme import ACCENT, BLUE, BORDER, DANGER, MUTED, PANEL, SUCCESS, TEXT, WARNING


class Card(QFrame):
    """A small metric card with a title, a large value and an optional sub-label."""

    def __init__(self, title: str, value: str = "—", sub: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(2)
        self.title = QLabel(title.upper())
        self.title.setObjectName("cardTitle")
        self.value = QLabel(value)
        self.value.setObjectName("cardValue")
        self.sub = QLabel(sub)
        self.sub.setObjectName("cardSub")
        self.sub.setWordWrap(True)
        layout.addWidget(self.title)
        layout.addWidget(self.value)
        layout.addWidget(self.sub)

    def set_value(self, value: str, sub: str | None = None) -> None:
        self.value.setText(value)
        if sub is not None:
            self.sub.setText(sub)


class StatusBadge(QLabel):
    COLORS = {
        "neutral": MUTED,
        "success": SUCCESS,
        "warning": WARNING,
        "danger": DANGER,
        "info": BLUE,
        "accent": ACCENT,
    }

    def __init__(self, text: str = "idle", level: str = "neutral", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.set_state(text, level)

    def set_state(self, text: str, level: str = "neutral") -> None:
        color = self.COLORS.get(level, MUTED)
        self.setText(text)
        self.setStyleSheet(
            f"QLabel {{ color: {color}; border: 1px solid {color}; border-radius: 9px;"
            f" padding: 2px 10px; font-weight: 700; font-size: 11px; }}"
        )


class PathEdit(QWidget):
    """A line edit with a real browse button."""

    textChanged = Signal(str)

    def __init__(self, mode: str = "file", file_filter: str = "All files (*)", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.mode = mode
        self.file_filter = file_filter
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.edit = QLineEdit()
        self.button = QPushButton("Browse…")
        self.button.setFixedWidth(86)
        self.button.clicked.connect(self._browse)
        self.edit.textChanged.connect(self.textChanged.emit)
        layout.addWidget(self.edit, 1)
        layout.addWidget(self.button)

    def _browse(self) -> None:
        if self.mode == "dir":
            path = QFileDialog.getExistingDirectory(self, "Select directory", self.edit.text() or str(Path.home()))
        elif self.mode == "save":
            path, _ = QFileDialog.getSaveFileName(self, "Select file", self.edit.text(), self.file_filter)
        else:
            path, _ = QFileDialog.getOpenFileName(self, "Select file", self.edit.text(), self.file_filter)
        if path:
            self.edit.setText(path)

    def path(self) -> str:
        return self.edit.text().strip()

    def set_path(self, value: str) -> None:
        self.edit.setText(value)


class VideoPreview(QWidget):
    """Live BGR frame with detection/tracking overlays. Never invents content."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(420, 240)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._image: QImage | None = None
        self._frame: Frame | None = None
        self._result: ProcessResult | None = None
        self._trails: dict[int, list[tuple[float, float]]] = {}
        self.show_boxes = True
        self.show_trails = True

    def clear(self) -> None:
        self._image = None
        self._frame = None
        self._result = None
        self._trails.clear()
        self.update()

    def set_frame(self, frame: Frame, result: ProcessResult | None = None) -> None:
        if frame.image.ndim == 2:
            rgb = np.stack([frame.image] * 3, axis=-1)
        else:
            rgb = frame.image[:, :, ::-1]
        rgb = np.ascontiguousarray(rgb)
        self._image = QImage(rgb.data, rgb.shape[1], rgb.shape[0], rgb.strides[0],
                             QImage.Format.Format_RGB888).copy()
        self._frame = frame
        self._result = result
        if result is not None:
            live = {tr.track_id for tr in result.tracks}
            for tid in list(self._trails):
                if tid not in live:
                    del self._trails[tid]
            for tr in result.tracks:
                point = ((tr.head_x, tr.head_y) if tr.has_head
                         else (tr.x + tr.w / 2.0, tr.y + tr.h / 2.0))
                self._trails.setdefault(tr.track_id, []).append(point)
                self._trails[tr.track_id] = self._trails[tr.track_id][-60:]
        self.update()

    def _image_rect(self) -> QRectF:
        area = QRectF(self.rect()).adjusted(6, 6, -6, -6)
        if self._image is None:
            return area
        size = self._image.size()
        size.scale(area.size().toSize(), Qt.AspectRatioMode.KeepAspectRatio)
        x = area.x() + (area.width() - size.width()) / 2.0
        y = area.y() + (area.height() - size.height()) / 2.0
        return QRectF(x, y, size.width(), size.height())

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt API
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), QColor("#080c10"))
        if self._image is None or self._frame is None:
            painter.setPen(QColor(MUTED))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter,
                             "No live preview\nStart a replay/video or Windows capture source")
            return
        target = self._image_rect()
        painter.drawImage(target, self._image)
        if not self.show_boxes or self._result is None:
            return
        frame = self._frame
        sx = target.width() / max(1, frame.width)
        sy = target.height() / max(1, frame.height)

        def pt(x: float, y: float) -> QPointF:
            return QPointF(target.x() + x * sx, target.y() + y * sy)

        # Detections in a dim blue, tracks in green/amber; the selected target is cyan.
        painter.setPen(QPen(QColor(70, 110, 150), 1, Qt.PenStyle.DashLine))
        for det in self._result.detections:
            painter.drawRect(QRectF(pt(det.x, det.y), pt(det.x + det.w, det.y + det.h)))
        target_id = self._result.target.track_id if self._result.target and self._result.target.valid else None
        if self.show_trails:
            for tid, trail in self._trails.items():
                if len(trail) < 2:
                    continue
                color = QColor(ACCENT if tid == target_id else SUCCESS)
                color.setAlpha(120)
                painter.setPen(QPen(color, 1.5))
                path = QPainterPath()
                path.moveTo(pt(*trail[0]))
                for point in trail[1:]:
                    path.lineTo(pt(*point))
                painter.drawPath(path)
        for tr in self._result.tracks:
            if tr.state == TrackState.CONFIRMED:
                color = QColor(ACCENT if tr.track_id == target_id else SUCCESS)
                width = 2.5 if tr.track_id == target_id else 1.5
            elif tr.state == TrackState.LOST:
                color = QColor(WARNING)
                width = 1
            else:
                color = QColor(MUTED)
                width = 1
            painter.setPen(QPen(color, width))
            painter.drawRect(QRectF(pt(tr.x, tr.y), pt(tr.x + tr.w, tr.y + tr.h)))
            painter.setPen(QPen(color, 1))
            painter.setFont(QFont("Segoe UI", 8))
            label = f"#{tr.track_id} {tr.class_name or 'object'} {tr.state.value} {tr.conf:.2f}"
            if tr.has_head:
                label += f" head {tr.head_conf:.2f}"
            painter.drawText(pt(tr.x, tr.y) + QPointF(2, -4), label)
            if tr.has_head and tr.head_x is not None and tr.head_y is not None:
                hp = pt(tr.head_x, tr.head_y)
                painter.setPen(QPen(QColor(ACCENT), 2))
                painter.drawLine(hp + QPointF(-5, 0), hp + QPointF(5, 0))
                painter.drawLine(hp + QPointF(0, -5), hp + QPointF(0, 5))
        # Crosshair is the frame centre by contract for this harness.
        c = pt(frame.width / 2.0, frame.height / 2.0)
        painter.setPen(QPen(QColor("#ffffff"), 1))
        painter.drawLine(c + QPointF(-9, 0), c + QPointF(9, 0))
        painter.drawLine(c + QPointF(0, -9), c + QPointF(0, 9))


@dataclass(slots=True)
class PlotSeries:
    name: str
    points: list[tuple[float, float]]
    color: str = ACCENT


class ResponsePlot(QWidget):
    """Small dependency-free line plot for controller step responses."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(230)
        self._series: list[PlotSeries] = []
        self._title = "Controller response"
        self._x_label = "ms"
        self._y_label = ""

    def set_series(self, series: list[PlotSeries], title: str = "Controller response",
                   x_label: str = "ms", y_label: str = "") -> None:
        self._series = series
        self._title = title
        self._x_label = x_label
        self._y_label = y_label
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt API
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), QColor(PANEL))
        area = QRectF(self.rect()).adjusted(48, 30, -16, -34)
        painter.setPen(QColor(TEXT))
        painter.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        painter.drawText(QRectF(12, 6, self.width() - 24, 20), Qt.AlignmentFlag.AlignLeft, self._title)
        if not self._series or not any(s.points for s in self._series):
            painter.setPen(QColor(MUTED))
            painter.drawText(area, Qt.AlignmentFlag.AlignCenter, "Run a simulation to plot a response")
            return
        xs = [p[0] for s in self._series for p in s.points]
        ys = [p[1] for s in self._series for p in s.points]
        xmax = max(xs) if max(xs) > 0 else 1.0
        ymax = max(max(ys), 1e-9)
        ymin = min(min(ys), 0.0)
        yspan = max(ymax - ymin, 1e-9)

        def xy(x: float, y: float) -> QPointF:
            return QPointF(area.x() + (x / xmax) * area.width(),
                           area.bottom() - ((y - ymin) / yspan) * area.height())

        painter.setPen(QPen(QColor(BORDER), 1))
        for i in range(5):
            y = area.top() + i * area.height() / 4.0
            painter.drawLine(QPointF(area.left(), y), QPointF(area.right(), y))
        painter.setPen(QColor(MUTED))
        painter.setFont(QFont("Segoe UI", 8))
        painter.drawText(QRectF(2, area.bottom() - 8, 42, 16), Qt.AlignmentFlag.AlignRight,
                         f"{ymin:.1f}")
        painter.drawText(QRectF(2, area.top() - 8, 42, 16), Qt.AlignmentFlag.AlignRight,
                         f"{ymax:.1f}")
        painter.drawText(QRectF(area.right() - 80, area.bottom() + 4, 80, 16),
                         Qt.AlignmentFlag.AlignRight, f"{xmax:.1f} {self._x_label}")
        if self._y_label:
            painter.drawText(QRectF(4, 6, 42, 16), Qt.AlignmentFlag.AlignLeft, self._y_label)
        for series in self._series:
            if not series.points:
                continue
            path = QPainterPath()
            first = True
            for x, y in series.points:
                p = xy(x, y)
                if first:
                    path.moveTo(p)
                    first = False
                else:
                    path.lineTo(p)
            painter.setPen(QPen(QColor(series.color), 2))
            painter.drawPath(path)
        # Legend
        lx = area.left() + 8
        for series in self._series:
            painter.setPen(QPen(QColor(series.color), 3))
            painter.drawLine(QPointF(lx, area.top() + 10), QPointF(lx + 18, area.top() + 10))
            painter.setPen(QColor(TEXT))
            painter.setFont(QFont("Segoe UI", 8))
            painter.drawText(QPointF(lx + 24, area.top() + 14), series.name)
            lx += 32 + painter.fontMetrics().horizontalAdvance(series.name)
