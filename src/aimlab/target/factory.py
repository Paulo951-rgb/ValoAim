"""Build target selector from the typed application config."""

from __future__ import annotations

from aimlab.config.schema import TargetConfig
from aimlab.target.selector import TargetParams, TargetSelector


def target_params_from_config(cfg: TargetConfig) -> TargetParams:
    return TargetParams(
        mode=cfg.mode,
        zone_radius_px=cfg.zone_radius_px,
        max_dist_px=cfg.max_dist_px,
        lock_ms=cfg.lock_ms,
        w_distance=cfg.w_distance,
        w_confidence=cfg.w_confidence,
        w_stability=cfg.w_stability,
        switch_margin=cfg.switch_margin,
    )


def make_selector(cfg: TargetConfig) -> TargetSelector:
    return TargetSelector(target_params_from_config(cfg))
