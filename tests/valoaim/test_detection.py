from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

from valoaim.capture.synthetic import SyntheticActor, SyntheticScenario, SyntheticSource, build_scenario
from valoaim.detection.backend import RawDetection
from valoaim.detection.engine import DetectionEngine
from valoaim.detection.model_registry import class_name_for, resolve_class_names, select_model
from valoaim.detection.onnx_backend import OnnxDetectionBackend
from valoaim.detection.synthetic_backend import SyntheticColorBackend
from valoaim.errors import InferenceError, ModelLoadError, ModelNotFoundError


def _frame(actors, width=1280, height=720):
    scenario = SyntheticScenario(name="test", actors=actors, width=width, height=height, fps=60.0)
    source = SyntheticSource(scenario, max_frames=1)
    source.open()
    frame = source.read()
    source.close()
    assert frame is not None
    return frame


def _engine(conf=0.5, **kwargs):
    return DetectionEngine(SyntheticColorBackend(confidence_threshold=conf), confidence_threshold=conf, **kwargs)


def test_missing_model_raises(tmp_path):
    with pytest.raises(ModelNotFoundError):
        select_model(None, [tmp_path])


def test_select_explicit_model(tmp_path):
    path = tmp_path / "best.onnx"
    path.write_bytes(b"not-a-real-model")
    candidate = select_model(path, [])
    assert candidate.kind == "onnx"
    assert candidate.path == path


def test_engine_requires_load():
    engine = _engine()
    frame = _frame([SyntheticActor("yoru", 200, 200)])
    with pytest.raises(ModelLoadError):
        engine.detect(frame)


def test_single_detection():
    engine = _engine()
    engine.load()
    frame = _frame([SyntheticActor("yoru", 300, 200)])
    detections = engine.detect(frame)
    assert len(detections) == 1
    detection = detections[0]
    assert detection.class_name == "yoru"
    assert detection.class_id == 7
    assert 0.5 <= detection.confidence <= 0.99
    assert detection.bbox.w > 20 and detection.bbox.h > 20
    assert detection.frame_id == frame.frame_id


def test_multiple_detections():
    engine = _engine()
    engine.load()
    frame = _frame([
        SyntheticActor("yoru", 200, 200),
        SyntheticActor("jett", 500, 200),
        SyntheticActor("reyna", 800, 200),
    ])
    detections = engine.detect(frame)
    assert {d.class_name for d in detections} == {"yoru", "jett", "reyna"}
    assert len(detections) == 3


def test_confidence_threshold_filters():
    engine = _engine(conf=0.95)
    engine.load()
    frame = _frame([SyntheticActor("yoru", 300, 200)])
    assert engine.detect(frame) == []


def test_class_filter():
    engine = _engine(class_filter=["jett"])
    engine.load()
    frame = _frame([SyntheticActor("yoru", 200, 200), SyntheticActor("jett", 500, 200)])
    detections = engine.detect(frame)
    assert [d.class_name for d in detections] == ["jett"]


def test_unknown_class_name_is_explicit():
    assert class_name_for(99, ["iso", "jett"]) == "unknown"
    assert class_name_for(-1, ["iso"]) == "unknown"
    assert class_name_for(1, ["iso", "jett"]) == "jett"


def test_resolution_change_counted():
    engine = _engine()
    engine.load()
    engine.detect(_frame([SyntheticActor("yoru", 100, 100)], width=640, height=360))
    engine.detect(_frame([SyntheticActor("yoru", 100, 100)], width=1280, height=720))
    assert engine.resolution_changes == 1


def test_invalid_onnx_raises(tmp_path):
    path = tmp_path / "bad.onnx"
    path.write_text("definitely not an onnx model")
    with pytest.raises(ModelLoadError):
        OnnxDetectionBackend(path).load()


def test_empty_image_raises():
    backend = SyntheticColorBackend()
    with pytest.raises(InferenceError):
        backend.infer(np.zeros((0, 0, 3), dtype=np.uint8))


@pytest.mark.integration
def test_real_onnx_model(real_onnx: Path, dataset_images: Path):
    backend = OnnxDetectionBackend(real_onnx, input_size=640, confidence_threshold=0.25)
    info = backend.load()
    assert info.backend == "onnxruntime"
    assert info.class_names == ("iso", "jett", "neon", "phoenix", "raze", "reyna", "waylay", "yoru")
    images = sorted(dataset_images.glob("*.jpg"))[:10]
    assert images, "the dataset fixture must contain images"
    detections = []
    image = None
    for image_path in images:
        image = cv2.imread(str(image_path))
        assert image is not None
        detections = backend.infer(image)
        if detections:
            break
    assert detections, "the real model should detect a character in at least one of the first 10 images"
    assert all(0.0 <= d.confidence <= 1.0 for d in detections)
    backend.close()
    with pytest.raises(InferenceError):
        backend.infer(image)


def test_eight_classes_without_names_are_not_labelled_as_agents(tmp_path):
    names = resolve_class_names(tmp_path / "model.onnx", "onnx", 8)
    assert names == [f"class_{i}" for i in range(8)]
    assert "yoru" not in names


def test_explicit_missing_model_does_not_fall_back_to_synthetic(tmp_path):
    from valoaim.detection.factory import build_engine
    from valoaim.errors import ModelNotFoundError
    from valoaim.settings import Settings

    settings = Settings(model_path=str(tmp_path / "missing.onnx"))
    with pytest.raises(ModelNotFoundError):
        build_engine(settings, models_dir=tmp_path, allow_synthetic_fallback=True)


def test_invalid_onnx_provider_is_rejected(tmp_path):
    path = tmp_path / "bad.onnx"
    path.write_text("not an onnx model")
    with pytest.raises(ValueError):
        OnnxDetectionBackend(path, provider_preference="cuda").load()


def test_directml_is_only_selected_when_installed():
    from valoaim.system import available_onnx_providers, select_onnx_providers

    providers = available_onnx_providers()
    selected = select_onnx_providers("auto")
    if "DmlExecutionProvider" in providers:
        assert selected[0] == "DmlExecutionProvider"
    else:
        assert "DmlExecutionProvider" not in selected
        assert selected[0] == "CPUExecutionProvider"
