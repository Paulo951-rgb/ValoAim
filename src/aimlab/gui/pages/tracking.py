"""Tracking page: current tracks, identities and target lock state."""

from __future__ import annotations

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from aimlab.contracts import TrackState
from aimlab.gui.controller import AimLabController
from aimlab.gui.pages.base import Page
from aimlab.gui.theme import ACCENT, SUCCESS, WARNING
from aimlab.gui.widgets import Card, VideoPreview


class TrackingPage(Page):
    def __init__(self, controller: AimLabController, parent: QWidget | None = None) -> None:
        super().__init__("Tracking", "ByteTrack identities across frames. The table is the live tracker output; benchmark scenarios add ground-truth ID-switch and fragmentation metrics.", controller, parent)
        self.seen_ids: set[int] = set()
        self.max_concurrent = 0

        metrics = QHBoxLayout()
        self.confirmed_card = Card("Confirmed", "0")
        self.tentative_card = Card("Tentative", "0")
        self.lost_card = Card("Lost", "0")
        self.unique_card = Card("Unique IDs seen", "0")
        self.concurrent_card = Card("Max concurrent", "0")
        for card in (self.confirmed_card, self.tentative_card, self.lost_card,
                     self.unique_card, self.concurrent_card):
            metrics.addWidget(card)
        self.body.addLayout(metrics)

        self.table = QTableWidget(0, 9)
        self.table.setHorizontalHeaderLabels(
            ["ID", "State", "x", "y", "w", "h", "Conf", "Head conf", "Hits/Misses"]
        )
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setAlternatingRowColors(True)
        self.table.setSortingEnabled(False)
        self.body.addWidget(self.table, 1)

        self.preview = VideoPreview()
        self.preview.setMinimumHeight(260)
        self.body.addWidget(self.preview, 2)
        self.lock_label = QLabel("Target lock: none")
        self.lock_label.setObjectName("muted")
        self.body.addWidget(self.lock_label)

        controller.preview.connect(self.preview.set_frame)
        controller.stats.connect(self._on_stats)
        controller.run_state_changed.connect(self._on_run_state)

    def _on_run_state(self, running: bool, _message: str) -> None:
        if running:
            self.seen_ids.clear()
            self.max_concurrent = 0
            self.table.setRowCount(0)

    def _on_stats(self, _snap, result) -> None:
        if result is None:
            return
        tracks = list(result.tracks)
        confirmed = [t for t in tracks if t.state == TrackState.CONFIRMED]
        tentative = [t for t in tracks if t.state == TrackState.TENTATIVE]
        lost = [t for t in tracks if t.state == TrackState.LOST]
        self.confirmed_card.set_value(str(len(confirmed)))
        self.tentative_card.set_value(str(len(tentative)))
        self.lost_card.set_value(str(len(lost)))
        self.seen_ids.update(t.track_id for t in tracks)
        self.unique_card.set_value(str(len(self.seen_ids)))
        self.max_concurrent = max(self.max_concurrent, len(tracks))
        self.concurrent_card.set_value(str(self.max_concurrent))

        target_id = result.target.track_id if result.target and result.target.valid else None
        self.lock_label.setText(
            f"Target lock: #{target_id}" if target_id is not None
            else f"Target lock: none ({result.target.reason if result.target else 'no target'})"
        )
        self.table.setRowCount(len(tracks))
        for row, tr in enumerate(tracks):
            values = [
                str(tr.track_id), tr.state.value, f"{tr.x:.0f}", f"{tr.y:.0f}",
                f"{tr.w:.0f}", f"{tr.h:.0f}", f"{tr.conf:.3f}",
                f"{tr.head_conf:.3f}" if tr.has_head else "—",
                f"{tr.hits}/{tr.misses}",
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                if tr.track_id == target_id:
                    item.setForeground(QColor(ACCENT))
                elif tr.state == TrackState.CONFIRMED:
                    item.setForeground(QColor(SUCCESS))
                elif tr.state == TrackState.LOST:
                    item.setForeground(QColor(WARNING))
                self.table.setItem(row, col, item)
