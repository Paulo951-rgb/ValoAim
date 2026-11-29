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
        w_visibility=cfg.w_visibility,
        max_misses=cfg.max_misses,
        min_head_conf=cfg.min_head_conf,
        switch_margin=cfg.switch_margin,
        require_enemy=cfg.require_enemy,
        include_classes=tuple(cfg.include_classes),
        exclude_classes=tuple(cfg.exclude_classes),
    )


def make_selector(cfg: TargetConfig) -> TargetSelector:
    return TargetSelector(target_params_from_config(cfg))
