"""Frame source backed by the Unreal bridge.

The game supplies exact actor projections; there is no screenshot and no invented
image content. A black frame of the game's viewport size carries the native state
so the existing pipeline (tracking, head, selection, math, metrics) stays identical.
"""

from __future__ import annotations

import numpy as np

from aimlab.capture.base import FrameSource, SourceInfo
from aimlab.clock import monotonic_now
from aimlab.config.schema import UnrealConfig
from aimlab.contracts import Frame
from aimlab.errors import CaptureError
from aimlab.unreal.client import UnrealLink


class UnrealFrameSource(FrameSource):
    name = "unreal"
    is_live = True
    validated_here = True
    validated_on_target = False

    def __init__(self, cfg: UnrealConfig, fps: float = 120.0, *, link: UnrealLink | None = None) -> None:
        self.cfg = cfg
        self.fps = fps
        self._link = link
        self._seq = 0
        self._image: np.ndarray | None = None
        self._image_size: tuple[int, int] | None = None
        self.info = SourceInfo(
            name="unreal",
            width=0,
            height=0,
            fps=fps,
            is_live=True,
            validated_here=True,
            validated_on_target=False,
        )

    @property
    def link(self) -> UnrealLink:
        if self._link is None:
            self._link = UnrealLink(
                self.cfg.endpoint,
                auth_token=self.cfg.auth_token,
                timeout_ms=self.cfg.timeout_ms,
                allow_remote=self.cfg.allow_remote,
                require_training_mode=self.cfg.require_training_mode,
                max_deg_per_tick=self.cfg.max_deg_per_tick,
            )
        return self._link

    def open(self) -> None:
        self.link.connect()
        self._seq = 0

    def read(self) -> Frame | None:
        try:
            snap = self.link.state()
        except Exception as exc:  # noqa: BLE001 - capture contract reports a clear error
            raise CaptureError(f"Unreal state unavailable: {exc}") from exc
        cam = snap.camera
        size = (cam.height, cam.width)
        if self._image is None or self._image_size != size:
            # Native data does not need pixels; reuse one black buffer to avoid
            # allocating ~6 MB per frame at 1080p/240 Hz.
            self._image = np.zeros((cam.height, cam.width, 3), dtype=np.uint8)
            self._image_size = size
        image = self._image
        self.info = SourceInfo(
            name="unreal",
            width=cam.width,
            height=cam.height,
            fps=self.fps,
            is_live=True,
            validated_here=True,
            validated_on_target=False,
        )
        frame = Frame(
            t_capture=monotonic_now(),
            image=image,
            seq=self._seq,
            source="unreal",
            dt=1.0 / self.fps if self.fps > 0 else None,
            native_state=snap,
        )
        self._seq += 1
        return frame

    def close(self) -> None:
        if self._link is not None:
            self._link.close()
