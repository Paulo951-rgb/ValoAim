"""GUI pages. Each page owns its widgets and talks to the controller via signals."""

from __future__ import annotations

from aimlab.gui.pages.benchmark import BenchmarkPage
from aimlab.gui.pages.capture import CapturePage
from aimlab.gui.pages.config import ConfigPage
from aimlab.gui.pages.dashboard import DashboardPage
from aimlab.gui.pages.detection import DetectionPage
from aimlab.gui.pages.logs import LogsPage
from aimlab.gui.pages.performance import PerformancePage
from aimlab.gui.pages.statistics import StatisticsPage
from aimlab.gui.pages.target import TargetPage
from aimlab.gui.pages.simulation import SimulationPage
from aimlab.gui.pages.tracking import TrackingPage
from aimlab.gui.pages.unreal import UnrealPage

__all__ = [
    "DashboardPage", "CapturePage", "DetectionPage", "TrackingPage",
    "TargetPage", "SimulationPage", "PerformancePage", "StatisticsPage",
    "ConfigPage", "LogsPage", "BenchmarkPage", "UnrealPage",
]
