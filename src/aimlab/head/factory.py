"""Build head estimator from the typed application config."""

from __future__ import annotations

from aimlab.config.schema import HeadConfig
from aimlab.head.estimator import HeadEstimator, HeadParams


def head_params_from_config(cfg: HeadConfig) -> HeadParams:
    return HeadParams(
        mode=cfg.mode,
        anatomical_ratio=cfg.anatomical_ratio,
        min_conf=cfg.min_conf,
        smoothing_alpha=cfg.smoothing_alpha,
        smoothing_window=cfg.smoothing_window,
        shape_completion=cfg.shape_completion,
        shape_tolerance=cfg.shape_tolerance,
        shape_history=cfg.shape_history,
        shape_conf_factor=cfg.shape_conf_factor,
    )


def make_head_estimator(cfg: HeadConfig) -> HeadEstimator:
    return HeadEstimator(head_params_from_config(cfg))
