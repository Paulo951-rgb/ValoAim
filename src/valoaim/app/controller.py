"""Application controller: owns the pipeline, workers and published snapshots.

The GUI never runs detection. It reads the latest snapshot or receives a callback
from this controller. ``start()`` performs explicit self-checks and reports what
failed instead of silently showing fake data.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import replace
from pathlib import Path
from typing import Callable

from valoaim.assist.controller import AssistConfig, AssistController
from valoaim.capture.base import FrameSource, LatestSlot
from valoaim.capture.factory import build_source, describe_capture_support, resolve_source_kind
from valoaim.coordinates import ViewportTransform
from valoaim.contracts import (
    AssistStatus,
    ConnectionState,
    Detection,
    FireStatus,
    Frame,
    MetricsSnapshot,
    ModelInfo,
    Point,
    RunState,
    SourceInfo,
    TargetState,
)
from valoaim.detection.engine import DetectionEngine
from valoaim.detection.factory import build_engine
from valoaim.errors import GameRefusedError, GameUnavailableError, ModelError
from valoaim.fire.controller import FireConfig, TrainingFireController
from valoaim.game.client import GameClient
from valoaim.game.native import merge_native
from valoaim.game.protocol import GameState
from valoaim.head.estimator import HeadConfig, HeadEstimator
from valoaim.metrics.collector import MetricsCollector
from valoaim.settings import Settings, SettingsStore
from valoaim.targeting.evaluator import TargetConfig, TargetEvaluator
from valoaim.tracking.tracker import TargetTracker, TrackingConfig

_log = logging.getLogger("valoaim.app")

SnapshotCallback = Callable[[MetricsSnapshot], None]


class ApplicationController:
    def __init__(
        self,
        settings: Settings | None = None,
        *,
        settings_store: SettingsStore | None = None,
        models_dir: str | Path | None = None,
        scenario: str = "demo",
        max_frames: int | None = None,
        allow_synthetic_fallback: bool = True,
    ) -> None:
        self.store = settings_store or SettingsStore()
        self.settings = settings or self.store.load()
        self.models_dir = models_dir
        self.scenario = scenario
        self.max_frames = max_frames
        self.allow_synthetic_fallback = allow_synthetic_fallback

        self.engine: DetectionEngine | None = None
        self.tracker = TargetTracker(TrackingConfig())
        self.head = HeadEstimator(HeadConfig(allow_anatomical=self.settings.allow_anatomical_head))
        self.evaluator = TargetEvaluator(self._target_config())
        self.assist = AssistController(self._assist_config())
        self.fire = TrainingFireController(self._fire_config())
        self.metrics = MetricsCollector()
        self.game: GameClient | None = None
        self.source: FrameSource | None = None

        self.state = RunState.IDLE
        self.connection = ConnectionState.DISCONNECTED
        self.last_error = ""
        self.errors: list[str] = []
        self.model_info: ModelInfo | None = None
        self.source_info: SourceInfo | None = None
        self.latest_snapshot: MetricsSnapshot | None = None
        self.latest_preview = None
        self._last_result = None

        self._slot = LatestSlot()
        self._stop = threading.Event()
        self._capture_finished = threading.Event()
        self._lock = threading.RLock()
        self._capture_thread: threading.Thread | None = None
        self._process_thread: threading.Thread | None = None
        self._game_thread: threading.Thread | None = None
        self._callbacks: list[SnapshotCallback] = []
        self._game_state: GameState | None = None
        self._game_error = ""
        self._last_frame_t: float | None = None
        self._last_preview_t = 0.0
        self._last_assist = None
        self._last_fire = None
        self._target: TargetState | None = None
        self._crosshair = Point(0.0, 0.0)
        self._frames = 0

    def _target_config(self) -> TargetConfig:
        return TargetConfig(
            activation_radius_px=self.settings.activation_radius_px,
            max_distance_m=self.settings.max_distance_m,
            require_enemy=False,
        )

    def _assist_config(self) -> AssistConfig:
        return AssistConfig(
            enabled=self.settings.assist_enabled,
            gain=self.settings.assist_gain,
            max_step_deg=self.settings.max_correction_deg_per_tick,
            activation_radius_px=self.settings.activation_radius_px,
        )

    def _fire_config(self) -> FireConfig:
        return FireConfig(
            enabled=self.settings.auto_fire_enabled,
            fire_interval_s=self.settings.fire_interval_ms / 1000.0,
            max_distance_m=self.settings.max_distance_m,
        )

    def update_settings(self, settings: Settings, *, save: bool = True) -> None:
        settings.validate()
        with self._lock:
            self.settings = settings
            self.evaluator.config = self._target_config()
            self.assist.config = self._assist_config()
            self.fire.config = self._fire_config()
            if self.engine is not None:
                self.engine.set_confidence(settings.confidence_threshold)
            self.head.config = replace(self.head.config, allow_anatomical=bool(settings.allow_anatomical_head))
        if save:
            self.store.save(settings)

    def reset_settings(self) -> Settings:
        settings = Settings()
        self.update_settings(settings)
        return settings

    def subscribe(self, callback: SnapshotCallback) -> None:
        self._callbacks.append(callback)

    def unsubscribe(self, callback: SnapshotCallback) -> None:
        if callback in self._callbacks:
            self._callbacks.remove(callback)

    # --- self-checks -----------------------------------------------------
    def component_report(self) -> list[dict[str, object]]:
        checks: list[dict[str, object]] = []
        capture = describe_capture_support()
        kind = resolve_source_kind(self.settings)
        if kind == "video" and not self.settings.video_path:
            capture_ok, capture_detail = False, "video source selected but no path configured"
        elif kind == "screen" and not capture["screen_available"]:
            capture_ok, capture_detail = False, str(capture["note"])
        elif kind == "screen" and self.settings.window_title and not capture["wgc_available"]:
            capture_ok, capture_detail = False, "windows-capture is not installed"
        elif kind == "screen" and not self.settings.window_title and not capture["dxcam_available"]:
            capture_ok, capture_detail = False, "dxcam is not installed"
        else:
            capture_ok, capture_detail = True, f"{kind} — {capture['note']}"
        checks.append({"name": "Capture", "ok": capture_ok, "detail": capture_detail})
        engine = None
        try:
            engine = build_engine(
                self.settings,
                models_dir=self.models_dir,
                allow_synthetic_fallback=(
                    self.allow_synthetic_fallback
                    and resolve_source_kind(self.settings) == "synthetic"
                ),
            )
            info = engine.load()
            checks.append({
                "name": "Model",
                "ok": True,
                "detail": f"{Path(info.path).name} · {info.backend} · {info.device} · {len(info.class_names)} classes",
            })
        except ModelError as exc:
            checks.append({"name": "Model", "ok": False, "detail": str(exc)})
        except Exception as exc:
            checks.append({"name": "Model", "ok": False, "detail": f"{type(exc).__name__}: {exc}"})
        finally:
            if engine is not None:
                try:
                    engine.close()
                except Exception:
                    pass
        client = None
        try:
            client = self._make_game_client()
            if client is None:
                checks.append({"name": "Game", "ok": False, "detail": "no endpoint configured"})
            else:
                hello = client.connect()
                checks.append({
                    "name": "Game",
                    "ok": True,
                    "detail": f"{hello.game_name or 'game'} · {hello.game_version} · session {hello.session_id[:8]}",
                })
        except Exception as exc:
            checks.append({"name": "Game", "ok": False, "detail": f"{type(exc).__name__}: {exc}"})
        finally:
            if client is not None:
                client.close()
        checks.append({
            "name": "Interface",
            "ok": True,
            "detail": "3 pages · PySide6 · offscreen-testable",
        })
        return checks

    # --- lifecycle -------------------------------------------------------
    def start(self) -> bool:
        if self.state is RunState.ERROR:
            self.stop()
        with self._lock:
            if self.state in (RunState.RUNNING, RunState.STARTING, RunState.STOPPING):
                return False
            self.state = RunState.STARTING
            self.last_error = ""
            self.errors.clear()
            self._stop.clear()
            self._capture_finished.clear()
            self._frames = 0
            self._last_frame_t = None
            self._game_state = None
            self._game_error = ""
            self._target = None
            self._last_assist = None
            self._last_fire = None
            self._last_result = None
            self.model_info = None
            self.source_info = None
            self.latest_preview = None
            self.metrics.reset()
            self.tracker.reset()
            self.head.reset()
            self.evaluator.reset()
            self.assist.reset()
            self.fire.reset()
        try:
            engine = build_engine(
                self.settings,
                models_dir=self.models_dir,
                allow_synthetic_fallback=(
                    self.allow_synthetic_fallback
                    and resolve_source_kind(self.settings) == "synthetic"
                ),
            )
            self.model_info = engine.load()
        except Exception as exc:
            self._fail(f"model: {type(exc).__name__}: {exc}")
            return False
        if self._start_aborted():
            engine.close()
            return False
        try:
            source = build_source(self.settings, scenario=self.scenario, max_frames=self.max_frames)
        except Exception as exc:
            self._fail(f"capture: {type(exc).__name__}: {exc}")
            engine.close()
            return False
        if self._start_aborted():
            source.close()
            engine.close()
            return False
        try:
            game = self._make_game_client()
        except Exception as exc:
            self._fail(f"game: {type(exc).__name__}: {exc}")
            source.close()
            engine.close()
            return False
        if self._start_aborted():
            if game is not None:
                game.close()
            source.close()
            engine.close()
            return False
        with self._lock:
            self.engine = engine
            self.source = source
            self.game = game
            if self._start_aborted_locked():
                self.engine = self.source = self.game = None
                aborted = True
            else:
                # Start the workers while holding the lifecycle lock so a
                # concurrent stop() cannot close resources mid-start.
                self._slot = LatestSlot()
                if game is not None:
                    self._game_thread = threading.Thread(
                        target=self._game_loop, daemon=True, name="valoaim-game"
                    )
                    self._game_thread.start()
                self._capture_thread = threading.Thread(
                    target=self._capture_loop, daemon=True, name="valoaim-capture"
                )
                self._process_thread = threading.Thread(
                    target=self._process_loop, daemon=True, name="valoaim-process"
                )
                self._capture_thread.start()
                self._process_thread.start()
                self.state = RunState.RUNNING
                aborted = False
        if aborted:
            for resource in (game, source, engine):
                if resource is not None:
                    try:
                        resource.close()
                    except Exception:
                        pass
            return False
        self._publish()
        return True

    def _start_aborted_locked(self) -> bool:
        return self._stop.is_set() or self.state is not RunState.STARTING

    def _start_aborted(self) -> bool:
        with self._lock:
            return self._start_aborted_locked()

    def stop(self) -> None:
        with self._lock:
            if self.state in (RunState.IDLE, RunState.STOPPING):
                return
            self.state = RunState.STOPPING
        self._stop.set()
        self._slot.close()
        for thread in (self._capture_thread, self._process_thread, self._game_thread):
            if thread is not None and thread.is_alive():
                thread.join(timeout=3.0)
        self._capture_thread = self._process_thread = self._game_thread = None
        if self.source is not None:
            try:
                self.source.close()
            except Exception:
                pass
            self.source = None
        if self.engine is not None:
            try:
                self.engine.close()
            except Exception:
                pass
            self.engine = None
        if self.game is not None:
            self.game.close()
            self.game = None
        with self._lock:
            self._game_state = None
            self.connection = ConnectionState.DISCONNECTED
            self.state = RunState.IDLE
            self._target = None
            self._last_assist = None
            self._last_fire = None
        self._publish()

    shutdown = stop

    @property
    def running(self) -> bool:
        return self.state in (RunState.RUNNING, RunState.STARTING, RunState.STOPPING)

    def _make_game_client(self) -> GameClient | None:
        endpoint = (self.settings.game_endpoint or "").strip()
        if not endpoint:
            return None
        return GameClient(
            endpoint,
            token=self.settings.game_token,
            timeout_ms=400.0,
            allow_remote=self.settings.allow_remote_game,
            require_training=False,
        )

    # --- workers ---------------------------------------------------------
    def _capture_loop(self) -> None:
        assert self.source is not None
        next_t = time.perf_counter()
        try:
            info = self.source.open()
            self.source_info = info
            while not self._stop.is_set():
                frame = self.source.read()
                if frame is None:
                    if self.source.info.is_live:
                        time.sleep(0.002)
                        continue
                    break
                self._slot.put(frame)
                period = 1.0 / max(1, self.settings.analysis_fps)
                next_t += period
                sleep_s = next_t - time.perf_counter()
                if sleep_s > 0:
                    time.sleep(sleep_s)
                else:
                    next_t = time.perf_counter()
        except Exception as exc:
            self._record_error(f"capture: {type(exc).__name__}: {exc}")
            self._stop.set()
            with self._lock:
                self.state = RunState.ERROR
            self._publish()
        finally:
            self._capture_finished.set()
            self._slot.close()

    @property
    def capture_finished(self) -> bool:
        return self._capture_finished.is_set()

    def _process_loop(self) -> None:
        while not self._stop.is_set():
            if self.max_frames is not None and self._frames >= self.max_frames:
                break
            frame = self._slot.get(0.2)
            if frame is None:
                if self._slot.closed:
                    break
                continue
            try:
                self._process_frame(frame)
            except Exception as exc:
                self._record_error(f"processing: {type(exc).__name__}: {exc}")
                if isinstance(exc, (GameUnavailableError, GameRefusedError)):
                    self.connection = ConnectionState.ERROR
                with self._lock:
                    self._game_state = None
        self._slot.close()

    def _game_loop(self) -> None:
        assert self.game is not None
        client = self.game
        while not self._stop.is_set():
            try:
                if not client.connected:
                    client.connect()
                state = client.state()
                with self._lock:
                    self._game_state = state
                    self._game_error = ""
                    self.connection = (
                        ConnectionState.TRAINING_READY
                        if state.training.active and state.training.authorized
                        else ConnectionState.CONNECTED
                    )
            except Exception as exc:
                with self._lock:
                    self._game_state = None
                    self._game_error = f"{type(exc).__name__}: {exc}"
                    self.connection = ConnectionState.ERROR
                try:
                    client.close()
                except Exception:
                    pass
                self._stop.wait(0.5)
            else:
                self._stop.wait(0.05)

    # --- processing ------------------------------------------------------
    def _process_frame(self, frame: Frame) -> None:
        assert self.engine is not None
        if self._stop.is_set():
            return
        t_start = time.perf_counter()
        if (t_start - frame.t_capture) * 1000.0 > self.settings.stale_ms:
            self.metrics.dropped_stale += 1
            self.metrics.dropped_queue = self._slot.dropped
            with self._lock:
                self._target = None
                self._last_assist = None
                self._last_fire = None
            self._publish()
            return
        with self._lock:
            game_state = self._game_state
        if game_state is not None and (self.game is None or not self.game.connected):
            # Never let a frame that started before a disconnect keep acting on
            # the previous native target.
            game_state = None
            with self._lock:
                self._game_state = None
        t_det0 = time.perf_counter()
        detections: list[Detection] = self.engine.detect(frame)
        t_det1 = time.perf_counter()
        if game_state is not None and not self.settings.capture_region:
            detections = merge_native(detections, game_state, frame.size)
        tracks = self.tracker.step(detections, frame.t_capture, frame.size)
        for track in tracks:
            self.head.update(track, frame.size)
        self.head.prune({track.track_id for track in tracks})
        t_track1 = time.perf_counter()

        if game_state is not None and not self.settings.capture_region:
            transform = ViewportTransform(
                viewport_width=game_state.camera.width,
                viewport_height=game_state.camera.height,
                frame_width=frame.width,
                frame_height=frame.height,
            )
            crosshair = transform.viewport_to_frame(game_state.camera.crosshair)
        else:
            crosshair = Point(frame.width / 2.0, frame.height / 2.0)
        self.evaluator.config = replace(
            self.evaluator.config,
            require_enemy=bool(game_state and game_state.training.active),
        )
        target = self.evaluator.evaluate(tracks, crosshair, frame.t_capture)

        dt = frame.dt or (
            (frame.t_capture - self._last_frame_t) if self._last_frame_t is not None else 1.0 / self.settings.analysis_fps
        )
        self._last_frame_t = frame.t_capture

        assist_decision = self.assist.update(
            target=target,
            crosshair=crosshair,
            camera=game_state.camera if game_state is not None else None,
            training=game_state.training if game_state is not None else None,
            game_connected=bool(self.game is not None and self.game.connected),
            t_capture=frame.t_capture,
            dt=max(1e-3, min(0.25, dt)),
            enabled=self.settings.assist_enabled,
            frame_size=frame.size,
        )
        if assist_decision.active and assist_decision.request is not None and self.game is not None:
            try:
                self.game.send_aim(assist_decision.request)
                self.metrics.corrections_applied += 1
            except GameUnavailableError as exc:
                self._record_error(f"aim: {exc}")
                self.connection = ConnectionState.ERROR
            except Exception as exc:
                self._record_error(f"aim refused: {exc}")

        fire_decision = self.fire.update(
            target=target,
            training=game_state.training if game_state is not None else None,
            player=game_state.player if game_state is not None else None,
            now=frame.t_capture,
            enabled=self.settings.auto_fire_enabled,
        )
        if fire_decision.should_fire and fire_decision.request is not None and self.game is not None:
            try:
                ack = self.game.send_fire(fire_decision.request)
                if ack.fired:
                    self.metrics.shots_fired += 1
                    self.fire.mark_fired(frame.t_capture)
                else:
                    self.fire.mark_attempt(frame.t_capture)
            except GameUnavailableError as exc:
                self._record_error(f"fire: {exc}")
                self.connection = ConnectionState.ERROR
                self.fire.mark_attempt(frame.t_capture)
            except Exception as exc:
                self._record_error(f"fire refused: {exc}")
                self.fire.mark_attempt(frame.t_capture)

        t_end = time.perf_counter()
        detect_ms = (t_det1 - t_det0) * 1000.0
        track_ms = (t_track1 - t_det1) * 1000.0
        total_ms = (t_end - frame.t_capture) * 1000.0
        self.metrics.corrections_requested = self.assist.corrections_requested
        self.metrics.dropped_queue = self._slot.dropped
        self.metrics.record_frame(
            t_capture=frame.t_capture,
            detect_ms=detect_ms,
            track_ms=track_ms,
            total_ms=total_ms,
            n_detections=len(detections),
            n_tracks=len(tracks),
            t_now=t_end,
        )
        from valoaim.app.result import Preview, ProcessResult

        result = ProcessResult(
            frame_id=frame.frame_id,
            t_capture=frame.t_capture,
            detections=tuple(detections),
            tracks=tuple(tracks),
            target=target,
            assist=assist_decision,
            fire=fire_decision,
            crosshair=crosshair,
            detect_ms=detect_ms,
            track_ms=track_ms,
            total_ms=total_ms,
            model=self.model_info,
            game=game_state,
            error=self._game_error,
        )
        self._last_result = result
        self._target = target
        self._last_assist = assist_decision
        self._last_fire = fire_decision
        self._crosshair = crosshair
        self._frames += 1
        now = time.perf_counter()
        if now - self._last_preview_t >= 0.05:
            self.latest_preview = Preview(image=frame.image.copy(), result=result)
            self._last_preview_t = now
        self._publish()

    # --- publishing ------------------------------------------------------
    def _record_error(self, message: str) -> None:
        _log.warning("%s", message)
        with self._lock:
            self.last_error = message
            self.errors.append(message)
            if len(self.errors) > 50:
                del self.errors[: len(self.errors) - 50]
            self.metrics.errors += 1

    def _fail(self, message: str) -> None:
        self._record_error(message)
        with self._lock:
            self.state = RunState.ERROR
        self._publish()

    def snapshot(self) -> MetricsSnapshot:
        with self._lock:
            game_state = self._game_state
            snapshot = self.metrics.snapshot(
                run_state=self.state,
                connection=self.connection,
                target=self._target,
                assist_status=(
                    self._last_assist.status if self._last_assist is not None else AssistStatus.DISABLED
                ),
                fire_status=(self._last_fire.status if self._last_fire is not None else FireStatus.DISABLED),
                model=self.model_info,
                source=self.source_info,
                last_error=self.last_error,
                head_method=self._target.head.method if self._target and self._target.head else None,
                native_actors=len(game_state.actors) if game_state is not None else 0,
                training_active=bool(game_state and game_state.training.active),
                training_authorized=bool(game_state and game_state.training.authorized),
                game_name=(game_state.game_name if game_state is not None else ""),
            )
            self.latest_snapshot = snapshot
            return snapshot

    def _publish(self) -> None:
        snapshot = self.snapshot()
        for callback in list(self._callbacks):
            try:
                callback(snapshot)
            except Exception:
                _log.exception("snapshot callback failed")

    def export_stats(self, path: str | Path) -> Path:
        return self.metrics.export_json(path)

    @property
    def last_result(self):
        return self._last_result

    @property
    def frames_processed(self) -> int:
        return self._frames
