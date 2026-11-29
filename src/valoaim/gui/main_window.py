"""Three-page ValoAim window. No heavy work runs on the GUI thread."""

from __future__ import annotations

import logging
from typing import Callable

from PySide6.QtCore import QThread, QTimer
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from valoaim import __version__
from valoaim.app.controller import ApplicationController
from valoaim.gui.pages.analysis import AnalysisPage
from valoaim.gui.pages.home import HomePage
from valoaim.gui.pages.settings import SettingsPage
from valoaim.gui.widgets import StatusPill
from valoaim.gui.workers import FunctionWorker

_log = logging.getLogger("valoaim.gui")


class MainWindow(QMainWindow):
    def __init__(self, controller: ApplicationController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.controller = controller
        self.setWindowTitle(f"ValoAim {__version__}")
        self.resize(1600, 950)
        self.setMinimumSize(1280, 800)

        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(224)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(14, 20, 14, 18)
        side.setSpacing(6)
        brand = QLabel("ValoAim")
        brand.setObjectName("brand")
        side.addWidget(brand)
        tagline = QLabel("vision externe")
        tagline.setObjectName("muted")
        side.addWidget(tagline)
        side.addSpacing(18)

        self.pages = [
            HomePage(controller),
            AnalysisPage(controller),
            SettingsPage(controller),
        ]
        names = ["Accueil", "Analyse", "Paramètres"]
        self.nav_buttons: list[QPushButton] = []
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        for index, name in enumerate(names):
            button = QPushButton(name)
            button.setObjectName("navButton")
            button.setCheckable(True)
            button.setChecked(index == 0)
            button.clicked.connect(lambda _checked=False, i=index: self.select_page(i))
            self.group.addButton(button, index)
            self.nav_buttons.append(button)
            side.addWidget(button)
        side.addStretch(1)
        self.capture_pill = StatusPill("capture : —", "neutral")
        side.addWidget(self.capture_pill)
        version = QLabel(f"v{__version__} · Windows externe")
        version.setObjectName("muted")
        side.addWidget(version)
        root.addWidget(sidebar)

        main = QWidget()
        main_layout = QVBoxLayout(main)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        self.stack = QStackedWidget()
        for page in self.pages:
            self.stack.addWidget(page)
        main_layout.addWidget(self.stack, 1)
        root.addWidget(main, 1)
        self.setCentralWidget(central)
        self.statusBar().showMessage("Prêt. Choisissez une source puis cliquez sur DÉMARRER.")

        self.home: HomePage = self.pages[0]  # type: ignore[assignment]
        self.analysis: AnalysisPage = self.pages[1]  # type: ignore[assignment]
        self.settings_page: SettingsPage = self.pages[2]  # type: ignore[assignment]
        self.home.start_requested.connect(self._start)
        self.home.stop_requested.connect(self._stop)
        self.home.refresh_checks_requested.connect(self._refresh_checks)

        self._threads: list[QThread] = []
        self._workers: list[FunctionWorker] = []
        self._last_preview_id: int | None = None
        self._checks_requested = False
        self._timer = QTimer(self)
        self._timer.setInterval(100)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        self.select_page(0)

    def select_page(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        self.nav_buttons[index].setChecked(True)
        self.pages[index].on_show()

    def _run_async(self, function: Callable[[], object], on_done: Callable[[object], None],
                   on_error: Callable[[str], None]) -> None:
        thread = QThread(self)
        worker = FunctionWorker(function)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(on_done)
        worker.finished.connect(thread.quit)
        worker.failed.connect(on_error)
        worker.failed.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(lambda: self._forget_thread(thread, worker))
        thread.finished.connect(thread.deleteLater)
        self._threads.append(thread)
        self._workers.append(worker)
        thread.start()

    def _forget_thread(self, thread: QThread, worker: FunctionWorker) -> None:
        if thread in self._threads:
            self._threads.remove(thread)
        if worker in self._workers:
            self._workers.remove(worker)

    def _start(self) -> None:
        self.home.set_busy(True, "DÉMARRAGE…")
        self.statusBar().showMessage("Chargement du modèle et démarrage des workers…")
        self._run_async(self.controller.start, self._on_started, self._on_start_failed)

    def _on_started(self, ok: object) -> None:
        self.home.set_busy(False)
        if bool(ok):
            self.statusBar().showMessage("Analyse démarrée.", 6000)
            self.select_page(1)
        else:
            self.statusBar().showMessage(self.controller.last_error or "Démarrage impossible.", 12000)
            self.home.refresh(self.controller.snapshot())
        self._refresh_checks()

    def _on_start_failed(self, message: str) -> None:
        self.home.set_busy(False)
        self.statusBar().showMessage(message, 12000)
        self.home.refresh(self.controller.snapshot())

    def _stop(self) -> None:
        self.home.set_busy(True, "ARRÊT…")
        self.statusBar().showMessage("Arrêt des workers…")
        self._run_async(self.controller.stop, self._on_stopped, self._on_stop_failed)

    def _on_stopped(self, _: object) -> None:
        self.home.set_busy(False)
        self.home.refresh(self.controller.snapshot())
        self.statusBar().showMessage("Analyse arrêtée.", 6000)

    def _on_stop_failed(self, message: str) -> None:
        self.home.set_busy(False)
        self.statusBar().showMessage(f"Arrêt incomplet : {message}", 12000)

    def _refresh_checks(self) -> None:
        if self._checks_requested:
            return
        self._checks_requested = True
        self._run_async(self.controller.component_report, self._on_checks, self._on_checks_failed)

    def _on_checks(self, checks: object) -> None:
        self._checks_requested = False
        if isinstance(checks, list):
            self.home.set_checks(checks)  # type: ignore[arg-type]

    def _on_checks_failed(self, message: str) -> None:
        self._checks_requested = False
        self.statusBar().showMessage(f"Vérifications : {message}", 10000)

    def _tick(self) -> None:
        snapshot = self.controller.latest_snapshot
        if snapshot is not None:
            self.home.refresh(snapshot)
            self.analysis.refresh(snapshot)
            if snapshot.run_state.value == "error":
                self.capture_pill.set_state("capture : erreur", "danger")
            elif snapshot.run_state.value in ("running", "starting"):
                backend = snapshot.source.backend if snapshot.source is not None else "—"
                self.capture_pill.set_state(f"capture : {backend}", "success")
            else:
                self.capture_pill.set_state("capture : —", "neutral")
        preview = self.controller.latest_preview
        if preview is not None and preview.result.frame_id != self._last_preview_id:
            self._last_preview_id = preview.result.frame_id
            self.analysis.set_preview(preview)

    def showEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().showEvent(event)
        if not self._checks_requested and self.home.check_rows.get("Model") is not None:
            if self.home.check_rows["Model"].detail.text() == "en attente…":
                self._refresh_checks()

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt API
        self._timer.stop()
        try:
            self.controller.stop()
        except Exception:
            _log.exception("controller stop failed during close")
        for thread in list(self._threads):
            if thread.isRunning():
                thread.quit()
                thread.wait(3000)
        event.accept()
