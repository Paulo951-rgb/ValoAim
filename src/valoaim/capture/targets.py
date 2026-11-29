"""Enumerate Windows screens and top-level windows for capture selection.

Only the Win32 API through ``ctypes`` is used. On other platforms the lists are
empty and the caller must report that capture selection is unavailable; no entry
is ever fabricated.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ScreenInfo:
    index: int
    left: int
    top: int
    right: int
    bottom: int
    primary: bool = False

    @property
    def width(self) -> int:
        return max(0, self.right - self.left)

    @property
    def height(self) -> int:
        return max(0, self.bottom - self.top)

    @property
    def label(self) -> str:
        suffix = " (principal)" if self.primary else ""
        return f"Écran {self.index} — {self.width}×{self.height}{suffix}"


@dataclass(frozen=True, slots=True)
class WindowInfo:
    handle: int
    title: str
    pid: int
    process: str
    left: int
    top: int
    right: int
    bottom: int
    minimized: bool = False

    @property
    def width(self) -> int:
        return max(0, self.right - self.left)

    @property
    def height(self) -> int:
        return max(0, self.bottom - self.top)

    @property
    def label(self) -> str:
        process = self.process or f"pid {self.pid}"
        state = " · réduite" if self.minimized else ""
        return f"{process} — {self.title} ({self.width}×{self.height}){state}"


def _process_name(pid: int) -> str:
    if pid <= 0:
        return ""
    try:
        import psutil  # type: ignore

        return psutil.Process(pid).name()
    except Exception:
        return ""


def list_screens() -> list[ScreenInfo]:
    """Return physical displays in Windows enumeration order, with 1-based indexes.

    The order is kept intact because ``windows-capture`` resolves its
    ``monitor_index`` against the same ``EnumDisplayMonitors`` sequence.
    """
    if sys.platform != "win32":
        return []
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32

    class MONITORINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", wintypes.RECT),
            ("rcWork", wintypes.RECT),
            ("dwFlags", wintypes.DWORD),
        ]

    found: list[ScreenInfo] = []
    hmonitor_type = getattr(wintypes, "HMONITOR", wintypes.HANDLE)

    @ctypes.WINFUNCTYPE(wintypes.BOOL, hmonitor_type, wintypes.HDC,
                        ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)
    def _callback(hmonitor, _hdc, _rect, _lparam):  # type: ignore[no-untyped-def]
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        if user32.GetMonitorInfoW(hmonitor, ctypes.byref(info)):
            rect = info.rcMonitor
            found.append(ScreenInfo(
                index=0,
                left=int(rect.left),
                top=int(rect.top),
                right=int(rect.right),
                bottom=int(rect.bottom),
                primary=bool(info.dwFlags & 1),
            ))
        return True

    user32.EnumDisplayMonitors(None, None, _callback, 0)
    return [
        ScreenInfo(i + 1, s.left, s.top, s.right, s.bottom, s.primary)
        for i, s in enumerate(found)
    ]


def list_windows(*, include_minimized: bool = True, title_filter: str = "") -> list[WindowInfo]:
    """Return titled top-level windows, including minimized ones by default."""
    if sys.platform != "win32":
        return []
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    found: list[WindowInfo] = []
    needle = title_filter.strip().casefold()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def _callback(hwnd, _lparam):  # type: ignore[no-untyped-def]
        visible = bool(user32.IsWindowVisible(hwnd))
        minimized = bool(user32.IsIconic(hwnd))
        if not visible and not (include_minimized and minimized):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buffer, length + 1)
        title = buffer.value.strip()
        if not title:
            return True
        if needle and needle not in title.casefold():
            return True
        rect = wintypes.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        found.append(WindowInfo(
            handle=int(hwnd),
            title=title,
            pid=int(pid.value),
            process=_process_name(int(pid.value)),
            left=int(rect.left),
            top=int(rect.top),
            right=int(rect.right),
            bottom=int(rect.bottom),
            minimized=minimized,
        ))
        return True

    user32.EnumWindows(_callback, 0)
    found.sort(key=lambda item: (item.process.casefold(), item.title.casefold(), item.handle))
    return found


def window_alive(handle: int) -> bool:
    if sys.platform != "win32" or handle <= 0:
        return False
    import ctypes

    return bool(ctypes.windll.user32.IsWindow(handle))


def is_minimized(handle: int) -> bool:
    if sys.platform != "win32" or handle <= 0:
        return False
    import ctypes

    return bool(ctypes.windll.user32.IsIconic(handle))


def find_window(handle: int = 0, title: str = "") -> WindowInfo | None:
    windows = list_windows()
    if handle:
        return next((w for w in windows if w.handle == handle), None)
    needle = title.strip().casefold()
    if not needle:
        return None
    return next((w for w in windows if needle in w.title.casefold()), None)


def screen_by_index(index: int) -> ScreenInfo | None:
    return next((s for s in list_screens() if s.index == index), None)
