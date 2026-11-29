"""Model discovery and inspection.

AimLab never downloads models. The user supplies an ONNX file; this module checks
that it exists, is a structurally valid ONNX graph, exposes a plausible image input
and reports the inference providers that ONNX Runtime actually offers.

Inspection does not prove detection accuracy or licence compatibility. Those remain
explicit user responsibilities and are shown as such in the GUI.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path

from aimlab.detection.labels import read_onnx_metadata_names, resolve_class_names
from aimlab.errors import DetectionError
from aimlab.system import available_inference_providers, select_providers


@dataclass(frozen=True, slots=True)
class ModelInfo:
    path: str
    exists: bool
    size_bytes: int
    valid: bool
    error: str = ""
    input_names: list[str] = field(default_factory=list)
    input_shapes: list[list[int | None]] = field(default_factory=list)
    output_names: list[str] = field(default_factory=list)
    output_shapes: list[list[int | None]] = field(default_factory=list)
    opset: int | None = None
    providers: list[str] = field(default_factory=list)
    family: str = ""
    class_names: list[str] = field(default_factory=list)
    metadata: dict[str, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def discover_models(directory: str | Path) -> list[Path]:
    """Return sorted ``.onnx`` files in ``directory`` (empty if it does not exist)."""
    root = Path(directory)
    if not root.is_dir():
        return []
    return sorted(p for p in root.iterdir() if p.is_file() and p.suffix.lower() == ".onnx")


def _shape_list(value_info) -> list[int | None]:
    shape = value_info.type.tensor_type.shape
    dims: list[int | None] = []
    for d in shape.dim:
        dims.append(int(d.dim_value) if d.dim_value > 0 else None)
    return dims


def inspect_onnx_model(path: str | Path) -> ModelInfo:
    """Inspect an ONNX file without running inference.

    Returns a ``ModelInfo`` with ``valid=False`` and a human-readable ``error`` for
    missing files or malformed graphs. Never raises for a bad user file.
    """
    p = Path(path)
    providers = select_providers() or available_inference_providers()
    warnings: list[str] = []
    if not p.exists():
        return ModelInfo(str(p), False, 0, False, f"model file not found: {p}", providers=providers)
    if not p.is_file():
        return ModelInfo(str(p), True, 0, False, f"not a regular file: {p}", providers=providers)
    size = p.stat().st_size
    if size == 0:
        return ModelInfo(str(p), True, 0, False, "model file is empty", providers=providers)
    if p.suffix.lower() != ".onnx":
        warnings.append("file extension is not .onnx; ONNX Runtime may still load it")

    try:
        import onnx  # type: ignore
    except ImportError:
        return ModelInfo(
            str(p), True, size, False,
            "onnx package is not installed; cannot inspect model structure",
            providers=providers, warnings=warnings,
        )

    try:
        model = onnx.load(str(p))
        onnx.checker.check_model(model)
    except Exception as exc:  # noqa: BLE001 - user file, report exact failure
        return ModelInfo(str(p), True, size, False, f"invalid ONNX model: {exc}",
                         providers=providers, warnings=warnings)

    inputs = [_shape_list(i) for i in model.graph.input]
    outputs = [_shape_list(o) for o in model.graph.output]
    input_names = [i.name for i in model.graph.input]
    output_names = [o.name for o in model.graph.output]
    opset = None
    if model.opset_import:
        opset = int(model.opset_import[0].version)

    if not inputs:
        warnings.append("model has no inputs")
    elif len(inputs[0]) != 4:
        warnings.append("first input is not rank-4 NCHW; YOLO preprocessing expects NCHW")
    else:
        if inputs[0][1] not in (3, None):
            warnings.append(f"first input has {inputs[0][1]} channels, expected 3")
        if inputs[0][2] is None or inputs[0][3] is None:
            warnings.append("spatial input dimensions are dynamic; input_size is used at runtime")
    if not outputs:
        warnings.append("model has no outputs")

    valid = bool(inputs and outputs)
    error = "" if valid else "model has no input or no output"
    family = ""
    if outputs:
        out = outputs[0]
        if len(out) == 4:
            family = "yolov2"
        elif len(out) == 3:
            family = "yolov8"
            dims = [d for d in out[1:3] if isinstance(d, int)]
            channels = min(dims) if len(dims) == 2 else (dims[0] if dims else None)
            if channels == 85:
                family = "yolov5"
            elif channels is not None and channels < 100 and (channels - 5) % 3 == 0:
                family = "yolov8-pose"
    metadata = {prop.key: prop.value for prop in model.metadata_props}
    n_classes = None
    if outputs:
        out = outputs[0]
        if len(out) == 4 and len(out) > 1 and isinstance(out[1], int):
            n_classes = out[1] // 5 - 5
        elif len(out) == 3:
            dims = [d for d in out[1:3] if isinstance(d, int)]
            if dims:
                channels = min(dims) if len(dims) == 2 else dims[0]
                if family == "yolov8-pose":
                    n_classes = 1
                else:
                    n_classes = channels - (5 if family == "yolov5" else 4)
    class_names = read_onnx_metadata_names(p) or resolve_class_names(p, [], n_classes)
    if family == "yolov8-pose" and not class_names:
        class_names = ["person"]
    return ModelInfo(
        path=str(p), exists=True, size_bytes=size, valid=valid, error=error,
        input_names=input_names, input_shapes=inputs,
        output_names=output_names, output_shapes=outputs,
        opset=opset, providers=providers, family=family,
        class_names=class_names, metadata=metadata, warnings=warnings,
    )


def require_valid_model(path: str | Path) -> ModelInfo:
    """Inspect a model and raise ``DetectionError`` when it is unusable."""
    info = inspect_onnx_model(path)
    if not info.valid:
        raise DetectionError(info.error or f"invalid model: {path}")
    return info
