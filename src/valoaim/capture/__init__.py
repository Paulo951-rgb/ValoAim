"""Frame acquisition layer."""

from valoaim.capture.base import FrameSource, LatestSlot
from valoaim.capture.factory import build_source, describe_capture_support
from valoaim.capture.synthetic import SyntheticSource, build_scenario

__all__ = [
    "FrameSource", "LatestSlot", "build_source", "describe_capture_support",
    "SyntheticSource", "build_scenario",
]
