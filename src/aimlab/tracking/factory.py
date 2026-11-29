"""Build tracking objects from the typed application config."""

from __future__ import annotations

from aimlab.config.schema import TrackingConfig
from aimlab.tracking.bytetrack import ByteTracker, TrackingParams


def tracking_params_from_config(cfg: TrackingConfig) -> TrackingParams:
    return TrackingParams(
        high_thresh=cfg.high_thresh,
        low_thresh=cfg.low_thresh,
        match_iou=cfg.match_iou,
        max_lost=cfg.max_lost,
        min_hits=cfg.min_hits,
        kalman_std_weight_position=cfg.kalman_std_weight_position,
        kalman_std_weight_velocity=cfg.kalman_std_weight_velocity,
    )


def make_tracker(cfg: TrackingConfig) -> ByteTracker:
    return ByteTracker(tracking_params_from_config(cfg))
