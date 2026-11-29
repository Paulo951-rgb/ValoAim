"""Select a capture source from settings and report what is really available."""

from __future__ import annotations

import sys
from pathlib import Path

from valoaim.capture.base import FrameSource
from valoaim.capture.screen import ScreenSource
from valoaim.capture.synthetic import SyntheticSource, build_scenario
from valoaim.capture.targets import find_window, list_screens, window_alive
from valoaim.capture.video import VideoSource
from valoaim.errors import CaptureError
from valoaim.settings import Settings


def resolve_source_kind(settings: Settings) -> str:
    if settings.capture_source != "auto":
        return settings.capture_source
    return "screen" if sys.platform == "win32" else "synthetic"


def build_source(
    settings: Settings,
    *,
    scenario: str | None = None,
    max_frames: int | None = None,
) -> FrameSource:
    kind = resolve_source_kind(settings)
    if kind == "video":
        if not settings.video_path:
            raise CaptureError("capture_source is 'video' but no video_path is configured")
        return VideoSource(settings.video_path, loop=False)
    if kind == "screen":
        return ScreenSource(
            mode="screen",
            monitor_index=settings.monitor_index,
            fps=float(settings.analysis_fps),
            backend=settings.capture_backend,
        )
    if kind == "window":
        return ScreenSource(
            mode="window",
            window_handle=settings.window_handle,
            window_title=settings.window_title,
            fps=float(settings.analysis_fps),
            backend=settings.capture_backend,
        )
    if kind == "synthetic":
        return SyntheticSource(
            build_scenario(scenario or settings.scenario), max_frames=max_frames
        )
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
        "gdi_available": sys.platform == "win32",
        "video_available": True,
        "synthetic_available": True,
        "default": resolve_source_kind(Settings()),
        "note": (
            "Windows capture is available; WGC is preferred, DXGI/GDI are fallbacks"
            if sys.platform == "win32"
            else "screen/window capture requires Windows; use a video or the synthetic scene here"
        ),
    }


def validate_capture_selection(settings: Settings) -> tuple[bool, str]:
    """Return ``(ok, detail)`` without opening the capture device."""
    kind = resolve_source_kind(settings)
    if kind == "synthetic":
        return True, f"scène synthétique '{settings.scenario}' (démonstration, pas une capture réelle)"
    if kind == "video":
        if not settings.video_path:
            return False, "source vidéo sélectionnée sans chemin"
        path = Path(settings.video_path).expanduser()
        if not path.exists():
            return False, f"chemin vidéo introuvable : {path}"
        return True, f"vidéo / images : {path}"
    if sys.platform != "win32":
        return False, "la capture écran/fenêtre nécessite Windows 10/11"
    if kind == "screen":
        monitors = list_screens()
        if not monitors:
            return False, "aucun écran détecté"
        monitor = next((m for m in monitors if m.index == settings.monitor_index), None)
        if monitor is None:
            available = ", ".join(str(m.index) for m in monitors)
            return False, f"écran {settings.monitor_index} absent (détectés : {available})"
        return True, f"{monitor.label} · backend {settings.capture_backend}"
    if kind == "window":
        if not settings.window_handle and not settings.window_title:
            return False, "aucune fenêtre sélectionnée"
        if settings.window_handle and not window_alive(settings.window_handle):
            return False, "la fenêtre sélectionnée est fermée ou indisponible"
        window = find_window(settings.window_handle, settings.window_title)
        if window is None:
            return False, "la fenêtre sélectionnée est introuvable (fermée ou élevée ?)"
        state = "réduite (repli GDI possible)" if window.minimized else "visible"
        return True, f"{window.label} · {state}"
    return False, f"source inconnue : {kind}"


def validate_video_path(path: str) -> bool:
    return bool(path) and Path(path).expanduser().exists()
