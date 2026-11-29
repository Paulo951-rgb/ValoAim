"""Reference HTTP/JSON aim-command transport.

This is a *transport* adapter, not a claim that the test game exposes this API. It
defines a minimal, documented contract that the game developers can implement (or
that a local test harness can expose):

Request (POST ``endpoint``)::

    {"dx_counts": 12.0, "dy_counts": -3.0, "t_capture": 1234.567, "command_id": "..."}

Response (2xx, JSON object)::

    {"applied": true, "note": "optional"}

The sink only reports ``applied=True`` when the server explicitly confirms it. A
timeout, HTTP error, malformed response or ``applied=false`` is surfaced; it is never
silently converted into a successful movement. The official ``game_api`` backend
remains reserved for the game's documented interface.
"""

from __future__ import annotations

import json
import math
from dataclasses import replace
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from aimlab.contracts import AimCommand
from aimlab.control.base import AimSink
from aimlab.errors import ControlError, NotConfiguredError


class HttpJsonGameApiSink(AimSink):
    """Deliver relative mouse counts over an HTTP JSON endpoint."""

    name = "http_json"
    validated_here = True
    validated_on_target = False

    def __init__(
        self,
        endpoint: str,
        max_counts_per_tick: float = 2000.0,
        *,
        timeout_ms: float = 250.0,
        auth_token: str = "",
    ) -> None:
        if max_counts_per_tick <= 0:
            raise ValueError("max_counts_per_tick must be positive")
        self.endpoint = endpoint
        self.max_counts_per_tick = max_counts_per_tick
        self.timeout_s = max(0.001, timeout_ms / 1000.0)
        self.auth_token = auth_token

    def apply(self, command: AimCommand) -> AimCommand:
        if not self.endpoint:
            raise NotConfiguredError("HttpJsonGameApiSink: endpoint is empty")
        dx = max(-self.max_counts_per_tick, min(self.max_counts_per_tick, float(command.dx_counts)))
        dy = max(-self.max_counts_per_tick, min(self.max_counts_per_tick, float(command.dy_counts)))
        if not (math.isfinite(dx) and math.isfinite(dy)):
            raise ControlError("HttpJsonGameApiSink: non-finite command")
        payload = {
            "dx_counts": dx,
            "dy_counts": dy,
            "t_capture": command.t_capture,
            "command_id": f"{command.t_capture:.9f}",
        }
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.auth_token:
            headers["Authorization"] = f"Bearer {self.auth_token}"
        request = Request(
            self.endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urlopen(request, timeout=self.timeout_s) as response:
                status = int(getattr(response, "status", 200))
                raw = response.read()
        except HTTPError as exc:
            raise ControlError(f"HTTP {exc.code} from {self.endpoint}") from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise ControlError(f"cannot reach {self.endpoint}: {exc}") from exc
        if status < 200 or status >= 300:
            raise ControlError(f"HTTP {status} from {self.endpoint}")
        try:
            body = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ControlError("game API returned a non-JSON response") from exc
        if not isinstance(body, dict) or not isinstance(body.get("applied"), bool):
            raise ControlError("game API response must contain a boolean 'applied' field")
        note = str(body.get("note", "http_json"))
        return replace(command, dx_counts=dx, dy_counts=dy, applied=bool(body["applied"]), note=note)
