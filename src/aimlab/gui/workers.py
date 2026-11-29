"""Background workers for live processing and benchmarks.

Workers run in a ``QThread`` and communicate only through Qt signals. Every value
they publish comes from a real pipeline frame or a real scenario evaluation.
"""

from __future__ import annotations

import logging
import threading
from typing import Callable

from PySide6.QtCore import QObject, Signal, Slot

from aimlab.analysis import analyze_path
from aimlab.capture.factory import make_source
from aimlab.control.activation import Activation
from aimlab.clock import monotonic_now
from aimlab.config.schema import AppConfig
from aimlab.pipeline import ProcessResult
from aimlab.evaluation import evaluate_scenario
from aimlab.pipeline import build_pipeline
from aimlab.runner import ThreadedRunner
from aimlab.sim.scenarios import build_scenario

_log = logging.getLogger("aimlab.gui.worker")


class RunWorker(QObject):
    preview = Signal(object, object)       # Frame, ProcessResult
    stats = Signal(object, object)         # MetricsSnapshot, ProcessResult | None
    info_ready = Signal(object)            # SourceInfo
    error = Signal(str)
    run_finished = Signal(int)             # processed frames

    def __init__(
        self,
        cfg: AppConfig,
        source_name: str,
        scenario_name: str,
        replay_path: str,
        hold: bool = True,
        max_frames: int | None = None,
        preview_interval_s: float = 0.04,
        stats_interval_s: float = 0.10,
        activation: Activation | None = None,
    ) -> None:
        super().__init__()
        self.cfg = cfg.model_copy(deep=True)
        self.source_name = source_name
        self.scenario_name = scenario_name
        self.replay_path = replay_path
        self.max_frames = max_frames
        self.preview_interval_s = preview_interval_s
        self.stats_interval_s = stats_interval_s
        self._stop = threading.Event()
        self._hold = threading.Event()
        if hold:
            self._hold.set()
        self.activation = activation
        self.pipeline = None
        self.source = None
        self._runner: ThreadedRunner | None = None
        self._last_result: ProcessResult | None = None
        self._last_preview = 0.0
        self._last_stats = 0.0

    def request_stop(self) -> None:
        self._stop.set()
        if self._runner is not None:
            self._runner.stop()

    def set_hold(self, hold: bool) -> None:
        if hold:
            self._hold.set()
        else:
            self._hold.clear()

    def _is_held(self) -> bool:
        if self._hold.is_set():
            return True
        return bool(self.activation and self.activation.available and self.activation.pressed())

    def _build_source(self):
        cfg = self.cfg.capture.model_copy(deep=True)
        cfg.source = self.source_name
        cfg.replay_path = self.replay_path
        if self.source_name == "synthetic":
            scenario = build_scenario(self.scenario_name)
            return make_source(cfg, scene=scenario.scene, max_frames=self.max_frames,
                               on_frame=scenario.on_frame, unreal=self.cfg.unreal)
        return make_source(cfg, max_frames=self.max_frames, unreal=self.cfg.unreal)

    @Slot()
    def run(self) -> None:
        processed = 0
        try:
            self.pipeline = build_pipeline(
                self.cfg,
                player_hold_fn=self._is_held,
                enabled_fn=lambda: True,
            )
            self.source = self._build_source()
            self._runner = ThreadedRunner(
                self.pipeline,
                self.source,
                max_frames=self.max_frames,
                on_result=self._on_result,
                on_info=self.info_ready.emit,
                on_error=self.error.emit,
            )
            processed = self._runner.run(join_timeout=30.0)
            if self.pipeline is not None:
                self.stats.emit(self.pipeline.snapshot(), self._last_result)
        except Exception as exc:  # noqa: BLE001 - surfaced in the GUI with context
            _log.exception("run failed")
            self.error.emit(f"{type(exc).__name__}: {exc}")
        finally:
            _log.info("run finished: %d frames", processed)
            self.run_finished.emit(processed)

    def _on_result(self, frame, result: ProcessResult) -> None:
        self._last_result = result
        now = monotonic_now()
        if now - self._last_preview >= self.preview_interval_s:
            self.preview.emit(frame, result)
            self._last_preview = now
        if now - self._last_stats >= self.stats_interval_s:
            if self.pipeline is not None:
                self.stats.emit(self.pipeline.snapshot(), result)
            self._last_stats = now


class AnalysisWorker(QObject):
    """Run the offline image/video analyzer off the GUI thread."""

    finished = Signal(object)  # AnalysisReport
    error = Signal(str)

    def __init__(self, cfg: AppConfig, input_path: str, output_dir: str,
                 max_frames: int | None = None) -> None:
        super().__init__()
        self.cfg = cfg.model_copy(deep=True)
        self.input_path = input_path
        self.output_dir = output_dir
        self.max_frames = max_frames

    @Slot()
    def run(self) -> None:
        try:
            report = analyze_path(self.input_path, self.cfg, self.output_dir,
                                  max_frames=self.max_frames, annotate=True)
            self.finished.emit(report)
        except Exception as exc:  # noqa: BLE001
            _log.exception("analysis failed")
            self.error.emit(f"{type(exc).__name__}: {exc}")


class UnrealProbeWorker(QObject):
    """Probe the Unreal bridge without sending any aim command."""

    finished = Signal(object)
    error = Signal(str)

    def __init__(self, cfg) -> None:
        super().__init__()
        self.cfg = cfg.model_copy(deep=True)

    @Slot()
    def run(self) -> None:
        from aimlab.unreal.client import UnrealLink

        link = UnrealLink(
            self.cfg.endpoint,
            auth_token=self.cfg.auth_token,
            timeout_ms=self.cfg.timeout_ms,
            allow_remote=self.cfg.allow_remote,
            require_training_mode=self.cfg.require_training_mode,
            max_deg_per_tick=self.cfg.max_deg_per_tick,
        )
        try:
            hello = link.hello()
            snap = link.state()
            latency = link.heartbeat()
            self.finished.emit({
                "hello": hello,
                "snapshot": snap,
                "heartbeat_ms": latency,
            })
        except Exception as exc:  # noqa: BLE001 - shown with context in the GUI
            _log.exception("Unreal probe failed")
            self.error.emit(f"{type(exc).__name__}: {exc}")
        finally:
            link.close()


class BenchmarkWorker(QObject):
    """Run the selected mandatory scenarios, one after another, off the GUI thread."""

    progress = Signal(str, int, int)       # scenario, completed, total
    result = Signal(object)                # ScenarioReport
    error = Signal(str)
    benchmark_finished = Signal(object)    # dict[name] = report dict

    def __init__(self, cfg: AppConfig, scenarios: list[str], max_frames: int | None = None) -> None:
        super().__init__()
        self.cfg = cfg.model_copy(deep=True)
        self.scenarios = list(scenarios)
        self.max_frames = max_frames
        self._stop = threading.Event()
        self._cancel: Callable[[], bool] = self._stop.is_set

    def request_stop(self) -> None:
        self._stop.set()

    @Slot()
    def run(self) -> None:
        reports: dict[str, dict] = {}
        total = len(self.scenarios)
        try:
            for i, name in enumerate(self.scenarios):
                if self._stop.is_set():
                    break
                self.progress.emit(name, i, total)
                scenario = build_scenario(name)
                report = evaluate_scenario(self.cfg, scenario, max_frames=self.max_frames)
                reports[name] = report.to_dict()
                self.result.emit(report)
            self.progress.emit("done", len(reports), total)
            self.benchmark_finished.emit(reports)
        except Exception as exc:  # noqa: BLE001
            _log.exception("benchmark failed")
            self.error.emit(f"{type(exc).__name__}: {exc}")
            self.benchmark_finished.emit(reports)

