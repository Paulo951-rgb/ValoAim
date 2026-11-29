"""Diagnostic report builder for the GUI and support requests.

The report contains runtime facts (versions, paths, providers, config hash and
counters). It intentionally omits usernames, environment dumps, window titles,
replay paths and image content.
"""

from __future__ import annotations

import json
import platform
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any

from aimlab.clock import wallclock_iso
from aimlab.config.loader import config_hash
from aimlab.config.schema import AppConfig
from aimlab.meta import git_sha, package_versions
from aimlab.system import describe_hardware


def _plain(value: Any) -> Any:
    if is_dataclass(value):
        return {k: _plain(v) for k, v in asdict(value).items()}
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _redacted_config(cfg: AppConfig) -> dict:
    data = cfg.model_dump(mode="json")
    for section, field in (
        ("capture", "replay_path"), ("capture", "window_title"),
        ("detection", "model_path"), ("control", "endpoint"),
        ("control", "auth_token"), ("unreal", "auth_token"), ("logging", "file"),
    ):
        if data.get(section, {}).get(field):
            data[section][field] = "<redacted>"
    return data


def build_diagnostic_report(
    cfg: AppConfig,
    *,
    config_path: str | Path | None = None,
    latest_snapshot: Any | None = None,
    errors: list[str] | None = None,
    run_state: str = "idle",
) -> dict:
    """Build a JSON-serialisable report with no personal data."""
    snap = None
    if latest_snapshot is not None:
        snap = {
            "capture_fps": latest_snapshot.capture_fps,
            "detect_fps": latest_snapshot.detect_fps,
            "latency_total_ms": _plain(latest_snapshot.latency_total_ms),
            "latency_detect_ms": _plain(latest_snapshot.latency_detect_ms),
            "n_detections": latest_snapshot.n_detections,
            "n_tracks": latest_snapshot.n_tracks,
            "assist_state": latest_snapshot.assist_state.value,
            "dropped_stale": latest_snapshot.dropped_stale,
            "dropped_queue": latest_snapshot.dropped_queue,
            "errors": latest_snapshot.errors,
            "resources": _plain(latest_snapshot.resources),
        }
    return {
        "timestamp": wallclock_iso(),
        "git_sha": git_sha(),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "packages": package_versions(),
        "hardware": describe_hardware(),
        "config_hash": config_hash(cfg),
        "config_path": Path(config_path).name if config_path else "",
        "config": _redacted_config(cfg),
        "run_state": run_state,
        "latest_snapshot": snap,
        "recent_errors": list(errors or [])[-20:],
        "notes": [
            "No image content, window titles or replay paths are included.",
            "GPU/VRAM are null when no telemetry source is available.",
        ],
    }


def write_diagnostic_report(report: dict, path: str | Path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    return p
