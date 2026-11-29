from __future__ import annotations

import json
import os
import stat
import sys

import pytest

from valoaim.errors import SettingsError
from valoaim.settings import Settings, SettingsStore


def test_defaults_are_valid():
    settings = Settings()
    assert settings.analysis_fps == 60
    assert settings.confidence_threshold == 0.5
    assert settings.capture_source == "auto"
    assert settings.onnx_provider == "auto"
    assert settings.allow_anatomical_head is True
    assert not hasattr(settings, "game_endpoint")
    assert not hasattr(settings, "game_token")


@pytest.mark.parametrize("field,value", [
    ("analysis_fps", 0),
    ("analysis_fps", 241),
    ("confidence_threshold", -0.1),
    ("confidence_threshold", 1.1),
    ("input_size", 500),
    ("capture_source", "webcam"),
    ("capture_backend", "vulkan"),
    ("onnx_provider", "cuda"),
    ("monitor_index", 0),
    ("window_handle", -1),
    ("scenario", "unknown"),
    ("stale_ms", 1),
    ("crosshair_offset_x", float("nan")),
])
def test_invalid_values_are_rejected(field, value):
    with pytest.raises(SettingsError):
        Settings(**{field: value})


def test_typed_settings_reject_wrong_types():
    with pytest.raises(SettingsError):
        Settings(allow_anatomical_head="false")  # type: ignore[arg-type]
    with pytest.raises(SettingsError):
        Settings(capture_source=123)  # type: ignore[arg-type]
    with pytest.raises(SettingsError):
        Settings(monitor_index="1")  # type: ignore[arg-type]


def test_from_dict_ignores_unknown_and_coerces_numbers():
    settings = Settings.from_dict({
        "analysis_fps": "90",
        "confidence_threshold": "0.7",
        "monitor_index": "2",
        "unknown_key": 42,
        "settings_version": 99,
    })
    assert settings.analysis_fps == 90
    assert settings.confidence_threshold == 0.7
    assert settings.monitor_index == 2


def test_legacy_game_fields_are_ignored():
    settings = Settings.from_dict({
        "game_endpoint": "http://127.0.0.1:7777",
        "game_token": "secret",
        "assist_enabled": True,
        "auto_fire_enabled": True,
        "capture_source": "screen",
    })
    assert settings.capture_source == "screen"
    assert not hasattr(settings, "game_endpoint")
    assert not hasattr(settings, "assist_enabled")


def test_store_roundtrip_and_permissions(tmp_path):
    path = tmp_path / "settings.json"
    store = SettingsStore(path)
    store.save(Settings(analysis_fps=90, model_path="/tmp/best.onnx", window_title="Chrome"))
    loaded = SettingsStore(path).load()
    assert loaded.analysis_fps == 90
    assert loaded.model_path == "/tmp/best.onnx"
    assert loaded.window_title == "Chrome"
    if sys.platform != "win32":
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600


def test_broken_file_is_backed_up(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("{not json")
    store = SettingsStore(path)
    loaded = store.load()
    assert loaded.analysis_fps == 60
    assert "could not be loaded" in store.last_error
    assert path.with_suffix(".broken.json").is_file()


def test_reset_writes_defaults(tmp_path):
    store = SettingsStore(tmp_path / "settings.json")
    store.save(Settings(analysis_fps=30))
    settings = store.reset()
    assert settings.analysis_fps == 60
    assert json.loads(store.path.read_text())["analysis_fps"] == 60
