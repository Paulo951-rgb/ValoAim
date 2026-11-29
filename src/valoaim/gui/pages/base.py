"""Shared page shell."""

from __future__ import annotations

from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from valoaim.app.controller import ApplicationController
from valoaim.contracts import MetricsSnapshot


class Page(QWidget):
    def __init__(self, controller: ApplicationController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.controller = controller
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(28, 22, 28, 22)
        self.root.setSpacing(14)

    def add_heading(self, title: str, subtitle: str) -> None:
        heading = QLabel(title)
        heading.setObjectName("title")
        sub = QLabel(subtitle)
        sub.setObjectName("subtitle")
        sub.setWordWrap(True)
        self.root.addWidget(heading)
        self.root.addWidget(sub)

    def refresh(self, snapshot: MetricsSnapshot) -> None:
        """Update from a real published snapshot."""

    def on_show(self) -> None:
        """Called when the page becomes visible."""
