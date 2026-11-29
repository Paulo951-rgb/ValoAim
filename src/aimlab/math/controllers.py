"""Aim controllers: P, PID, interpolation and easing-curve.

All controllers consume a 2-D pixel error ``(dx, dy)`` and a time step ``dt`` and
return the pixel step to apply *this tick*. They share a common post-processing
chain, applied in this fixed order:

1. dead-zone  — |error| <= deadzone_px  ->  step = 0
2. magnitude  — clamp |step| <= max_step_px
3. slew rate  — limit |step - previous_step| <= max_speed_px_s * dt

Units: pixels and seconds. ``kp`` for P/PID is a per-tick gain; for
interpolation/curve it is a per-second convergence rate (documented in config).
"""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass

from aimlab.contracts import ControllerKind


@dataclass(frozen=True, slots=True)
class ControllerParams:
    kp: float = 0.35
    ki: float = 0.0
    kd: float = 0.05
    integral_clamp: float = 200.0
    deadzone_px: float = 1.5
    max_step_px: float = 60.0
    max_speed_px_s: float = 4000.0
    curve: str = "ease_out_quad"
    time_based: bool = False
    reference_fps: float = 120.0


def _mag(x: float, y: float) -> float:
    return math.hypot(x, y)


def _clamp_mag(x: float, y: float, limit: float) -> tuple[float, float]:
    m = _mag(x, y)
    if m > limit and m > 0.0:
        s = limit / m
        return x * s, y * s
    return x, y


def _limit_change(prev: tuple[float, float], new: tuple[float, float], max_delta: float) -> tuple[float, float]:
    dx = new[0] - prev[0]
    dy = new[1] - prev[1]
    m = _mag(dx, dy)
    if m > max_delta and m > 0.0:
        s = max_delta / m
        dx *= s
        dy *= s
    return prev[0] + dx, prev[1] + dy


def _ease(curve: str, x: float) -> float:
    x = min(1.0, max(0.0, x))
    if curve == "linear":
        return x
    if curve == "ease_out_quad":
        return 1.0 - (1.0 - x) ** 2
    if curve == "ease_in_out_cubic":
        return 4 * x**3 if x < 0.5 else 1.0 - ((-2 * x + 2) ** 3) / 2.0
    if curve == "bezier":
        return _bezier_ease(x)
    return x


def _bezier_ease(x: float) -> float:
    """Cubic Bezier easing with control points (0.25,0.1)-(0.25,1.0)."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    x1, y1, x2, y2 = 0.25, 0.1, 0.25, 1.0

    def bx(t: float) -> float:
        return 3 * (1 - t) ** 2 * t * x1 + 3 * (1 - t) * t**2 * x2 + t**3

    def by(t: float) -> float:
        return 3 * (1 - t) ** 2 * t * y1 + 3 * (1 - t) * t**2 * y2 + t**3

    lo, hi = 0.0, 1.0
    for _ in range(40):
        mid = (lo + hi) / 2.0
        if bx(mid) < x:
            lo = mid
        else:
            hi = mid
    return by((lo + hi) / 2.0)


class Controller(ABC):
    kind: ControllerKind

    def __init__(self, params: ControllerParams) -> None:
        self.p = params
        self._prev_step: tuple[float, float] = (0.0, 0.0)
        self._reset_state()

    def reset(self) -> None:
        self._prev_step = (0.0, 0.0)
        self._reset_state()

    def _reset_state(self) -> None:  # override when the controller is stateful
        pass

    def _kp(self, dt: float) -> float:
        """Return the per-tick proportional gain, optionally frame-rate compensated.

        ``kp`` is documented as a fraction per tick at ``reference_fps``. When
        ``time_based`` is enabled the equivalent fraction for an arbitrary ``dt`` is
        ``1 - (1 - kp) ** (dt * reference_fps)``. This keeps convergence independent
        of the capture rate instead of making a 144 Hz build twice as aggressive as a
        60 Hz build.
        """
        if not self.p.time_based:
            return self.p.kp
        kp = min(max(self.p.kp, 0.0), 0.999999)
        if dt <= 0.0:
            return 0.0
        return 1.0 - (1.0 - kp) ** (dt * self.p.reference_fps)

    @abstractmethod
    def _raw_step(self, dx: float, dy: float, dt: float) -> tuple[float, float]:
        """Return the raw (unclamped) step for this tick."""

    def step(self, dx: float, dy: float, dt: float) -> tuple[float, float]:
        if _mag(dx, dy) <= self.p.deadzone_px:
            raw = (0.0, 0.0)
        else:
            raw = self._raw_step(dx, dy, dt)
        raw = _clamp_mag(raw[0], raw[1], self.p.max_step_px)
        if dt > 0 and self.p.max_speed_px_s > 0:
            raw = _limit_change(self._prev_step, raw, self.p.max_speed_px_s * dt)
        self._prev_step = raw
        return raw


class PController(Controller):
    kind = ControllerKind.P

    def _raw_step(self, dx: float, dy: float, dt: float) -> tuple[float, float]:
        kp = self._kp(dt)
        return kp * dx, kp * dy


class PIDController(Controller):
    kind = ControllerKind.PID

    def _reset_state(self) -> None:
        self._ix = 0.0
        self._iy = 0.0
        self._prev_err = (0.0, 0.0)

    def _raw_step(self, dx: float, dy: float, dt: float) -> tuple[float, float]:
        if dt > 0:
            self._ix += dx * dt
            self._iy += dy * dt
            c = self.p.integral_clamp
            self._ix = max(-c, min(c, self._ix))
            self._iy = max(-c, min(c, self._iy))
            ddx = (dx - self._prev_err[0]) / dt
            ddy = (dy - self._prev_err[1]) / dt
        else:
            ddx = ddy = 0.0
        self._prev_err = (dx, dy)
        kp = self._kp(dt)
        rx = kp * dx + self.p.ki * self._ix + self.p.kd * ddx
        ry = kp * dy + self.p.ki * self._iy + self.p.kd * ddy
        return rx, ry


class InterpolationController(Controller):
    kind = ControllerKind.INTERPOLATION

    def _raw_step(self, dx: float, dy: float, dt: float) -> tuple[float, float]:
        rate = max(self.p.kp, 1e-3)
        alpha = 1.0 - math.exp(-rate * dt) if dt > 0 else 0.0
        return dx * alpha, dy * alpha


class CurveController(Controller):
    kind = ControllerKind.CURVE

    def _raw_step(self, dx: float, dy: float, dt: float) -> tuple[float, float]:
        rate = max(self.p.kp, 1e-3)
        alpha = 1.0 - math.exp(-rate * dt) if dt > 0 else 0.0
        shaped = _ease(self.p.curve, alpha)
        return dx * shaped, dy * shaped


_REGISTRY = {
    ControllerKind.P: PController,
    ControllerKind.PID: PIDController,
    ControllerKind.INTERPOLATION: InterpolationController,
    ControllerKind.CURVE: CurveController,
}


def make_controller(kind: ControllerKind | str, params: ControllerParams) -> Controller:
    """Build a controller by kind. Raises KeyError for unknown kinds."""
    k = ControllerKind(kind) if not isinstance(kind, ControllerKind) else kind
    return _REGISTRY[k](params)
