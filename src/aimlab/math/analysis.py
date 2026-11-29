"""Controller step-response analysis (real measurements, used by benchmarks).

Simulates a 1-D step response on the x axis (controllers are axis-symmetric) and
measures settle time, overshoot and residual error. This is genuine simulation of
the controller dynamics, not a claim about on-target behaviour.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from aimlab.math.controllers import Controller


@dataclass(frozen=True, slots=True)
class ConvergenceMetrics:
    initial_error_px: float
    dt: float
    n_ticks: int
    settle_time_s: float | None
    overshoot_px: float
    overshoot_pct: float
    final_error_px: float
    converged: bool
    trajectory: list[float] = field(default_factory=list)


def simulate_step_response(
    controller: Controller,
    initial_error_px: float,
    dt: float,
    max_ticks: int = 600,
    settle_band_px: float = 1.0,
) -> ConvergenceMetrics:
    """Simulate a positive x-error converging to 0 and measure the response."""
    controller.reset()
    err = float(initial_error_px)
    traj: list[float] = [err]
    settle_tick: int | None = None
    for k in range(1, max_ticks + 1):
        step = controller.step(err, 0.0, dt)[0]
        err -= step
        traj.append(err)
        if abs(err) <= settle_band_px:
            if settle_tick is None:
                settle_tick = k
        else:
            settle_tick = None  # must stay inside the band to count as settled
        if err == 0.0 and settle_tick is not None:
            break
    overshoot = max(0.0, -min(traj))
    final = abs(traj[-1])
    converged = settle_tick is not None and final <= settle_band_px
    return ConvergenceMetrics(
        initial_error_px=initial_error_px,
        dt=dt,
        n_ticks=len(traj) - 1,
        settle_time_s=(settle_tick * dt) if settle_tick is not None else None,
        overshoot_px=overshoot,
        overshoot_pct=(overshoot / initial_error_px * 100.0) if initial_error_px else 0.0,
        final_error_px=final,
        converged=converged,
        trajectory=traj,
    )
