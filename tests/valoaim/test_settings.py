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
    assert settings.assist_enabled is False
    assert settings.auto_fire_enabled is False


@pytest.mark.parametrize("field,value", [
    ("analysis_fps", 0),
    ("analysis_fps", 241),
    ("confidence_threshold", -0.1),
    ("confidence_threshold", 1.1),
    ("activation_radius_px", 5),
    ("max_distance_m", 0),
    ("input_size", 500),
    ("capture_source", "webcam"),
    ("stale_ms", 1),
    ("fire_interval_ms", 1),
])
def test_invalid_values_are_rejected(field, value):
    with pytest.raises(SettingsError):
        Settings(**{field: value})


def test_typed_settings_reject_wrong_types():
    with pytest.raises(SettingsError):
        Settings(allow_remote_game="false")  # type: ignore[arg-type]
    with pytest.raises(SettingsError):
        Settings(game_endpoint=123)  # type: ignore[arg-type]
    with pytest.raises(SettingsError):
        Settings(capture_region=["0", "0", "640", "360"])  # type: ignore[list-item]


def test_remote_endpoint_requires_explicit_permission():
    with pytest.raises(SettingsError):
        Settings(game_endpoint="http://192.168.1.20:7777")
    settings = Settings(game_endpoint="http://192.168.1.20:7777", allow_remote_game=True)
    assert settings.allow_remote_game


def test_ipv6_loopback_endpoint_is_accepted():
    settings = Settings(game_endpoint="http://[::1]:7777")
    assert settings.game_endpoint.endswith("7777")


def test_capture_region_validation():
    with pytest.raises(SettingsError):
        Settings(capture_region=[10, 10, 5, 20])
    assert Settings(capture_region=[0, 0, 640, 360]).capture_region == [0, 0, 640, 360]


def test_from_dict_ignores_unknown_and_coerces_numbers():
    settings = Settings.from_dict({
        "analysis_fps": "90",
        "confidence_threshold": "0.7",
        "unknown_key": 42,
        "settings_version": 99,
    })
    assert settings.analysis_fps == 90
    assert settings.confidence_threshold == 0.7


def test_store_roundtrip_and_permissions(tmp_path):
    path = tmp_path / "settings.json"
    store = SettingsStore(path)
    store.save(Settings(analysis_fps=90, game_token="secret"))
    loaded = SettingsStore(path).load()
    assert loaded.analysis_fps == 90
    assert loaded.game_token == "secret"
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
