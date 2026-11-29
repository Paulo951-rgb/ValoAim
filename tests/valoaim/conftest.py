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
    path = model_dir / "best.onnx"
    if not path.is_file():
        pytest.skip("models/best.onnx not present; real-model test skipped")
    return path


@pytest.fixture()
def dataset_images() -> Path:
    path = Path("/tmp/vcd/dataset/valorant-char-detection.v2i.yolov11/valid/images")
    if not path.is_dir():
        pytest.skip("external validation dataset not present")
    return path
