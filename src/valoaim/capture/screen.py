"""Windows screen/window capture.

Two real adapters are supported:

* ``windows-capture`` (Windows Graphics Capture) when a window title is given;
* ``dxcam`` (DXGI Desktop Duplication) for a monitor/region.

Neither adapter is executed in the Linux development container. Off Windows the
constructor fails explicitly; it never returns synthetic frames.
"""

from __future__ import annotations

import sys
import threading
import time
from typing import Any

import numpy as np

from valoaim.capture.base import FrameSource
from valoaim.contracts import Frame, SourceInfo
from valoaim.errors import CaptureError, CaptureUnavailableError


def _crop(image: np.ndarray, region: tuple[int, int, int, int] | None) -> np.ndarray:
    if region is None:
        return image
    left, top, right, bottom = region
    height, width = image.shape[:2]
    left, top = max(0, left), max(0, top)
    right, bottom = min(width, right), min(height, bottom)
    if right <= left or bottom <= top:
        raise CaptureError(f"capture region {region} does not overlap the {width}x{height} frame")
    return image[top:bottom, left:right]


def _to_bgr(buffer: Any) -> np.ndarray:
    arr = np.asarray(buffer, dtype=np.uint8)
    if arr.ndim == 2:
        return np.ascontiguousarray(arr)
    if arr.ndim != 3:
        raise CaptureError(f"unsupported capture buffer shape {arr.shape}")
    channels = arr.shape[2]
    if channels == 4:
        return np.ascontiguousarray(arr[:, :, :3])
    if channels == 3:
        return np.ascontiguousarray(arr)
    raise CaptureError(f"unsupported capture buffer channel count {channels}")


class ScreenSource(FrameSource):
    def __init__(
        self,
        *,
        window_title: str = "",
        region: tuple[int, int, int, int] | None = None,
        fps: float = 120.0,
        monitor_index: int | None = None,
    ) -> None:
        if sys.platform != "win32":
            raise CaptureUnavailableError(
                "screen capture requires Windows 10/11 with windows-capture or dxcam; "
                "no fake frames are produced on this platform"
            )
        self.window_title = window_title.strip()
        self.region = region
        self.fps = float(fps)
        self.monitor_index = monitor_index
        self._camera: Any = None
        self._capture: Any = None
        self._control: Any = None
        self._latest: np.ndarray | None = None
        self._lock = threading.Lock()
        self._closed = False
        self._frame_id = 0
        self._info = SourceInfo(
            name="screen", width=0, height=0, fps=self.fps, is_live=True,
            detail="Windows capture (not validated on the target in this build)",
        )

    @property
    def info(self) -> SourceInfo:
        return self._info

    def open(self) -> SourceInfo:
        if self.window_title:
            self._open_wgc()
        else:
            self._open_dxcam()
        return self._info

    def _open_wgc(self) -> None:
        try:
            from windows_capture import WindowsCapture  # type: ignore
        except ImportError as exc:
            raise CaptureUnavailableError(
                "windows-capture is not installed; pip install windows-capture"
            ) from exc
        capture = WindowsCapture(
            cursor_capture=False,
            draw_border=False,
            window_name=self.window_title,
        )

        @capture.event
        def on_frame_arrived(frame: Any, capture_control: Any) -> None:  # noqa: ANN001
            try:
                image = _to_bgr(frame.frame_buffer)
                image = _crop(image, self.region)
            except Exception:
                return
            with self._lock:
                self._latest = image

        @capture.event
        def on_closed() -> None:
            with self._lock:
                self._closed = True

        try:
            self._control = capture.start_free_threaded()
        except Exception as exc:
            raise CaptureError(f"Windows Graphics Capture failed to start: {exc}") from exc
        self._capture = capture
        self._info = SourceInfo(
            name="screen", width=0, height=0, fps=self.fps, is_live=True,
            detail=f"WGC window {self.window_title!r} (not validated on target)",
        )

    def _open_dxcam(self) -> None:
        try:
            import dxcam  # type: ignore
        except ImportError as exc:
            raise CaptureUnavailableError("dxcam is not installed; pip install dxcam") from exc
        output_index = max(0, (self.monitor_index or 1) - 1)
        try:
            self._camera = dxcam.create(output_idx=output_index, output_color="BGR")
            if self._camera is None:
                raise CaptureError("dxcam.create returned None (no DXGI output?)")
            self._camera.start(target_fps=self.fps, video_mode=True)
        except Exception as exc:
            raise CaptureError(f"DXGI Desktop Duplication failed to start: {exc}") from exc
        self._info = SourceInfo(
            name="screen", width=0, height=0, fps=self.fps, is_live=True,
            detail=f"DXGI output {output_index} (not validated on target)",
        )

    def read(self) -> Frame | None:
        if self._camera is not None:
            image = self._camera.get_latest_frame()
            if image is None:
                return None
            image = _crop(_to_bgr(image), self.region)
        else:
            deadline = time.perf_counter() + 1.0
            image = None
            while time.perf_counter() < deadline:
                with self._lock:
                    image = self._latest
                    self._latest = None
                    closed = self._closed
                if image is not None:
                    break
                if closed:
                    raise CaptureError("capture window closed")
                time.sleep(0.002)
            if image is None:
                return None
        if not self._info.width:
            self._info = SourceInfo(
                name="screen", width=int(image.shape[1]), height=int(image.shape[0]),
                fps=self.fps, is_live=True, detail=self._info.detail,
            )
        frame = Frame(
            frame_id=self._frame_id,
            t_capture=time.perf_counter(),
            image=image,
            source="screen",
            dt=1.0 / self.fps if self.fps > 0 else None,
        )
        self._frame_id += 1
        return frame

    def close(self) -> None:
        if self._camera is not None:
            try:
                self._camera.stop()
            except Exception:
                pass
            release = getattr(self._camera, "release", None)
            if callable(release):
                try:
                    release()
                except Exception:
                    pass
            self._camera = None
        if self._control is not None:
            try:
                self._control.stop()
            except Exception:
                pass
            self._control = None
        with self._lock:
            self._closed = True
