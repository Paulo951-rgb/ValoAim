"""First-run onboarding dialog: capabilities, limits and a real demo entry point."""

from __future__ import annotations

import platform

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from aimlab import __version__
from aimlab.system import describe_hardware


class FirstRunDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Welcome to AimLab")
        self.setMinimumWidth(640)
        self.start_demo = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 22, 26, 20)
        title = QLabel(f"AimLab {__version__}")
        title.setObjectName("title")
        layout.addWidget(title)
        body = QLabel(
            "<p>A computer-vision research harness for a developer-sanctioned test shooter.</p>"
            "<p><b>What works now:</b> synthetic and replay capture, colour-blob detection, "
            "YOLO ONNX adapter, ByteTrack tracking, anatomical head estimation, target "
            "selection, four aim controllers, real metrics, benchmark scenarios.</p>"
            "<p><b>What is deliberately blocked:</b> Windows Graphics Capture / DXGI capture "
            "until run on a Windows target, and the official game input API until its "
            "documentation is supplied. No code path injects input or fires a shot.</p>"
            "<p>The demo uses generated frames and the recording sink. It is not a game.</p>"
        )
        body.setWordWrap(True)
        body.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(body)
        hardware = describe_hardware()
        providers = hardware.get("onnx_providers") or ["none (onnxruntime missing)"]
        hw = QLabel(
            f"Detected: {platform.platform()} · CPU {hardware.get('cpu_count', '?')} threads · "
            f"RAM {hardware.get('ram_total_mb', '?')} MB · ONNX providers {', '.join(providers)}"
        )
        hw.setObjectName("muted")
        hw.setWordWrap(True)
        layout.addWidget(hw)
        self.skip_check = QCheckBox("Do not show this again")
        layout.addWidget(self.skip_check)
        actions = QHBoxLayout()
        actions.addStretch(1)
        close = QPushButton("Close")
        close.clicked.connect(self.reject)
        demo = QPushButton("Start synthetic demo")
        demo.setObjectName("primary")
        demo.clicked.connect(self._accept_demo)
        actions.addWidget(close)
        actions.addWidget(demo)
        layout.addLayout(actions)

    def _accept_demo(self) -> None:
        self.start_demo = True
        self.accept()
