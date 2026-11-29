"""Statistics page: session-level counters derived from real pipeline results."""

from __future__ import annotations

import json
import time
from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QGridLayout, QHBoxLayout, QMessageBox, QPushButton, QWidget

from aimlab.gui.controller import AimLabController
from aimlab.gui.pages.base import Page
from aimlab.gui.widgets import Card


class StatisticsPage(Page):
    def __init__(self, controller: AimLabController, parent: QWidget | None = None) -> None:
        super().__init__(
            "Statistics",
            "Session counters accumulated from real ProcessResult values. No value is estimated or back-filled.",
            controller,
            parent,
        )
        grid = QGridLayout()
        grid.setSpacing(10)
        specs = [
            ("frames", "Frames"), ("detections", "Detections"),
            ("unique_tracks", "Unique tracks"), ("targets", "Target acquisitions"),
            ("switches", "Target switches"), ("commands", "Commands"),
            ("applied", "Applied commands"), ("errors", "Errors"),
            ("duration", "Duration"), ("fps", "Average FPS"),
        ]
        self.cards: dict[str, Card] = {}
        for i, (key, title) in enumerate(specs):
            card = Card(title, "0")
            self.cards[key] = card
            grid.addWidget(card, i // 5, i % 5)
        for col in range(5):
            grid.setColumnStretch(col, 1)
        self.body.addLayout(grid)
        self.body.addStretch(1)

        actions = QHBoxLayout()
        self.export_button = QPushButton("Export session JSON")
        self.export_button.clicked.connect(self._export)
        actions.addWidget(self.export_button)
        actions.addStretch(1)
        self.body.addLayout(actions)

        self._reset()
        controller.stats.connect(self._on_stats)
        controller.run_state_changed.connect(self._on_run_state)

    def _reset(self) -> None:
        self.frames = 0
        self.detections = 0
        self.unique_tracks: set[int] = set()
        self.targets = 0
        self.switches = 0
        self.commands = 0
        self.applied = 0
        self.errors = 0
        self.started = 0.0
        self._last_target_id: int | None = None
        self._last_t: float | None = None
        for card in self.cards.values():
            card.set_value("0")

    def _on_run_state(self, running: bool, _message: str) -> None:
        if running:
            self._reset()
            self.started = time.monotonic()

    def _on_stats(self, snap, result) -> None:
        if result is not None:
            self.frames += 1
            self.detections += len(result.detections)
            self.unique_tracks.update(t.track_id for t in result.tracks)
            target = result.target
            if target is not None and target.valid:
                self.targets += 1
                if self._last_target_id is not None and target.track_id != self._last_target_id:
                    self.switches += 1
                self._last_target_id = target.track_id
            if result.command is not None:
                self.commands += 1
                self.applied += int(result.command.applied)
            self._last_t = result.t_capture
        self.errors = snap.errors
        duration = (time.monotonic() - self.started) if self.started else 0.0
        fps = self.frames / duration if duration > 0 else 0.0
        self.cards["frames"].set_value(str(self.frames))
        self.cards["detections"].set_value(str(self.detections))
        self.cards["unique_tracks"].set_value(str(len(self.unique_tracks)))
        self.cards["targets"].set_value(str(self.targets))
        self.cards["switches"].set_value(str(self.switches))
        self.cards["commands"].set_value(str(self.commands))
        self.cards["applied"].set_value(str(self.applied))
        self.cards["errors"].set_value(str(self.errors))
        self.cards["duration"].set_value(f"{duration:.1f} s")
        self.cards["fps"].set_value(f"{fps:.1f}")

    def _export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export session statistics", "session.json",
                                              "JSON (*.json)")
        if not path:
            return
        data = {
            "frames": self.frames,
            "detections": self.detections,
            "unique_tracks": len(self.unique_tracks),
            "target_acquisitions": self.targets,
            "target_switches": self.switches,
            "commands": self.commands,
            "applied_commands": self.applied,
            "errors": self.errors,
            "last_t_capture": self._last_t,
        }
        try:
            Path(path).write_text(json.dumps(data, indent=2), encoding="utf-8")
        except OSError as exc:
            QMessageBox.critical(self, "Export failed", str(exc))
