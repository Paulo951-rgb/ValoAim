"""Reusable widgets for the compact ValoAim interface."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from valoaim.gui import theme


class Card(QFrame):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(16, 14, 16, 14)
        self.body.setSpacing(8)


class StatTile(Card):
    def __init__(self, title: str, value: str = "—", sub: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.title = QLabel(title.upper())
        self.title.setObjectName("tileTitle")
        self.value = QLabel(value)
        self.value.setObjectName("tileValue")
        self.sub = QLabel(sub)
        self.sub.setObjectName("tileSub")
        self.body.addWidget(self.title)
        self.body.addWidget(self.value)
        self.body.addWidget(self.sub)

    def set_value(self, value: str, sub: str | None = None) -> None:
        self.value.setText(value)
        if sub is not None:
            self.sub.setText(sub)


class StatusPill(QLabel):
    def __init__(self, text: str = "—", level: str = "neutral", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.set_state(text, level)

    def set_state(self, text: str, level: str = "neutral") -> None:
        colors = {
            "success": (theme.SUCCESS, "#0E2A25"),
            "danger": (theme.DANGER, "#2C1518"),
            "warning": (theme.WARNING, "#2B2110"),
            "info": (theme.BLUE, "#101E33"),
            "neutral": (theme.MUTED, theme.PANEL_ALT),
        }
        fg, bg = colors.get(level, colors["neutral"])
        self.setText(text)
        self.setStyleSheet(
            f"color: {fg}; background-color: {bg}; border: 1px solid {fg};"
            "border-radius: 9px; padding: 3px 10px; font-size: 11px; font-weight: 700;"
        )


class ActivityIndicator(QWidget):
    """Small pulsing dot; animated only while the pipeline runs."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(28, 28)
        self._phase = 0.0
        self._active = False
        self._timer = QTimer(self)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._tick)

    def set_active(self, active: bool) -> None:
        self._active = active
        if active:
            self._timer.start()
        else:
            self._timer.stop()
            self._phase = 0.0
        self.update()

    def _tick(self) -> None:
        self._phase = (self._phase + 0.12) % 1.0
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt API
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        center = QRectF(0, 0, 28, 28).center()
        if not self._active:
            painter.setBrush(QColor("#3A4757"))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(center, 5, 5)
            return
        for i in range(3):
            radius = 5 + i * 4 + 2 * self._phase
            alpha = max(20, 160 - i * 50 - int(self._phase * 40))
            color = QColor(theme.ACCENT)
            color.setAlpha(alpha)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(color, 2))
            painter.drawEllipse(center, radius, radius)
        painter.setBrush(QColor(theme.ACCENT))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(center, 4, 4)


class CheckRow(QWidget):
    def __init__(self, name: str, ok: bool | None, detail: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(10)
        self.icon = QLabel()
        self.icon.setFixedWidth(18)
        self.name = QLabel(name)
        self.name.setFixedWidth(92)
        self.detail = QLabel(detail)
        self.detail.setObjectName("muted")
        self.detail.setWordWrap(True)
        layout.addWidget(self.icon)
        layout.addWidget(self.name)
        layout.addWidget(self.detail, 1)
        self.set_state(ok, detail)

    def set_state(self, ok: bool | None, detail: str = "") -> None:
        if ok is True:
            self.icon.setText("✓")
            self.icon.setStyleSheet(f"color: {theme.SUCCESS}; font-weight: 800;")
        elif ok is False:
            self.icon.setText("✕")
            self.icon.setStyleSheet(f"color: {theme.DANGER}; font-weight: 800;")
        else:
            self.icon.setText("…")
            self.icon.setStyleSheet(f"color: {theme.WARNING}; font-weight: 800;")
        if detail:
            self.detail.setText(detail)


class InfoRow(QWidget):
    def __init__(self, label: str, value: str = "—", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.label = QLabel(label)
        self.label.setObjectName("muted")
        self.value = QLabel(value)
        self.value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.label)
        layout.addStretch(1)
        layout.addWidget(self.value)

    def set_value(self, value: str, level: str | None = None) -> None:
        self.value.setText(value)
        if level == "success":
            self.value.setStyleSheet(f"color: {theme.SUCCESS};")
        elif level == "danger":
            self.value.setStyleSheet(f"color: {theme.DANGER};")
        elif level == "warning":
            self.value.setStyleSheet(f"color: {theme.WARNING};")
        elif level == "accent":
            self.value.setStyleSheet(f"color: {theme.ACCENT};")
        else:
            self.value.setStyleSheet("")
