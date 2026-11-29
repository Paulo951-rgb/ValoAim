"""Filesystem locations for the desktop application.

Development runs use the repository ``config/default.yaml`` as a template. An
installed application keeps the user's configuration and logs in the user profile so
an upgrade never overwrites them.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

APP_DIR_NAME = "AimLab"


def user_data_dir() -> Path:
    override = os.environ.get("AIMLAB_DATA_DIR")
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or str(Path.home())
        return Path(base) / APP_DIR_NAME
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "aimlab"


def user_config_dir() -> Path:
    override = os.environ.get("AIMLAB_CONFIG_DIR")
    return Path(override) if override else user_data_dir() / "config"


def profiles_dir() -> Path:
    return user_config_dir() / "profiles"


def logs_dir() -> Path:
    override = os.environ.get("AIMLAB_LOG_DIR")
    return Path(override) if override else user_data_dir() / "logs"


def bundled_config_path() -> Path | None:
    candidates = [
        os.environ.get("AIMLAB_BUNDLED_CONFIG", ""),
        str(Path(sys.executable).resolve().parent / "config" / "default.yaml"),
        str(Path(getattr(sys, "_MEIPASS", "")) / "config" / "default.yaml") if getattr(sys, "_MEIPASS", None) else "",
        str(Path(__file__).resolve().parents[2] / "config" / "default.yaml"),
        str(Path.cwd() / "config" / "default.yaml"),
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return Path(candidate)
    return None


def ensure_user_config() -> Path:
    """Return the user's config path, creating it from the bundled template once."""
    target = user_config_dir() / "config.yaml"
    if target.exists():
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    bundled = bundled_config_path()
    if bundled is not None:
        shutil.copy2(bundled, target)
    else:
        from aimlab.config.loader import save_config
        from aimlab.config.schema import AppConfig

        save_config(AppConfig(), target, backup=False)
    return target
