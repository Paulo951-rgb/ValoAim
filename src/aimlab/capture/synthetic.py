"""Synthetic capture source backed by a ``SyntheticScene``.

Each ``read`` advances the scene by a fixed ``1/fps`` step, applies any scripted
per-frame event, renders real pixels and stamps a monotonic capture timestamp.
"""

from __future__ import annotations

from typing import Callable

from aimlab.capture.base import FrameSource, SourceInfo
from aimlab.clock import monotonic_now
from aimlab.contracts import Frame
from aimlab.sim.scene import SyntheticScene

OnFrame = Callable[[SyntheticScene, int], None]


class SyntheticSource(FrameSource):
    def __init__(
        self,
        scene: SyntheticScene,
        fps: float = 120.0,
        max_frames: int | None = None,
        on_frame: OnFrame | None = None,
    ) -> None:
        self.scene = scene
        self.fps = fps
        self.max_frames = max_frames
        self.on_frame = on_frame
        self._i = 0
        self.info = SourceInfo(
            name="synthetic",
            width=scene.width,
            height=scene.height,
            fps=fps,
            is_live=True,
            validated_here=True,
            validated_on_target=False,
        )

    def open(self) -> None:
        self._i = 0

    def read(self) -> Frame | None:
        if self.max_frames is not None and self._i >= self.max_frames:
            return None
        if self.on_frame is not None:
            self.on_frame(self.scene, self._i)
        self.scene.step(1.0 / self.fps)
        image = self.scene.render()
        self.info = SourceInfo(
            name="synthetic",
            width=self.scene.width,
            height=self.scene.height,
            fps=self.fps,
            is_live=True,
            validated_here=True,
            validated_on_target=False,
        )
        frame = Frame(t_capture=monotonic_now(), image=image, seq=self._i, source="synthetic",
                      dt=1.0 / self.fps)
        self._i += 1
        return frame
