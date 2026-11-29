"""Real Windows screen and window capture.

Backends, in priority order:

* ``wgc``  — Windows Graphics Capture through ``windows-capture`` (Windows 10/11).
* ``dxgi`` — DXGI Desktop Duplication through ``dxcam`` (monitor only).
* ``gdi``  — GDI ``PrintWindow`` / ``BitBlt`` through ``ctypes`` (fallback).

Off Windows the constructor fails explicitly. It never returns synthetic frames
and never labels a fallback as the requested backend.
"""

from __future__ import annotations

import sys
import threading
import time
from typing import Any

import numpy as np

from valoaim.capture.base import FrameSource
from valoaim.capture.targets import (
    ScreenInfo,
    WindowInfo,
    is_minimized,
    list_screens,
    list_windows,
    window_alive,
)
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
        return np.array(arr, dtype=np.uint8, copy=True)
    if arr.ndim != 3:
        raise CaptureError(f"unsupported capture buffer shape {arr.shape}")
    channels = arr.shape[2]
    if channels == 4:
        return np.array(arr[:, :, :3], dtype=np.uint8, copy=True)
    if channels == 3:
        return np.array(arr, dtype=np.uint8, copy=True)
    raise CaptureError(f"unsupported capture buffer channel count {channels}")


class _WgcCapture:
    name = "wgc"

    def __init__(
        self,
        *,
        window_title: str = "",
        window_handle: int = 0,
        monitor_index: int = 1,
        fps: float = 60.0,
    ) -> None:
        self.window_title = window_title
        self.window_handle = int(window_handle)
        self.monitor_index = monitor_index
        self.fps = fps
        self._latest: np.ndarray | None = None
        self._lock = threading.Lock()
        self._closed = False
        self._control: Any = None
        self._capture: Any = None

    def start(self) -> None:
        try:
            from windows_capture import WindowsCapture  # type: ignore
        except ImportError as exc:
            raise CaptureUnavailableError(
                "windows-capture is not installed; pip install windows-capture"
            ) from exc
        kwargs: dict[str, Any] = {"cursor_capture": False, "draw_border": False}
        if self.window_handle > 0:
            kwargs["window_hwnd"] = self.window_handle
        elif self.window_title:
            kwargs["window_name"] = self.window_title
        else:
            kwargs["monitor_index"] = max(1, int(self.monitor_index))
        capture = WindowsCapture(**kwargs)

        @capture.event
        def on_frame_arrived(frame: Any, capture_control: Any) -> None:  # noqa: ANN001
            try:
                image = _to_bgr(frame.frame_buffer)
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

    def read(self) -> np.ndarray | None:
        with self._lock:
            image, self._latest = self._latest, None
            closed = self._closed
        if image is None and closed:
            raise CaptureError("capture window closed")
        return image

    def close(self) -> None:
        if self._control is not None:
            try:
                self._control.stop()
            except Exception:
                pass
            self._control = None


class _DxcamCapture:
    name = "dxgi"

    def __init__(self, *, monitor_index: int = 1, fps: float = 60.0) -> None:
        self.monitor_index = max(1, int(monitor_index))
        self.fps = fps
        self._camera: Any = None

    def start(self) -> None:
        try:
            import dxcam  # type: ignore
        except ImportError as exc:
            raise CaptureUnavailableError("dxcam is not installed; pip install dxcam") from exc
        try:
            self._camera = dxcam.create(output_idx=self.monitor_index - 1, output_color="BGR")
            if self._camera is None:
                raise CaptureError("dxcam.create returned None (no DXGI output?)")
            self._camera.start(target_fps=self.fps, video_mode=True)
        except CaptureError:
            raise
        except Exception as exc:
            raise CaptureError(f"DXGI Desktop Duplication failed to start: {exc}") from exc

    def read(self) -> np.ndarray | None:
        if self._camera is None:
            raise CaptureError("DXGI capture used before start()")
        image = self._camera.get_latest_frame()
        if image is None:
            return None
        return _to_bgr(image)

    def close(self) -> None:
        if self._camera is None:
            return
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


class _GdiCapture:
    """GDI fallback: PrintWindow for a window, BitBlt for a monitor."""

    name = "gdi"

    def __init__(
        self,
        *,
        window_handle: int = 0,
        monitor: ScreenInfo | None = None,
    ) -> None:
        self.window_handle = int(window_handle)
        self.monitor = monitor

    def _capture_window(self, hwnd: int) -> np.ndarray:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        gdi32 = ctypes.windll.gdi32
        rect = wintypes.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            raise CaptureError("GetWindowRect failed for the selected window")
        width, height = rect.right - rect.left, rect.bottom - rect.top
        if width <= 0 or height <= 0:
            raise CaptureError("the selected window has no drawable area (minimized?)")

        client = wintypes.RECT()
        user32.GetClientRect(hwnd, ctypes.byref(client))
        origin = wintypes.POINT(0, 0)
        user32.ClientToScreen(hwnd, ctypes.byref(origin))
        offset_x = max(0, int(origin.x - rect.left))
        offset_y = max(0, int(origin.y - rect.top))

        window_dc = user32.GetWindowDC(hwnd)
        if not window_dc:
            raise CaptureError("GetWindowDC failed (window unavailable)")
        memory_dc = gdi32.CreateCompatibleDC(window_dc)
        bitmap = gdi32.CreateCompatibleBitmap(window_dc, width, height)
        previous = gdi32.SelectObject(memory_dc, bitmap)
        try:
            # PW_RENDERFULLCONTENT (2) captures DirectComposition content on Win 10+.
            ok = user32.PrintWindow(hwnd, memory_dc, 2)
            if not ok:
                gdi32.BitBlt(memory_dc, 0, 0, width, height, window_dc, 0, 0, 0x00CC0020)
            buffer = self._bitmap_to_array(gdi32, memory_dc, bitmap, width, height)
        finally:
            gdi32.SelectObject(memory_dc, previous)
            gdi32.DeleteObject(bitmap)
            gdi32.DeleteDC(memory_dc)
            user32.ReleaseDC(hwnd, window_dc)
        client_width = int(client.right - client.left)
        client_height = int(client.bottom - client.top)
        if client_width > 0 and client_height > 0:
            cropped = buffer[offset_y:offset_y + client_height, offset_x:offset_x + client_width]
            if cropped.size:
                return np.ascontiguousarray(cropped)
        return buffer

    def _capture_monitor(self, monitor: ScreenInfo) -> np.ndarray:
        import ctypes

        user32 = ctypes.windll.user32
        gdi32 = ctypes.windll.gdi32
        width, height = monitor.width, monitor.height
        if width <= 0 or height <= 0:
            raise CaptureError("the selected monitor has no drawable area")
        screen_dc = user32.GetDC(0)
        if not screen_dc:
            raise CaptureError("GetDC failed for the desktop")
        memory_dc = gdi32.CreateCompatibleDC(screen_dc)
        bitmap = gdi32.CreateCompatibleBitmap(screen_dc, width, height)
        previous = gdi32.SelectObject(memory_dc, bitmap)
        try:
            ok = gdi32.BitBlt(
                memory_dc, 0, 0, width, height, screen_dc,
                monitor.left, monitor.top, 0x00CC0020,
            )
            if not ok:
                raise CaptureError("BitBlt failed for the selected monitor")
            return self._bitmap_to_array(gdi32, memory_dc, bitmap, width, height)
        finally:
            gdi32.SelectObject(memory_dc, previous)
            gdi32.DeleteObject(bitmap)
            gdi32.DeleteDC(memory_dc)
            user32.ReleaseDC(0, screen_dc)

    @staticmethod
    def _bitmap_to_array(gdi32: Any, memory_dc: Any, bitmap: Any, width: int, height: int) -> np.ndarray:
        import ctypes
        from ctypes import wintypes

        class BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [
                ("biSize", wintypes.DWORD),
                ("biWidth", wintypes.LONG),
                ("biHeight", wintypes.LONG),
                ("biPlanes", wintypes.WORD),
                ("biBitCount", wintypes.WORD),
                ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD),
                ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG),
                ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD),
            ]

        class BITMAPINFO(ctypes.Structure):
            _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]

        info = BITMAPINFO()
        info.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        info.bmiHeader.biWidth = width
        info.bmiHeader.biHeight = -height  # top-down
        info.bmiHeader.biPlanes = 1
        info.bmiHeader.biBitCount = 32
        info.bmiHeader.biCompression = 0  # BI_RGB
        buffer = ctypes.create_string_buffer(width * height * 4)
        lines = gdi32.GetDIBits(memory_dc, bitmap, 0, height, buffer, ctypes.byref(info), 0)
        if lines != height:
            raise CaptureError("GetDIBits did not return a full frame")
        array = np.frombuffer(buffer, dtype=np.uint8).reshape(height, width, 4)
        return np.ascontiguousarray(array[:, :, :3])

    def read(self) -> np.ndarray:
        if self.window_handle:
            return self._capture_window(self.window_handle)
        if self.monitor is None:
            raise CaptureError("GDI capture has no target")
        return self._capture_monitor(self.monitor)

    def close(self) -> None:
        return None


class ScreenSource(FrameSource):
    """Capture a monitor or a selected window on Windows."""

    def __init__(
        self,
        *,
        mode: str = "screen",
        monitor_index: int = 1,
        window_handle: int = 0,
        window_title: str = "",
        fps: float = 60.0,
        backend: str = "auto",
    ) -> None:
        if sys.platform != "win32":
            raise CaptureUnavailableError(
                "screen and window capture require Windows 10/11; "
                "no fake frames are produced on this platform"
            )
        if mode not in ("screen", "window"):
            raise CaptureError(f"unsupported screen capture mode {mode!r}")
        if backend not in ("auto", "wgc", "dxgi", "gdi"):
            raise CaptureError(f"unsupported capture backend {backend!r}")
        self.mode = mode
        self.monitor_index = int(monitor_index)
        self.window_handle = int(window_handle)
        self.window_title = window_title.strip()
        self.fps = float(fps)
        self.backend = backend
        self._capture: Any = None
        self._backend_name = ""
        self._frame_id = 0
        self._fallback_used = False
        self._wgc_started_at = 0.0
        self._info = SourceInfo(
            kind=mode, name=mode, width=0, height=0, fps=self.fps, is_live=True,
            backend="", detail="not opened",
        )

    @property
    def info(self) -> SourceInfo:
        return self._info

    def _resolve_target(self) -> tuple[ScreenInfo | None, WindowInfo | None]:
        if self.mode == "screen":
            monitors = list_screens()
            if not monitors:
                raise CaptureError("no display was detected")
            monitor = next((m for m in monitors if m.index == self.monitor_index), None)
            if monitor is None:
                available = ", ".join(str(m.index) for m in monitors)
                raise CaptureError(
                    f"monitor {self.monitor_index} is not available (detected: {available})"
                )
            return monitor, None
        window: WindowInfo | None = None
        if self.window_handle:
            if not window_alive(self.window_handle):
                raise CaptureError("the selected window is closed or unavailable")
            window = next(
                (w for w in list_windows() if w.handle == self.window_handle), None
            )
            if window is None:
                raise CaptureError("the selected window is not enumerable (closed or elevated?)")
        if window is None and self.window_title:
            needle = self.window_title.casefold()
            window = next(
                (w for w in list_windows() if needle in w.title.casefold()), None
            )
            if window is None:
                raise CaptureError(f"window {self.window_title!r} was not found")
        if window is None:
            raise CaptureError("no window was selected")
        if window.minimized or is_minimized(window.handle):
            # WGC may not deliver frames for a minimized window; GDI PrintWindow
            # is the only backend that sometimes can. Try WGC first, then fall back.
            self._wgc_started_at = time.perf_counter()
        return None, window

    def _candidates(self, monitor: ScreenInfo | None, window: WindowInfo | None) -> list[str]:
        if self.backend != "auto":
            return [self.backend]
        if window is not None:
            return ["wgc", "gdi"]
        return ["wgc", "dxgi", "gdi"]

    def _start_backend(self, name: str, monitor: ScreenInfo | None, window: WindowInfo | None) -> Any:
        if name == "wgc":
            capture = _WgcCapture(
                window_title=window.title if window is not None else "",
                window_handle=window.handle if window is not None else 0,
                monitor_index=monitor.index if monitor is not None else self.monitor_index,
                fps=self.fps,
            )
            capture.start()
            self._wgc_started_at = time.perf_counter()
            return capture
        if name == "dxgi":
            if monitor is None:
                raise CaptureUnavailableError("DXGI capture supports monitors only")
            capture = _DxcamCapture(monitor_index=monitor.index, fps=self.fps)
            capture.start()
            return capture
        if name == "gdi":
            return _GdiCapture(
                window_handle=window.handle if window is not None else 0,
                monitor=monitor,
            )
        raise CaptureError(f"unknown capture backend {name!r}")

    def open(self) -> SourceInfo:
        monitor, window = self._resolve_target()
        errors: list[str] = []
        for name in self._candidates(monitor, window):
            try:
                self._capture = self._start_backend(name, monitor, window)
                self._backend_name = name
                break
            except Exception as exc:
                errors.append(f"{name}: {type(exc).__name__}: {exc}")
                self._capture = None
        if self._capture is None:
            raise CaptureError(
                "no Windows capture backend could start: " + " | ".join(errors)
            )
        width = monitor.width if monitor is not None else (window.width if window else 0)
        height = monitor.height if monitor is not None else (window.height if window else 0)
        target = monitor.label if monitor is not None else (window.title if window else "")
        self._info = SourceInfo(
            kind=self.mode,
            name=self.mode,
            width=int(width),
            height=int(height),
            fps=self.fps,
            is_live=True,
            backend=self._backend_name,
            detail=target,
        )
        return self._info

    def _switch_to_gdi(self, window: WindowInfo | None, monitor: ScreenInfo | None) -> bool:
        if self._fallback_used or self._backend_name == "gdi":
            return False
        self._fallback_used = True
        try:
            if self._capture is not None:
                self._capture.close()
            self._capture = self._start_backend("gdi", monitor, window)
            self._backend_name = "gdi"
            self._info = SourceInfo(
                kind=self._info.kind, name=self._info.name,
                width=self._info.width, height=self._info.height,
                fps=self._info.fps, is_live=True, backend="gdi",
                detail=self._info.detail + " (repli GDI)",
            )
            return True
        except Exception:
            self._capture = None
            return False

    def read(self) -> Frame | None:
        if self._capture is None:
            raise CaptureError("ScreenSource.read called before open()")
        if self.mode == "window" and self.window_handle and not window_alive(self.window_handle):
            raise CaptureError("the selected window was closed")
        try:
            image = self._capture.read()
        except CaptureError:
            raise
        except Exception as exc:
            raise CaptureError(f"capture backend failed: {exc}") from exc
        if image is None:
            # WGC delivers frames asynchronously. If a minimized or occluded
            # window stays silent, try the GDI fallback once.
            if self._backend_name == "wgc" and time.perf_counter() - self._wgc_started_at > 1.0:
                monitor, window = None, None
                try:
                    monitor, window = self._resolve_target()
                except Exception:
                    pass
                if self._switch_to_gdi(window, monitor):
                    image = self._capture.read()
            if image is None:
                return None
        actual_size = (int(image.shape[1]), int(image.shape[0]))
        if (self._info.width, self._info.height) != actual_size:
            self._info = SourceInfo(
                kind=self._info.kind, name=self._info.name,
                width=actual_size[0], height=actual_size[1],
                fps=self._info.fps, is_live=True, backend=self._info.backend,
                detail=self._info.detail,
            )
        frame = Frame(
            frame_id=self._frame_id,
            t_capture=time.perf_counter(),
            image=image,
            source=self.mode,
            dt=(1.0 / self.fps) if self.fps > 0 else None,
        )
        self._frame_id += 1
        return frame

    def close(self) -> None:
        if self._capture is not None:
            try:
                self._capture.close()
            except Exception:
                pass
            self._capture = None
