"""Windows capture backends (WGC and DXGI Desktop Duplication).

The implementations are real adapters around optional Windows-only libraries, but
they cannot be executed in the Linux development container. They therefore report
``validated_here=False`` and ``validated_on_target=False`` until a Windows 11 run is
recorded in ``docs/10-packaging-windows.md``.

Backends
--------
WGC (``windows-capture``)
    Preferred for windowed/borderless games. The callback runs on a capture thread;
    only the newest frame is retained, so a slow detector cannot build an unbounded
    queue.
DXGI (``dxcam``)
    Desktop Duplication fallback. It can capture exclusive fullscreen, but a mode
    change, GPU reset or secure desktop invalidates the duplicator; ``read`` surfaces
    that as ``CaptureError`` instead of returning a stale frame.

Both adapters crop an optional ``capture_region`` and return BGR ``Frame`` objects
timestamped immediately after acquisition. No synthetic frame is ever produced when
the real backend fails.
"""

from __future__ import annotations

import logging
import sys
import threading
import time
from dataclasses import replace
from typing import Any, Callable

import cv2
import numpy as np

from aimlab.capture.base import FrameSource, SourceInfo
from aimlab.clock import monotonic_now
from aimlab.contracts import Frame
from aimlab.errors import CaptureError, CaptureUnavailableError, NotValidatedOnTargetError

Region = tuple[int, int, int, int]
_log = logging.getLogger("aimlab.capture.windows")


def normalize_region(region: Any) -> Region | None:
    """Return a validated ``(left, top, right, bottom)`` region or None."""
    if region in (None, [], ()):
        return None
    if len(region) != 4:
        raise CaptureUnavailableError("capture_region must contain [left, top, right, bottom]")
    left, top, right, bottom = (int(v) for v in region)
    if right <= left or bottom <= top:
        raise CaptureUnavailableError(f"invalid capture_region {region!r}")
    return left, top, right, bottom


def crop_region(image: np.ndarray, region: Region | None) -> np.ndarray:
    """Crop a region, clipping it to the image instead of producing empty frames."""
    if region is None:
        return image
    h, w = image.shape[:2]
    left, top, right, bottom = region
    left, top = max(0, left), max(0, top)
    right, bottom = min(w, right), min(h, bottom)
    if right <= left or bottom <= top:
        raise CaptureError(f"capture_region {region!r} does not overlap the {w}x{h} frame")
    return image[top:bottom, left:right]


def to_bgr(image: Any, width: int | None = None, height: int | None = None) -> np.ndarray:
    """Convert a capture buffer (BGRA/RGBA/BGR/RGB/gray) to a contiguous BGR array."""
    arr = np.asarray(image, dtype=np.uint8)
    if arr.ndim == 1 and width and height:
        arr = arr.reshape(height, width, -1)
    if arr.ndim == 2:
        return cv2.cvtColor(arr, cv2.COLOR_GRAY2BGR)
    if arr.ndim != 3:
        raise CaptureError(f"unsupported capture buffer shape {arr.shape}")
    channels = arr.shape[2]
    if channels == 4:
        return np.ascontiguousarray(arr[:, :, :3])
    if channels == 3:
        return np.ascontiguousarray(arr)
    raise CaptureError(f"unsupported capture buffer channel count {channels}")


class _LatestFrame:
    """Thread-safe latest-wins frame queue used by callback-based backends."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._condition = threading.Condition(self._lock)
        self._frame: Frame | None = None
        self._closed = False
        self._error: str | None = None
        self._dropped = 0

    def put(self, frame: Frame) -> None:
        with self._condition:
            if self._closed:
                return
            if self._frame is not None:
                self._dropped += 1
            self._frame = frame
            self._condition.notify()

    def set_error(self, message: str) -> None:
        with self._condition:
            self._error = message
            self._closed = True
            self._condition.notify_all()

    def get(self, timeout_s: float) -> Frame | None:
        deadline = monotonic_now() + timeout_s
        with self._condition:
            while self._frame is None and not self._closed:
                remaining = deadline - monotonic_now()
                if remaining <= 0:
                    return None
                self._condition.wait(remaining)
            frame, self._frame = self._frame, None
            return frame

    def close(self) -> None:
        with self._condition:
            self._closed = True
            self._condition.notify_all()

    @property
    def closed(self) -> bool:
        with self._lock:
            return self._closed

    @property
    def dropped(self) -> int:
        with self._lock:
            return self._dropped

    @property
    def error(self) -> str | None:
        with self._lock:
            return self._error


class _WindowsSource(FrameSource):
    _backend = "windows"
    _detail = ""

    def __init__(
        self,
        window_title: str = "",
        fps: float = 120.0,
        *,
        capture_region: Any = None,
        timeout_ms: float = 1000.0,
        capture_factory: Callable[..., Any] | None = None,
    ) -> None:
        self.window_title = window_title
        self.fps = fps
        self.region = normalize_region(capture_region)
        self.timeout_s = max(0.001, timeout_ms / 1000.0)
        self._capture_factory = capture_factory
        self.info = SourceInfo(
            name=self._backend,
            width=0,
            height=0,
            fps=fps,
            is_live=True,
            validated_here=False,
            validated_on_target=False,
        )

    def _require_target(self) -> None:
        if sys.platform != "win32" and self._capture_factory is None:
            raise NotValidatedOnTargetError(
                f"{self._backend} capture ({self._detail}) requires a Windows 11 target; "
                "no fake frames are produced on this platform."
            )


class WindowsGraphicsCaptureSource(_WindowsSource):
    """Windows Graphics Capture adapter using the optional ``windows-capture`` package."""

    _backend = "wgc"
    _detail = "Windows.Graphics.Capture"

    def __init__(
        self,
        window_title: str = "",
        fps: float = 120.0,
        *,
        capture_region: Any = None,
        timeout_ms: float = 1000.0,
        monitor_index: int | None = None,
        cursor_capture: bool = False,
        draw_border: bool = False,
        capture_factory: Callable[..., Any] | None = None,
    ) -> None:
        super().__init__(
            window_title,
            fps,
            capture_region=capture_region,
            timeout_ms=timeout_ms,
            capture_factory=capture_factory,
        )
        if monitor_index is not None and monitor_index < 1:
            raise CaptureUnavailableError(
                "WGC monitor_index is 1-based (windows-capture rejects index 0); "
                "use null/None for the primary monitor"
            )
        self.monitor_index = monitor_index
        self.cursor_capture = cursor_capture
        self.draw_border = draw_border
        self._capture: Any = None
        self._control: Any = None
        self._queue = _LatestFrame()
        self._started = False
        self._seq = 0

    def _make_capture(self) -> Any:
        if self._capture_factory is not None:
            return self._capture_factory(
                window_title=self.window_title,
                monitor_index=self.monitor_index,
                cursor_capture=self.cursor_capture,
                draw_border=self.draw_border,
            )
        try:
            from windows_capture import WindowsCapture  # type: ignore
        except ImportError as exc:
            raise CaptureUnavailableError(
                "WGC requires the optional 'windows-capture' package; "
                "install AimLab with the 'windows' extra on Windows 11."
            ) from exc
        kwargs: dict[str, Any] = {
            "cursor_capture": self.cursor_capture,
            "draw_border": self.draw_border,
        }
        if self.window_title:
            kwargs["window_name"] = self.window_title
        elif self.monitor_index is not None:
            kwargs["monitor_index"] = self.monitor_index
        # With neither target, windows-capture defaults to monitor 1 (primary).
        return WindowsCapture(**kwargs)

    def open(self) -> None:
        self._require_target()
        self._queue = _LatestFrame()
        self._seq = 0
        self._control = None
        self._capture = self._make_capture()
        if self._capture is None:
            raise CaptureUnavailableError("WGC could not create a capture session")
        try:
            @self._capture.event
            def on_frame_arrived(frame: Any, control: Any) -> None:
                self._control = control
                try:
                    t_capture = monotonic_now()
                    image = self._frame_to_bgr(frame)
                    image = crop_region(image, self.region)
                    self.info = replace(self.info, width=int(image.shape[1]), height=int(image.shape[0]))
                    self._queue.put(
                        Frame(
                            t_capture=t_capture,
                            image=image,
                            seq=self._seq,
                            source=self._backend,
                            dt=1.0 / self.fps if self.fps > 0 else None,
                        )
                    )
                    self._seq += 1
                except Exception as exc:  # noqa: BLE001 - callback thread must not die silently
                    _log.exception("WGC frame callback failed")
                    self._queue.set_error(f"WGC frame conversion failed: {exc}")

            @self._capture.event
            def on_closed() -> None:
                self._queue.close()

            starter = getattr(self._capture, "start_free_threaded", None)
            if callable(starter):
                starter()
            else:
                threading.Thread(target=self._capture.start, daemon=True, name="aimlab-wgc").start()
            self._started = True
        except Exception as exc:
            self._capture = None
            raise CaptureUnavailableError(f"WGC start failed: {exc}") from exc

    def _frame_to_bgr(self, frame: Any) -> np.ndarray:
        buffer = getattr(frame, "frame_buffer", None)
        if buffer is None:
            buffer = frame
        width = int(getattr(frame, "width", 0) or 0)
        height = int(getattr(frame, "height", 0) or 0)
        return to_bgr(buffer, width=width or None, height=height or None)

    def read(self) -> Frame | None:
        if not self._started:
            raise CaptureError("WGC source is not open")
        frame = self._queue.get(self.timeout_s)
        if frame is None:
            error = self._queue.error
            if error:
                raise CaptureError(error)
            if self._queue.closed:
                return None
            raise CaptureError(
                f"WGC produced no frame within {self.timeout_s * 1000:.0f} ms "
                f"(window may be minimized, closed or on a secure desktop)"
            )
        return frame

    def close(self) -> None:
        self._queue.close()
        control = self._control
        if control is not None:
            try:
                control.stop()
            except Exception:
                _log.warning("WGC control.stop() failed during close", exc_info=True)
        if self._capture is not None:
            stop = getattr(self._capture, "stop", None)
            if callable(stop):
                try:
                    stop()
                except Exception:
                    _log.warning("WGC capture.stop() failed during close", exc_info=True)
        self._capture = None
        self._control = None
        self._started = False


class DxgiDesktopDuplicationSource(_WindowsSource):
    """DXGI Desktop Duplication adapter using the optional ``dxcam`` package."""

    _backend = "dxgi"
    _detail = "DXGI Desktop Duplication"

    def __init__(
        self,
        window_title: str = "",
        fps: float = 120.0,
        *,
        capture_region: Any = None,
        timeout_ms: float = 1000.0,
        device_index: int = 0,
        output_index: int = 0,
        capture_factory: Callable[..., Any] | None = None,
    ) -> None:
        super().__init__(
            window_title,
            fps,
            capture_region=capture_region,
            timeout_ms=timeout_ms,
            capture_factory=capture_factory,
        )
        self.device_index = device_index
        self.output_index = output_index
        self._camera: Any = None
        self._seq = 0
        self._window_region: Region | None = None

    def _resolve_window_region(self) -> Region | None:
        if self.region is not None or not self.window_title:
            return None
        from aimlab.capture.windows_enum import find_window

        window = find_window(self.window_title, exact=False)
        if window is None:
            raise CaptureUnavailableError(
                f"DXGI: window {self.window_title!r} not found. DXGI captures the desktop; "
                "use WGC for a specific window or choose an existing title."
            )
        if window.width <= 0 or window.height <= 0:
            raise CaptureUnavailableError(f"DXGI: window {self.window_title!r} has no drawable area")
        _log.info("DXGI captures the desktop region of window %r: %s",
                  window.title, (window.left, window.top, window.right, window.bottom))
        return (window.left, window.top, window.right, window.bottom)

    def open(self) -> None:
        self._require_target()
        self._window_region = self._resolve_window_region()
        if self._capture_factory is not None:
            self._camera = self._capture_factory(
                device_index=self.device_index,
                output_index=self.output_index,
            )
        else:
            try:
                import dxcam  # type: ignore
            except ImportError as exc:
                raise CaptureUnavailableError(
                    "DXGI capture requires the optional 'dxcam' package; "
                    "install AimLab with the 'windows' extra on Windows 11."
                ) from exc
            self._camera = dxcam.create(
                device_idx=self.device_index,
                output_idx=self.output_index,
                output_color="BGR",
            )
        if self._camera is None:
            raise CaptureUnavailableError("DXGI could not create an output duplicator")

    def read(self) -> Frame | None:
        if self._camera is None:
            raise CaptureError("DXGI source is not open")
        deadline = monotonic_now() + self.timeout_s
        region = self.region or self._window_region
        while monotonic_now() < deadline:
            try:
                image = self._camera.grab(region=region)
            except Exception as exc:  # noqa: BLE001 - dxcam raises backend-specific errors
                raise CaptureError(
                    f"DXGI grab failed (desktop mode change, access loss or invalid region): {exc}"
                ) from exc
            if image is None:
                time.sleep(min(0.002, max(0.0005, 1.0 / max(self.fps, 1.0) / 4.0)))
                continue
            t_capture = monotonic_now()
            bgr = to_bgr(image)
            self.info = replace(self.info, width=int(bgr.shape[1]), height=int(bgr.shape[0]))
            frame = Frame(
                t_capture=t_capture,
                image=bgr,
                seq=self._seq,
                source=self._backend,
                dt=1.0 / self.fps if self.fps > 0 else None,
            )
            self._seq += 1
            return frame
        raise CaptureError(f"DXGI produced no frame within {self.timeout_s * 1000:.0f} ms")

    def close(self) -> None:
        camera, self._camera = self._camera, None
        if camera is not None:
            release = getattr(camera, "release", None)
            if callable(release):
                try:
                    release()
                except Exception:
                    _log.warning("DXGI release() failed during close", exc_info=True)
