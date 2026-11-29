"""Performance page: measured latency, rates and resource usage."""

from __future__ import annotations

import time

from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QMessageBox, QPushButton, QWidget

from aimlab.gui.controller import AimLabController
from aimlab.gui.pages.base import Page
from aimlab.gui.widgets import Card, PlotSeries, ResponsePlot
from aimlab.optimization import apply_profile


class PerformancePage(Page):
    def __init__(self, controller: AimLabController, parent: QWidget | None = None) -> None:
        super().__init__(
            "Performance",
            "Measurements from the live MetricsSnapshot. Percentiles are computed from real samples in the configured window; GPU/VRAM show n/a when no telemetry source is available.",
            controller,
            parent,
        )
        profiles = QHBoxLayout()
        profiles.addWidget(QLabel("Explicit profile:"))
        for name, label in (("balanced", "Balanced"), ("performance", "Performance"), ("eco", "Eco")):
            button = QPushButton(label)
            button.clicked.connect(lambda _checked=False, n=name: self._apply_profile(n))
            profiles.addWidget(button)
        profiles.addStretch(1)
        self.profile_status = QLabel(f"current: {controller.cfg.performance.profile}")
        self.profile_status.setObjectName("muted")
        profiles.addWidget(self.profile_status)
        self.body.addLayout(profiles)

        grid = QGridLayout()
        grid.setSpacing(10)
        specs = [
            ("capture_fps", "Capture FPS"), ("detect_fps", "Detection FPS"),
            ("p50", "Total P50"), ("p95", "Total P95"), ("p99", "Total P99"),
            ("mean", "Total mean"), ("min", "Total min"), ("max", "Total max"),
            ("capture", "Capture latency P50"), ("detect", "Detection latency P50"),
            ("math", "Math latency P50"), ("stale", "Dropped stale"),
            ("queue", "Dropped queue"), ("errors", "Errors"),
            ("cpu", "CPU"), ("ram", "RAM"), ("gpu", "GPU"), ("vram", "VRAM"),
        ]
        self.cards: dict[str, Card] = {}
        for i, (key, title) in enumerate(specs):
            card = Card(title, "—")
            self.cards[key] = card
            grid.addWidget(card, i // 6, i % 6)
        for col in range(6):
            grid.setColumnStretch(col, 1)
        self.body.addLayout(grid)
        self.plot = ResponsePlot()
        self.plot.setMinimumHeight(180)
        self.body.addWidget(self.plot, 1)
        self._started = time.monotonic()
        self._history: list[tuple[float, float]] = []
        controller.stats.connect(self._on_stats)

    def _apply_profile(self, name: str) -> None:
        if self.controller.running:
            QMessageBox.warning(self, "Run active",
                                "Stop the pipeline before changing the performance profile.")
            return
        try:
            cfg = apply_profile(self.controller.cfg, name)
            self.controller.set_config(cfg, save=True)
            self.profile_status.setText(f"current: {name} (saved)")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Cannot apply profile", str(exc))

    def _on_stats(self, snap, _result) -> None:
        self.cards["capture_fps"].set_value(f"{snap.capture_fps:.1f}")
        self.cards["detect_fps"].set_value(f"{snap.detect_fps:.1f}")
        for key, stats in (
            ("total", snap.latency_total_ms),
            ("capture", snap.latency_capture_ms),
            ("detect", snap.latency_detect_ms),
            ("math", snap.latency_math_ms),
        ):
            if stats is None:
                for suffix in ("p50", "p95", "p99", "mean", "min", "max"):
                    self.cards[suffix if key == "total" else key].set_value("—")
                continue
            if key == "total":
                for suffix in ("p50", "p95", "p99", "mean", "min", "max"):
                    self.cards[suffix].set_value(f"{getattr(stats, suffix):.2f} ms")
            else:
                self.cards[key].set_value(f"{stats.p50:.2f} ms")
        self.cards["stale"].set_value(str(snap.dropped_stale))
        self.cards["queue"].set_value(str(snap.dropped_queue))
        self.cards["errors"].set_value(str(snap.errors))
        res = snap.resources
        self.cards["cpu"].set_value(f"{res.cpu_percent:.1f}%")
        self.cards["ram"].set_value(f"{res.ram_mb:.0f} MB")
        self.cards["gpu"].set_value("n/a" if res.gpu_percent is None else f"{res.gpu_percent:.1f}%",
                                    "no telemetry" if res.gpu_percent is None else "")
        self.cards["vram"].set_value("n/a" if res.vram_mb is None else f"{res.vram_mb:.0f} MB",
                                     "no telemetry" if res.vram_mb is None else "")
        if snap.latency_total_ms is not None:
            self._history.append((time.monotonic() - self._started, snap.latency_total_ms.p50))
            self._history = self._history[-180:]
            self.plot.set_series([PlotSeries("total P50", list(self._history), "#4fd1c5")],
                                 "Total latency over time", "s", "ms")
