from __future__ import annotations

import numpy as np
import pytest

from aimlab.capture.windows import (
    DxgiDesktopDuplicationSource,
    WindowsGraphicsCaptureSource,
    crop_region,
    normalize_region,
    to_bgr,
)
from aimlab.errors import CaptureError, CaptureUnavailableError


class _Frame:
    def __init__(self, buffer, width: int, height: int) -> None:
        self.frame_buffer = buffer
        self.width = width
        self.height = height


class _Control:
    def __init__(self) -> None:
        self.stopped = False

    def stop(self) -> None:
        self.stopped = True


class _FakeWgc:
    def __init__(self, **kwargs) -> None:
        self.kwargs = kwargs
        self.handlers = []
        self.control = _Control()
        self.stopped = False

    def event(self, fn):
        self.handlers.append(fn)
        return fn

    def start_free_threaded(self) -> None:
        image = np.zeros((3, 4, 4), dtype=np.uint8)
        image[:, :, 2] = 200
        self.handlers[0](_Frame(image, 4, 3), self.control)

    def stop(self) -> None:
        self.stopped = True


class _FakeCamera:
    def __init__(self, **kwargs) -> None:
        self.kwargs = kwargs
        self.released = False
        self.calls = 0

    def grab(self, region=None):
        self.calls += 1
        return np.full((5, 6, 3), 7, dtype=np.uint8)

    def release(self) -> None:
        self.released = True


def test_region_validation_and_clipping():
    assert normalize_region([]) is None
    assert normalize_region([0, 0, 10, 10]) == (0, 0, 10, 10)
    with pytest.raises(CaptureUnavailableError):
        normalize_region([0, 0, 0, 10])
    image = np.zeros((10, 10, 3), dtype=np.uint8)
    assert crop_region(image, (-5, -5, 5, 5)).shape == (5, 5, 3)
    with pytest.raises(CaptureError):
        crop_region(image, (20, 20, 30, 30))


def test_to_bgr_handles_bgra_and_gray():
    bgra = np.zeros((2, 3, 4), dtype=np.uint8)
    bgra[:, :, 0] = 1
    bgra[:, :, 1] = 2
    bgra[:, :, 2] = 3
    bgr = to_bgr(bgra)
    assert bgr.shape == (2, 3, 3)
    assert bgr[0, 0].tolist() == [1, 2, 3]
    gray = np.full((2, 2), 9, dtype=np.uint8)
    assert to_bgr(gray).shape == (2, 2, 3)


def test_wgc_adapter_receives_callback_frame():
    source = WindowsGraphicsCaptureSource(
        "Test Game", 120.0, capture_region=[0, 0, 3, 2], capture_factory=_FakeWgc
    )
    source.open()
    frame = source.read()
    assert frame is not None
    assert frame.source == "wgc"
    assert frame.image.shape == (2, 3, 3)
    assert source.info.width == 3 and source.info.height == 2
    assert source.info.validated_here is False
    source.close()


def test_wgc_timeout_is_an_error_not_a_fake_frame():
    class _NoFrame(_FakeWgc):
        def start_free_threaded(self) -> None:
            pass

    source = WindowsGraphicsCaptureSource("Test Game", 120.0, timeout_ms=10, capture_factory=_NoFrame)
    source.open()
    with pytest.raises(CaptureError, match="no frame"):
        source.read()
    source.close()


def test_dxgi_adapter_returns_bgr_and_releases():
    camera = _FakeCamera()
    source = DxgiDesktopDuplicationSource("", 120.0, capture_factory=lambda **_: camera)
    source.open()
    frame = source.read()
    assert frame is not None
    assert frame.source == "dxgi"
    assert frame.image.shape == (5, 6, 3)
    source.close()
    assert camera.released is True


def test_wgc_monitor_index_is_one_based_and_zero_is_rejected():
    with pytest.raises(CaptureUnavailableError, match="1-based"):
        WindowsGraphicsCaptureSource("", 120.0, monitor_index=0, capture_factory=_FakeWgc)
    source = WindowsGraphicsCaptureSource("", 120.0, monitor_index=2, capture_factory=_FakeWgc)
    source.open()
    assert source._capture.kwargs["monitor_index"] == 2
    source.close()


def test_wgc_primary_monitor_omits_invalid_zero_index():
    source = WindowsGraphicsCaptureSource("", 120.0, monitor_index=None, capture_factory=_FakeWgc)
    source.open()
    assert source._capture.kwargs["monitor_index"] is None
    source.close()


def test_wgc_callback_error_is_surfaced_not_swallowed():
    class _BadFrame:
        frame_buffer = np.zeros((3, 4, 2), dtype=np.uint8)
        width = 4
        height = 3

    class _Bad(_FakeWgc):
        def start_free_threaded(self) -> None:
            self.handlers[0](_BadFrame(), self.control)

    source = WindowsGraphicsCaptureSource("", 120.0, timeout_ms=10, capture_factory=_Bad)
    source.open()
    with pytest.raises(CaptureError, match="conversion failed"):
        source.read()
    source.close()


def test_monitor_enumeration_is_empty_off_windows():
    from aimlab.capture.windows_enum import list_monitors

    assert list_monitors() == []
