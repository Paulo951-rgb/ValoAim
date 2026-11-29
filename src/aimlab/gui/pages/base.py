"""Shared page shell."""

from __future__ import annotations

from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from aimlab.gui.controller import AimLabController


class Page(QWidget):
    def __init__(self, title: str, subtitle: str, controller: AimLabController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.controller = controller
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(24, 20, 24, 20)
        self.layout.setSpacing(14)
        heading = QLabel(title)
        heading.setObjectName("title")
        self.layout.addWidget(heading)
        sub = QLabel(subtitle)
        sub.setObjectName("subtitle")
        sub.setWordWrap(True)
        self.layout.addWidget(sub)
        self.body = QVBoxLayout()
        self.body.setSpacing(12)
        self.layout.addLayout(self.body, 1)

    def on_show(self) -> None:
        """Called when the page becomes visible."""

    def on_close(self) -> None:
        """Release page-owned threads/resources before the window closes."""
