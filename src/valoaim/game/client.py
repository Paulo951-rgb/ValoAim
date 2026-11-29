"""HTTP client for ``valoaim.game.v2``.

Security boundaries:

* loopback endpoints only unless ``allow_remote`` is explicitly enabled;
* the shared token travels in a bearer header, never in the URL;
* commands are refused unless the game reports an authorized training session;
* a connection error invalidates the last state immediately;
* the token is never logged.
"""

from __future__ import annotations

import json
import math
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from valoaim.contracts import AimRequest, FireRequest
from valoaim.errors import (
    GameAuthError,
    GameProtocolError,
    GameRefusedError,
    GameUnavailableError,
)
from valoaim.game.protocol import (
    PROTOCOL,
    PROTOCOL_VERSION,
    SESSION_HEADER,
    AimPayload,
    FireAck,
    FirePayload,
    GameAck,
    GameHello,
    GameState,
)

_LOOPBACK = {"127.0.0.1", "localhost", "::1", "[::1]"}


class GameClient:
    def __init__(
        self,
        endpoint: str,
        *,
        token: str = "",
        timeout_ms: float = 400.0,
        allow_remote: bool = False,
        require_training: bool = True,
    ) -> None:
        if timeout_ms <= 0:
            raise ValueError("timeout_ms must be positive")
        self.endpoint = self._validate_endpoint(endpoint, allow_remote)
        self.token = token
        self.timeout_s = float(timeout_ms) / 1000.0
        self.require_training = bool(require_training)
        self.hello: GameHello | None = None
        self.last_state: GameState | None = None
        self.last_error = ""
        self._failed = False
        self._lock = threading.RLock()

    @staticmethod
    def _validate_endpoint(endpoint: str, allow_remote: bool) -> str:
        value = (endpoint or "").strip()
        if not value:
            raise GameProtocolError("game endpoint is empty")
        parsed = urlsplit(value)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise GameProtocolError("game endpoint must be an http(s) URL with a host")
        if not allow_remote and parsed.hostname.lower() not in _LOOPBACK:
            raise GameProtocolError(
                "game endpoint must be loopback unless allow_remote is enabled"
            )
        return value.rstrip("/")

    def _url(self, path: str) -> str:
        root = self.endpoint if self.endpoint.endswith("/valoaim/v2") else self.endpoint + "/valoaim/v2"
        return root + path

    def _request(
        self,
        method: str,
        path: str,
        payload: dict | None = None,
        *,
        session: str | None = None,
    ) -> dict:
        headers = {"Accept": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if session:
            headers[SESSION_HEADER] = session
        data = None
        if payload is not None:
            data = json.dumps(payload, allow_nan=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = Request(self._url(path), data=data, headers=headers, method=method)
        try:
            with urlopen(request, timeout=self.timeout_s) as response:
                raw = response.read()
        except HTTPError as exc:
            body = ""
            try:
                body = exc.read().decode("utf-8", "replace")[:300]
            except Exception:
                pass
            if exc.code == 401:
                raise GameAuthError("the game rejected the local token") from exc
            if exc.code == 403:
                raise GameRefusedError(f"the game refused the action: {body or exc.reason}") from exc
            if exc.code == 409:
                raise GameProtocolError(f"session or version conflict: {body or exc.reason}") from exc
            if exc.code in (429, 503):
                raise GameUnavailableError(f"game bridge unavailable (HTTP {exc.code}): {body}") from exc
            raise GameProtocolError(f"game bridge HTTP {exc.code}: {body or exc.reason}") from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise GameUnavailableError(f"cannot reach game bridge at {self.endpoint}: {exc}") from exc
        try:
            body = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise GameProtocolError("game bridge returned non-JSON data") from exc
        if not isinstance(body, dict):
            raise GameProtocolError("game bridge response must be a JSON object")
        return body

    def connect(self) -> GameHello:
        with self._lock:
            try:
                hello = GameHello.from_dict(self._request("GET", "/hello"))
            except GameUnavailableError:
                self._failed = True
                raise
            if hello.protocol != PROTOCOL:
                self._failed = True
                raise GameProtocolError(
                    f"unsupported protocol {hello.protocol!r}; expected {PROTOCOL!r}"
                )
            if hello.protocol_version != PROTOCOL_VERSION:
                self._failed = True
                raise GameProtocolError(
                    f"unsupported protocol version {hello.protocol_version}; expected {PROTOCOL_VERSION}"
                )
            if self.require_training and not hello.training_mode:
                self._failed = True
                raise GameRefusedError("the game is not in a training session")
            self.hello = hello
            self._failed = False
            self.last_error = ""
            return hello

    def ensure_connected(self) -> GameHello:
        with self._lock:
            if self.hello is None:
                return self.connect()
            return self.hello

    def state(self) -> GameState:
        with self._lock:
            hello = self.ensure_connected()
            try:
                state = GameState.from_dict(
                    self._request("GET", "/state", session=hello.session_id)
                )
            except GameUnavailableError:
                self._failed = True
                raise
            if state.session_id != hello.session_id:
                self._failed = True
                raise GameProtocolError("state.session_id does not match the negotiated session")
            if self.require_training and not state.training.active:
                self._failed = True
                raise GameRefusedError("the game stopped reporting a training session")
            self.last_state = state
            self.last_error = ""
            return state

    def health(self) -> float:
        started = time.perf_counter()
        body = self._request("GET", "/health")
        if body.get("ok") is not True:
            raise GameProtocolError("health response must contain ok=true")
        return (time.perf_counter() - started) * 1000.0

    def send_aim(self, request: AimRequest) -> GameAck:
        if not (math.isfinite(request.dx_deg) and math.isfinite(request.dy_deg)):
            raise GameProtocolError("aim correction must be finite")
        with self._lock:
            hello = self.ensure_connected()
            if not hello.training_authorized:
                raise GameRefusedError("the game has not authorized aim commands")
            payload = AimPayload(
                session_id=hello.session_id,
                seq=self.last_state.seq if self.last_state else 0,
                timestamp=request.t_capture,
                target_id=request.target_id,
                dx_deg=request.dx_deg,
                dy_deg=request.dy_deg,
            )
            try:
                ack = GameAck.from_dict(
                    self._request("POST", "/aim", payload.to_dict(), session=hello.session_id)
                )
            except GameUnavailableError:
                self._failed = True
                raise
            if not ack.applied:
                raise GameRefusedError(ack.reason or "the game refused the aim command")
            return ack

    def send_fire(self, request: FireRequest) -> FireAck:
        with self._lock:
            hello = self.ensure_connected()
            if not hello.training_authorized:
                raise GameRefusedError("the game has not authorized firing")
            payload = FirePayload(
                session_id=hello.session_id,
                timestamp=request.t_capture,
                target_id=request.target_id,
            )
            try:
                return FireAck.from_dict(
                    self._request("POST", "/fire", payload.to_dict(), session=hello.session_id)
                )
            except GameUnavailableError:
                self._failed = True
                raise

    def probe(self) -> dict[str, object]:
        started = time.perf_counter()
        hello = self.connect()
        state = self.state()
        latency_ms = (time.perf_counter() - started) * 1000.0
        return {
            "hello": hello,
            "state": state,
            "latency_ms": latency_ms,
            "session_id": hello.session_id,
        }

    def close(self) -> None:
        with self._lock:
            self.hello = None
            self.last_state = None
            self._failed = False

    @property
    def connected(self) -> bool:
        with self._lock:
            return self.hello is not None and not self._failed

    @property
    def session_id(self) -> str:
        with self._lock:
            return self.hello.session_id if self.hello else ""

    @property
    def training_active(self) -> bool:
        state = self.last_state
        return bool(state and state.training.active)

    @property
    def training_authorized(self) -> bool:
        state = self.last_state
        if state is not None:
            return state.training.authorized
        return bool(self.hello and self.hello.training_authorized)
