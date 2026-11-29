"""Class-name metadata for generic ONNX detectors.

No model is downloaded by AimLab. Names come from, in priority order:
1. an explicit config list;
2. a sidecar ``<model>.names`` / ``<model>.txt`` / ``<model>.json``;
3. ONNX metadata properties (``names`` or ``class_names``);
4. the COCO-80 order used by Ultralytics YOLO exports when the model has 80 classes.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path

COCO_NAMES = [
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck",
    "boat", "traffic light", "fire hydrant", "stop sign", "parking meter", "bench",
    "bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra",
    "giraffe", "backpack", "umbrella", "handbag", "tie", "suitcase", "frisbee",
    "skis", "snowboard", "sports ball", "kite", "baseball bat", "baseball glove",
    "skateboard", "surfboard", "tennis racket", "bottle", "wine glass", "cup",
    "fork", "knife", "spoon", "bowl", "banana", "apple", "sandwich", "orange",
    "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch",
    "potted plant", "bed", "dining table", "toilet", "tv", "laptop", "mouse",
    "remote", "keyboard", "cell phone", "microwave", "oven", "toaster", "sink",
    "refrigerator", "book", "clock", "vase", "scissors", "teddy bear", "hair drier",
    "toothbrush",
]

VOC_NAMES = [
    "aeroplane", "bicycle", "bird", "boat", "bottle", "bus", "car", "cat", "chair",
    "cow", "diningtable", "dog", "horse", "motorbike", "person", "pottedplant",
    "sheep", "sofa", "train", "tvmonitor",
]


def _parse_names_text(text: str) -> list[str]:
    names: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if ":" in line:
            key, value = line.split(":", 1)
            if key.strip().isdigit():
                line = value.strip()
        names.append(line)
    return names


def _parse_names_json(text: str) -> list[str]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        try:
            data = ast.literal_eval(text)
        except (ValueError, SyntaxError) as exc:
            raise ValueError("metadata is neither JSON nor a Python literal") from exc
    if isinstance(data, list):
        return [str(x) for x in data]
    if isinstance(data, dict):
        names = data.get("names", data)
        if isinstance(names, dict):
            return [str(names[k]) for k in sorted(names, key=lambda x: int(x))]
        if isinstance(names, list):
            return [str(x) for x in names]
    raise ValueError("JSON metadata has no usable names list")


def read_names_file(path: str | Path) -> list[str]:
    """Read a specific .names/.txt/.json class-name file."""
    p = Path(path)
    if not p.is_file():
        return []
    try:
        text = p.read_text(encoding="utf-8")
        return _parse_names_json(text) if p.suffix.lower() == ".json" else _parse_names_text(text)
    except (OSError, ValueError, json.JSONDecodeError):
        return []


def read_sidecar_names(model_path: str | Path) -> list[str]:
    """Read class names from a sibling sidecar, or return ``[]``."""
    p = Path(model_path)
    for suffix in (".names", ".txt", ".json"):
        candidate = p.with_suffix(suffix)
        if not candidate.is_file():
            continue
        try:
            text = candidate.read_text(encoding="utf-8")
            names = _parse_names_json(text) if suffix == ".json" else _parse_names_text(text)
        except (OSError, ValueError, json.JSONDecodeError):
            continue
        if names:
            return names
    return []


def read_onnx_metadata_names(model_path: str | Path) -> list[str]:
    """Read Ultralytics-style ``names`` metadata from an ONNX graph, or ``[]``."""
    try:
        import onnx  # type: ignore
    except ImportError:
        return []
    try:
        model = onnx.load(str(model_path), load_external_data=False)
    except Exception:
        return []
    for prop in model.metadata_props:
        if prop.key not in ("names", "class_names"):
            continue
        try:
            return _parse_names_json(prop.value)
        except (ValueError, json.JSONDecodeError):
            continue
    return []


def resolve_class_names(model_path: str | Path, explicit: list[str] | None = None,
                        num_classes: int | None = None) -> list[str]:
    """Resolve names using explicit values, sidecars, ONNX metadata, then COCO."""
    if explicit:
        return list(explicit)
    names = read_sidecar_names(model_path)
    if names:
        return names
    names = read_onnx_metadata_names(model_path)
    if names:
        return names
    if num_classes == 80:
        return list(COCO_NAMES)
    if num_classes == 20:
        return list(VOC_NAMES)
    return []
