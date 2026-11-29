"""Main application window and navigation."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from aimlab import __version__
from aimlab.gui.controller import AimLabController
from aimlab.gui.onboarding import FirstRunDialog
from aimlab.gui.pages import (
    BenchmarkPage,
    CapturePage,
    ConfigPage,
    DashboardPage,
    DetectionPage,
    LogsPage,
    PerformancePage,
    SimulationPage,
    StatisticsPage,
    TargetPage,
    TrackingPage,
    UnrealPage,
)
from aimlab.gui.pages.base import Page
from aimlab.gui.theme import ACCENT
from aimlab.gui.widgets import StatusBadge

_log = logging.getLogger("aimlab.gui.window")


class MainWindow(QMainWindow):
    def __init__(self, controller: AimLabController, *, show_onboarding: bool = False,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.controller = controller
        self.setWindowTitle(f"AimLab {__version__} — computer-vision research harness")
        self.resize(1440, 900)
        self.setMinimumSize(1120, 720)

        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(216)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(12, 16, 12, 16)
        side_layout.setSpacing(4)
        brand = QLabel("AimLab")
        brand.setStyleSheet(f"font-size: 24px; font-weight: 800; color: {ACCENT};")
        side_layout.addWidget(brand)
        version = QLabel(f"v{__version__} · research harness")
        version.setObjectName("muted")
        side_layout.addWidget(version)
        side_layout.addSpacing(14)

        self.pages: list[Page] = [
            DashboardPage(controller),
            CapturePage(controller),
            DetectionPage(controller),
            TrackingPage(controller),
            TargetPage(controller),
            SimulationPage(controller),
            PerformancePage(controller),
            StatisticsPage(controller),
            ConfigPage(controller),
            LogsPage(controller),
            BenchmarkPage(controller),
            UnrealPage(controller),
        ]
        self.nav_buttons: list[QPushButton] = []
        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        names = ["Dashboard", "Capture", "Detection", "Tracking", "Target Selection",
                 "Aim Controller", "Performance", "Statistics", "Settings", "Logs", "Benchmark",
                 "Unreal Bridge"]
        for i, (name, page) in enumerate(zip(names, self.pages)):
            button = QPushButton(name)
            button.setObjectName("navButton")
            button.setCheckable(True)
            button.setChecked(i == 0)
            button.clicked.connect(lambda _checked=False, idx=i: self._select(idx))
            self.nav_group.addButton(button, i)
            self.nav_buttons.append(button)
            side_layout.addWidget(button)
        side_layout.addStretch(1)
        hint = QLabel("F1: about\nCtrl+1..0: pages")
        hint.setObjectName("muted")
        side_layout.addWidget(hint)
        root.addWidget(sidebar)

        main = QWidget()
        main_layout = QVBoxLayout(main)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        header = QFrame()
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(24, 12, 24, 4)
        title = QLabel("Real-time computer-vision research")
        title.setObjectName("subtitle")
        header_layout.addWidget(title)
        header_layout.addStretch(1)
        self.run_badge = StatusBadge("idle", "neutral")
        header_layout.addWidget(self.run_badge)
        main_layout.addWidget(header)
        self.stack = QStackedWidget()
        for page in self.pages:
            self.stack.addWidget(page)
        main_layout.addWidget(self.stack, 1)
        root.addWidget(main, 1)
        self.setCentralWidget(central)
        self.statusBar().showMessage("Ready. Start a synthetic/replay source, or connect the Unreal bridge.")

        self._build_menu()
        self._install_shortcuts()
        controller.run_state_changed.connect(self._on_run_state)
        controller.error.connect(lambda message: self.statusBar().showMessage(message, 12000))
        self._select(0)
        if show_onboarding:
            self.show_onboarding()

    def _build_menu(self) -> None:
        file_menu = self.menuBar().addMenu("&File")
        save = QAction("&Save configuration", self)
        save.setShortcut(QKeySequence.StandardKey.Save)
        save.triggered.connect(self.pages[8]._save)  # type: ignore[attr-defined]
        file_menu.addAction(save)
        open_folder = QAction("Open &user config folder", self)
        open_folder.triggered.connect(self._open_config_folder)
        file_menu.addAction(open_folder)
        file_menu.addSeparator()
        quit_action = QAction("&Quit", self)
        quit_action.setShortcut(QKeySequence.StandardKey.Quit)
        quit_action.triggered.connect(self.close)
        file_menu.addAction(quit_action)
        help_menu = self.menuBar().addMenu("&Help")
        about = QAction("&About AimLab", self)
        about.setShortcut(QKeySequence.StandardKey.HelpContents)
        about.triggered.connect(self._about)
        help_menu.addAction(about)

    def _install_shortcuts(self) -> None:
        for i in range(10):
            key = f"Ctrl+{(i + 1) % 10}"
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.activated.connect(lambda idx=i: self._select(idx))

    def _select(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        self.nav_buttons[index].setChecked(True)
        self.pages[index].on_show()

    def _on_run_state(self, running: bool, message: str) -> None:
        self.run_badge.set_state("running" if running else "idle",
                                 "success" if running else "neutral")
        self.run_badge.setToolTip(message)
        self.statusBar().showMessage(message, 8000)

    def _open_config_folder(self) -> None:
        path = self.controller.config_path
        folder = path.parent if path is not None else Path.home()
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _about(self) -> None:
        QMessageBox.about(
            self, "About AimLab",
            f"<h2>AimLab {__version__}</h2>"
            "<p>Computer-vision research harness for a developer-sanctioned test shooter.</p>"
            "<p>No commercial game is targeted, no anti-cheat is bypassed, and no shot is "
            "fired by the software. Aim corrections leave only through the configured "
            "AimSink; the Unreal bridge is the documented native path.</p>"
            "<p>GPU/VRAM telemetry is shown as n/a when unavailable; it is never estimated.</p>",
        )

    def show_onboarding(self) -> bool:
        dialog = FirstRunDialog(self)
        accepted = dialog.exec() == FirstRunDialog.DialogCode.Accepted
        if accepted and dialog.start_demo:
            self.pages[0]._start_demo()  # type: ignore[attr-defined]
        return dialog.skip_check.isChecked()

    def start_demo(self) -> None:
        self.pages[0]._start_demo()  # type: ignore[attr-defined]

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt API
        self.controller.stop()
        for page in self.pages:
            try:
                page.on_close()
            except Exception:
                _log.exception("page cleanup failed for %s", type(page).__name__)
        event.accept()
