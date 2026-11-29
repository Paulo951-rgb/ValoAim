"""Config load/save with mandatory backup and stable hashing."""

from __future__ import annotations

import hashlib
import json
import shutil
import time
from pathlib import Path

import yaml
from pydantic import ValidationError

from aimlab.config.schema import AppConfig
from aimlab.errors import ConfigError


def load_config(path: str | Path) -> AppConfig:
    """Load and validate a YAML config. Raises ConfigError on any problem."""
    p = Path(path)
    if not p.exists():
        raise ConfigError(f"Config file not found: {p}")
    try:
        raw = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:  # pragma: no cover - defensive
        raise ConfigError(f"Invalid YAML in {p}: {exc}") from exc
    try:
        return AppConfig.model_validate(raw)
    except ValidationError as exc:
        raise ConfigError(f"Invalid config {p}:\n{exc}") from exc


def save_config(cfg: AppConfig, path: str | Path, backup: bool = True) -> Path | None:
    """Write ``cfg`` to ``path``. If the file exists, back it up first.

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
    data = cfg.model_dump(mode="json")
    p.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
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
