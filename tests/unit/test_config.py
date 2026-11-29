from pathlib import Path

import pytest

from aimlab.config.loader import (
    config_hash,
    ensure_default_config,
    load_config,
    save_config,
)
from aimlab.config.schema import AppConfig
from aimlab.errors import ConfigError


def test_default_config_roundtrip(tmp_path: Path):
    p = tmp_path / "cfg.yaml"
    cfg = ensure_default_config(p)
    assert p.exists()
    assert isinstance(cfg, AppConfig)
    again = load_config(p)
    assert again.model_dump() == cfg.model_dump()


def test_config_hash_is_stable_and_sensitive():
    a = AppConfig()
    b = AppConfig()
    assert config_hash(a) == config_hash(b)
    c = AppConfig.model_validate(a.model_dump())
    c.detection.conf_threshold = 0.9
    assert config_hash(a) != config_hash(c)


def test_save_backs_up_existing(tmp_path: Path):
    p = tmp_path / "cfg.yaml"
    save_config(AppConfig(), p, backup=False)
    cfg = AppConfig()
    cfg.math.kp = 0.99
    backup = save_config(cfg, p, backup=True)
    assert backup is not None and backup.exists()
    # Original preserved in backup
    assert load_config(backup).math.kp == 0.35
    assert load_config(p).math.kp == 0.99


def test_save_config_backup_collision_keeps_both(tmp_path: Path, monkeypatch):
    p = tmp_path / "cfg.yaml"
    save_config(AppConfig(), p, backup=False)
    monkeypatch.setattr("aimlab.config.loader.time.strftime", lambda _fmt: "20260101-000000")
    cfg1 = AppConfig()
    cfg1.math.kp = 0.5
    b1 = save_config(cfg1, p, backup=True)
    cfg2 = AppConfig()
    cfg2.math.kp = 0.7
    b2 = save_config(cfg2, p, backup=True)
    assert b1 is not None and b2 is not None and b1 != b2
    assert b1.exists() and b2.exists()
    assert b1.name.endswith("20260101-000000.yaml")
    assert b2.name.endswith("20260101-000000-1.yaml")


def test_unknown_key_rejected(tmp_path: Path):
    p = tmp_path / "bad.yaml"
    p.write_text("detection:\n  nope: 1\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(p)


def test_missing_file_raises(tmp_path: Path):
    with pytest.raises(ConfigError):
        load_config(tmp_path / "missing.yaml")
