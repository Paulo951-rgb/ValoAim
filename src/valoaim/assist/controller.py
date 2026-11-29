"""Deterministic, bounded aim-assist decision.

The controller produces a *request*. The game applies it through its own camera
API and may refuse. There is no mouse injection, no memory access and no random
jitter.

Progressive behaviour:
* exponential smoothing in time (``1 - exp(-dt/tau)``), independent of FPS;
* per-tick amplitude clamp;
* slew-rate clamp;
* immediate reset when the target, game, or training mode becomes invalid.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from valoaim.contracts import (
    AimRequest,
    AssistDecision,
    AssistStatus,
    Point,
    TargetState,
)
from valoaim.game.protocol import GameCamera, GameTraining


@dataclass(frozen=True, slots=True)
class AssistConfig:
    enabled: bool = False
    gain: float = 0.55
    deadzone_px: float = 1.0
    max_step_deg: float = 1.5
    max_speed_deg_s: float = 120.0
    smoothing_tau_s: float = 0.05
    activation_radius_px: float = 220.0


@dataclass
class _Smoother:
    dx: float = 0.0
    dy: float = 0.0
    target_id: int | None = None
    t: float | None = None


class AssistController:
    def __init__(self, config: AssistConfig | None = None) -> None:
        self.config = config or AssistConfig()
        self._smoother = _Smoother()
        self.corrections_requested = 0

    def reset(self) -> None:
        self._smoother = _Smoother()
        self.corrections_requested = 0

    def _invalidate(self) -> None:
        self._smoother = _Smoother()

    def update(
        self,
        *,
        target: TargetState | None,
        crosshair: Point,
        camera: GameCamera | None,
        training: GameTraining | None,
        game_connected: bool,
        t_capture: float,
        dt: float,
        enabled: bool | None = None,
        frame_size: tuple[int, int] | None = None,
    ) -> AssistDecision:
        enabled = self.config.enabled if enabled is None else bool(enabled)
        if not enabled:
            self._invalidate()
            return AssistDecision(AssistStatus.DISABLED, t_capture, reason="assist disabled")
        if not game_connected:
            self._invalidate()
            return AssistDecision(AssistStatus.NO_GAME, t_capture, reason="game not connected")
        if training is None or not training.active or not training.authorized:
            self._invalidate()
            return AssistDecision(AssistStatus.NOT_TRAINING, t_capture, reason="training mode not authorized")
        if camera is None:
            self._invalidate()
            return AssistDecision(AssistStatus.NO_GAME, t_capture, reason="no camera data")
        if target is None or not target.valid or target.head is None:
            self._invalidate()
            return AssistDecision(
                AssistStatus.TARGET_INVALID,
                t_capture,
                reason=target.reason if target is not None else "no_target",
            )
        if target.native_actor_id is None:
            self._invalidate()
            return AssistDecision(
                AssistStatus.TARGET_INVALID, t_capture, reason="native_actor_id_missing"
            )
        if target.distance_m is None:
            self._invalidate()
            return AssistDecision(
                AssistStatus.TARGET_INVALID, t_capture, reason="distance_unknown"
            )
        if target.is_bot is False:
            self._invalidate()
            return AssistDecision(
                AssistStatus.TARGET_INVALID, t_capture, reason="not_bot"
            )
        if target.visible is False:
            self._invalidate()
            return AssistDecision(
                AssistStatus.TARGET_INVALID, t_capture, reason="not_visible"
            )
        offset = Point(target.head.x - crosshair.x, target.head.y - crosshair.y)
        distance = math.hypot(offset.x, offset.y)
        if distance > self.config.activation_radius_px:
            self._invalidate()
            return AssistDecision(
                AssistStatus.OUT_OF_RADIUS, t_capture, reason="out_of_radius", offset_px=offset
            )
        if distance <= self.config.deadzone_px:
            self._invalidate()
            return AssistDecision(
                AssistStatus.DEADZONE, t_capture, reason="deadzone", offset_px=offset
            )

        width, height = frame_size or (camera.width, camera.height)
        fov_v = camera.fov_v_deg
        if fov_v is None:
            fov_v = math.degrees(
                2.0 * math.atan(math.tan(math.radians(camera.fov_h_deg) / 2.0) * height / width)
            )
        deg_per_px_x = camera.fov_h_deg / float(width)
        deg_per_px_y = fov_v / float(height)
        desired_dx = offset.x * deg_per_px_x * self.config.gain
        desired_dy = -offset.y * deg_per_px_y * self.config.gain

        if self._smoother.target_id != target.track_id or self._smoother.t is None:
            self._smoother = _Smoother(target_id=target.track_id, t=t_capture)
        elapsed = max(1e-3, min(0.25, t_capture - (self._smoother.t or t_capture)))
        dt_used = max(1e-3, min(0.25, float(dt) if dt > 0 else elapsed))
        alpha = 1.0 - math.exp(-dt_used / max(1e-3, self.config.smoothing_tau_s))
        smoothed_dx = self._smoother.dx + alpha * (desired_dx - self._smoother.dx)
        smoothed_dy = self._smoother.dy + alpha * (desired_dy - self._smoother.dy)

        max_slew = self.config.max_speed_deg_s * dt_used
        dx = max(-max_slew, min(max_slew, smoothed_dx))
        dy = max(-max_slew, min(max_slew, smoothed_dy))
        dx = max(-self.config.max_step_deg, min(self.config.max_step_deg, dx))
        dy = max(-self.config.max_step_deg, min(self.config.max_step_deg, dy))

        self._smoother.dx = dx
        self._smoother.dy = dy
        self._smoother.t = t_capture
        self._smoother.target_id = target.track_id

        if abs(dx) < 1e-4 and abs(dy) < 1e-4:
            return AssistDecision(
                AssistStatus.DEADZONE, t_capture, reason="converged", offset_px=offset
            )
        request = AimRequest(
            target_id=target.native_actor_id,
            dx_deg=float(dx),
            dy_deg=float(dy),
            t_capture=t_capture,
            confidence=target.head.confidence,
        )
        self.corrections_requested += 1
        return AssistDecision(
            AssistStatus.ACTIVE, t_capture, request=request, reason="ok", offset_px=offset
        )
