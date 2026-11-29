"""Model discovery and class-name resolution.

No weights are shipped with ValoAim. The user places a model in ``models/`` (or
selects one in the advanced settings). The application never downloads weights.

The upstream Valorant model is an Ultralytics YOLO11s derivative with eight
classes: iso, jett, neon, phoenix, raze, reyna, waylay, yoru. If a model exposes a
different class count, names come from its metadata or a sidecar; otherwise the
classes are reported as ``class_<id>`` and the UI warns about it.
"""

from __future__ import annotations

import ast
import json
import logging
from dataclasses import dataclass
from pathlib import Path

from valoaim.errors import ModelNotFoundError

_log = logging.getLogger("valoaim.detection.models")

VALORANT_CLASSES: tuple[str, ...] = (
    "iso", "jett", "neon", "phoenix", "raze", "reyna", "waylay", "yoru",
)
SUPPORTED_SUFFIXES = (".onnx", ".pt")
_PREFERRED_NAMES = ("best.onnx", "best.pt", "model.onnx", "model.pt")


@dataclass(frozen=True, slots=True)
class ModelCandidate:
    path: Path
    kind: str  # "onnx" | "ultralytics"

    @property
    def name(self) -> str:
        return self.path.name


def model_kind(path: str | Path) -> str:
    suffix = Path(path).suffix.lower()
    if suffix == ".onnx":
        return "onnx"
    if suffix == ".pt":
        return "ultralytics"
    raise ModelNotFoundError(
        f"unsupported model extension {suffix!r}; use .onnx (recommended) or .pt"
    )


def discover_models(directories: list[str | Path]) -> list[ModelCandidate]:
    """Return candidate models, best first, from the given directories."""
    seen: set[Path] = set()
    found: list[ModelCandidate] = []
    for directory in directories:
        if not directory:
            continue
        root = Path(directory).expanduser()
        if not root.is_dir():
            continue
        for suffix in SUPPORTED_SUFFIXES:
            for path in sorted(root.glob(f"*{suffix}")):
                resolved = path.resolve()
                if resolved in seen or path.stat().st_size < 1024:
                    continue
                seen.add(resolved)
                found.append(ModelCandidate(path=resolved, kind=model_kind(path)))
    order = {name: i for i, name in enumerate(_PREFERRED_NAMES)}
    found.sort(key=lambda c: (order.get(c.name.lower(), len(order)), c.name.lower()))
    return found


def select_model(
    explicit_path: str | Path | None,
    directories: list[str | Path],
) -> ModelCandidate:
    if explicit_path:
        path = Path(explicit_path).expanduser()
        if not path.is_file():
            raise ModelNotFoundError(f"configured model does not exist: {path}")
        return ModelCandidate(path=path.resolve(), kind=model_kind(path))
    candidates = discover_models(directories)
    if not candidates:
        searched = ", ".join(str(Path(d)) for d in directories if d)
        raise ModelNotFoundError(
            "no detection model found. Put best.onnx or best.pt in models/ "
            f"(searched: {searched or 'none'})."
        )
    return candidates[0]


def _parse_names_payload(text: str) -> list[str]:
    data: object
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        data = ast.literal_eval(text)
    if isinstance(data, list):
        return [str(x) for x in data]
    if isinstance(data, dict):
        names = data.get("names", data)
        if isinstance(names, dict):
            return [str(names[k]) for k in sorted(names, key=lambda x: int(x))]
        if isinstance(names, list):
            return [str(x) for x in names]
    raise ValueError("no usable names list")


def read_sidecar_names(path: str | Path) -> list[str]:
    model = Path(path)
    for suffix in (".names", ".txt", ".json"):
        candidate = model.with_suffix(suffix)
        if not candidate.is_file():
            continue
        try:
            names = _parse_names_payload(candidate.read_text(encoding="utf-8"))
        except (OSError, ValueError, SyntaxError, json.JSONDecodeError):
            continue
        if names:
            return names
    return []


def read_onnx_names(path: str | Path) -> list[str]:
    try:
        import onnx  # type: ignore
    except ImportError:
        return []
    try:
        model = onnx.load(str(path), load_external_data=False)
    except Exception:
        return []
    for prop in model.metadata_props:
        if prop.key in ("names", "class_names"):
            try:
                return _parse_names_payload(prop.value)
            except (ValueError, SyntaxError, json.JSONDecodeError):
                continue
    return []


def read_pt_names(path: str | Path) -> list[str]:
    """Read names from an Ultralytics checkpoint without keeping the model."""
    try:
        from ultralytics import YOLO  # type: ignore
    except ImportError:
        return []
    try:
        model = YOLO(str(path))
        names = model.names
    except Exception:
        return []
    if isinstance(names, dict):
        return [str(names[k]) for k in sorted(names, key=lambda x: int(x))]
    if isinstance(names, (list, tuple)):
        return [str(x) for x in names]
    return []


def resolve_class_names(path: str | Path, kind: str, num_classes: int | None) -> list[str]:
    names = read_sidecar_names(path)
    if not names and kind == "onnx":
        names = read_onnx_names(path)
    if not names and kind == "ultralytics":
        names = read_pt_names(path)
    if not names and num_classes:
        # A class count alone is not evidence of identity. Never label an
        # arbitrary 8-class model as the eight Valorant duelists.
        names = [f"class_{i}" for i in range(num_classes)]
    return names


def class_name_for(class_id: int, names: list[str]) -> str:
    """Never invent an identity: unknown ids become ``unknown``."""
    if 0 <= class_id < len(names) and names[class_id]:
        return names[class_id]
    return "unknown"
