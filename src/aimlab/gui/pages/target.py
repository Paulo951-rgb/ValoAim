"""Target-selection page: policy controls and live selected target."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QWidget,
)

from aimlab.gui.controller import AimLabController
from aimlab.gui.pages.base import Page
from aimlab.gui.widgets import Card, StatusBadge


class TargetPage(Page):
    def __init__(self, controller: AimLabController, parent: QWidget | None = None) -> None:
        super().__init__(
            "Target Selection",
            "Choose one opponent from confirmed tracks. The score combines crosshair distance, head confidence, track stability and visibility; a temporary lock prevents target flapping.",
            controller,
            parent,
        )
        cfg = controller.cfg.target
        box = QGroupBox("Policy")
        form = QFormLayout(box)
        self.mode_combo = QComboBox()
        for label, value in (("Nearest", "nearest"), ("Auto score", "auto"), ("Zone", "zone")):
            self.mode_combo.addItem(label, value)
        self.mode_combo.setCurrentIndex(max(0, self.mode_combo.findData(cfg.mode)))
        form.addRow("Mode", self.mode_combo)
        self.zone_spin = self._spin(cfg.zone_radius_px, 0, 5000, " px")
        form.addRow("Zone radius", self.zone_spin)
        self.max_dist_spin = self._spin(cfg.max_dist_px, 1, 10000, " px")
        form.addRow("Max distance", self.max_dist_spin)
        self.lock_spin = self._spin(cfg.lock_ms, 0, 5000, " ms")
        form.addRow("Lock duration", self.lock_spin)
        self.switch_spin = self._spin(cfg.switch_margin, 0, 10, "")
        self.switch_spin.setSingleStep(0.05)
        form.addRow("Switch margin", self.switch_spin)
        self.w_dist_spin = self._spin(cfg.w_distance, 0, 100, "")
        form.addRow("Weight distance", self.w_dist_spin)
        self.w_conf_spin = self._spin(cfg.w_confidence, 0, 100, "")
        form.addRow("Weight confidence", self.w_conf_spin)
        self.w_stab_spin = self._spin(cfg.w_stability, 0, 100, "")
        form.addRow("Weight stability", self.w_stab_spin)
        self.w_vis_spin = self._spin(cfg.w_visibility, 0, 100, "")
        form.addRow("Weight visibility", self.w_vis_spin)
        self.max_misses_spin = QSpinBox()
        self.max_misses_spin.setRange(0, 1000)
        self.max_misses_spin.setValue(cfg.max_misses)
        form.addRow("Max misses", self.max_misses_spin)
        self.min_head_spin = self._spin(cfg.min_head_conf, 0, 1, "")
        self.min_head_spin.setSingleStep(0.05)
        form.addRow("Min head confidence", self.min_head_spin)
        self.require_enemy_check = QCheckBox("Only explicitly marked enemies")
        self.require_enemy_check.setChecked(cfg.require_enemy)
        form.addRow("", self.require_enemy_check)
        self.include_classes_edit = QLineEdit(", ".join(cfg.include_classes))
        self.include_classes_edit.setPlaceholderText("CV class allowlist, comma separated (empty = all)")
        form.addRow("Include classes", self.include_classes_edit)
        self.exclude_classes_edit = QLineEdit(", ".join(cfg.exclude_classes))
        self.exclude_classes_edit.setPlaceholderText("CV class denylist, e.g. ally, teammate")
        form.addRow("Exclude classes", self.exclude_classes_edit)
        self.body.addWidget(box)

        actions = QHBoxLayout()
        self.apply_button = QPushButton("Apply and save")
        self.apply_button.setObjectName("primary")
        self.apply_button.clicked.connect(self._apply)
        self.badge = StatusBadge("idle", "neutral")
        actions.addWidget(self.apply_button)
        actions.addWidget(self.badge)
        actions.addStretch(1)
        self.body.addLayout(actions)

        cards = QHBoxLayout()
        self.target_card = Card("Selected target", "—")
        self.head_card = Card("Head", "—")
        self.conf_card = Card("Head confidence", "—")
        self.dist_card = Card("Crosshair distance", "—")
        for card in (self.target_card, self.head_card, self.conf_card, self.dist_card):
            cards.addWidget(card)
        self.body.addLayout(cards)
        self.reason = QLabel("No target.")
        self.reason.setObjectName("muted")
        self.reason.setWordWrap(True)
        self.body.addWidget(self.reason)
        self.body.addStretch(1)

        controller.stats.connect(self._on_stats)
        controller.run_state_changed.connect(
            lambda running, _msg: self.badge.set_state("running" if running else "idle",
                                                       "success" if running else "neutral")
        )

    @staticmethod
    def _spin(value: float, lo: float, hi: float, suffix: str) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setRange(lo, hi)
        spin.setDecimals(3)
        spin.setSingleStep(10.0 if suffix == " px" else 0.1)
        spin.setValue(float(value))
        spin.setSuffix(suffix)
        return spin

    def _apply(self) -> None:
        try:
            cfg = self.controller.cfg.model_copy(deep=True)
            cfg.target.mode = str(self.mode_combo.currentData())
            cfg.target.zone_radius_px = float(self.zone_spin.value())
            cfg.target.max_dist_px = float(self.max_dist_spin.value())
            cfg.target.lock_ms = float(self.lock_spin.value())
            cfg.target.switch_margin = float(self.switch_spin.value())
            cfg.target.w_distance = float(self.w_dist_spin.value())
            cfg.target.w_confidence = float(self.w_conf_spin.value())
            cfg.target.w_stability = float(self.w_stab_spin.value())
            cfg.target.w_visibility = float(self.w_vis_spin.value())
            cfg.target.max_misses = int(self.max_misses_spin.value())
            cfg.target.min_head_conf = float(self.min_head_spin.value())
            cfg.target.require_enemy = self.require_enemy_check.isChecked()
            cfg.target.include_classes = [x.strip() for x in self.include_classes_edit.text().split(",") if x.strip()]
            cfg.target.exclude_classes = [x.strip() for x in self.exclude_classes_edit.text().split(",") if x.strip()]
            self.controller.set_config(cfg, save=True)
            self.badge.set_state("saved", "success")
            if self.controller.running:
                QMessageBox.information(self, "Restart required",
                                        "Target policy saved. Stop and start the run to apply it.")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Invalid target policy", str(exc))

    def _on_stats(self, _snap, result) -> None:
        if result is None or result.target is None or not result.target.valid:
            self.target_card.set_value("—")
            self.head_card.set_value("—")
            self.conf_card.set_value("—")
            self.dist_card.set_value("—")
            self.reason.setText(
                f"No target ({result.target.reason})." if result and result.target else "No target."
            )
            return
        target = result.target
        self.target_card.set_value(f"#{target.track_id}")
        self.head_card.set_value(f"{target.head_x:.1f}, {target.head_y:.1f}")
        self.conf_card.set_value(f"{target.conf:.3f}")
        frame = self.controller.latest_frame
        if frame is not None and target.head_x is not None and target.head_y is not None:
            import math

            dist = math.hypot(target.head_x - frame.width / 2, target.head_y - frame.height / 2)
            self.dist_card.set_value(f"{dist:.1f} px")
        self.reason.setText(f"Selected by {target.mode.value} ({target.reason}).")
