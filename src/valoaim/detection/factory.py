"""Build a detection engine from user settings with honest fallbacks."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from valoaim.detection.backend import DetectionBackend
from valoaim.detection.engine import DetectionEngine
from valoaim.detection.model_registry import ModelCandidate, select_model
from valoaim.detection.onnx_backend import OnnxDetectionBackend
from valoaim.detection.synthetic_backend import SyntheticColorBackend
from valoaim.detection.ultralytics_backend import UltralyticsBackend
from valoaim.errors import ModelLoadError, ModelNotFoundError
from valoaim.settings import Settings
from valoaim.system import model_search_dirs


def _ultralytics_available() -> bool:
    try:
        import ultralytics  # noqa: F401
        import torch  # noqa: F401
    except ImportError:
        return False
    return True


def make_backend(
    candidate: ModelCandidate,
    settings: Settings,
) -> DetectionBackend:
    if candidate.kind == "onnx":
        return OnnxDetectionBackend(
            candidate.path,
            input_size=settings.input_size,
            confidence_threshold=settings.confidence_threshold,
            provider_preference=settings.onnx_provider,
        )
    if not _ultralytics_available():
        sibling = candidate.path.with_suffix(".onnx")
        if sibling.is_file():
            return OnnxDetectionBackend(
                sibling,
                input_size=settings.input_size,
                confidence_threshold=settings.confidence_threshold,
                provider_preference=settings.onnx_provider,
            )
        raise ModelLoadError(
            "the selected model is a PyTorch .pt checkpoint but ultralytics/torch are not installed. "
            "Export it once to ONNX with: python -m valoaim export-model <file.pt>"
        )
    return UltralyticsBackend(
        candidate.path,
        input_size=settings.input_size,
        confidence_threshold=settings.confidence_threshold,
    )


def build_engine(
    settings: Settings,
    *,
    model_path: str | Path | None = None,
    models_dir: str | Path | None = None,
    allow_synthetic_fallback: bool = False,
) -> DetectionEngine:
    explicit = model_path or settings.model_path or None
    try:
        candidate = select_model(explicit, model_search_dirs(models_dir))
    except ModelNotFoundError:
        # A user-selected model that is missing/invalid is an error, never a
        # reason to silently run the synthetic backend.
        if allow_synthetic_fallback and not explicit:
            return DetectionEngine(
                SyntheticColorBackend(confidence_threshold=settings.confidence_threshold),
                confidence_threshold=settings.confidence_threshold,
            )
        raise
    return DetectionEngine(
        make_backend(candidate, settings),
        confidence_threshold=settings.confidence_threshold,
    )


def export_onnx(pt_path: str | Path, output: str | Path | None = None, imgsz: int = 640) -> Path:
    """Export a user-supplied checkpoint to ONNX. Returns the ONNX path."""
    try:
        from ultralytics import YOLO  # type: ignore
    except ImportError as exc:
        raise ModelLoadError("ultralytics is required to export a .pt checkpoint") from exc
    source = Path(pt_path).expanduser()
    if not source.is_file():
        raise ModelNotFoundError(f"checkpoint not found: {source}")
    target = Path(output) if output else source.with_suffix(".onnx")
    # Export in a temp directory so a checkpoint named best.pt never clobbers a
    # separately exported best.onnx that lives beside it.
    with tempfile.TemporaryDirectory(prefix="valoaim-export-") as tmp:
        copy = Path(tmp) / source.name
        shutil.copy2(source, copy)
        model = YOLO(str(copy))
        exported = Path(model.export(format="onnx", imgsz=imgsz, opset=12, dynamic=False))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(exported.read_bytes())
    return target
