"""Aim engine: crosshair-to-target geometry, controller stepping, pixel->count conversion.

This module is pure and game-agnostic. It never talks to capture, detection or the
game input interface; it only transforms positions into corrections.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from aimlab.contracts import AimCorrection
from aimlab.math.controllers import Controller

_MIN_DT = 1e-4


@dataclass(frozen=True, slots=True)
class AimParams:
    fov_h_deg: float = 103.0
    counts_per_degree: float = 0.0


@dataclass(frozen=True, slots=True)
class AimResult:
    correction: AimCorrection
    step_px: tuple[float, float]
    counts: tuple[float, float] | None
    calibrated: bool


def compute_error(crosshair_x: float, crosshair_y: float, head_x: float, head_y: float) -> tuple[float, float, float]:
    """Return ``(dx, dy, dist)`` in pixels from crosshair to head."""
    dx = head_x - crosshair_x
    dy = head_y - crosshair_y
    return dx, dy, math.hypot(dx, dy)


def deg_per_px(fov_h_deg: float, frame_width: int) -> float:
    """Degrees of rotation per horizontal pixel, assuming a planar FOV."""
    if frame_width <= 0:
        raise ValueError("frame_width must be positive")
    return fov_h_deg / float(frame_width)


def pixels_to_counts(step_px: float, frame_width: int, fov_h_deg: float, counts_per_degree: float) -> float | None:
    """Convert a pixel step to mouse counts. Returns None when uncalibrated."""
    if counts_per_degree <= 0.0:
        return None
    return step_px * deg_per_px(fov_h_deg, frame_width) * counts_per_degree


class AimEngine:
    def __init__(self, params: AimParams, controller: Controller) -> None:
        self.params = params
        self.controller = controller

    def reset(self) -> None:
        self.controller.reset()

    def update(
        self,
        *,
        crosshair_x: float,
        crosshair_y: float,
        head_x: float,
        head_y: float,
        frame_width: int,
        t_capture: float,
        dt: float,
        stale: bool = False,
    ) -> AimResult:
        dx, dy, dist = compute_error(crosshair_x, crosshair_y, head_x, head_y)
        if stale:
            corr = AimCorrection(dx=dx, dy=dy, dist=dist, t_capture=t_capture,
                                 controller=self.controller.kind, stale=True)
            return AimResult(correction=corr, step_px=(0.0, 0.0), counts=None, calibrated=False)

        step = self.controller.step(dx, dy, max(dt, _MIN_DT))
        calibrated = self.params.counts_per_degree > 0.0
        counts: tuple[float, float] | None = None
        if calibrated:
            cx = pixels_to_counts(step[0], frame_width, self.params.fov_h_deg, self.params.counts_per_degree)
            cy = pixels_to_counts(step[1], frame_width, self.params.fov_h_deg, self.params.counts_per_degree)
            counts = (cx or 0.0, cy or 0.0)
        corr = AimCorrection(dx=dx, dy=dy, dist=dist, t_capture=t_capture,
                             controller=self.controller.kind, stale=False)
        return AimResult(correction=corr, step_px=step, counts=counts, calibrated=calibrated)
