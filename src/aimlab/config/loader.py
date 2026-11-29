"""Config load/save with backup, atomic replacement, versioning and profiles."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import time
from pathlib import Path

import yaml
from pydantic import ValidationError

from aimlab.config.schema import AppConfig
from aimlab.errors import ConfigError

CURRENT_CONFIG_VERSION = 1
_PROFILE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def migrate_config(raw: dict) -> dict:
    """Migrate a raw config mapping to the current schema version.

    Version 1 is the first public schema. A missing ``version`` is treated as 1 so
    configurations written before versioning still load. A newer file is rejected
    instead of being silently down-converted.
    """
    if not isinstance(raw, dict):
        raise ConfigError("Config root must be a mapping")
    data = dict(raw)
    version = data.get("version", 1)
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise ConfigError(f"Invalid config version: {version!r}")
    if version > CURRENT_CONFIG_VERSION:
        raise ConfigError(
            f"Config version {version} is newer than supported version "
            f"{CURRENT_CONFIG_VERSION}; update AimLab"
        )
    # windows-capture monitor indexes are 1-based; older AimLab configs used 0 to
    # mean "primary". Normalise that legacy value instead of passing an invalid index.
    capture = data.get("capture")
    if isinstance(capture, dict) and capture.get("monitor_index") == 0:
        capture["monitor_index"] = None
    # Future migrations go here in ascending order:
    # if version < 2: data = _migrate_1_to_2(data); version = 2
    data["version"] = CURRENT_CONFIG_VERSION
    return data


def load_config(path: str | Path) -> AppConfig:
    """Load, migrate and validate a YAML config. Raises ConfigError on any problem."""
    p = Path(path)
    if not p.exists():
        raise ConfigError(f"Config file not found: {p}")
    try:
        text = p.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"Cannot read config {p}: {exc}") from exc
    try:
        raw = yaml.safe_load(text) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"Invalid YAML in {p}: {exc}") from exc
    try:
        migrated = migrate_config(raw)
        return AppConfig.model_validate(migrated)
    except ValidationError as exc:
        raise ConfigError(f"Invalid config {p}:\n{exc}") from exc


def _atomic_write_text(path: Path, text: str) -> None:
    """Write text to a temporary sibling and atomically replace the destination."""
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        finally:
            raise


def save_config(cfg: AppConfig, path: str | Path, backup: bool = True) -> Path | None:
    """Atomically write ``cfg`` to ``path``, backing up an existing file first.

    Returns the backup path (or None if no backup was made). A backup is never
    overwritten: the timestamp guarantees uniqueness and a counter breaks ties.
    """
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    backup_path: Path | None = None
    if backup and p.exists():
        stamp = time.strftime("%Y%m%d-%H%M%S")
        backup_path = p.with_name(f"{p.stem}.backup-{stamp}{p.suffix}")
        n = 1
        while backup_path.exists():
            backup_path = p.with_name(f"{p.stem}.backup-{stamp}-{n}{p.suffix}")
            n += 1
        shutil.copy2(p, backup_path)
    cfg.version = CURRENT_CONFIG_VERSION
    data = cfg.model_dump(mode="json")
    _atomic_write_text(p, yaml.safe_dump(data, sort_keys=False, allow_unicode=True))
    return backup_path


def ensure_default_config(path: str | Path) -> AppConfig:
    """Create the config with defaults if it does not exist, then return it."""
    p = Path(path)
    if p.exists():
        return load_config(p)
    cfg = AppConfig()
    save_config(cfg, p, backup=False)
    return cfg


def config_hash(cfg: AppConfig) -> str:
    """Stable SHA-256 of the canonical JSON form (used to tag benchmark results)."""
    canonical = json.dumps(cfg.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _validate_profile_name(name: str) -> str:
    if not _PROFILE_NAME.match(name):
        raise ConfigError(
            "Profile name must be 1-64 characters: letters, digits, dot, dash or underscore"
        )
    return name


def profile_path(directory: str | Path, name: str) -> Path:
    _validate_profile_name(name)
    return Path(directory) / f"{name}.yaml"


def list_profiles(directory: str | Path) -> list[str]:
    root = Path(directory)
    if not root.is_dir():
        return []
    return sorted(p.stem for p in root.glob("*.yaml") if p.is_file())


def save_profile(cfg: AppConfig, directory: str | Path, name: str, backup: bool = True) -> Path:
    path = profile_path(directory, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    save_config(cfg, path, backup=backup)
    return path


def load_profile(directory: str | Path, name: str) -> AppConfig:
    return load_config(profile_path(directory, name))


def delete_profile(directory: str | Path, name: str) -> None:
    path = profile_path(directory, name)
    if not path.exists():
        raise ConfigError(f"Profile not found: {name}")
    path.unlink()
