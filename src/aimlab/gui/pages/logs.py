"""Logs and diagnostics page."""

from __future__ import annotations

import logging
from datetime import datetime

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from aimlab.diagnostics import write_diagnostic_report
from aimlab.gui.controller import AimLabController
from aimlab.gui.pages.base import Page


class LogBridge(QObject):
    record = Signal(object)


class QtLogHandler(logging.Handler):
    """Forward Python log records to the GUI through a Qt signal."""

    def __init__(self, bridge: LogBridge) -> None:
        super().__init__()
        self.bridge = bridge

    def emit(self, record: logging.LogRecord) -> None:
        self.bridge.record.emit(record)


class LogsPage(Page):
    def __init__(self, controller: AimLabController, parent: QWidget | None = None) -> None:
        super().__init__("Logs", "Live application log and privacy-safe diagnostic export. Logs are also written to the user data directory.", controller, parent)
        self.records: list[logging.LogRecord] = []
        self.bridge = LogBridge()
        self.handler = QtLogHandler(self.bridge)
        self.handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        logging.getLogger("aimlab").addHandler(self.handler)
        self.bridge.record.connect(self._on_record)

        filters = QHBoxLayout()
        self.level_combo = QComboBox()
        self.level_combo.addItems(["ALL", "DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"])
        self.level_combo.currentTextChanged.connect(self._rebuild)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Filter message or logger…")
        self.search_edit.textChanged.connect(self._rebuild)
        self.clear_button = QPushButton("Clear")
        self.clear_button.clicked.connect(self._clear)
        self.export_button = QPushButton("Export log…")
        self.export_button.clicked.connect(self._export)
        self.diagnostic_button = QPushButton("Save diagnostic report…")
        self.diagnostic_button.setObjectName("primary")
        self.diagnostic_button.clicked.connect(self._diagnostic)
        filters.addWidget(QLabel("Level"))
        filters.addWidget(self.level_combo)
        filters.addWidget(self.search_edit, 1)
        filters.addWidget(self.clear_button)
        filters.addWidget(self.export_button)
        filters.addWidget(self.diagnostic_button)
        self.body.addLayout(filters)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Time", "Level", "Logger", "Message"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(0, 150)
        self.table.setColumnWidth(1, 80)
        self.table.setColumnWidth(2, 180)
        self.table.setAlternatingRowColors(True)
        self.body.addWidget(self.table, 1)
        self.count_label = QLabel("0 records")
        self.count_label.setObjectName("muted")
        self.body.addWidget(self.count_label)

    def detach(self) -> None:
        logging.getLogger("aimlab").removeHandler(self.handler)

    def on_close(self) -> None:
        self.detach()

    def _on_record(self, record: logging.LogRecord) -> None:
        self.records.append(record)
        if len(self.records) > 5000:
            del self.records[:1000]
        if self._matches(record):
            self._append_row(record)
            self.table.scrollToBottom()
        self.count_label.setText(f"{len(self.records)} records")

    def _matches(self, record: logging.LogRecord) -> bool:
        level = self.level_combo.currentText()
        if level != "ALL" and record.levelname != level:
            return False
        needle = self.search_edit.text().strip().lower()
        if needle and needle not in record.getMessage().lower() and needle not in record.name.lower():
            return False
        return True

    def _append_row(self, record: logging.LogRecord) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        stamp = datetime.fromtimestamp(record.created).strftime("%H:%M:%S.%f")[:-3]
        for col, value in enumerate((stamp, record.levelname, record.name, record.getMessage())):
            self.table.setItem(row, col, QTableWidgetItem(value))

    def _rebuild(self) -> None:
        self.table.setRowCount(0)
        for record in self.records:
            if self._matches(record):
                self._append_row(record)
        self.table.scrollToBottom()
        self.count_label.setText(f"{len(self.records)} records")

    def _clear(self) -> None:
        self.records.clear()
        self.table.setRowCount(0)
        self.count_label.setText("0 records")

    def _export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export log", "aimlab-log.txt", "Text (*.txt *.log)")
        if not path:
            return
        try:
            formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
            with open(path, "w", encoding="utf-8") as fh:
                for record in self.records:
                    fh.write(formatter.format(record) + "\n")
            self.count_label.setText(f"Exported {len(self.records)} records to {path}")
        except OSError as exc:
            QMessageBox.critical(self, "Cannot export log", str(exc))

    def _diagnostic(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save diagnostic report", "aimlab-diagnostic.json",
                                              "JSON (*.json)")
        if not path:
            return
        try:
            report = self.controller.diagnostic_report()
            write_diagnostic_report(report, path)
            QMessageBox.information(self, "Diagnostic saved",
                                    "Report written without image content, window titles or replay paths.")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Cannot write diagnostic", str(exc))
