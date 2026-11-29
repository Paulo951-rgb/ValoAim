"""Dataset manifest and YOLO export utilities.

AimLab does not ship a labelled dataset. This module validates a user-supplied
annotation file, copies the referenced images, and writes deterministic
train/val/test splits plus YOLO labels and a separate head-position file. It never
fabricates labels or fills missing annotations.
"""

from __future__ import annotations

import hashlib
import json
import random
import shutil
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from aimlab.errors import ConfigError


@dataclass(frozen=True, slots=True)
class DatasetBox:
    x: float
    y: float
    w: float
    h: float
    class_name: str = "person"
    team: str = ""
    is_enemy: bool | None = None
    head_x: float | None = None
    head_y: float | None = None
    head_conf: float = 0.0
    visible: bool = True

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "DatasetBox":
        if not isinstance(raw, dict):
            raise ConfigError("dataset box must be an object")
        try:
            box = cls(
                x=float(raw["x"]), y=float(raw["y"]),
                w=float(raw["w"]), h=float(raw["h"]),
                class_name=str(raw.get("class_name", "person")),
                team=str(raw.get("team", "")),
                is_enemy=None if raw.get("is_enemy") is None else bool(raw["is_enemy"]),
                head_x=None if raw.get("head_x") is None else float(raw["head_x"]),
                head_y=None if raw.get("head_y") is None else float(raw["head_y"]),
                head_conf=float(raw.get("head_conf", 0.0)),
                visible=bool(raw.get("visible", True)),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ConfigError(f"invalid dataset box: {exc}") from exc
        if box.w <= 0 or box.h <= 0:
            raise ConfigError("dataset box width and height must be positive")
        if not (0.0 <= box.head_conf <= 1.0):
            raise ConfigError("dataset head_conf must be in [0, 1]")
        if (box.head_x is None) != (box.head_y is None):
            raise ConfigError("dataset head_x and head_y must both be set or both None")
        return box

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class DatasetImage:
    image: str
    width: int
    height: int
    split: str = ""
    boxes: tuple[DatasetBox, ...] = field(default_factory=tuple)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "DatasetImage":
        if not isinstance(raw, dict):
            raise ConfigError("dataset image must be an object")
        try:
            width, height = int(raw["width"]), int(raw["height"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ConfigError(f"dataset image width/height invalid: {exc}") from exc
        if width <= 0 or height <= 0:
            raise ConfigError("dataset image width/height must be positive")
        boxes = raw.get("boxes", [])
        if not isinstance(boxes, list):
            raise ConfigError("dataset image boxes must be a list")
        split = str(raw.get("split", ""))
        if split and split not in ("train", "val", "test"):
            raise ConfigError("split must be train, val, test or empty")
        return cls(
            image=str(raw.get("image", "")),
            width=width,
            height=height,
            split=split,
            boxes=tuple(DatasetBox.from_dict(b) for b in boxes),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "image": self.image,
            "width": self.width,
            "height": self.height,
            "split": self.split,
            "boxes": [b.to_dict() for b in self.boxes],
        }


def load_annotations(path: str | Path) -> list[DatasetImage]:
    p = Path(path)
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigError(f"cannot read annotations {p}: {exc}") from exc
    items = raw.get("images") if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        raise ConfigError("annotation root must be a list or an object with 'images'")
    images = [DatasetImage.from_dict(item) for item in items]
    names = [img.image for img in images]
    if len(names) != len(set(names)):
        raise ConfigError("annotation file contains duplicate image names")
    return images


def validate_annotations(images: list[DatasetImage], image_root: str | Path) -> dict[str, Any]:
    root = Path(image_root)
    errors: list[str] = []
    classes: set[str] = set()
    for item in images:
        if not item.image:
            errors.append("empty image name")
            continue
        path = root / item.image
        if not path.is_file():
            errors.append(f"missing image: {item.image}")
        for box in item.boxes:
            classes.add(box.class_name)
            if box.x < 0 or box.y < 0 or box.x + box.w > item.width + 1e-6 or box.y + box.h > item.height + 1e-6:
                errors.append(f"{item.image}: box outside {item.width}x{item.height}")
            if box.head_x is not None and not (0 <= box.head_x <= item.width and 0 <= box.head_y <= item.height):
                errors.append(f"{item.image}: head outside image")
    split_names: dict[str, set[str]] = {"train": set(), "val": set(), "test": set()}
    for item in images:
        if item.split:
            split_names[item.split].add(item.image)
    for a, b in (("train", "val"), ("train", "test"), ("val", "test")):
        overlap = split_names[a] & split_names[b]
        if overlap:
            errors.append(f"split leakage {a}/{b}: {sorted(overlap)[:5]}")
    return {
        "ok": not errors,
        "errors": errors,
        "n_images": len(images),
        "n_boxes": sum(len(item.boxes) for item in images),
        "classes": sorted(classes),
        "splits": {k: len(v) for k, v in split_names.items()},
    }


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def export_yolo(
    annotations: str | Path,
    image_root: str | Path,
    out_dir: str | Path,
    *,
    train: float = 0.7,
    val: float = 0.15,
    test: float = 0.15,
    seed: int = 0,
) -> dict[str, Any]:
    """Copy images and write deterministic YOLO labels, head labels and a manifest.

    Existing explicit splits are preserved. Images without a split are shuffled with
    ``seed`` and assigned to train/val/test. Nothing is overwritten silently: the
    output directory must not already contain a dataset manifest.
    """
    if abs((train + val + test) - 1.0) > 1e-6:
        raise ConfigError("train+val+test must equal 1.0")
    images = load_annotations(annotations)
    root = Path(image_root)
    report = validate_annotations(images, root)
    if not report["ok"]:
        raise ConfigError("invalid annotations: " + "; ".join(report["errors"][:10]))
    out = Path(out_dir)
    manifest_path = out / "manifest.json"
    if manifest_path.exists():
        raise ConfigError(f"{manifest_path} already exists; choose a new output directory")
    unassigned = [img for img in images if not img.split]
    rng = random.Random(seed)
    rng.shuffle(unassigned)
    n = len(unassigned)
    n_train = int(n * train)
    n_val = int(n * val)
    assigned = {img.image: img.split for img in images if img.split}
    for i, img in enumerate(unassigned):
        assigned[img.image] = "train" if i < n_train else ("val" if i < n_train + n_val else "test")
    classes = sorted({box.class_name for img in images for box in img.boxes})
    class_ids = {name: i for i, name in enumerate(classes)}
    for split in ("train", "val", "test"):
        (out / "images" / split).mkdir(parents=True, exist_ok=True)
        (out / "labels" / split).mkdir(parents=True, exist_ok=True)
        (out / "heads" / split).mkdir(parents=True, exist_ok=True)
    for item in images:
        split = assigned[item.image]
        rel = Path(item.image)
        src = root / rel
        dst = out / "images" / split / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        label_lines = []
        head_rows = []
        for box in item.boxes:
            cx = (box.x + box.w / 2.0) / item.width
            cy = (box.y + box.h / 2.0) / item.height
            label_lines.append(
                f"{class_ids[box.class_name]} {cx:.6f} {cy:.6f} "
                f"{box.w / item.width:.6f} {box.h / item.height:.6f}"
            )
            if box.head_x is not None:
                head_rows.append({
                    "head_x": box.head_x, "head_y": box.head_y,
                    "head_conf": box.head_conf, "class_name": box.class_name,
                    "is_enemy": box.is_enemy, "team": box.team, "visible": box.visible,
                })
        label_path = out / "labels" / split / rel.with_suffix(".txt")
        head_path = out / "heads" / split / rel.with_suffix(".json")
        label_path.parent.mkdir(parents=True, exist_ok=True)
        head_path.parent.mkdir(parents=True, exist_ok=True)
        label_path.write_text("\n".join(label_lines) + "\n", encoding="utf-8")
        head_path.write_text(json.dumps(head_rows, indent=2), encoding="utf-8")
    (out / "classes.txt").write_text("\n".join(classes) + "\n", encoding="utf-8")
    (out / "dataset.yaml").write_text(
        "path: .\ntrain: images/train\nval: images/val\ntest: images/test\n"
        f"names: {json.dumps(classes)}\n",
        encoding="utf-8",
    )
    manifest = {
        "seed": seed,
        "train": train, "val": val, "test": test,
        "classes": classes,
        "images": len(images),
        "boxes": report["n_boxes"],
        "splits": {s: sum(1 for v in assigned.values() if v == s) for s in ("train", "val", "test")},
        "annotation_sha256": _sha256(Path(annotations)),
        "head_labels": "heads/<split>/<image>.json",
        "source_images": str(root.resolve()),
    }
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
