"""GUI pages. Each page owns its widgets and talks to the controller via signals."""

from __future__ import annotations

from aimlab.gui.pages.benchmark import BenchmarkPage
from aimlab.gui.pages.capture import CapturePage
from aimlab.gui.pages.config import ConfigPage
from aimlab.gui.pages.dashboard import DashboardPage
from aimlab.gui.pages.detection import DetectionPage
from aimlab.gui.pages.logs import LogsPage
from aimlab.gui.pages.simulation import SimulationPage
from aimlab.gui.pages.tracking import TrackingPage

__all__ = [
    "DashboardPage", "CapturePage", "DetectionPage", "TrackingPage",
    "SimulationPage", "ConfigPage", "LogsPage", "BenchmarkPage",
]
