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


def test_unknown_key_rejected(tmp_path: Path):
    p = tmp_path / "bad.yaml"
    p.write_text("detection:\n  nope: 1\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(p)


def test_missing_file_raises(tmp_path: Path):
    with pytest.raises(ConfigError):
        load_config(tmp_path / "missing.yaml")
