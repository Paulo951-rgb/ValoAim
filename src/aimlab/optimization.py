"""Explicit performance profiles.

Profiles only change measured, well-defined knobs; they never claim a speed-up.
The user can still edit every field after applying one. Results must be measured
with ``aimlab benchmark`` on the target machine.
"""

from __future__ import annotations

from dataclasses import dataclass

from aimlab.config.schema import AppConfig


@dataclass(frozen=True, slots=True)
class Profile:
    name: str
    description: str
    analysis_fps: float
    input_size: int
    intra_op_threads: int
    inter_op_threads: int
    execution_mode: str
    graph_optimization: str
    camera_motion: bool
    stale_ms: float


PROFILES: dict[str, Profile] = {
    "balanced": Profile(
        "balanced", "Default desktop balance: 120 Hz analysis, 640 input, runtime threads.",
        120.0, 640, 0, 0, "sequential", "all", False, 30.0,
    ),
    "performance": Profile(
        "performance", "Lower input resolution and 240 Hz analysis; measure CPU/GPU before keeping it.",
        240.0, 480, 0, 0, "sequential", "all", False, 20.0,
    ),
    "eco": Profile(
        "eco", "Lowest load: 60 Hz, 320 input, one ONNX thread per pool.",
        60.0, 320, 1, 1, "sequential", "basic", False, 60.0,
    ),
}


def apply_profile(cfg: AppConfig, name: str) -> AppConfig:
    """Return a deep copy with the profile's explicit knobs applied."""
    if name == "custom":
        out = cfg.model_copy(deep=True)
        out.performance.profile = "custom"
        return out
    profile = PROFILES.get(name)
    if profile is None:
        raise ValueError(f"unknown performance profile {name!r}; choose custom, balanced, performance or eco")
    out = cfg.model_copy(deep=True)
    out.performance.profile = name  # type: ignore[assignment]
    out.performance.analysis_fps = profile.analysis_fps
    out.performance.intra_op_threads = profile.intra_op_threads
    out.performance.inter_op_threads = profile.inter_op_threads
    out.performance.execution_mode = profile.execution_mode  # type: ignore[assignment]
    out.performance.graph_optimization = profile.graph_optimization  # type: ignore[assignment]
    out.detection.input_size = profile.input_size
    out.tracking.camera_motion = profile.camera_motion
    out.capture.stale_ms = profile.stale_ms
    return out
