"""Exception hierarchy.

Every module documents which of these it raises. Callers must never catch the
base ``AimLabError`` unless they intend to treat all failures uniformly.
"""

from __future__ import annotations


class AimLabError(Exception):
    """Base class for every error raised by AimLab."""


class ConfigError(AimLabError):
    """Invalid or unreadable configuration."""


class ContractError(AimLabError):
    """A data contract (Frame, Detection, ...) was built with invalid values."""


class CaptureError(AimLabError):
    """Generic capture failure."""


class CaptureUnavailableError(CaptureError):
    """The requested capture source cannot be opened on this platform/backend."""


class StaleFrameError(CaptureError):
    """A frame is older than the configured staleness budget and must be dropped."""


class DetectionError(AimLabError):
    """Detection backend failed (model missing, bad tensor, ...)."""


class TrackingError(AimLabError):
    """Tracker invariant violated (e.g. non-monotonic timestamps)."""


class ControlError(AimLabError):
    """Aim sink failed to apply a command."""


class NotConfiguredError(ControlError):
    """The official game input interface is not configured (no endpoint/device)."""


class NotValidatedOnTargetError(AimLabError):
    """Feature is implemented but cannot be validated in the current environment.

    Raised by Windows-only capture backends and the official game input adapter so
    that no code path can silently pretend these work off the Windows target.
    """
