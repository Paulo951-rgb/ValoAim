"""Enumerate visible top-level Windows windows for capture selection.

Uses only the Win32 API through ``ctypes``. On non-Windows platforms it returns an
empty list; callers must not fabricate window entries.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class WindowInfo:
    hwnd: int
    title: str
    pid: int
    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return max(0, self.right - self.left)

    @property
    def height(self) -> int:
        return max(0, self.bottom - self.top)


def list_windows(*, min_width: int = 64, min_height: int = 64,
                 title_contains: str = "") -> list[WindowInfo]:
    """Return visible top-level windows with a non-empty title."""
    if sys.platform != "win32":
        return []
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    found: list[WindowInfo] = []
    needle = title_contains.casefold()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def _callback(hwnd, _lparam):  # type: ignore[no-untyped-def]
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip()
        if not title or (needle and needle not in title.casefold()):
            return True
        rect = wintypes.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return True
        width, height = rect.right - rect.left, rect.bottom - rect.top
        if width < min_width or height < min_height:
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        found.append(WindowInfo(int(hwnd), title, int(pid.value),
                                int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)))
        return True

    user32.EnumWindows(_callback, 0)
    return sorted(found, key=lambda w: (w.title.casefold(), w.hwnd))


def find_window(title: str, *, exact: bool = False) -> WindowInfo | None:
    """Find a visible window by exact or case-insensitive substring title."""
    title = title.strip()
    if not title:
        return None
    windows = list_windows()
    if exact:
        return next((w for w in windows if w.title == title), None)
    needle = title.casefold()
    return next((w for w in windows if needle in w.title.casefold()), None)
