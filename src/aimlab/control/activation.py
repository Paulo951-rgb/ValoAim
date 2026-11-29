"""Read-only player activation input.

The aim assist must only act while the player deliberately holds an activation
control. This module *reads* a key/mouse button; it never synthesises input and never
fires. On Windows it uses ``GetAsyncKeyState``. On other platforms it reports
unavailable instead of pretending a key is held.
"""

from __future__ import annotations

import sys
from typing import Callable

_VK = {
    "mouse_left": 0x01,
    "mouse_right": 0x02,
    "mouse_middle": 0x04,
    "mouse_x1": 0x05,
    "mouse_x2": 0x06,
    "shift": 0x10,
    "ctrl": 0x11,
    "alt": 0x12,
    "space": 0x20,
    "caps_lock": 0x14,
    "tab": 0x09,
    "f1": 0x70,
    "f2": 0x71,
    "f3": 0x72,
    "f4": 0x73,
    "f5": 0x74,
    "f6": 0x75,
    "f7": 0x76,
    "f8": 0x77,
    "f9": 0x78,
    "f10": 0x79,
    "f11": 0x7A,
    "f12": 0x7B,
}


def virtual_key(name: str) -> int:
    """Resolve a documented key name to a Windows virtual-key code."""
    key = name.strip().lower()
    if key in _VK:
        return _VK[key]
    if len(key) == 1 and key.isalpha():
        return ord(key.upper())
    if len(key) == 1 and key.isdigit():
        return ord(key)
    raise ValueError(f"unknown activation key {name!r}")


class Activation:
    available: bool = False
    name: str = "none"

    def pressed(self) -> bool:
        return False


class UnavailableActivation(Activation):
    def __init__(self, name: str = "unavailable") -> None:
        self.name = name


class KeyboardActivation(Activation):
    available = True

    def __init__(self, key: str, reader: Callable[[int], bool] | None = None) -> None:
        self.name = key
        self._vk = virtual_key(key)
        self._reader = reader or _windows_key_pressed

    def pressed(self) -> bool:
        return bool(self._reader(self._vk))


def _windows_key_pressed(vk: int) -> bool:
    if sys.platform != "win32":
        return False
    import ctypes

    return bool(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000)


def make_activation(key: str, reader: Callable[[int], bool] | None = None) -> Activation:
    """Build an activation reader, or an explicit unavailable one off Windows."""
    if not key:
        return UnavailableActivation("disabled")
    if reader is None and sys.platform != "win32":
        return UnavailableActivation(key)
    try:
        return KeyboardActivation(key, reader=reader)
    except ValueError:
        return UnavailableActivation(key)
