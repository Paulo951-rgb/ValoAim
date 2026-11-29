from __future__ import annotations

import sys

import cv2
import numpy as np
import pytest

from valoaim.capture.base import LatestSlot
from valoaim.capture.factory import build_source, resolve_source_kind
from valoaim.capture.screen import ScreenSource
from valoaim.capture.synthetic import SyntheticSource, build_scenario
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


def test_screen_source_closed_window_raises(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    source = ScreenSource()
    source._closed = True
    with pytest.raises(CaptureError, match="closed"):
        source.read()


def test_factory_auto_uses_synthetic_on_linux():
    settings = Settings(capture_source="auto", video_path="", game_endpoint="")
    if sys.platform != "win32":
        assert resolve_source_kind(settings) == "synthetic"
    source = build_source(settings, scenario="static", max_frames=1)
    assert isinstance(source, SyntheticSource)


def test_factory_requires_video_path():
    settings = Settings(capture_source="video", video_path="", game_endpoint="")
    with pytest.raises(CaptureError):
        build_source(settings)
