"""Aim sink factory (config -> AimSink)."""

from __future__ import annotations

from aimlab.config.schema import ControlConfig, UnrealConfig
from aimlab.control.base import AimSink
from aimlab.control.game_api import GameApiSink
from aimlab.control.http_json import HttpJsonGameApiSink
from aimlab.control.recording import RecordingSink


def make_sink(cfg: ControlConfig, unreal: UnrealConfig | None = None) -> AimSink:
    if cfg.backend == "unreal":
        if unreal is None:
            raise ValueError("unreal aim sink requires the UnrealConfig section")
        from aimlab.control.unreal import UnrealAimSink
        return UnrealAimSink(unreal)
    if cfg.backend == "recording":
        return RecordingSink(cfg.max_counts_per_tick)
    if cfg.backend == "game_api":
        return GameApiSink(cfg.endpoint, cfg.max_counts_per_tick)
    if cfg.backend == "http_json":
        return HttpJsonGameApiSink(
            cfg.endpoint,
            cfg.max_counts_per_tick,
            timeout_ms=cfg.http_timeout_ms,
            auth_token=cfg.auth_token,
        )
    raise ValueError(f"unknown control backend {cfg.backend!r}")
