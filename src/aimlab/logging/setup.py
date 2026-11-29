"""Logging: standard logger setup + a thread-safe JSONL event log."""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path

from aimlab.clock import wallclock_iso


def configure_logging(level: str = "INFO") -> logging.Logger:
    logger = logging.getLogger("aimlab")
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        logger.addHandler(handler)
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    return logger


class EventLogger:
    """Append structured events to a JSONL file (one JSON object per line)."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._fh = self.path.open("a", encoding="utf-8")

    def log(self, event: str, **fields) -> None:
        record = {"t": wallclock_iso(), "event": event, **fields}
        line = json.dumps(record, default=str)
        with self._lock:
            self._fh.write(line + "\n")
            self._fh.flush()

    def close(self) -> None:
        with self._lock:
            if not self._fh.closed:
                self._fh.close()

    def __enter__(self) -> "EventLogger":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
