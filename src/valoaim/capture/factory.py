"""Select a capture source from settings."""

from __future__ import annotations

import sys
from pathlib import Path

from valoaim.capture.base import FrameSource
from valoaim.capture.screen import ScreenSource
from valoaim.capture.synthetic import SyntheticSource, build_scenario
from valoaim.capture.video import VideoSource
from valoaim.errors import CaptureError
from valoaim.settings import Settings


def resolve_source_kind(settings: Settings) -> str:
    if settings.capture_source != "auto":
        return settings.capture_source
    if settings.video_path:
        return "video"
    if sys.platform == "win32":
        return "screen"
    return "synthetic"


def build_source(
    settings: Settings,
    *,
    scenario: str = "demo",
    max_frames: int | None = None,
) -> FrameSource:
    kind = resolve_source_kind(settings)
    if kind == "video":
        if not settings.video_path:
            raise CaptureError("capture_source is 'video' but no video_path is configured")
        return VideoSource(settings.video_path, loop=False)
    if kind == "screen":
        region = tuple(settings.capture_region) if len(settings.capture_region) == 4 else None
        return ScreenSource(
            window_title=settings.window_title,
            region=region,  # type: ignore[arg-type]
            fps=float(settings.analysis_fps),
        )
    if kind == "synthetic":
        return SyntheticSource(build_scenario(scenario), max_frames=max_frames)
    raise CaptureError(f"unknown capture source {kind!r}")


def _module_available(name: str) -> bool:
    try:
        __import__(name)
        return True
    except ImportError:
        return False


def describe_capture_support() -> dict[str, bool | str]:
    return {
        "platform": sys.platform,
        "screen_available": sys.platform == "win32",
        "wgc_available": _module_available("windows_capture"),
        "dxcam_available": _module_available("dxcam"),
        "video_available": True,
        "synthetic_available": True,
        "default": resolve_source_kind(Settings()) if sys.platform == "win32" else "synthetic",
        "note": (
            "Windows screen capture is available but not validated on the target in this build"
            if sys.platform == "win32"
            else "screen capture requires Windows; use a video or the synthetic scene here"
        ),
    }


def validate_video_path(path: str) -> bool:
    return bool(path) and Path(path).expanduser().exists()
