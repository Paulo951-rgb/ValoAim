"""Windows capture backends — interface only, NOT implemented or validated here.

Per the project rules we do not ship fake implementations of Windows-only capture.
These classes exist so the factory and configuration can reference them, but
``open()`` raises ``NotValidatedOnTargetError`` with an explicit message. A real
implementation (Windows Graphics Capture / DXGI Desktop Duplication) must be added
and validated on a Windows 11 target before it can be advertised as working.
"""

from __future__ import annotations

from aimlab.capture.base import FrameSource, SourceInfo
from aimlab.contracts import Frame
from aimlab.errors import NotValidatedOnTargetError


class _WindowsCaptureStub(FrameSource):
    _backend = "windows"
    _detail = ""

    def __init__(self, window_title: str = "", fps: float = 120.0) -> None:
        self.window_title = window_title
        self.fps = fps
        self.info = SourceInfo(name=self._backend, width=0, height=0, fps=fps, is_live=True,
                               validated_here=False, validated_on_target=False)

    def open(self) -> None:
        raise NotValidatedOnTargetError(
            f"{self._backend} capture ({self._detail}) requires a Windows 11 target and is not "
            f"implemented/validated in this environment. Provide the game build and run on the "
            f"target to validate this backend."
        )

    def read(self) -> Frame | None:  # pragma: no cover - never reached (open raises)
        raise NotValidatedOnTargetError(f"{self._backend} capture is not available")


class WindowsGraphicsCaptureSource(_WindowsCaptureStub):
    _backend = "wgc"
    _detail = "Windows.Graphics.Capture"


class DxgiDesktopDuplicationSource(_WindowsCaptureStub):
    _backend = "dxgi"
    _detail = "DXGI Desktop Duplication"
