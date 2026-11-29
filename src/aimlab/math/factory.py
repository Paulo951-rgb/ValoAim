"""Build aim math objects from the typed application config."""

from __future__ import annotations

from aimlab.config.schema import MathConfig
from aimlab.math.aim_engine import AimEngine, AimParams
from aimlab.math.controllers import Controller, ControllerParams, make_controller


def controller_params_from_config(cfg: MathConfig) -> ControllerParams:
    return ControllerParams(
        kp=cfg.kp,
        ki=cfg.ki,
        kd=cfg.kd,
        integral_clamp=cfg.integral_clamp,
        deadzone_px=cfg.deadzone_px,
        max_step_px=cfg.max_step_px,
        max_speed_px_s=cfg.max_speed_px_s,
        curve=cfg.curve,
        time_based=cfg.time_based,
        reference_fps=cfg.reference_fps,
    )


def make_engine(cfg: MathConfig) -> AimEngine:
    controller: Controller = make_controller(cfg.controller, controller_params_from_config(cfg))
    params = AimParams(
        fov_h_deg=cfg.fov_h_deg,
        fov_v_deg=cfg.fov_v_deg,
        counts_per_degree=cfg.counts_per_degree,
        prediction_ms=cfg.prediction_ms,
    )
    return AimEngine(params, controller)
