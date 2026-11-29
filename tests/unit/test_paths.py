from __future__ import annotations

from pathlib import Path

from aimlab import paths


def test_directory_overrides(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AIMLAB_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AIMLAB_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("AIMLAB_LOG_DIR", str(tmp_path / "logs"))
    assert paths.user_data_dir() == tmp_path / "data"
    assert paths.user_config_dir() == tmp_path / "config"
    assert paths.logs_dir() == tmp_path / "logs"


def test_ensure_user_config_copies_template_once(tmp_path: Path, monkeypatch):
    template = tmp_path / "template.yaml"
    template.write_text("version: 1\ncapture:\n  source: synthetic\n", encoding="utf-8")
    monkeypatch.setenv("AIMLAB_CONFIG_DIR", str(tmp_path / "user-config"))
    monkeypatch.setenv("AIMLAB_BUNDLED_CONFIG", str(template))
    target = paths.ensure_user_config()
    assert target.read_text(encoding="utf-8") == template.read_text(encoding="utf-8")
    target.write_text("version: 1\ncapture:\n  source: replay\n", encoding="utf-8")
    assert paths.ensure_user_config() == target
    assert "replay" in target.read_text(encoding="utf-8")
