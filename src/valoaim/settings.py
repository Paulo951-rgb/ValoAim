"""Simple, persisted user settings.

The visible configuration is deliberately small. Advanced transport/model options
exist but are hidden behind a collapsible section in the GUI. The file is plain
JSON so it can be inspected, backed up or deleted; no YAML editing is required.

The settings file may contain the local game token. It is written with mode 0600
on POSIX and is never logged.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from valoaim.errors import SettingsError

_SETTINGS_VERSION = 2
_ALLOWED_SOURCES = ("auto", "screen", "video", "synthetic")


@dataclass
class Settings:
    # --- visible settings -------------------------------------------------
    analysis_fps: int = 60
    confidence_threshold: float = 0.50
    assist_sensitivity: float = 0.50
    activation_radius_px: float = 220.0
    max_distance_m: float = 40.0
    assist_enabled: bool = False
    auto_fire_enabled: bool = False

    # --- advanced (collapsible) -------------------------------------------
    game_endpoint: str = "http://127.0.0.1:7777"
    game_token: str = ""
    allow_remote_game: bool = False
    model_path: str = ""
    input_size: int = 640
    capture_source: str = "auto"
    video_path: str = ""
    window_title: str = ""
    capture_region: list[int] = field(default_factory=list)
    stale_ms: float = 100.0
    max_correction_deg_per_tick: float = 1.5
    fire_interval_ms: float = 120.0
    show_debug_overlay: bool = True
    allow_anatomical_head: bool = True

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        for name in (
            "game_endpoint", "game_token", "model_path", "video_path",
            "window_title", "capture_source",
        ):
            if not isinstance(getattr(self, name), str):
                raise SettingsError(f"{name} must be a string")
        for name in (
            "assist_enabled", "auto_fire_enabled", "allow_remote_game",
            "show_debug_overlay", "allow_anatomical_head",
        ):
            if not isinstance(getattr(self, name), bool):
                raise SettingsError(f"{name} must be a boolean")
        if not (1 <= int(self.analysis_fps) <= 240):
            raise SettingsError("analysis_fps must be between 1 and 240")
        if not (0.0 <= float(self.confidence_threshold) <= 1.0):
            raise SettingsError("confidence_threshold must be in [0, 1]")
        if not (0.0 <= float(self.assist_sensitivity) <= 1.0):
            raise SettingsError("assist_sensitivity must be in [0, 1]")
        if not (10.0 <= float(self.activation_radius_px) <= 1200.0):
            raise SettingsError("activation_radius_px must be between 10 and 1200")
        if not (1.0 <= float(self.max_distance_m) <= 250.0):
            raise SettingsError("max_distance_m must be between 1 and 250")
        if int(self.input_size) not in (320, 416, 512, 640, 768, 960, 1280):
            raise SettingsError("input_size must be one of 320, 416, 512, 640, 768, 960, 1280")
        if self.capture_source not in _ALLOWED_SOURCES:
            raise SettingsError(f"capture_source must be one of {_ALLOWED_SOURCES}")
        if self.capture_region and (
            not isinstance(self.capture_region, list)
            or len(self.capture_region) != 4
            or not all(isinstance(v, int) and not isinstance(v, bool) for v in self.capture_region)
            or self.capture_region[2] <= self.capture_region[0]
            or self.capture_region[3] <= self.capture_region[1]
        ):
            raise SettingsError("capture_region must be [left, top, right, bottom] with right>left and bottom>top")
        if not (10.0 <= float(self.stale_ms) <= 2000.0):
            raise SettingsError("stale_ms must be between 10 and 2000")
        if not (0.05 <= float(self.max_correction_deg_per_tick) <= 20.0):
            raise SettingsError("max_correction_deg_per_tick must be between 0.05 and 20")
        if not (16.0 <= float(self.fire_interval_ms) <= 2000.0):
            raise SettingsError("fire_interval_ms must be between 16 and 2000")
        if any(ord(ch) < 32 for ch in self.game_token):
            raise SettingsError("game_token must not contain control characters")
        if self.game_endpoint and not self.game_endpoint.startswith(("http://", "https://")):
            raise SettingsError("game_endpoint must be an http(s) URL")
        if self.game_endpoint and not self.allow_remote_game:
            try:
                host = urlsplit(self.game_endpoint).hostname or ""
            except ValueError as exc:
                raise SettingsError("game_endpoint is not a valid URL") from exc
            if host.lower() not in ("127.0.0.1", "localhost", "::1"):
                raise SettingsError(
                    "game_endpoint must be loopback unless allow_remote_game is enabled"
                )

    @property
    def assist_gain(self) -> float:
        """Map the user-facing 0..1 sensitivity to a bounded correction gain."""
        return 0.10 + 0.90 * float(self.assist_sensitivity)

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
        # Coerce numeric strings produced by hand-edited files.
        for name in ("analysis_fps", "input_size"):
            if name in values:
                values[name] = int(values[name])
        for name in (
            "confidence_threshold", "assist_sensitivity", "activation_radius_px",
            "max_distance_m", "stale_ms", "max_correction_deg_per_tick", "fire_interval_ms",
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
