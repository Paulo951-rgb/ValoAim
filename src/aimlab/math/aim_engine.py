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
    fov_v_deg: float | None = None
    counts_per_degree: float = 0.0
    prediction_ms: float = 0.0


@dataclass(frozen=True, slots=True)
class AimResult:
    correction: AimCorrection
    step_px: tuple[float, float]
    counts: tuple[float, float] | None
    calibrated: bool
    step_deg: tuple[float, float] | None = None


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


def vertical_fov_deg(fov_h_deg: float, frame_width: int, frame_height: int) -> float:
    """Derive vertical FOV from horizontal FOV and aspect ratio (rectilinear camera).

    Using the horizontal deg/px for the vertical axis underestimates vertical motion
    on a 16:9 frame by ~17.8% (the correct vertical scale is ~21.7% larger). Games
    that expose an independent vertical FOV can set ``AimParams.fov_v_deg`` instead.
    """
    if frame_width <= 0 or frame_height <= 0:
        raise ValueError("frame dimensions must be positive")
    tan_v = math.tan(math.radians(fov_h_deg) / 2.0) * frame_height / frame_width
    return math.degrees(2.0 * math.atan(tan_v))


def pixels_to_counts_axis(step_px: float, deg_per_px_value: float, counts_per_degree: float) -> float | None:
    """Convert a pixel step on one axis to mouse counts. None when uncalibrated."""
    if counts_per_degree <= 0.0:
        return None
    return step_px * deg_per_px_value * counts_per_degree


def pixels_to_counts(step_px: float, frame_width: int, fov_h_deg: float, counts_per_degree: float) -> float | None:
    """Convert a horizontal pixel step to mouse counts. Returns None when uncalibrated."""
    return pixels_to_counts_axis(step_px, deg_per_px(fov_h_deg, frame_width), counts_per_degree)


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
        frame_height: int | None = None,
        t_capture: float,
        dt: float,
        stale: bool = False,
        head_vx: float = 0.0,
        head_vy: float = 0.0,
    ) -> AimResult:
        if self.params.prediction_ms > 0.0:
            lead_s = self.params.prediction_ms / 1000.0
            head_x = head_x + head_vx * lead_s
            head_y = head_y + head_vy * lead_s
        dx, dy, dist = compute_error(crosshair_x, crosshair_y, head_x, head_y)
        if stale:
            corr = AimCorrection(dx=dx, dy=dy, dist=dist, t_capture=t_capture,
                                 controller=self.controller.kind, stale=True)
            return AimResult(correction=corr, step_px=(0.0, 0.0), counts=None,
                             calibrated=False, step_deg=(0.0, 0.0))

        step = self.controller.step(dx, dy, max(dt, _MIN_DT))
        deg_x = deg_per_px(self.params.fov_h_deg, frame_width)
        if frame_height is not None and frame_height > 0:
            fov_v = self.params.fov_v_deg or vertical_fov_deg(
                self.params.fov_h_deg, frame_width, frame_height
            )
            deg_y = fov_v / float(frame_height)
        else:
            deg_y = deg_x
        step_deg = (step[0] * deg_x, step[1] * deg_y)
        calibrated = self.params.counts_per_degree > 0.0
        counts: tuple[float, float] | None = None
        if calibrated:
            cx = pixels_to_counts_axis(step[0], deg_x, self.params.counts_per_degree)
            cy = pixels_to_counts_axis(step[1], deg_y, self.params.counts_per_degree)
            counts = (cx or 0.0, cy or 0.0)
        corr = AimCorrection(dx=dx, dy=dy, dist=dist, t_capture=t_capture,
                             controller=self.controller.kind, stale=False)
        return AimResult(correction=corr, step_px=step, counts=counts,
                         calibrated=calibrated, step_deg=step_deg)
