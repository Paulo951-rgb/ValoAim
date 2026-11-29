import sys

from aimlab.capture.windows_enum import WindowInfo, find_window, list_windows


def test_window_info_geometry():
    w = WindowInfo(1, "Example", 42, 10, 20, 110, 220)
    assert w.width == 100
    assert w.height == 200


def test_list_windows_is_empty_off_windows():
    if sys.platform != "win32":
        assert list_windows() == []
        assert find_window("anything") is None


def test_find_window_empty_title():
    assert find_window("   ") is None
