from __future__ import annotations

import logging
import time
from pathlib import Path

import pytest

pytest.importorskip("PySide6.QtWidgets")

from aimlab.config.loader import load_config
from aimlab.gui.onboarding import FirstRunDialog
from aimlab.gui.workers import AnalysisWorker, BenchmarkWorker


def _wait_until(qapp, predicate, timeout: float = 12.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        qapp.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    qapp.processEvents()
    return predicate()


def test_window_has_all_pages(window, qapp):
    assert len(window.pages) == 12
    assert [b.text() for b in window.nav_buttons] == [
        "Dashboard", "Capture", "Detection", "Tracking", "Target Selection",
        "Aim Controller", "Performance", "Statistics", "Settings", "Logs", "Benchmark",
        "Unreal Bridge",
    ]
    window.nav_buttons[3].click()
    qapp.processEvents()
    assert window.stack.currentIndex() == 3


def test_live_synthetic_run_reaches_dashboard(window, controller, qapp):
    controller.start("synthetic", "multi", hold=True, max_frames=30)
    assert _wait_until(qapp, lambda: not controller.running and controller.latest_snapshot is not None)
    snap = controller.latest_snapshot
    assert snap is not None
    assert snap.n_detections > 0
    assert snap.detect_fps > 0
    assert controller.latest_result is not None
    assert window.pages[0].cards["fps"].value.text() != "—"
    assert window.pages[0].target_values["state"].text() in {
        "inactive", "available", "active", "invalid_target", "target_lost",
    }
    controller.stop()
    qapp.processEvents()


def test_controller_can_restart_after_finished(controller, qapp):
    for _ in range(2):
        controller.start("synthetic", "static", hold=True, max_frames=5)
        assert _wait_until(qapp, lambda: not controller.running and controller.latest_snapshot is not None)
        assert controller._thread is None
        assert controller._worker is None


def test_windows_capture_fails_with_explicit_reason(controller, qapp):
    controller.start("wgc", "static", hold=True, max_frames=1)
    assert _wait_until(qapp, lambda: controller.last_error is not None, timeout=8.0)
    assert "Windows 11" in controller.last_error or "not implemented" in controller.last_error
    assert _wait_until(qapp, lambda: not controller.running, timeout=5.0)


def test_config_page_roundtrip(window, controller, qapp, tmp_path):
    page = window.pages[8]
    editor = next(e for e in page.editors if e.path == ("math", "kp"))
    editor.widget.setValue(0.42)
    cfg = page._collect()
    assert cfg.math.kp == pytest.approx(0.42, abs=1e-6)
    page._save()
    assert controller.config_path is not None
    saved = load_config(controller.config_path)
    assert saved.math.kp == pytest.approx(0.42, abs=1e-6)
    assert list(Path(controller.config_path).parent.glob("*.backup-*.yaml"))


def test_simulation_uses_real_controller_classes(window, qapp):
    page = window.pages[5]
    page._run_selected()
    assert page.table.rowCount() == 1
    page._compare()
    assert page.table.rowCount() == 4
    assert len(page.plot._series) == 4


def test_benchmark_worker_measures_and_exports(tmp_path, qapp, window):
    from aimlab.config.schema import AppConfig

    worker = BenchmarkWorker(AppConfig(), ["static", "multi"], max_frames=8)
    reports = []
    finished = []
    worker.result.connect(reports.append)
    worker.benchmark_finished.connect(finished.append)
    worker.run()
    assert len(reports) == 2
    assert len(finished) == 1
    assert all(r.n_frames == 8 for r in reports)

    page = window.pages[10]
    page.results = {r.name: r.to_dict() for r in reports}
    json_path = tmp_path / "out.json"
    csv_path = tmp_path / "out.csv"
    html_path = tmp_path / "out.html"
    page.export_json(json_path)
    page.export_csv(csv_path)
    page.export_html(html_path)
    assert '"results"' in json_path.read_text(encoding="utf-8")
    assert "static" in csv_path.read_text(encoding="utf-8")
    assert "<table>" in html_path.read_text(encoding="utf-8")


def test_logs_page_receives_records(window, qapp):
    page = window.pages[9]
    logger = logging.getLogger("aimlab.gui.test")
    logger.setLevel(logging.INFO)
    logger.info("hello from a real log record")
    qapp.processEvents()
    assert page.table.rowCount() >= 1
    assert "hello from a real log record" in page.table.item(page.table.rowCount() - 1, 3).text()


def test_capture_page_exposes_window_picker_and_region(window, qapp):
    page = window.pages[1]
    assert page.window_combo.count() >= 1
    page.source_combo.setCurrentIndex(page.source_combo.findData("wgc"))
    qapp.processEvents()
    assert page.window_combo.isEnabled()
    assert page.region_edit.isEnabled()
    page.region_edit.setText("10,20,300,400")
    assert page._parse_region() == [10, 20, 300, 400]


def test_analysis_worker_runs_real_offline_pipeline(tmp_path, qapp):
    import cv2
    import numpy as np

    from aimlab.config.schema import AppConfig

    image = np.zeros((160, 240, 3), dtype=np.uint8)
    cv2.rectangle(image, (100, 40), (140, 130), (0, 0, 255), -1)
    source = tmp_path / "frame.png"
    cv2.imwrite(str(source), image)
    cfg = AppConfig()
    cfg.detection.backend = "color_blob"
    cfg.detection.blob_min_area = 20
    cfg.tracking.min_hits = 1
    worker = AnalysisWorker(cfg, str(source), str(tmp_path / "out"))
    reports, errors = [], []
    worker.finished.connect(reports.append)
    worker.error.connect(errors.append)
    worker.run()
    assert not errors
    assert len(reports) == 1
    assert reports[0].frames == 1
    assert reports[0].total_detections >= 1
    assert (tmp_path / "out" / "report.json").is_file()


def test_onboarding_exposes_limits(window):
    dialog = FirstRunDialog(window)
    assert dialog.skip_check is not None
    assert dialog.start_demo is False
    dialog._accept_demo()
    assert dialog.start_demo is True


def test_unreal_page_probes_simulator_without_sending_aim(window, qapp):
    import threading

    from aimlab.harness.unreal_sim import make_unreal_server

    server, state = make_unreal_server(token="gui-token")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        page = window.pages[11]
        page.endpoint_edit.setText(f"http://127.0.0.1:{server.server_port}")
        page.token_edit.setText("gui-token")
        page._probe()
        assert _wait_until(qapp, lambda: page.table.rowCount() == len(state.actors), timeout=8.0)
        assert state.commands == 0
        assert "connected" in page.badge.text().lower()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
