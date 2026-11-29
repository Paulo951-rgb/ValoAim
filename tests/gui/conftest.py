from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_LOGGING_RULES", "qt.qpa.*=false")

import pytest  # noqa: E402

pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtWidgets import QApplication  # noqa: E402

from aimlab.gui.controller import AimLabController  # noqa: E402
from aimlab.gui.main_window import MainWindow  # noqa: E402
from aimlab.gui.theme import apply_theme  # noqa: E402


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    apply_theme(app)
    yield app


@pytest.fixture
def isolated_paths(tmp_path, monkeypatch):
    monkeypatch.setenv("AIMLAB_CONFIG_DIR", str(tmp_path / "user-config"))
    monkeypatch.setenv("AIMLAB_DATA_DIR", str(tmp_path / "user-data"))
    monkeypatch.setenv("AIMLAB_LOG_DIR", str(tmp_path / "user-logs"))
    return tmp_path


@pytest.fixture
def controller(tmp_path, isolated_paths):
    c = AimLabController(tmp_path / "config" / "config.yaml")
    yield c
    c.stop()


@pytest.fixture
def window(qapp, controller):
    w = MainWindow(controller, show_onboarding=False)
    w.show()
    qapp.processEvents()
    yield w
    w.close()
    qapp.processEvents()
