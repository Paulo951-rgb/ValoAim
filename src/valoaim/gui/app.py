"""Desktop entry point."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from valoaim.app.controller import ApplicationController
from valoaim.gui.main_window import MainWindow
from valoaim.gui.theme import apply_theme
from valoaim.settings import SettingsStore


def create_application(argv: list[str] | None = None) -> tuple[QApplication, MainWindow]:
    app = QApplication.instance()
    if app is None:
        app = QApplication(argv if argv is not None else sys.argv)
    apply_theme(app)
    controller = ApplicationController(settings_store=SettingsStore())
    window = MainWindow(controller)
    return app, window


def main() -> int:
    app, window = create_application()
    window.show()
    return int(app.exec())


if __name__ == "__main__":
    raise SystemExit(main())
