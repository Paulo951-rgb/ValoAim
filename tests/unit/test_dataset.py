from __future__ import annotations

import json

import cv2
import numpy as np
import pytest

from aimlab.dataset import export_yolo, load_annotations, validate_annotations
from aimlab.errors import ConfigError


def _dataset(tmp_path):
    root = tmp_path / "images"
    root.mkdir()
    cv2.imwrite(str(root / "a.png"), np.zeros((100, 200, 3), dtype=np.uint8))
    cv2.imwrite(str(root / "b.png"), np.zeros((100, 200, 3), dtype=np.uint8))
    data = {"images": [
        {"image": "a.png", "width": 200, "height": 100, "boxes": [
            {"x": 10, "y": 20, "w": 40, "h": 60, "class_name": "enemy",
             "is_enemy": True, "head_x": 30, "head_y": 30, "head_conf": 0.9},
        ]},
        {"image": "b.png", "width": 200, "height": 100, "boxes": [
            {"x": 50, "y": 10, "w": 30, "h": 50, "class_name": "ally", "is_enemy": False},
        ]},
    ]}
    path = tmp_path / "labels.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return root, path


def test_validate_and_export_yolo(tmp_path):
    root, labels = _dataset(tmp_path)
    images = load_annotations(labels)
    report = validate_annotations(images, root)
    assert report["ok"] and report["n_boxes"] == 2
    manifest = export_yolo(labels, root, tmp_path / "out", train=0.5, val=0.5, test=0.0, seed=1)
    assert manifest["classes"] == ["ally", "enemy"]
    assert manifest["images"] == 2
    assert (tmp_path / "out" / "manifest.json").is_file()
    assert (tmp_path / "out" / "dataset.yaml").is_file()
    label_files = list((tmp_path / "out" / "labels").rglob("*.txt"))
    assert len(label_files) == 2
    line = label_files[0].read_text().strip().split()
    assert len(line) == 5 and 0.0 <= float(line[1]) <= 1.0


def test_export_refuses_existing_manifest(tmp_path):
    root, labels = _dataset(tmp_path)
    out = tmp_path / "out"
    export_yolo(labels, root, out, train=0.5, val=0.5, test=0.0)
    with pytest.raises(ConfigError, match="already exists"):
        export_yolo(labels, root, out, train=0.5, val=0.5, test=0.0)


def test_duplicate_image_names_are_rejected(tmp_path):
    root, labels = _dataset(tmp_path)
    data = json.loads(labels.read_text())
    data["images"][0]["split"] = "train"
    data["images"][1]["split"] = "train"
    labels.write_text(json.dumps(data))
    # Duplicate assignment is not leakage, but a second entry for the same image is
    # rejected earlier. Validate that duplicate image names are refused.
    with pytest.raises(ConfigError, match="duplicate"):
        data["images"].append(data["images"][0])
        labels.write_text(json.dumps(data))
        load_annotations(labels)


def test_box_outside_image_is_rejected(tmp_path):
    root, labels = _dataset(tmp_path)
    data = json.loads(labels.read_text())
    data["images"][0]["boxes"][0]["x"] = 190
    labels.write_text(json.dumps(data))
    report = validate_annotations(load_annotations(labels), root)
    assert report["ok"] is False
    assert any("outside" in e for e in report["errors"])
