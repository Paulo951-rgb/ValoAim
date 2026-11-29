"""HTTP client for the versioned Unreal bridge.

Security boundaries:
* loopback endpoints only unless ``allow_remote`` is explicitly enabled;
* the shared token is sent as a bearer header, never in the URL;
* commands are refused unless the game reports an authorized training session;
* every command is clamped to ``max_deg_per_tick`` before it leaves AimLab.
"""

from __future__ import annotations

import json
import math
import threading
import time
from dataclasses import replace
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from aimlab.errors import (
    UnrealAuthError,
    UnrealProtocolError,
    UnrealRefusedError,
    UnrealUnavailableError,
)
from aimlab.unreal.protocol import (
    PROTOCOL,
    PROTOCOL_VERSION,
    UnrealAck,
    UnrealHello,
    UnrealSnapshot,
)

_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


class UnrealLink:
    """Synchronous, bounded HTTP client. Safe to share between a detector and sink."""

    def __init__(
        self,
        endpoint: str,
        *,
        auth_token: str = "",
        timeout_ms: float = 500.0,
        allow_remote: bool = False,
        require_training_mode: bool = True,
        max_deg_per_tick: float = 2.0,
    ) -> None:
        if timeout_ms <= 0:
            raise ValueError("timeout_ms must be positive")
        if max_deg_per_tick <= 0:
            raise ValueError("max_deg_per_tick must be positive")
        self.endpoint = self._validate_endpoint(endpoint, allow_remote)
        self.auth_token = auth_token
        self.timeout_s = timeout_ms / 1000.0
        self.require_training_mode = require_training_mode
        self.max_deg_per_tick = float(max_deg_per_tick)
        self.hello_info: UnrealHello | None = None
        self.last_snapshot: UnrealSnapshot | None = None
        self._lock = threading.Lock()

    @staticmethod
    def _validate_endpoint(endpoint: str, allow_remote: bool) -> str:
        value = (endpoint or "").strip()
        if not value:
            raise UnrealProtocolError("Unreal endpoint is empty")
        parsed = urlsplit(value)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise UnrealProtocolError("Unreal endpoint must be an http(s) URL with a host")
        if not allow_remote and parsed.hostname.lower() not in _LOOPBACK_HOSTS:
            raise UnrealProtocolError(
                "Unreal endpoint must be loopback (127.0.0.1/localhost) unless allow_remote is enabled"
            )
        return value.rstrip("/")

    def _url(self, suffix: str) -> str:
        base = self.endpoint
        root = base if base.endswith("/aimlab/v1") else base + "/aimlab/v1"
        return root + suffix

    def _request(self, method: str, suffix: str, payload: dict | None = None) -> dict:
        headers = {"Accept": "application/json"}
        data = None
        if payload is not None:
            data = json.dumps(payload, allow_nan=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if self.auth_token:
            headers["Authorization"] = f"Bearer {self.auth_token}"
        request = Request(self._url(suffix), data=data, headers=headers, method=method)
        try:
            with urlopen(request, timeout=self.timeout_s) as response:
                status = int(getattr(response, "status", 200))
                raw = response.read()
        except HTTPError as exc:
            body = ""
            try:
                body = exc.read().decode("utf-8", "replace")[:300]
            except Exception:  # noqa: BLE001 - best-effort diagnostic only
                pass
            if exc.code in (401, 403):
                raise UnrealAuthError(f"Unreal bridge rejected credentials (HTTP {exc.code})") from exc
            raise UnrealUnavailableError(
                f"Unreal bridge HTTP {exc.code} for {suffix}: {body or exc.reason}"
            ) from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise UnrealUnavailableError(f"cannot reach Unreal bridge at {self.endpoint}: {exc}") from exc
        if status < 200 or status >= 300:
            raise UnrealUnavailableError(f"Unreal bridge HTTP {status} for {suffix}")
        try:
            body = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise UnrealProtocolError("Unreal bridge returned non-JSON data") from exc
        if not isinstance(body, dict):
            raise UnrealProtocolError("Unreal bridge response must be a JSON object")
        return body

    def hello(self) -> UnrealHello:
        info = UnrealHello.from_dict(self._request("GET", "/hello"))
        if info.protocol != PROTOCOL:
            raise UnrealProtocolError(
                f"unsupported protocol {info.protocol!r}; expected {PROTOCOL!r}"
            )
        if info.protocol_version != PROTOCOL_VERSION:
            raise UnrealProtocolError(
                f"unsupported protocol version {info.protocol_version}; expected {PROTOCOL_VERSION}"
            )
        if self.require_training_mode and not info.training_mode:
            raise UnrealRefusedError("the game is not in a training session")
        with self._lock:
            self.hello_info = info
        return info

    def connect(self) -> UnrealHello:
        with self._lock:
            if self.hello_info is not None:
                return self.hello_info
        return self.hello()

    def close(self) -> None:
        with self._lock:
            self.hello_info = None
            self.last_snapshot = None

    def state(self) -> UnrealSnapshot:
        if self.hello_info is None:
            self.connect()
        snap = UnrealSnapshot.from_dict(self._request("GET", "/state"))
        if self.require_training_mode and not snap.training_mode:
            raise UnrealRefusedError("the game stopped reporting a training session")
        with self._lock:
            self.last_snapshot = snap
            if self.hello_info is not None:
                self.hello_info = replace(
                    self.hello_info,
                    training_mode=snap.training_mode,
                    training_authorized=snap.training_authorized,
                )
        return snap

    def heartbeat(self) -> float:
        started = time.perf_counter()
        body = self._request("GET", "/health")
        if body.get("ok") is not True:
            raise UnrealProtocolError("health response must contain ok=true")
        return (time.perf_counter() - started) * 1000.0

    def send_aim(
        self,
        dx_deg: float,
        dy_deg: float,
        *,
        target_id: int | None = None,
        t_capture: float = 0.0,
    ) -> UnrealAck:
        if not (math.isfinite(dx_deg) and math.isfinite(dy_deg)):
            raise UnrealProtocolError("aim command must be finite")
        if self.hello_info is None:
            self.connect()
        assert self.hello_info is not None
        if not self.hello_info.training_authorized:
            raise UnrealRefusedError("the game has not authorized aim commands for this training session")
        dx = max(-self.max_deg_per_tick, min(self.max_deg_per_tick, float(dx_deg)))
        dy = max(-self.max_deg_per_tick, min(self.max_deg_per_tick, float(dy_deg)))
        payload = {
            "dx_deg": dx,
            "dy_deg": dy,
            "target_id": target_id,
            "t_capture": float(t_capture),
            "protocol": PROTOCOL,
        }
        ack = UnrealAck.from_dict(self._request("POST", "/aim", payload))
        if not ack.applied:
            raise UnrealRefusedError(ack.note or "the game refused the aim command")
        return ack
