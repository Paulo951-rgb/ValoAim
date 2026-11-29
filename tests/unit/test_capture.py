import cv2
import numpy as np
import pytest

from aimlab.capture.replay import ReplaySource
from aimlab.capture.synthetic import SyntheticSource
from aimlab.capture.windows import DxgiDesktopDuplicationSource, WindowsGraphicsCaptureSource
from aimlab.errors import CaptureUnavailableError, NotValidatedOnTargetError
from aimlab.sim.scenarios import build_scenario


def test_synthetic_source_sequence_and_budget():
    sc = build_scenario("static")
    src = SyntheticSource(sc.scene, fps=120, max_frames=5, on_frame=sc.on_frame)
    src.open()
    frames = [src.read() for _ in range(6)]
    assert all(f is not None for f in frames[:5])
    assert frames[5] is None
    assert [f.seq for f in frames[:5]] == [0, 1, 2, 3, 4]
    assert frames[0].image.shape == (720, 1280, 3)
    assert all(f.dt == pytest.approx(1.0 / 120.0) for f in frames[:5])


def test_synthetic_resolution_change():
    sc = build_scenario("resolution_change")
    src = SyntheticSource(sc.scene, fps=120, max_frames=230, on_frame=sc.on_frame)
    src.open()
    widths = {}
    for _ in range(230):
        f = src.read()
        widths[f.seq] = f.width
    assert widths[0] == 1280
    assert widths[150] == 960
    assert widths[210] == 1600


def test_replay_from_image_folder(tmp_path):
    for i in range(3):
        img = np.full((100, 200, 3), i * 10, dtype=np.uint8)
        cv2.imwrite(str(tmp_path / f"{i:03d}.png"), img)
    src = ReplaySource(str(tmp_path), loop=False)
    src.open()
    frames = [src.read() for _ in range(4)]
    assert [f is not None for f in frames] == [True, True, True, False]
    assert frames[0].image.shape == (100, 200, 3)
    assert [f.seq for f in frames[:3]] == [0, 1, 2]
    assert frames[0].dt == pytest.approx(1.0 / 60.0)


def test_replay_from_video_increments_seq_and_sets_dt(tmp_path):
    path = tmp_path / "clip.avi"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 30.0, (64, 48))
    assert writer.isOpened()
    for i in range(3):
        writer.write(np.full((48, 64, 3), i * 50, dtype=np.uint8))
    writer.release()
    src = ReplaySource(str(path), loop=False)
    src.open()
    frames = [src.read() for _ in range(4)]
    assert [f is not None for f in frames] == [True, True, True, False]
    assert [f.seq for f in frames[:3]] == [0, 1, 2]
    assert all(f.dt == pytest.approx(1.0 / 30.0) for f in frames[:3])


def test_replay_missing_path_raises(tmp_path):
    with pytest.raises(CaptureUnavailableError):
        ReplaySource(str(tmp_path / "nope")).open()


def test_windows_backends_are_explicitly_unvalidated():
    with pytest.raises(NotValidatedOnTargetError):
        WindowsGraphicsCaptureSource().open()
    with pytest.raises(NotValidatedOnTargetError):
        DxgiDesktopDuplicationSource().open()
