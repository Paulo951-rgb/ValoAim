from __future__ import annotations

import sys

import cv2
import numpy as np
import pytest

from valoaim.capture.base import LatestSlot
from valoaim.capture.factory import (
    build_source,
    resolve_source_kind,
    validate_capture_selection,
)
from valoaim.capture.screen import ScreenSource, _crop, _to_bgr, _WgcCapture
from valoaim.capture.synthetic import SyntheticSource, build_scenario
from valoaim.capture.targets import ScreenInfo, WindowInfo, list_screens, list_windows
from valoaim.capture.video import VideoSource
from valoaim.contracts import Frame
from valoaim.errors import CaptureError, CaptureUnavailableError
from valoaim.settings import Settings


def frame(frame_id: int) -> Frame:
    return Frame(frame_id=frame_id, t_capture=0.0, image=np.zeros((8, 8, 3), dtype=np.uint8))


def test_latest_slot_keeps_newest_and_counts_drops():
    slot = LatestSlot()
    slot.put(frame(1))
    slot.put(frame(2))
    slot.put(frame(3))
    assert slot.dropped == 2
    assert slot.put_count == 3
    got = slot.get(timeout_s=0.0)
    assert got is not None and got.frame_id == 3
    assert slot.get(timeout_s=0.0) is None


def test_latest_slot_close_wakes_consumer():
    slot = LatestSlot()
    slot.close()
    assert slot.closed
    assert slot.get(timeout_s=0.01) is None
    slot.put(frame(1))
    assert slot.get(timeout_s=0.0) is None


@pytest.mark.parametrize("name", ["demo", "static", "crossing", "occlusion", "disappear", "false_positive"])
def test_synthetic_scenarios_produce_frames(name):
    source = SyntheticSource(build_scenario(name), max_frames=5)
    info = source.open()
    assert info.kind == "synthetic"
    assert info.width > 0 and info.height > 0
    frames = []
    while (item := source.read()) is not None:
        frames.append(item)
    source.close()
    assert len(frames) == 5
    assert all(item.image.shape == (720, 1280, 3) for item in frames)
    assert [item.frame_id for item in frames] == [0, 1, 2, 3, 4]


def test_video_source_single_image(tmp_path):
    path = tmp_path / "one.png"
    cv2.imwrite(str(path), np.zeros((30, 40, 3), dtype=np.uint8))
    source = VideoSource(path)
    info = source.open()
    assert info.kind == "video"
    assert (info.width, info.height) == (40, 30)
    assert source.read() is not None
    assert source.read() is None
    source.close()


def test_video_source_directory(tmp_path):
    for index in range(2):
        cv2.imwrite(str(tmp_path / f"{index}.png"), np.full((10, 12, 3), index, dtype=np.uint8))
    source = VideoSource(tmp_path)
    source.open()
    assert source.read() is not None
    assert source.read() is not None
    assert source.read() is None
    source.close()


def test_video_source_missing_path(tmp_path):
    with pytest.raises(CaptureError):
        VideoSource(tmp_path / "missing.mp4").open()


def test_screen_source_is_unavailable_off_windows():
    if sys.platform == "win32":
        pytest.skip("Windows host")
    with pytest.raises(CaptureUnavailableError):
        ScreenSource()


def test_screen_source_rejects_unknown_backend_on_windows(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    with pytest.raises(CaptureError):
        ScreenSource(backend="vulkan")


def test_wgc_closed_flag_raises_capture_error():
    capture = _WgcCapture(window_title="Chrome")
    capture._closed = True
    with pytest.raises(CaptureError, match="closed"):
        capture.read()


def test_factory_auto_uses_synthetic_on_linux():
    settings = Settings(capture_source="auto")
    if sys.platform != "win32":
        assert resolve_source_kind(settings) == "synthetic"
    source = build_source(settings, scenario="static", max_frames=1)
    assert isinstance(source, SyntheticSource)


def test_factory_requires_video_path():
    settings = Settings(capture_source="video", video_path="")
    with pytest.raises(CaptureError):
        build_source(settings)


def test_factory_screen_is_unavailable_off_windows():
    if sys.platform == "win32":
        pytest.skip("Windows host")
    settings = Settings(capture_source="screen")
    with pytest.raises(CaptureUnavailableError):
        build_source(settings)


def test_validate_selection_synthetic_and_video(tmp_path):
    ok, detail = validate_capture_selection(Settings(capture_source="synthetic"))
    assert ok and "synthétique" in detail
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"not-a-video")
    ok, detail = validate_capture_selection(
        Settings(capture_source="video", video_path=str(video))
    )
    assert ok and str(video) in detail


def test_validate_selection_screen_off_windows():
    if sys.platform == "win32":
        pytest.skip("Windows host")
    ok, detail = validate_capture_selection(Settings(capture_source="screen"))
    assert not ok
    assert "Windows" in detail


def test_validate_selection_screen_missing_monitor(monkeypatch):
    import valoaim.capture.factory as factory

    monkeypatch.setattr(factory.sys, "platform", "win32")
    monkeypatch.setattr(factory, "list_screens", lambda: [ScreenInfo(1, 0, 0, 1920, 1080, True)])
    ok, detail = validate_capture_selection(
        Settings(capture_source="screen", monitor_index=2)
    )
    assert not ok
    assert "absent" in detail


def test_validate_selection_closed_window(monkeypatch):
    import valoaim.capture.factory as factory

    monkeypatch.setattr(factory.sys, "platform", "win32")
    monkeypatch.setattr(factory, "window_alive", lambda handle: False)
    ok, detail = validate_capture_selection(
        Settings(capture_source="window", window_handle=123)
    )
    assert not ok
    assert "fermée" in detail


def test_validate_selection_minimized_window(monkeypatch):
    import valoaim.capture.factory as factory

    window = WindowInfo(123, "Chrome", 42, "chrome.exe", 0, 0, 800, 600, minimized=True)
    monkeypatch.setattr(factory.sys, "platform", "win32")
    monkeypatch.setattr(factory, "window_alive", lambda handle: True)
    monkeypatch.setattr(factory, "find_window", lambda handle, title: window)
    ok, detail = validate_capture_selection(
        Settings(capture_source="window", window_handle=123)
    )
    assert ok
    assert "réduite" in detail


def test_target_labels_include_dimensions_and_process():
    screen = ScreenInfo(1, 0, 0, 2560, 1440, True)
    window = WindowInfo(9, "Spotify", 42, "spotify.exe", 0, 0, 1280, 720, minimized=True)
    assert "2560×1440" in screen.label
    assert "principal" in screen.label
    assert "spotify.exe" in window.label
    assert "réduite" in window.label


def test_enumeration_is_empty_off_windows():
    if sys.platform == "win32":
        pytest.skip("Windows host")
    assert list_screens() == []
    assert list_windows() == []


def test_to_bgr_handles_channels():
    rgba = np.zeros((4, 5, 4), dtype=np.uint8)
    assert _to_bgr(rgba).shape == (4, 5, 3)
    gray = np.zeros((4, 5), dtype=np.uint8)
    assert _to_bgr(gray).shape == (4, 5)
    with pytest.raises(CaptureError):
        _to_bgr(np.zeros((4, 5, 2), dtype=np.uint8))


def test_crop_rejects_non_overlapping_region():
    image = np.zeros((10, 10, 3), dtype=np.uint8)
    with pytest.raises(CaptureError):
        _crop(image, (20, 20, 30, 30))
    assert _crop(image, (2, 2, 5, 5)).shape == (3, 3, 3)
