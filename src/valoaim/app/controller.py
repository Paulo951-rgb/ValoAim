"""Application controller: owns the capture/detection pipeline and snapshots.

The GUI never runs detection. It reads the latest snapshot or receives a callback
from this controller. ``start()`` performs explicit self-checks and reports what
failed instead of silently showing fake data.
"""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Callable

from valoaim.app.result import Preview, ProcessResult
from valoaim.capture.base import FrameSource, LatestSlot
from valoaim.capture.factory import (
    build_source,
    describe_capture_support,
    validate_capture_selection,
)
from valoaim.contracts import (
    CrosshairAnalysis,
    Detection,
    Frame,
    MetricsSnapshot,
    ModelInfo,
    Point,
    RunState,
    SourceInfo,
)
from valoaim.detection.engine import DetectionEngine
from valoaim.detection.factory import build_engine
from valoaim.errors import ModelError
from valoaim.head.estimator import HeadConfig, HeadEstimator
from valoaim.metrics.collector import MetricsCollector
from valoaim.settings import Settings, SettingsStore
from valoaim.system import (
    available_onnx_providers,
    describe_hardware,
    provider_device_label,
    select_onnx_providers,
)
from valoaim.targeting.evaluator import CrosshairAnalyzer, CrosshairConfig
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
        scenario: str | None = None,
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
        self.analyzer = CrosshairAnalyzer(CrosshairConfig())
        self.metrics = MetricsCollector()
        self.source: FrameSource | None = None

        self.state = RunState.IDLE
        self.last_error = ""
        self.errors: list[str] = []
        self.model_info: ModelInfo | None = None
        self.source_info: SourceInfo | None = None
        self.latest_snapshot: MetricsSnapshot | None = None
        self.latest_preview: Preview | None = None
        self._last_result: ProcessResult | None = None

        self._slot = LatestSlot()
        self._stop = threading.Event()
        self._capture_finished = threading.Event()
        self._lock = threading.RLock()
        self._capture_thread: threading.Thread | None = None
        self._process_thread: threading.Thread | None = None
        self._callbacks: list[SnapshotCallback] = []
        self._last_frame_t: float | None = None
        self._last_preview_t = 0.0
        self._analysis: CrosshairAnalysis | None = None
        self._crosshair = Point(0.0, 0.0)
        self._frames = 0

    def _head_config(self) -> HeadConfig:
        return HeadConfig(allow_anatomical=self.settings.allow_anatomical_head)

    def update_settings(self, settings: Settings, *, save: bool = True) -> None:
        settings.validate()
        with self._lock:
            self.settings = settings
            if self.engine is not None:
                self.engine.set_confidence(settings.confidence_threshold)
            self.head.config = self._head_config()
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
        capture_ok, capture_detail = validate_capture_selection(self.settings)
        if capture_ok:
            capture_detail = f"{capture_detail} · {capture['note']}"
        checks.append({"name": "Capture", "ok": capture_ok, "detail": capture_detail})

        engine = None
        try:
            engine = build_engine(
                self.settings,
                models_dir=self.models_dir,
                allow_synthetic_fallback=(
                    self.allow_synthetic_fallback
                    and self.settings.capture_source == "synthetic"
                ),
            )
            info = engine.load()
            checks.append({
                "name": "Model",
                "ok": True,
                "detail": (
                    f"{Path(info.path).name} · {info.backend} · {info.device} · "
                    f"{len(info.class_names)} classes"
                ),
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

        providers = available_onnx_providers()
        try:
            selected = select_onnx_providers(self.settings.onnx_provider)
        except ValueError as exc:
            checks.append({"name": "Provider", "ok": False, "detail": str(exc)})
        else:
            label = provider_device_label(selected[0]) if selected else "indisponible"
            dml = "DmlExecutionProvider" in providers
            detail = f"{label} · disponibles : {', '.join(providers) or 'aucun'}"
            if self.settings.onnx_provider == "dml" and not dml:
                checks.append({
                    "name": "Provider",
                    "ok": False,
                    "detail": "DirectML demandé mais onnxruntime-directml n'est pas installé",
                })
            else:
                checks.append({"name": "Provider", "ok": True, "detail": detail})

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
            self._analysis = None
            self._last_result = None
            self.model_info = None
            self.source_info = None
            self.latest_preview = None
            self.metrics.reset()
            self.tracker.reset()
            self.head.reset()
            self.analyzer.reset()
        try:
            engine = build_engine(
                self.settings,
                models_dir=self.models_dir,
                allow_synthetic_fallback=(
                    self.allow_synthetic_fallback
                    and self.settings.capture_source == "synthetic"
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
            source = build_source(
                self.settings, scenario=self.scenario, max_frames=self.max_frames
            )
        except Exception as exc:
            self._fail(f"capture: {type(exc).__name__}: {exc}")
            engine.close()
            return False
        if self._start_aborted():
            source.close()
            engine.close()
            return False
        with self._lock:
            self.engine = engine
            self.source = source
            if self._start_aborted_locked():
                self.engine = self.source = None
                aborted = True
            else:
                # Start the workers while holding the lifecycle lock so a
                # concurrent stop() cannot close resources mid-start.
                self._slot = LatestSlot()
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
            for resource in (source, engine):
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
        for thread in (self._capture_thread, self._process_thread):
            if thread is not None and thread.is_alive():
                thread.join(timeout=3.0)
        self._capture_thread = self._process_thread = None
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
        with self._lock:
            self.state = RunState.IDLE
            self._analysis = None
        self._publish()

    shutdown = stop

    @property
    def running(self) -> bool:
        return self.state in (RunState.RUNNING, RunState.STARTING, RunState.STOPPING)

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
        self._slot.close()

    # --- processing ------------------------------------------------------
    def _crosshair_for(self, frame: Frame) -> Point:
        x = frame.width / 2.0 + float(self.settings.crosshair_offset_x)
        y = frame.height / 2.0 + float(self.settings.crosshair_offset_y)
        return Point(
            max(0.0, min(float(frame.width - 1), x)),
            max(0.0, min(float(frame.height - 1), y)),
        )

    def _process_frame(self, frame: Frame) -> None:
        assert self.engine is not None
        if self._stop.is_set():
            return
        t_start = time.perf_counter()
        if (t_start - frame.t_capture) * 1000.0 > self.settings.stale_ms:
            self.metrics.dropped_stale += 1
            self.metrics.dropped_queue = self._slot.dropped
            with self._lock:
                self._analysis = None
            self._publish()
            return
        t_det0 = time.perf_counter()
        detections: list[Detection] = self.engine.detect(frame)
        t_det1 = time.perf_counter()
        tracks = self.tracker.step(detections, frame.t_capture, frame.size)
        t_track1 = time.perf_counter()
        for track in tracks:
            self.head.update(track, frame.size)
        self.head.prune({track.track_id for track in tracks})
        t_head1 = time.perf_counter()

        crosshair = self._crosshair_for(frame)
        analysis = self.analyzer.analyze(tracks, crosshair, frame.t_capture)
        t_analysis1 = time.perf_counter()

        self._last_frame_t = frame.t_capture

        total_ms = (t_analysis1 - frame.t_capture) * 1000.0
        detect_ms = (t_det1 - t_det0) * 1000.0
        track_ms = (t_track1 - t_det1) * 1000.0
        head_ms = (t_head1 - t_track1) * 1000.0
        analysis_ms = (t_analysis1 - t_head1) * 1000.0
        self.metrics.dropped_queue = self._slot.dropped
        self.metrics.record_frame(
            t_capture=frame.t_capture,
            detect_ms=detect_ms,
            track_ms=track_ms,
            head_ms=head_ms,
            analysis_ms=analysis_ms,
            total_ms=total_ms,
            n_detections=len(detections),
            n_tracks=len(tracks),
            t_now=t_analysis1,
        )

        result = ProcessResult(
            frame_id=frame.frame_id,
            t_capture=frame.t_capture,
            detections=tuple(detections),
            tracks=tuple(tracks),
            analysis=analysis,
            crosshair=crosshair,
            detect_ms=detect_ms,
            track_ms=track_ms,
            head_ms=head_ms,
            analysis_ms=analysis_ms,
            total_ms=total_ms,
            model=self.model_info,
            error=self.last_error,
        )
        self._last_result = result
        self._analysis = analysis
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
            analysis = self._analysis
            snapshot = self.metrics.snapshot(
                run_state=self.state,
                analysis=analysis,
                model=self.model_info,
                source=self.source_info,
                last_error=self.last_error,
                head_method=(analysis.head.method if analysis and analysis.head else None),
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
    def last_result(self) -> ProcessResult | None:
        return self._last_result

    @property
    def frames_processed(self) -> int:
        return self._frames

    def hardware_report(self) -> dict[str, object]:
        return describe_hardware()
