import json

from aimlab.logging.setup import EventLogger, configure_logging


def test_event_logger_writes_jsonl(tmp_path):
    path = tmp_path / "events.jsonl"
    with EventLogger(path) as log:
        log.log("frame", state="active", target=1, n_det=2)
        log.log("frame", state="available", target=None, n_det=1)
    lines = path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2
    rec = json.loads(lines[0])
    assert rec["event"] == "frame" and rec["state"] == "active" and rec["n_det"] == 2
    assert "t" in rec


def test_configure_logging_returns_logger():
    logger = configure_logging("DEBUG")
    assert logger.name == "aimlab"
