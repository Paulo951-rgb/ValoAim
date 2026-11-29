from __future__ import annotations

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from valoaim.app.controller import ApplicationController  # noqa: E402
from valoaim.gui.main_window import MainWindow  # noqa: E402
from valoaim.gui.theme import apply_theme  # noqa: E402
from valoaim.settings import Settings, SettingsStore  # noqa: E402


@pytest.fixture(autouse=True)
def _isolate_model_search(tmp_path, monkeypatch):
    import valoaim.detection.factory as factory

    monkeypatch.setattr(factory, "model_search_dirs", lambda extra=None: [tmp_path])


@pytest.fixture(scope="module")
def app():
    application = QApplication.instance() or QApplication([])
    apply_theme(application)
    return application


def pump(app, seconds: float) -> None:
    deadline = time.perf_counter() + seconds
    while time.perf_counter() < deadline:
        app.processEvents()
        time.sleep(0.01)


def make_window(app, tmp_path, **kwargs):
    settings = Settings(
        capture_source="synthetic",
        model_path="",
        analysis_fps=120,
        game_endpoint="",
        assist_enabled=False,
        auto_fire_enabled=False,
        **kwargs,
    )
    store = SettingsStore(tmp_path / "settings.json")
    controller = ApplicationController(settings=settings, settings_store=store, max_frames=400)
    window = MainWindow(controller)
    window.show()
    pump(app, 0.1)
    return window, controller


def test_three_pages_and_navigation(app, tmp_path):
    window, _ = make_window(app, tmp_path)
    try:
        assert window.stack.count() == 3
        assert [button.text() for button in window.nav_buttons] == ["Accueil", "Analyse", "Paramètres"]
        window.select_page(2)
        assert window.stack.currentIndex() == 2
        assert window.nav_buttons[2].isChecked()
        window.select_page(0)
        assert window.stack.currentIndex() == 0
    finally:
        window.close()
        pump(app, 0.05)


def test_self_checks_populate(app, tmp_path):
    window, _ = make_window(app, tmp_path)
    try:
        pump(app, 0.6)
        assert "synthetic" in window.home.check_rows["Model"].detail.text().lower()
        assert "3 pages" in window.home.check_rows["Interface"].detail.text()
    finally:
        window.close()
        pump(app, 0.05)


def test_start_and_stop_from_home(app, tmp_path):
    window, controller = make_window(app, tmp_path)
    try:
        window.home.start_button.click()
        pump(app, 1.2)
        assert controller.running
        assert controller.frames_processed > 0
        assert window.home.start_button.text() == "ARRÊTER"
        window.home.start_button.click()
        pump(app, 1.0)
        assert not controller.running
        assert window.home.start_button.text() == "DÉMARRER"
    finally:
        window.close()
        pump(app, 0.05)


def test_settings_changes_persist(app, tmp_path):
    window, controller = make_window(app, tmp_path)
    try:
        window.select_page(2)
        window.settings_page.conf_slider.setValue(70)
        pump(app, 0.7)
        assert controller.settings.confidence_threshold == pytest.approx(0.70)
        assert SettingsStore(tmp_path / "settings.json").load().confidence_threshold == pytest.approx(0.70)
        window.settings_page.reset_button.click()
        pump(app, 0.2)
        assert controller.settings.confidence_threshold == pytest.approx(0.50)
    finally:
        window.close()
        pump(app, 0.05)


def test_analysis_overlay_renders(app, tmp_path):
    window, controller = make_window(app, tmp_path)
    try:
        window.home.start_button.click()
        pump(app, 1.0)
        window.select_page(1)
        pump(app, 0.3)
        assert controller.latest_preview is not None
        assert window.analysis.image_label.pixmap() is not None
        window.analysis.debug_button.setChecked(False)
        pump(app, 0.2)
    finally:
        window.home.start_button.click()
        pump(app, 0.8)
        window.close()
        pump(app, 0.05)
