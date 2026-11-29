"""Dashboard: live operational view of the real pipeline."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from aimlab.contracts import AssistState, MetricsSnapshot
from aimlab.pipeline import ProcessResult
from aimlab.gui.controller import AimLabController
from aimlab.gui.pages.base import Page
from aimlab.gui.widgets import Card, StatusBadge, VideoPreview


def _ms(stats, key: str = "p50") -> str:
    if stats is None:
        return "—"
    return f"{getattr(stats, key):.2f} ms"


class DashboardPage(Page):
    def __init__(self, controller: AimLabController, parent: QWidget | None = None) -> None:
        super().__init__("Dashboard", "Live pipeline state. Every value comes from a real frame and a real MetricsSnapshot.", controller, parent)

        status_frame = QFrame()
        status_frame.setObjectName("card")
        status_layout = QHBoxLayout(status_frame)
        status_layout.setContentsMargins(14, 10, 14, 10)
        self.engine_badge = StatusBadge("idle", "neutral")
        self.capture_badge = StatusBadge("not started", "neutral")
        self.detection_badge = StatusBadge(controller.cfg.detection.backend, "info")
        self.tracking_badge = StatusBadge("ByteTrack", "info")
        self.assist_badge = StatusBadge("inactive", "neutral")
        for label, badge in (
            ("ENGINE", self.engine_badge), ("CAPTURE", self.capture_badge),
            ("DETECTOR", self.detection_badge), ("TRACKER", self.tracking_badge),
            ("ASSIST", self.assist_badge),
        ):
            box = QVBoxLayout()
            title = QLabel(label)
            title.setObjectName("cardTitle")
            box.addWidget(title)
            box.addWidget(badge)
            status_layout.addLayout(box)
        status_layout.addStretch(1)
        self.hold_check = QCheckBox("Hold activation")
        self.hold_check.setChecked(True)
        self.hold_check.setToolTip(
            "Manual fallback for the player's activation input. On Windows the configured "
            f"read-only key ({controller.cfg.control.activation_key}) also works. AimLab never fires."
        )
        self.hold_check.toggled.connect(controller.set_hold)
        status_layout.addWidget(self.hold_check)
        self.start_button = QPushButton("Start pipeline")
        self.start_button.setObjectName("primary")
        self.start_button.clicked.connect(self._start_demo)
        self.stop_button = QPushButton("Stop")
        self.stop_button.setObjectName("danger")
        self.stop_button.setEnabled(False)
        self.stop_button.clicked.connect(controller.stop)
        status_layout.addWidget(self.start_button)
        status_layout.addWidget(self.stop_button)
        self.body.addWidget(status_frame)

        grid = QGridLayout()
        grid.setSpacing(10)
        self.cards: dict[str, Card] = {}
        specs = [
            ("fps", "Detection FPS"), ("latency", "Total latency mean"),
            ("p50", "Total latency P50"), ("p95", "Total latency P95"),
            ("p99", "Total latency P99"), ("cpu", "CPU"),
            ("ram", "RAM"), ("gpu", "GPU"), ("vram", "VRAM"),
            ("detections", "Detections"), ("tracks", "Tracks"), ("errors", "Errors"),
        ]
        for i, (key, title) in enumerate(specs):
            card = Card(title)
            self.cards[key] = card
            grid.addWidget(card, i // 4, i % 4)
        for c in range(4):
            grid.setColumnStretch(c, 1)
        self.body.addLayout(grid)

        lower = QHBoxLayout()
        lower.setSpacing(12)
        self.preview = VideoPreview()
        lower.addWidget(self.preview, 3)

        target_frame = QFrame()
        target_frame.setObjectName("card")
        target_frame.setMinimumWidth(280)
        target_layout = QVBoxLayout(target_frame)
        target_layout.setContentsMargins(14, 12, 14, 12)
        title = QLabel("SELECTED TARGET")
        title.setObjectName("cardTitle")
        target_layout.addWidget(title)
        self.target_values: dict[str, QLabel] = {}
        for key, label in (
            ("id", "Track id"), ("head", "Head (x, y)"), ("conf", "Head confidence"),
            ("crosshair", "Crosshair"), ("error", "Aim error"), ("step", "Controller step"),
            ("state", "Assist state"), ("command", "Command"),
        ):
            row = QHBoxLayout()
            name = QLabel(label)
            name.setObjectName("muted")
            value = QLabel("—")
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            value.setWordWrap(True)
            row.addWidget(name)
            row.addWidget(value, 1)
            target_layout.addLayout(row)
            self.target_values[key] = value
        target_layout.addStretch(1)
        note = QLabel(
            "Uncalibrated counts_per_degree = 0 means no mouse command is applied. "
            "The recording sink still records the computed correction."
        )
        note.setObjectName("muted")
        note.setWordWrap(True)
        target_layout.addWidget(note)
        lower.addWidget(target_frame, 1)
        self.body.addLayout(lower, 1)

        controller.preview.connect(self.preview.set_frame)
        controller.stats.connect(self._on_stats)
        controller.run_state_changed.connect(self._on_run_state)
        controller.source_info.connect(self._on_source_info)
        controller.error.connect(self._on_error)

    def _start_demo(self) -> None:
        cfg = self.controller.cfg
        source = cfg.capture.source
        if source == "replay" and not cfg.capture.replay_path:
            QMessageBox.warning(self, "Replay path missing", "Set a replay path in the Capture tab first.")
            return
        if source in ("wgc", "dxgi") and not cfg.capture.window_title:
            QMessageBox.warning(self, "Window title missing", "Set the game window title in the Capture tab first.")
            return
        try:
            self.controller.start(
                source,
                "multi",
                replay_path=cfg.capture.replay_path,
                hold=self.hold_check.isChecked(),
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Cannot start pipeline", str(exc))

    def _on_run_state(self, running: bool, message: str) -> None:
        self.start_button.setEnabled(not running)
        self.stop_button.setEnabled(running)
        self.engine_badge.set_state("running" if running else "idle", "success" if running else "neutral")
        self.engine_badge.setToolTip(message)

    def _on_source_info(self, info) -> None:
        self.capture_badge.set_state(info.name, "success" if info.validated_here else "warning")
        self.capture_badge.setToolTip(
            f"{info.width}x{info.height} @ {info.fps:.0f} FPS; "
            f"validated_here={info.validated_here}; validated_on_target={info.validated_on_target}"
        )

    def _on_error(self, message: str) -> None:
        self.engine_badge.set_state("error", "danger")
        self.engine_badge.setToolTip(message)

    def _on_stats(self, snap: MetricsSnapshot, result: ProcessResult | None) -> None:
        self.cards["fps"].set_value(f"{snap.detect_fps:.1f}", f"capture {snap.capture_fps:.1f} FPS")
        total = snap.latency_total_ms
        self.cards["latency"].set_value(_ms(total, "mean"))
        self.cards["p50"].set_value(_ms(total, "p50"))
        self.cards["p95"].set_value(_ms(total, "p95"))
        self.cards["p99"].set_value(_ms(total, "p99"))
        r = snap.resources
        self.cards["cpu"].set_value(f"{r.cpu_percent:.1f}%")
        self.cards["ram"].set_value(f"{r.ram_mb:.0f} MB")
        self.cards["gpu"].set_value("n/a" if r.gpu_percent is None else f"{r.gpu_percent:.1f}%",
                                    "no telemetry" if r.gpu_percent is None else "")
        self.cards["vram"].set_value("n/a" if r.vram_mb is None else f"{r.vram_mb:.0f} MB",
                                     "no telemetry" if r.vram_mb is None else "")
        self.cards["detections"].set_value(str(snap.n_detections))
        self.cards["tracks"].set_value(str(snap.n_tracks), f"stale {snap.dropped_stale}")
        self.cards["errors"].set_value(str(snap.errors))
        self.assist_badge.set_state(snap.assist_state.value,
                                    "success" if snap.assist_state == AssistState.ACTIVE else "warning")
        if result is None:
            return
        target = result.target
        if target is not None and target.valid:
            self.target_values["id"].setText(str(target.track_id))
            self.target_values["head"].setText(
                f"{target.head_x:.1f}, {target.head_y:.1f}" if target.head_x is not None else "—"
            )
            self.target_values["conf"].setText(f"{target.conf:.3f}")
        else:
            for key in ("id", "head", "conf"):
                self.target_values[key].setText("—")
        frame = self.controller.latest_frame
        if frame is not None:
            self.target_values["crosshair"].setText(f"{frame.width / 2:.0f}, {frame.height / 2:.0f}")
        if result.aim is not None:
            corr = result.aim.correction
            self.target_values["error"].setText(f"dx {corr.dx:+.1f}, dy {corr.dy:+.1f} (dist {corr.dist:.1f})")
            self.target_values["step"].setText(f"{result.aim.step_px[0]:+.2f}, {result.aim.step_px[1]:+.2f} px")
            self.target_values["command"].setText(
                "uncalibrated; not applied" if not result.aim.calibrated
                else ("applied" if result.command and result.command.applied else "recorded only")
            )
        else:
            self.target_values["error"].setText("—")
            self.target_values["step"].setText("—")
            self.target_values["command"].setText("—")
        self.target_values["state"].setText(result.assist_state.value)
