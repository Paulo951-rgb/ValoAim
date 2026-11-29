"""Frame acquisition layer."""

from valoaim.capture.base import FrameSource, LatestSlot
from valoaim.capture.factory import (
    build_source,
    describe_capture_support,
    resolve_source_kind,
    validate_capture_selection,
)
from valoaim.capture.synthetic import SyntheticSource, build_scenario
from valoaim.capture.targets import ScreenInfo, WindowInfo, list_screens, list_windows

__all__ = [
    "FrameSource", "LatestSlot", "build_source", "describe_capture_support",
    "resolve_source_kind", "validate_capture_selection", "SyntheticSource",
    "build_scenario", "ScreenInfo", "WindowInfo", "list_screens", "list_windows",
]
