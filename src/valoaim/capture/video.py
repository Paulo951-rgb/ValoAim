"""Replay source for a video file, a single image or a directory of images."""

from __future__ import annotations

import time
from pathlib import Path

import cv2

from valoaim.capture.base import FrameSource
from valoaim.contracts import Frame, SourceInfo
from valoaim.errors import CaptureError

_IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tif", ".tiff")


class VideoSource(FrameSource):
    def __init__(self, path: str | Path, *, loop: bool = False) -> None:
        self.path = Path(path).expanduser()
        self.loop = loop
        self._capture: cv2.VideoCapture | None = None
        self._images: list[Path] = []
        self._image_index = 0
        self._single: Path | None = None
        self._frame_id = 0
        self._fps = 0.0
        self._info = SourceInfo(kind="video", name="video", width=0, height=0, fps=0.0, is_live=False, detail=str(self.path))

    @property
    def info(self) -> SourceInfo:
        return self._info

    def open(self) -> SourceInfo:
        if not self.path.exists():
            raise CaptureError(f"input path does not exist: {self.path}")
        self._frame_id = 0
        if self.path.is_dir():
            self._images = sorted(
                p for p in self.path.iterdir() if p.suffix.lower() in _IMAGE_SUFFIXES
            )
            if not self._images:
                raise CaptureError(f"no images in {self.path}")
            first = cv2.imread(str(self._images[0]))
            if first is None:
                raise CaptureError(f"cannot read image {self._images[0]}")
            height, width = first.shape[:2]
            self._info = SourceInfo(
                kind="video", name="video", width=width, height=height, fps=0.0,
                is_live=False, detail=f"{len(self._images)} images from {self.path}",
            )
            return self._info
        if self.path.suffix.lower() in _IMAGE_SUFFIXES:
            image = cv2.imread(str(self.path))
            if image is None:
                raise CaptureError(f"cannot read image {self.path}")
            self._single = self.path
            height, width = image.shape[:2]
            self._info = SourceInfo(
                kind="video", name="video", width=width, height=height, fps=0.0,
                is_live=False, detail=str(self.path)
            )
            return self._info
        capture = cv2.VideoCapture(str(self.path))
        if not capture.isOpened():
            raise CaptureError(f"cannot open video {self.path}")
        self._capture = capture
        self._fps = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)
        width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        self._info = SourceInfo(
            kind="video", name="video", width=width, height=height, fps=self._fps,
            is_live=False, detail=str(self.path)
        )
        return self._info

    def _make_frame(self, image) -> Frame:
        frame = Frame(
            frame_id=self._frame_id,
            t_capture=time.perf_counter(),
            image=image,
            source="video",
            dt=(1.0 / self._fps) if self._fps > 0 else None,
        )
        self._frame_id += 1
        return frame

    def read(self) -> Frame | None:
        if self._single is not None:
            if self._frame_id > 0:
                return None
            image = cv2.imread(str(self._single))
            if image is None:
                raise CaptureError(f"cannot read image {self._single}")
            return self._make_frame(image)
        if self._images:
            if self._image_index >= len(self._images):
                if not self.loop:
                    return None
                self._image_index = 0
            image = cv2.imread(str(self._images[self._image_index]))
            self._image_index += 1
            if image is None:
                raise CaptureError(f"cannot read image {self._images[self._image_index - 1]}")
            return self._make_frame(image)
        if self._capture is None:
            raise CaptureError("VideoSource.read called before open()")
        ok, image = self._capture.read()
        if not ok:
            if self.loop:
                self._capture.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ok, image = self._capture.read()
            if not ok:
                return None
        return self._make_frame(image)

    def close(self) -> None:
        if self._capture is not None:
            self._capture.release()
            self._capture = None
        self._images = []
        self._single = None
