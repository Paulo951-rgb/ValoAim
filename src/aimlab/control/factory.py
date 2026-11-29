"""Aim sink factory (config -> AimSink)."""

from __future__ import annotations

from aimlab.config.schema import ControlConfig
from aimlab.control.base import AimSink
from aimlab.control.game_api import GameApiSink
from aimlab.control.recording import RecordingSink


def make_sink(cfg: ControlConfig) -> AimSink:
    if cfg.backend == "recording":
        return RecordingSink(cfg.max_counts_per_tick)
    if cfg.backend == "game_api":
        return GameApiSink(cfg.endpoint, cfg.max_counts_per_tick)
    raise ValueError(f"unknown control backend {cfg.backend!r}")
