"""Monotonic clock helpers.

All pipeline timestamps use ``time.perf_counter()`` (monotonic, seconds). Wall-clock
time is only used for log lines and benchmark metadata, never for latency math.
"""

from __future__ import annotations

import time


def monotonic_now() -> float:
    """Return the current monotonic time in seconds."""
    return time.perf_counter()


def wallclock_iso() -> str:
    """Return the current UTC wall-clock time as an ISO-8601 string (metadata only)."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
