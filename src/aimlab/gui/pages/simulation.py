"""Controller simulation page using the real math module (not a mock)."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from aimlab.gui.controller import AimLabController
from aimlab.gui.pages.base import Page
from aimlab.gui.widgets import PlotSeries, ResponsePlot
from aimlab.math.analysis import simulate_step_response
from aimlab.math.controllers import make_controller
from aimlab.math.factory import controller_params_from_config


class SimulationPage(Page):
    def __init__(self, controller: AimLabController, parent: QWidget | None = None) -> None:
        super().__init__("Aim Controller", "Step-response simulation of the actual controller classes. This measures controller dynamics only; it is not an on-target mouse result.", controller, parent)
        form_box = QGroupBox("Simulation")
        form = QFormLayout(form_box)
        self.kind_combo = QComboBox()
        for label, value in (("Proportional (P)", "p"), ("PID", "pid"),
                             ("Interpolation", "interpolation"), ("Easing curve", "curve")):
            self.kind_combo.addItem(label, value)
        self.kind_combo.setCurrentIndex(max(0, self.kind_combo.findData(controller.cfg.math.controller)))
        form.addRow("Controller", self.kind_combo)
        self.error_spin = QDoubleSpinBox()
        self.error_spin.setRange(1.0, 5000.0)
        self.error_spin.setValue(100.0)
        self.error_spin.setSuffix(" px")
        form.addRow("Initial error", self.error_spin)
        self.dt_spin = QDoubleSpinBox()
        self.dt_spin.setRange(0.1, 100.0)
        self.dt_spin.setValue(10.0)
        self.dt_spin.setSuffix(" ms")
        form.addRow("Tick dt", self.dt_spin)
        self.ticks_spin = QSpinBox()
        self.ticks_spin.setRange(1, 10000)
        self.ticks_spin.setValue(600)
        form.addRow("Max ticks", self.ticks_spin)
        self.body.addWidget(form_box)

        actions = QHBoxLayout()
        self.run_button = QPushButton("Run selected")
        self.run_button.setObjectName("primary")
        self.run_button.clicked.connect(self._run_selected)
        self.compare_button = QPushButton("Compare all controllers")
        self.compare_button.clicked.connect(self._compare)
        actions.addWidget(self.run_button)
        actions.addWidget(self.compare_button)
        actions.addStretch(1)
        self.body.addLayout(actions)

        self.plot = ResponsePlot()
        self.body.addWidget(self.plot, 2)
        self.result_label = QLabel("No simulation run yet.")
        self.result_label.setObjectName("muted")
        self.body.addWidget(self.result_label)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(
            ["Controller", "Settle ms", "Overshoot px", "Overshoot %", "Final error px", "Converged", "Ticks"]
        )
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setMaximumHeight(190)
        self.body.addWidget(self.table, 1)

    def _run_selected(self) -> None:
        kind = str(self.kind_combo.currentData())
        params = controller_params_from_config(self.controller.cfg.math)
        ctrl = make_controller(kind, params)
        dt_s = self.dt_spin.value() / 1000.0
        metrics = simulate_step_response(ctrl, self.error_spin.value(), dt_s, self.ticks_spin.value())
        points = [(i * dt_s * 1000.0, err) for i, err in enumerate(metrics.trajectory)]
        self.plot.set_series([PlotSeries(kind, points)], f"{kind} step response")
        settle = "n/a" if metrics.settle_time_s is None else f"{metrics.settle_time_s * 1000:.1f} ms"
        self.result_label.setText(
            f"settle={settle}; overshoot={metrics.overshoot_px:.2f} px "
            f"({metrics.overshoot_pct:.1f}%); final={metrics.final_error_px:.3f} px; "
            f"converged={metrics.converged}; ticks={metrics.n_ticks}"
        )
        self._fill_table([{
            "controller": kind,
            "settle_time_ms": None if metrics.settle_time_s is None else metrics.settle_time_s * 1000,
            "overshoot_px": metrics.overshoot_px,
            "overshoot_pct": metrics.overshoot_pct,
            "final_error_px": metrics.final_error_px,
            "converged": metrics.converged,
            "n_ticks": metrics.n_ticks,
        }])

    def _compare(self) -> None:
        params = controller_params_from_config(self.controller.cfg.math)
        dt_s = self.dt_spin.value() / 1000.0
        dt_ms = self.dt_spin.value()
        rows: list[dict] = []
        series: list[PlotSeries] = []
        colors = ["#00c2a8", "#3b82f6", "#f59e0b", "#ef4444"]
        for i, kind in enumerate(("p", "pid", "interpolation", "curve")):
            ctrl = make_controller(kind, params)
            metrics = simulate_step_response(ctrl, self.error_spin.value(), dt_s, self.ticks_spin.value())
            rows.append({
                "controller": kind,
                "settle_time_ms": None if metrics.settle_time_s is None else metrics.settle_time_s * 1000,
                "overshoot_px": metrics.overshoot_px,
                "overshoot_pct": metrics.overshoot_pct,
                "final_error_px": metrics.final_error_px,
                "converged": metrics.converged,
                "n_ticks": metrics.n_ticks,
            })
            series.append(PlotSeries(kind, [(k * dt_ms, err) for k, err in enumerate(metrics.trajectory)],
                                     colors[i]))
        self._fill_table(rows)
        self.plot.set_series(series, "Controller comparison")
        self.result_label.setText("Comparison uses the same config gains, initial error, dt and tick budget for every controller.")

    def _fill_table(self, rows: list[dict]) -> None:
        self.table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            settle = "n/a" if row["settle_time_ms"] is None else f"{row['settle_time_ms']:.1f}"
            values = [
                str(row["controller"]), settle, f"{row['overshoot_px']:.2f}",
                f"{row['overshoot_pct']:.1f}", f"{row['final_error_px']:.3f}",
                str(row["converged"]), str(row["n_ticks"]),
            ]
            for c, value in enumerate(values):
                self.table.setItem(r, c, QTableWidgetItem(value))
