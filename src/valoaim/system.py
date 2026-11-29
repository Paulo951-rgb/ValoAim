"""Runtime and hardware detection.

ValoAim only reports acceleration that the runtime actually exposes. An AMD GPU
is never assumed to support CUDA; a CUDA build that cannot see a device is
reported as CPU.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import psutil

_PROVIDER_PREFERENCE = (
    "TensorrtExecutionProvider",
    "CUDAExecutionProvider",
    "DmlExecutionProvider",
    "OpenVINOExecutionProvider",
    "CPUExecutionProvider",
)


def available_onnx_providers() -> list[str]:
    try:
        import onnxruntime as ort  # type: ignore
    except ImportError:
        return []
    return list(ort.get_available_providers())


def select_onnx_providers(preference: str = "auto") -> list[str]:
    """Return an ordered provider chain. Explicit unavailable providers raise."""
    available = available_onnx_providers()
    if preference in ("", "auto"):
        chain = [p for p in _PROVIDER_PREFERENCE if p in available]
        if not chain and "CPUExecutionProvider" in available:
            chain = ["CPUExecutionProvider"]
        return chain
    mapping = {
        "cpu": "CPUExecutionProvider",
        "cuda": "CUDAExecutionProvider",
        "tensorrt": "TensorrtExecutionProvider",
        "dml": "DmlExecutionProvider",
        "directml": "DmlExecutionProvider",
        "openvino": "OpenVINOExecutionProvider",
    }
    target = mapping.get(preference.strip().lower())
    if target is None:
        raise ValueError(f"unknown ONNX provider preference {preference!r}")
    if target not in available:
        raise ValueError(f"{target} is not available; available={available}")
    chain = [target]
    if target != "CPUExecutionProvider" and "CPUExecutionProvider" in available:
        chain.append("CPUExecutionProvider")
    return chain


def provider_device_label(provider: str) -> str:
    labels = {
        "TensorrtExecutionProvider": "TensorRT (GPU)",
        "CUDAExecutionProvider": "CUDA (GPU)",
        "DmlExecutionProvider": "DirectML (GPU)",
        "OpenVINOExecutionProvider": "OpenVINO",
        "CPUExecutionProvider": "CPU",
    }
    return labels.get(provider, provider)


def torch_device() -> tuple[str, str]:
    """Return ``(device, label)`` for Ultralytics; never claims a missing GPU."""
    try:
        import torch  # type: ignore
    except ImportError:
        return ("cpu", "CPU")
    try:
        if torch.cuda.is_available() and torch.cuda.device_count() > 0:
            name = torch.cuda.get_device_name(0)
            return ("cuda:0", f"CUDA (GPU) · {name}")
    except Exception:
        pass
    return ("cpu", "CPU")


def model_search_dirs(extra: str | Path | None = None) -> list[Path]:
    dirs: list[Path] = []
    if extra:
        dirs.append(Path(extra).expanduser())
    env = os.environ.get("VALOAIM_MODELS_DIR", "").strip()
    if env:
        dirs.append(Path(env).expanduser())
    dirs.append(Path.cwd() / "models")
    dirs.append(Path(__file__).resolve().parents[2] / "models")
    unique: list[Path] = []
    for directory in dirs:
        resolved = directory.resolve() if directory.exists() else directory
        if resolved not in unique:
            unique.append(resolved)
    return unique


def describe_hardware() -> dict[str, object]:
    memory = psutil.virtual_memory()
    device, label = torch_device()
    return {
        "platform": sys.platform,
        "python": sys.version.split()[0],
        "cpu_count": os.cpu_count(),
        "ram_total_mb": round(memory.total / (1024 * 1024), 1),
        "onnx_providers": available_onnx_providers(),
        "selected_onnx_providers": select_onnx_providers(),
        "torch_device": device,
        "torch_device_label": label,
        "has_torch": _has_module("torch"),
        "has_ultralytics": _has_module("ultralytics"),
        "has_onnxruntime": _has_module("onnxruntime"),
        "has_qt": _has_module("PySide6"),
    }


def _has_module(name: str) -> bool:
    try:
        __import__(name)
        return True
    except ImportError:
        return False
