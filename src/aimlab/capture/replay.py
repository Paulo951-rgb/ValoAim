"""Replay capture source: a directory of images or a video file.

This is the seam for replacing synthetic data with real game frames: drop captured
frames in a folder (or a recorded clip) and the rest of the pipeline is unchanged.
"""

from __future__ import annotations

from pathlib import Path

import cv2

from aimlab.capture.base import FrameSource, SourceInfo
from aimlab.clock import monotonic_now
from aimlab.contracts import Frame
from aimlab.errors import CaptureUnavailableError

_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff"}


class ReplaySource(FrameSource):
    def __init__(self, path: str, loop: bool = True, fps: float = 60.0) -> None:
        self.path = Path(path)
        self.loop = loop
        self.fps = fps
        self._images: list[Path] = []
        self._cap: cv2.VideoCapture | None = None
        self._idx = 0
        self.info = SourceInfo(name="replay", width=0, height=0, fps=fps, is_live=False,
                               validated_here=False, validated_on_target=False)

    def open(self) -> None:
        if not self.path.exists():
            raise CaptureUnavailableError(f"Replay path does not exist: {self.path}")
        if self.path.is_dir():
            self._images = sorted(p for p in self.path.iterdir() if p.suffix.lower() in _IMAGE_EXTS)
            if not self._images:
                raise CaptureUnavailableError(f"No images found in {self.path}")
            img = cv2.imread(str(self._images[0]))
            if img is None:
                raise CaptureUnavailableError(f"Cannot read first image in {self.path}")
            self.info = SourceInfo(name="replay", width=img.shape[1], height=img.shape[0], fps=self.fps,
                                   is_live=False, validated_here=False, validated_on_target=False)
        else:
            self._cap = cv2.VideoCapture(str(self.path))
            if not self._cap.isOpened():
                raise CaptureUnavailableError(f"Cannot open video: {self.path}")
            w = int(self._cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            h = int(self._cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            vfps = self._cap.get(cv2.CAP_PROP_FPS) or self.fps
            self.info = SourceInfo(name="replay", width=w, height=h, fps=vfps, is_live=False,
                                   validated_here=False, validated_on_target=False)

    def read(self) -> Frame | None:
        if self._cap is not None:
            ok, img = self._cap.read()
            if not ok:
                if not self.loop:
                    return None
                self._cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ok, img = self._cap.read()
                if not ok:
                    return None
        else:
            if self._idx >= len(self._images):
                if not self.loop:
                    return None
                self._idx = 0
            img = cv2.imread(str(self._images[self._idx]))
            if img is None:
                raise CaptureUnavailableError(f"Cannot read {self._images[self._idx]}")
        seq = self._idx
        self._idx += 1
        dt = 1.0 / self.info.fps if self.info.fps > 0 else None
        return Frame(t_capture=monotonic_now(), image=img, seq=seq, source="replay", dt=dt)

    def close(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None
