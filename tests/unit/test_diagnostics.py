from __future__ import annotations

import json
from pathlib import Path

from aimlab.config.schema import AppConfig
from aimlab.diagnostics import build_diagnostic_report, write_diagnostic_report


def test_diagnostic_report_redacts_paths_and_titles(tmp_path: Path):
    cfg = AppConfig()
    cfg.capture.replay_path = "/home/alice/secret/replay.mp4"
    cfg.capture.window_title = "Alice's Game Window"
    cfg.detection.model_path = "/home/alice/secret/model.onnx"
    cfg.control.endpoint = "https://alice:token@example.invalid"
    cfg.logging.file = "/home/alice/secret/aimlab.log"
    report = build_diagnostic_report(cfg, config_path="/home/alice/.config/aimlab.yaml",
                                     errors=["boom"])
    dumped = json.dumps(report)
    assert "alice" not in dumped
    assert "Alice's Game Window" not in dumped
    assert "secret" not in dumped
    assert report["config"]["capture"]["replay_path"] == "<redacted>"
    assert report["config"]["capture"]["window_title"] == "<redacted>"
    assert report["config_path"] == "aimlab.yaml"
    assert report["recent_errors"] == ["boom"]

    out = write_diagnostic_report(report, tmp_path / "diag.json")
    assert json.loads(out.read_text(encoding="utf-8"))["run_state"] == "idle"
