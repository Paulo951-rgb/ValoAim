from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("onnx")
pytest.importorskip("onnxruntime")

from onnx import TensorProto, helper  # noqa: E402

from aimlab.contracts import Frame  # noqa: E402
from aimlab.detection.yolo_onnx import YoloOnnxDetector  # noqa: E402
from aimlab.models import inspect_onnx_model  # noqa: E402


def _write_yolo_fixture(path: Path) -> None:
    values = np.zeros((1, 10, 6), dtype=np.float32)
    # One anchor at letterboxed (60, 210) with size 20x40 and class-0 score 0.9.
    values[0, 0] = [60.0, 210.0, 20.0, 40.0, 0.9, 0.1]
    output = helper.make_tensor_value_info("output0", TensorProto.FLOAT, [1, 10, 6])
    images = helper.make_tensor_value_info("images", TensorProto.FLOAT, [1, 3, 640, 640])
    const = helper.make_node(
        "Constant", [], ["output0"],
        value=helper.make_tensor("value", TensorProto.FLOAT, [1, 10, 6], values.flatten()),
    )
    graph = helper.make_graph([const], "fixture", [images], [output])
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 13)])
    path.write_bytes(model.SerializeToString())


def test_missing_and_bad_model_are_rejected(tmp_path: Path):
    missing = inspect_onnx_model(tmp_path / "missing.onnx")
    assert not missing.valid and "not found" in missing.error
    bad = tmp_path / "bad.onnx"
    bad.write_bytes(b"not an onnx graph")
    info = inspect_onnx_model(bad)
    assert not info.valid
    assert "invalid ONNX" in info.error


def test_inspect_and_run_yolo_fixture(tmp_path: Path):
    path = tmp_path / "fixture.onnx"
    _write_yolo_fixture(path)
    info = inspect_onnx_model(path)
    assert info.valid, info.error
    assert info.input_shapes == [[1, 3, 640, 640]]
    assert info.output_shapes == [[1, 10, 6]]
    assert "CPUExecutionProvider" in info.providers or info.providers

    detector = YoloOnnxDetector(str(path), 640, 0.35, 0.5, ["person", "other"], [0])
    detector.open()
    try:
        frame = Frame(t_capture=0.0, image=np.zeros((720, 1280, 3), dtype=np.uint8))
        dets = detector.detect(frame)
    finally:
        detector.close()
    assert len(dets) == 1
    d = dets[0]
    assert d.conf == pytest.approx(0.9, abs=1e-6)
    assert (d.x, d.y, d.w, d.h) == pytest.approx((100.0, 100.0, 40.0, 80.0), abs=1e-5)


def test_detect_before_open_raises(tmp_path: Path):
    detector = YoloOnnxDetector(str(tmp_path / "x.onnx"), 640, 0.35, 0.5, ["person"], [0])
    with pytest.raises(Exception, match="before open"):
        detector.detect(Frame(t_capture=0.0, image=np.zeros((10, 10, 3), dtype=np.uint8)))
