"""AimLab desktop application (PySide6).

The GUI is a thin, testable layer over the same pipeline used by the CLI. It never
fabricates metrics: values shown in the dashboard come from ``MetricsSnapshot`` and
from the last real ``ProcessResult``.
"""

from __future__ import annotations

__all__ = ["main"]

from aimlab.gui.app import main  # noqa: E402,F401
