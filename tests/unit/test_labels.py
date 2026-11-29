import json
from pathlib import Path

from aimlab.detection.labels import COCO_NAMES, read_names_file, resolve_class_names


def test_names_text_and_numbered(tmp_path: Path):
    p = tmp_path / "names.names"
    p.write_text("# comment\n0: person\n1: bicycle\n", encoding="utf-8")
    assert read_names_file(p) == ["person", "bicycle"]


def test_names_json_dict(tmp_path: Path):
    p = tmp_path / "names.json"
    p.write_text(json.dumps({"names": {"1": "b", "0": "a"}}), encoding="utf-8")
    assert read_names_file(p) == ["a", "b"]


def test_sidecar_is_used(tmp_path: Path):
    model = tmp_path / "model.onnx"
    model.write_bytes(b"not a model")
    model.with_suffix(".txt").write_text("cat\ndog\n", encoding="utf-8")
    assert resolve_class_names(model) == ["cat", "dog"]


def test_coco_fallback():
    assert resolve_class_names("/does/not/exist.onnx", [], 80) == COCO_NAMES


def test_python_dict_metadata_and_malformed_file(tmp_path: Path):
    good = tmp_path / "good.json"
    good.write_text("{0: 'person', 1: 'car'}", encoding="utf-8")
    assert read_names_file(good) == ["person", "car"]
    bad = tmp_path / "bad.json"
    bad.write_text("{not valid", encoding="utf-8")
    assert read_names_file(bad) == []
