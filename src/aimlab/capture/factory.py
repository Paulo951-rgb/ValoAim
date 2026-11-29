"""Capture source factory (config -> FrameSource)."""

from __future__ import annotations

from aimlab.capture.base import FrameSource
from aimlab.capture.replay import ReplaySource
from aimlab.capture.synthetic import SyntheticSource
from aimlab.capture.windows import DxgiDesktopDuplicationSource, WindowsGraphicsCaptureSource
from aimlab.config.schema import CaptureConfig
from aimlab.sim.scene import SyntheticScene
from aimlab.sim.scenarios import default_scene


def make_source(
    cfg: CaptureConfig,
    scene: SyntheticScene | None = None,
    max_frames: int | None = None,
    on_frame=None,
) -> FrameSource:
    if cfg.source == "synthetic":
        return SyntheticSource(
            scene if scene is not None else default_scene(),
            fps=cfg.target_fps,
            max_frames=max_frames,
            on_frame=on_frame,
        )
    if cfg.source == "replay":
        return ReplaySource(cfg.replay_path, loop=cfg.loop, fps=cfg.target_fps)
    if cfg.source == "wgc":
        return WindowsGraphicsCaptureSource(cfg.window_title, cfg.target_fps)
    if cfg.source == "dxgi":
        return DxgiDesktopDuplicationSource(cfg.window_title, cfg.target_fps)
    raise ValueError(f"unknown capture source {cfg.source!r}")
