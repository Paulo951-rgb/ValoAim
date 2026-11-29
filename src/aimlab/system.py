"""Hardware / runtime detection.

Chooses inference providers only among those the runtime actually reports. Never
assumes a GPU is compatible with a library.
"""

from __future__ import annotations

import os

import psutil

_PREFERRED_ORDER = ["TensorrtExecutionProvider", "CUDAExecutionProvider",
                    "DmlExecutionProvider", "OpenVINOExecutionProvider", "CPUExecutionProvider"]


def available_inference_providers() -> list[str]:
    """Return the ONNX Runtime providers available here ([] if not installed)."""
    try:
        import onnxruntime as ort  # type: ignore
    except ImportError:
        return []
    return list(ort.get_available_providers())


def select_providers() -> list[str]:
    """Order available providers by preference; CPU is always the final fallback."""
    avail = available_inference_providers()
    if not avail:
        return []
    ordered = [p for p in _PREFERRED_ORDER if p in avail]
    ordered += [p for p in avail if p not in ordered]
    return ordered


_ALIASES = {
    "cpu": "CPUExecutionProvider",
    "cuda": "CUDAExecutionProvider",
    "tensorrt": "TensorrtExecutionProvider",
    "dml": "DmlExecutionProvider",
    "directml": "DmlExecutionProvider",
    "openvino": "OpenVINOExecutionProvider",
}


def resolve_provider_chain(preference: str = "") -> list[str]:
    """Resolve ``auto``/``cpu``/``cuda``/``dml``/... to an available ORT chain.

    An explicit provider that the runtime does not report raises ``ValueError``
    instead of silently falling back to CPU. ``auto`` keeps the normal preference
    order and always ends with CPU when available.
    """
    preference = (preference or "").strip().lower()
    if preference in ("", "auto"):
        return select_providers()
    target = _ALIASES.get(preference)
    if target is None:
        raise ValueError(f"unknown inference provider preference {preference!r}")
    available = available_inference_providers()
    if target not in available:
        raise ValueError(f"inference provider {target} is not available; available={available}")
    chain = [target]
    if target != "CPUExecutionProvider" and "CPUExecutionProvider" in available:
        chain.append("CPUExecutionProvider")
    return chain


def describe_hardware() -> dict[str, object]:
    vm = psutil.virtual_memory()
    return {
        "cpu_count": os.cpu_count(),
        "ram_total_mb": round(vm.total / (1024 * 1024), 1),
        "onnx_providers": available_inference_providers(),
        "selected_providers": select_providers(),
        "has_cuda": "CUDAExecutionProvider" in available_inference_providers(),
        "has_directml": "DmlExecutionProvider" in available_inference_providers(),
    }
