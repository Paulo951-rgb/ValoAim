from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from aimlab.config.loader import (
    config_hash,
    delete_profile,
    ensure_default_config,
    list_profiles,
    load_config,
    load_profile,
    migrate_config,
    save_config,
    save_profile,
)
from aimlab.config.schema import AppConfig
from aimlab.errors import ConfigError


def test_missing_version_is_migrated_to_current():
    assert migrate_config({})["version"] == 1
    assert migrate_config({"capture": {"source": "synthetic"}})["version"] == 1


def test_future_version_is_rejected():
    with pytest.raises(ConfigError, match="newer than supported"):
        migrate_config({"version": 999})


def test_invalid_version_and_root_are_rejected():
    with pytest.raises(ConfigError):
        migrate_config({"version": "one"})
    with pytest.raises(ConfigError):
        migrate_config([])


def test_unknown_key_is_rejected(tmp_path: Path):
    path = tmp_path / "bad.yaml"
    path.write_text(yaml.safe_dump({"unknown_section": 1}), encoding="utf-8")
    with pytest.raises(ConfigError, match="Invalid config"):
        load_config(path)


def test_save_is_atomic_and_creates_unique_backup(tmp_path: Path):
    path = tmp_path / "aimlab.yaml"
    cfg = AppConfig()
    assert save_config(cfg, path, backup=False) is None
    cfg.detection.conf_threshold = 0.75
    backup = save_config(cfg, path)
    assert backup is not None and backup.exists()
    assert load_config(path).detection.conf_threshold == 0.75
    cfg.detection.conf_threshold = 0.8
    second = save_config(cfg, path)
    assert second != backup and second.exists()
    assert not list(tmp_path.glob("*.tmp"))


def test_ensure_default_config_does_not_overwrite(tmp_path: Path):
    path = tmp_path / "aimlab.yaml"
    cfg = ensure_default_config(path)
    cfg.detection.conf_threshold = 0.66
    save_config(cfg, path, backup=False)
    again = ensure_default_config(path)
    assert again.detection.conf_threshold == 0.66


def test_config_hash_is_stable_and_order_independent():
    a = AppConfig()
    b = AppConfig()
    assert config_hash(a) == config_hash(b)
    b.math.kp = 0.5
    assert config_hash(a) != config_hash(b)


def test_profile_roundtrip_and_delete(tmp_path: Path):
    cfg = AppConfig()
    cfg.math.controller = "p"
    save_profile(cfg, tmp_path, "close-range")
    assert list_profiles(tmp_path) == ["close-range"]
    assert load_profile(tmp_path, "close-range").math.controller == "p"
    delete_profile(tmp_path, "close-range")
    assert list_profiles(tmp_path) == []


def test_profile_name_validation(tmp_path: Path):
    with pytest.raises(ConfigError):
        save_profile(AppConfig(), tmp_path, "../escape")
    with pytest.raises(ConfigError):
        load_profile(tmp_path, "bad name")


def test_legacy_monitor_index_zero_is_migrated_to_primary(tmp_path):
    from aimlab.config.loader import load_config

    path = tmp_path / "legacy.yaml"
    path.write_text("version: 1\ncapture:\n  monitor_index: 0\n", encoding="utf-8")
    cfg = load_config(path)
    assert cfg.capture.monitor_index is None
