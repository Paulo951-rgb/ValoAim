from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))


@pytest.fixture()
def model_dir() -> Path:
    return ROOT / "models"


@pytest.fixture()
def real_onnx(model_dir: Path) -> Path:
    import os

    env = os.environ.get("VALOAIM_TEST_MODEL")
    path = Path(env) if env else model_dir / "best.onnx"
    if not path.is_file():
        pytest.skip("real ONNX model not present; set VALOAIM_TEST_MODEL or add models/best.onnx")
    return path


@pytest.fixture()
def dataset_images() -> Path:
    import os

    env = os.environ.get("VALOAIM_TEST_DATASET")
    candidates = []
    if env:
        candidates.append(Path(env))
    candidates.extend([
        Path("/tmp/vcd_data/dataset/valorant-char-detection.v3i.yolov11/test/images"),
        Path("/tmp/vcd/dataset/valorant-char-detection.v2i.yolov11/valid/images"),
    ])
    for path in candidates:
        if path.is_dir():
            return path
    pytest.skip("external validation dataset not present; set VALOAIM_TEST_DATASET")
