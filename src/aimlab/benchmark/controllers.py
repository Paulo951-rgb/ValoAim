"""Controller comparison via simulated step response (real controller dynamics).

This measures the controllers' own behaviour (settle time, overshoot, residual
error) on a 100 px step. It is a simulation of controller dynamics, not a claim
about on-target mouse behaviour.
"""

from __future__ import annotations

from pathlib import Path

from aimlab.math.analysis import simulate_step_response
from aimlab.math.controllers import ControllerParams, make_controller

_SPECS = {
    "p": ControllerParams(kp=0.35, deadzone_px=0.0, max_step_px=60.0, max_speed_px_s=4000.0),
    "pid": ControllerParams(kp=0.35, ki=0.0, kd=0.05, deadzone_px=0.0, max_step_px=60.0, max_speed_px_s=4000.0),
    "interpolation": ControllerParams(kp=8.0, deadzone_px=0.0, max_step_px=60.0, max_speed_px_s=4000.0),
    "curve": ControllerParams(kp=8.0, curve="ease_out_quad", deadzone_px=0.0, max_step_px=60.0, max_speed_px_s=4000.0),
}


def compare_controllers(initial_error_px: float = 100.0, dt: float = 0.01, max_ticks: int = 800) -> list[dict]:
    rows: list[dict] = []
    for kind, params in _SPECS.items():
        ctrl = make_controller(kind, params)
        m = simulate_step_response(ctrl, initial_error_px, dt, max_ticks=max_ticks)
        rows.append({
            "controller": kind,
            "settle_time_ms": (m.settle_time_s * 1000.0) if m.settle_time_s is not None else None,
            "overshoot_px": m.overshoot_px,
            "overshoot_pct": m.overshoot_pct,
            "final_error_px": m.final_error_px,
            "converged": m.converged,
            "n_ticks": m.n_ticks,
        })
    return rows


def write_markdown(rows: list[dict], path: str | Path) -> None:
    lines = [
        "# Controller comparison (simulated step response)",
        "",
        "Step of 100 px, dt = 10 ms. Measures controller dynamics only (not on-target).",
        "",
        "| Controller | Settle time (ms) | Overshoot (px) | Overshoot (%) | Final error (px) | Converged | Ticks |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        st = "n/a" if r["settle_time_ms"] is None else f"{r['settle_time_ms']:.0f}"
        lines.append(
            f"| {r['controller']} | {st} | {r['overshoot_px']:.2f} | {r['overshoot_pct']:.1f} | "
            f"{r['final_error_px']:.3f} | {r['converged']} | {r['n_ticks']} |"
        )
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")
