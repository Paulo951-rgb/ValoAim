"""Benchmark page: run mandatory scenarios off the GUI thread and export results."""

from __future__ import annotations

import csv
import html
import json
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QThread
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from aimlab.gui.controller import AimLabController
from aimlab.gui.pages.base import Page
from aimlab.gui.workers import BenchmarkWorker
from aimlab.meta import collect_meta
from aimlab.sim.scenarios import list_scenarios


class BenchmarkPage(Page):
    def __init__(self, controller: AimLabController, parent: QWidget | None = None) -> None:
        super().__init__("Benchmark", "Run the ten mandatory synthetic scenarios through the real pipeline. Results are measurements from this machine, not estimates.", controller, parent)
        self.results: dict[str, dict] = {}
        self._worker: BenchmarkWorker | None = None
        self._thread: QThread | None = None

        controls = QHBoxLayout()
        self.max_frames_spin = QSpinBox()
        self.max_frames_spin.setRange(0, 100_000)
        self.max_frames_spin.setValue(0)
        self.max_frames_spin.setSpecialValueText("full scenario")
        controls.addWidget(QLabel("Max frames per scenario"))
        controls.addWidget(self.max_frames_spin)
        controls.addStretch(1)
        self.run_button = QPushButton("Run selected")
        self.run_button.setObjectName("primary")
        self.run_button.clicked.connect(self._run)
        self.stop_button = QPushButton("Stop after current")
        self.stop_button.setEnabled(False)
        self.stop_button.clicked.connect(self._stop)
        self.export_button = QPushButton("Export JSON…")
        self.export_button.setEnabled(False)
        self.export_button.clicked.connect(self._export_json)
        self.csv_button = QPushButton("CSV…")
        self.csv_button.setEnabled(False)
        self.csv_button.clicked.connect(self._export_csv)
        self.html_button = QPushButton("HTML…")
        self.html_button.setEnabled(False)
        self.html_button.clicked.connect(self._export_html)
        controls.addWidget(self.run_button)
        controls.addWidget(self.stop_button)
        controls.addWidget(self.export_button)
        controls.addWidget(self.csv_button)
        controls.addWidget(self.html_button)
        self.body.addLayout(controls)

        self.checks: dict[str, QCheckBox] = {}
        grid = QGridLayout()
        for i, name in enumerate(list_scenarios()):
            check = QCheckBox(name)
            check.setChecked(True)
            self.checks[name] = check
            grid.addWidget(check, i // 5, i % 5)
        self.body.addLayout(grid)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setFormat("%v%")
        self.body.addWidget(self.progress)
        self.status = QLabel("No benchmark run.")
        self.status.setObjectName("muted")
        self.body.addWidget(self.status)

        self.table = QTableWidget(0, 10)
        self.table.setHorizontalHeaderLabels([
            "Scenario", "Frames", "FPS", "Det match", "Continuity",
            "ID switches", "Fragmentation", "FP frames", "FN frames", "P50 total ms",
        ])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setAlternatingRowColors(True)
        self.body.addWidget(self.table, 1)

    def _run(self) -> None:
        selected = [name for name, check in self.checks.items() if check.isChecked()]
        if not selected:
            QMessageBox.warning(self, "No scenarios", "Select at least one scenario.")
            return
        if self.controller.running:
            QMessageBox.warning(self, "Pipeline running",
                                "Stop the live run before benchmarking; both would compete for the CPU.")
            return
        self.results.clear()
        self.table.setRowCount(0)
        self.progress.setValue(0)
        self.export_button.setEnabled(False)
        self.csv_button.setEnabled(False)
        self.html_button.setEnabled(False)
        self.run_button.setEnabled(False)
        self.stop_button.setEnabled(True)
        max_frames = self.max_frames_spin.value() or None
        worker = BenchmarkWorker(self.controller.cfg, selected, max_frames=max_frames)
        thread = QThread(self)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.progress.connect(self._on_progress)
        worker.result.connect(self._on_result)
        worker.error.connect(self._on_error)
        worker.benchmark_finished.connect(self._on_finished)
        worker.benchmark_finished.connect(thread.quit)
        thread.finished.connect(self._cleanup)
        self._worker = worker
        self._thread = thread
        self.status.setText("Running…")
        thread.start()

    def _stop(self) -> None:
        if self._worker is not None:
            self._worker.request_stop()
            self.stop_button.setEnabled(False)
            self.status.setText("Stopping after the current scenario…")

    def _on_progress(self, scenario: str, completed: int, total: int) -> None:
        pct = int(100 * completed / max(1, total))
        self.progress.setValue(pct)
        self.status.setText(f"Running {scenario} ({completed}/{total})")

    def _on_result(self, report) -> None:
        data = report.to_dict()
        self.results[data["name"]] = data
        row = self.table.rowCount()
        self.table.insertRow(row)
        p50 = data.get("latency_total_ms") or {}
        values = [
            data["name"], str(data["n_frames"]), f"{data['measured_fps']:.1f}",
            f"{data['det_match_rate']:.3f}", f"{data['track_continuity']:.3f}",
            str(data["id_switches"]), str(data["fragmentation"]),
            str(data["false_positive_frames"]), str(data["false_negative_frames"]),
            f"{p50.get('p50', 0.0):.2f}",
        ]
        for col, value in enumerate(values):
            self.table.setItem(row, col, QTableWidgetItem(value))

    def _on_error(self, message: str) -> None:
        QMessageBox.critical(self, "Benchmark error", message)

    def _on_finished(self, results: dict) -> None:
        self.progress.setValue(100)
        self.status.setText(f"Finished: {len(results)} scenario(s).")
        self.run_button.setEnabled(True)
        self.stop_button.setEnabled(False)
        self.export_button.setEnabled(bool(results))
        self.csv_button.setEnabled(bool(results))
        self.html_button.setEnabled(bool(results))

    def on_close(self) -> None:
        if self._worker is not None:
            self._worker.request_stop()
        thread = self._thread
        if thread is not None and thread.isRunning():
            thread.quit()
            thread.wait(2000)

    def _cleanup(self) -> None:
        thread = self._thread
        self._thread = None
        self._worker = None
        if thread is not None:
            thread.deleteLater()

    def _export_json(self) -> None:
        default = f"benchmarks/gui-{datetime.now():%Y%m%d-%H%M%S}.json"
        path, _ = QFileDialog.getSaveFileName(self, "Export benchmark JSON", default, "JSON (*.json)")
        if not path:
            return
        try:
            p = Path(path)
            self.export_json(p)
            self.status.setText(f"JSON exported to {p}")
        except OSError as exc:
            QMessageBox.critical(self, "Cannot export", str(exc))

    def _export_csv(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export benchmark CSV",
                                              "benchmarks/gui-benchmark.csv", "CSV (*.csv)")
        if not path:
            return
        try:
            self.export_csv(path)
            self.status.setText(f"CSV exported to {path}")
        except OSError as exc:
            QMessageBox.critical(self, "Cannot export", str(exc))

    def _export_html(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export benchmark HTML",
                                              "benchmarks/gui-benchmark.html", "HTML (*.html)")
        if not path:
            return
        try:
            self.export_html(path)
            self.status.setText(f"HTML exported to {path}")
        except OSError as exc:
            QMessageBox.critical(self, "Cannot export", str(exc))

    def export_json(self, path: str | Path) -> None:
        """Write measured results with provenance metadata (used by the GUI and tests)."""
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        payload = {"meta": collect_meta(self.controller.cfg), "results": self.results}
        p.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")

    def export_csv(self, path: str | Path) -> None:
        """Write the current result table as CSV (used by the GUI and tests)."""
        fields = [
            "name", "n_frames", "measured_fps", "det_match_rate", "track_continuity",
            "id_switches", "fragmentation", "false_positive_frames", "false_negative_frames",
        ]
        with Path(path).open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
            writer.writeheader()
            for report in self.results.values():
                writer.writerow(report)

    def export_html(self, path: str | Path) -> None:
        rows = []
        for report in self.results.values():
            p50 = (report.get("latency_total_ms") or {}).get("p50", 0.0)
            rows.append(
                "<tr>" + "".join(
                    f"<td>{html.escape(str(v))}</td>" for v in (
                        report["name"], report["n_frames"], f"{report['measured_fps']:.1f}",
                        f"{report['det_match_rate']:.3f}", f"{report['track_continuity']:.3f}",
                        report["id_switches"], report["fragmentation"], f"{p50:.2f}",
                    )
                ) + "</tr>"
            )
        Path(path).write_text(
            "<!doctype html><meta charset='utf-8'><title>AimLab benchmark</title>"
            "<style>body{font-family:Segoe UI,sans-serif;background:#0f1419;color:#e6edf3}"
            "table{border-collapse:collapse}td,th{border:1px solid #2a3540;padding:6px}</style>"
            "<h1>AimLab benchmark</h1><p>Measured on this machine; synthetic scenarios.</p>"
            "<table><tr><th>Scenario</th><th>Frames</th><th>FPS</th><th>Det match</th>"
            "<th>Continuity</th><th>ID switches</th><th>Fragmentation</th><th>P50 ms</th></tr>"
            + "".join(rows) + "</table>",
            encoding="utf-8",
        )
