"""Typed exceptions shared by ValoAim layers.

Each error carries enough context for the UI to explain what failed without
leaking credentials or stack traces to the user.
"""

from __future__ import annotations


class ValoAimError(Exception):
    """Base class for every recoverable ValoAim error."""


class SettingsError(ValoAimError):
    """Settings could not be read, validated or written."""


class CaptureError(ValoAimError):
    """A frame source failed to produce a valid frame."""


class CaptureUnavailableError(CaptureError):
    """The requested capture backend is not available on this platform."""


class ModelError(ValoAimError):
    """A detection model is missing, unreadable or incompatible."""


class ModelNotFoundError(ModelError):
    """No usable model file was found."""


class ModelLoadError(ModelError):
    """A model file exists but the backend could not load it."""


class InferenceError(ValoAimError):
    """Inference failed for a specific frame."""


class TrackingError(ValoAimError):
    """The tracker received inconsistent input (for example non-monotonic time)."""


class GameProtocolError(ValoAimError):
    """The game bridge returned malformed or inconsistent data."""


class GameUnavailableError(GameProtocolError):
    """The game bridge cannot be reached or stopped responding."""


class GameAuthError(GameProtocolError):
    """The game bridge rejected the local token or the session."""


class GameRefusedError(GameProtocolError):
    """The game bridge understood the request but refused the action."""


class AssistError(ValoAimError):
    """The assist controller could not produce a valid decision."""


class FireError(ValoAimError):
    """The training fire controller could not produce a valid decision."""
