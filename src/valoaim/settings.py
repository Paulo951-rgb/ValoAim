"""Persisted user settings for the external Windows vision application.

The file is plain JSON, written atomically with mode 0600 on POSIX. There is no
game endpoint, token or session: ValoAim observes pixels only.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any

from valoaim.errors import SettingsError

_SETTINGS_VERSION = 3
_ALLOWED_SOURCES = ("auto", "screen", "window", "video", "synthetic")
_ALLOWED_BACKENDS = ("auto", "wgc", "dxgi", "gdi")
_ALLOWED_PROVIDERS = ("auto", "cpu", "dml")
_ALLOWED_SIZES = (320, 416, 512, 640, 768, 960, 1280)
_ALLOWED_SCENARIOS = (
    "demo", "static", "crossing", "occlusion", "disappear", "false_positive",
)


@dataclass
class Settings:
    # --- analysis -------------------------------------------------------
    analysis_fps: int = 60
    confidence_threshold: float = 0.50
    stale_ms: float = 100.0

    # --- source selection ------------------------------------------------
    capture_source: str = "auto"
    monitor_index: int = 1
    window_handle: int = 0
    window_title: str = ""
    video_path: str = ""
    scenario: str = "demo"
    capture_backend: str = "auto"

    # --- model ----------------------------------------------------------
    model_path: str = ""
    input_size: int = 640
    onnx_provider: str = "auto"

    # --- crosshair and display -----------------------------------------
    crosshair_offset_x: float = 0.0
    crosshair_offset_y: float = 0.0
    allow_anatomical_head: bool = True
    show_debug_overlay: bool = True

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        for name in (
            "capture_source", "window_title", "video_path", "scenario",
            "capture_backend", "model_path", "onnx_provider",
        ):
            if not isinstance(getattr(self, name), str):
                raise SettingsError(f"{name} must be a string")
        for name in ("allow_anatomical_head", "show_debug_overlay"):
            if not isinstance(getattr(self, name), bool):
                raise SettingsError(f"{name} must be a boolean")
        for name in ("analysis_fps", "monitor_index", "window_handle", "input_size"):
            if not isinstance(getattr(self, name), int) or isinstance(getattr(self, name), bool):
                raise SettingsError(f"{name} must be an integer")
        if not (1 <= int(self.analysis_fps) <= 240):
            raise SettingsError("analysis_fps must be between 1 and 240")
        if not (0.0 <= float(self.confidence_threshold) <= 1.0):
            raise SettingsError("confidence_threshold must be in [0, 1]")
        if int(self.input_size) not in _ALLOWED_SIZES:
            raise SettingsError(f"input_size must be one of {_ALLOWED_SIZES}")
        if self.capture_source not in _ALLOWED_SOURCES:
            raise SettingsError(f"capture_source must be one of {_ALLOWED_SOURCES}")
        if self.capture_backend not in _ALLOWED_BACKENDS:
            raise SettingsError(f"capture_backend must be one of {_ALLOWED_BACKENDS}")
        if self.onnx_provider not in _ALLOWED_PROVIDERS:
            raise SettingsError(f"onnx_provider must be one of {_ALLOWED_PROVIDERS}")
        if int(self.monitor_index) < 1:
            raise SettingsError("monitor_index must be >= 1")
        if int(self.window_handle) < 0:
            raise SettingsError("window_handle must be >= 0")
        if self.scenario not in _ALLOWED_SCENARIOS:
            raise SettingsError(f"scenario must be one of {_ALLOWED_SCENARIOS}")
        for name in ("crosshair_offset_x", "crosshair_offset_y"):
            value = float(getattr(self, name))
            if value != value or not (-10000.0 <= value <= 10000.0):
                raise SettingsError(f"{name} must be finite and within +/-10000 px")
        if not (10.0 <= float(self.stale_ms) <= 2000.0):
            raise SettingsError("stale_ms must be between 10 and 2000")
        if any(ord(ch) < 32 for ch in self.window_title):
            raise SettingsError("window_title must not contain control characters")

    @property
    def is_windows_capture(self) -> bool:
        return self.capture_source in ("auto", "screen", "window")

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["settings_version"] = _SETTINGS_VERSION
        return data

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Settings":
        if not isinstance(raw, dict):
            raise SettingsError("settings root must be a JSON object")
        known = {f.name for f in fields(cls)}
        values = {k: v for k, v in raw.items() if k in known}
        for name in ("analysis_fps", "monitor_index", "window_handle", "input_size"):
            if name in values:
                values[name] = int(values[name])
        for name in (
            "confidence_threshold", "stale_ms", "crosshair_offset_x", "crosshair_offset_y",
        ):
            if name in values:
                values[name] = float(values[name])
        return cls(**values)


def default_settings_path() -> Path:
    override = os.environ.get("VALOAIM_CONFIG_DIR", "").strip()
    if override:
        return Path(override).expanduser() / "settings.json"
    if sys.platform == "win32":
        base = os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming"))
        return Path(base) / "ValoAim" / "settings.json"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "ValoAim" / "settings.json"
    base = os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))
    return Path(base) / "valoaim" / "settings.json"


class SettingsStore:
    """Load/save settings atomically, keeping a backup of an unreadable file."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path is not None else default_settings_path()
        self.last_error: str = ""

    def load(self) -> Settings:
        self.last_error = ""
        if not self.path.is_file():
            return Settings()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            return Settings.from_dict(raw)
        except (OSError, ValueError, TypeError, SettingsError) as exc:
            self.last_error = f"settings could not be loaded: {exc}"
            self._backup_broken_file()
            return Settings()

    def save(self, settings: Settings) -> Path:
        settings.validate()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(settings.to_dict(), indent=2, sort_keys=True) + "\n"
        fd, tmp_name = tempfile.mkstemp(prefix=".settings-", suffix=".json", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(tmp_name, 0o600)
            os.replace(tmp_name, self.path)
        except OSError as exc:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise SettingsError(f"cannot write settings to {self.path}: {exc}") from exc
        return self.path

    def reset(self) -> Settings:
        settings = Settings()
        self.save(settings)
        return settings

    def _backup_broken_file(self) -> None:
        try:
            backup = self.path.with_suffix(".broken.json")
            self.path.replace(backup)
        except OSError:
            pass
