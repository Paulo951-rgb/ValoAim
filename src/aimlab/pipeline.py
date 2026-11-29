"""Pipeline integration: capture -> detect -> track -> head -> select -> aim -> sink.

Two entry points:

* ``Pipeline.process_frame`` — pure, synchronous single-frame step returning every
  intermediate result (used by tests, validation and benchmarks).
* ``Pipeline.run`` — drives a ``FrameSource`` to exhaustion with optional real-time
  pacing, updating metrics.

Staleness: a frame older than ``stale_ms`` at processing time is rejected before
detection (no wasted work) and counted. Corrections always carry the frame's
capture timestamp.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

import cv2

from aimlab.clock import monotonic_now
from aimlab.config.schema import AppConfig
from aimlab.contracts import (
    AimCommand,
    AssistState,
    Detection,
    Frame,
    MetricsSnapshot,
    TargetState,
    Track,
)
from aimlab.control.assist import AssistStateMachine
from aimlab.control.base import AimSink
from aimlab.control.factory import make_sink
from aimlab.detection.base import Detector
from aimlab.detection.factory import make_detector
from aimlab.head.estimator import HeadEstimator
from aimlab.head.factory import make_head_estimator
from aimlab.math.aim_engine import AimEngine, AimResult
from aimlab.math.factory import make_engine
from aimlab.metrics.aggregator import PipelineMetrics
from aimlab.target.factory import make_selector
from aimlab.target.selector import TargetSelector
from aimlab.tracking.bytetrack import ByteTracker
from aimlab.tracking.cmc import estimate_translation
from aimlab.tracking.factory import make_tracker

CrosshairFn = Callable[[Frame], tuple[float, float]]
BoolFn = Callable[[], bool]


@dataclass(frozen=True, slots=True)
class ProcessResult:
    t_capture: float
    dropped_stale: bool
    detections: tuple[Detection, ...]
    tracks: tuple[Track, ...]
    target: TargetState | None
    assist_state: AssistState
    aim: AimResult | None
    command: AimCommand | None
    latency_capture_ms: float
    latency_detect_ms: float
    latency_math_ms: float
    latency_total_ms: float
    dt: float = 0.0


def center_crosshair(frame: Frame) -> tuple[float, float]:
    return frame.width / 2.0, frame.height / 2.0


class Pipeline:
    def __init__(
        self,
        cfg: AppConfig,
        detector: Detector,
        tracker: ByteTracker,
        head: HeadEstimator,
        selector: TargetSelector,
        engine: AimEngine,
        sink: AimSink,
        *,
        crosshair_fn: CrosshairFn = center_crosshair,
        player_hold_fn: BoolFn | None = None,
        enabled_fn: BoolFn | None = None,
        metrics: PipelineMetrics | None = None,
    ) -> None:
        self.cfg = cfg
        self.detector = detector
        self.tracker = tracker
        self.head = head
        self.selector = selector
        self.engine = engine
        self.sink = sink
        self.crosshair_fn = crosshair_fn
        self.player_hold_fn = player_hold_fn
        self.enabled_fn = enabled_fn
        self.stale_ms = cfg.capture.stale_ms
        self.assist = AssistStateMachine(cfg.control.require_player_hold)
        self.metrics = metrics or PipelineMetrics(cfg.performance.metrics_window)
        self._last_t: float | None = None
        self._last_result: ProcessResult | None = None
        self._last_head: tuple[int, float, float, float] | None = None
        self._prev_gray = None

    def open(self) -> None:
        """Acquire detector resources (model/session). Idempotent at caller level."""
        self.detector.open()

    def close(self) -> None:
        """Release detector and sink resources. Safe after a failed open()."""
        try:
            self.detector.close()
        finally:
            self.sink.close()

    def reset(self) -> None:
        self.tracker.reset()
        self.head.reset()
        self.selector.reset()
        self.engine.reset()
        self.assist.reset()
        self._last_t = None
        self._last_head = None
        self._prev_gray = None

    def _dt(self, frame: Frame) -> float:
        if frame.dt is not None:
            dt = frame.dt
        elif self._last_t is None:
            dt = 1.0 / self.cfg.performance.analysis_fps
        else:
            dt = frame.t_capture - self._last_t
        self._last_t = frame.t_capture
        return max(1e-3, min(dt, 0.2))

    def process_frame(self, frame: Frame) -> ProcessResult:
        t_start = monotonic_now()
        if (t_start - frame.t_capture) * 1000.0 > self.stale_ms:
            self.metrics.dropped_stale += 1
            self.metrics.frames += 1
            res = ProcessResult(
                t_capture=frame.t_capture,
                dropped_stale=True,
                detections=(),
                tracks=(),
                target=None,
                assist_state=self.assist.state,
                aim=None,
                command=None,
                latency_capture_ms=(t_start - frame.t_capture) * 1000.0,
                latency_detect_ms=0.0,
                latency_math_ms=0.0,
                latency_total_ms=(monotonic_now() - frame.t_capture) * 1000.0,
            )
            self._last_result = res
            return res

        t_det0 = monotonic_now()
        detections = self.detector.detect(frame)
        t_det1 = monotonic_now()

        camera_motion = None
        if self.cfg.tracking.camera_motion:
            gray = cv2.cvtColor(frame.image, cv2.COLOR_BGR2GRAY) if frame.image.ndim == 3 else frame.image
            if self._prev_gray is not None:
                camera_motion = estimate_translation(
                    self._prev_gray,
                    gray,
                    max_size=self.cfg.tracking.cmc_max_size,
                    min_response=self.cfg.tracking.cmc_min_response,
                )
            self._prev_gray = gray.copy()
        tracks = self.tracker.step(
            list(detections), frame.t_capture, (frame.width, frame.height), camera_motion
        )
        tracks = [
            self.head.update(tr, {name: (x, y, conf) for name, x, y, conf in tr.keypoints}
                             if tr.keypoints else None)
            for tr in tracks
        ]
        self.head.prune({tr.track_id for tr in tracks})

        cx, cy = self.crosshair_fn(frame)
        target = self.selector.select(tracks, cx, cy, frame.t_capture)
        player_hold = self.player_hold_fn() if self.player_hold_fn is not None else True
        enabled = self.enabled_fn() if self.enabled_fn is not None else True
        state = self.assist.update(player_hold=player_hold, target=target, stale=False, enabled=enabled)

        aim: AimResult | None = None
        command: AimCommand | None = None
        dt_used = 0.0
        head_vx = 0.0
        head_vy = 0.0
        if target.valid and target.track_id is not None and target.head_x is not None and target.head_y is not None:
            if self._last_head is not None and self._last_head[0] == target.track_id:
                _, lx, ly, lt = self._last_head
                elapsed = target.t_capture - lt
                if elapsed > 1e-4:
                    head_vx = max(-10000.0, min(10000.0, (target.head_x - lx) / elapsed))
                    head_vy = max(-10000.0, min(10000.0, (target.head_y - ly) / elapsed))
            self._last_head = (target.track_id, target.head_x, target.head_y, target.t_capture)
        else:
            self._last_head = None
        t_math0 = monotonic_now()
        if state == AssistState.ACTIVE and target.valid and target.head_x is not None and target.head_y is not None:
            dt_used = self._dt(frame)
            aim = self.engine.update(
                crosshair_x=cx,
                crosshair_y=cy,
                head_x=target.head_x,
                head_y=target.head_y,
                frame_width=frame.width,
                frame_height=frame.height,
                t_capture=frame.t_capture,
                dt=dt_used,
                stale=False,
                head_vx=head_vx,
                head_vy=head_vy,
            )
            degrees_ok = bool(getattr(self.sink, "supports_degrees", False)) and aim.step_deg is not None
            if aim.counts is not None or degrees_ok:
                counts = aim.counts or (0.0, 0.0)
                deg = aim.step_deg if degrees_ok else None
                command = self.sink.apply(AimCommand(
                    dx_counts=counts[0], dy_counts=counts[1],
                    t_capture=frame.t_capture,
                    dx_deg=deg[0] if deg is not None else None,
                    dy_deg=deg[1] if deg is not None else None,
                    target_id=target.track_id,
                ))
            else:
                command = AimCommand(dx_counts=0.0, dy_counts=0.0, t_capture=frame.t_capture,
                                     applied=False, note="no correction")
        t_math1 = monotonic_now()

        lc = (t_det0 - frame.t_capture) * 1000.0
        ld = (t_det1 - t_det0) * 1000.0
        lm = (t_math1 - t_math0) * 1000.0
        lt = (monotonic_now() - frame.t_capture) * 1000.0
        self.metrics.latency_capture.add(lc)
        self.metrics.latency_detect.add(ld)
        self.metrics.latency_math.add(lm)
        self.metrics.latency_total.add(lt)
        self.metrics.capture_rate.tick(frame.t_capture)
        self.metrics.detect_rate.tick(t_det1)
        self.metrics.frames += 1

        res = ProcessResult(
            t_capture=frame.t_capture,
            dropped_stale=False,
            detections=tuple(detections),
            tracks=tuple(tracks),
            target=target,
            assist_state=state,
            aim=aim,
            command=command,
            latency_capture_ms=lc,
            latency_detect_ms=ld,
            latency_math_ms=lm,
            latency_total_ms=lt,
            dt=dt_used,
        )
        self._last_result = res
        return res

    def snapshot(self) -> MetricsSnapshot:
        r = self._last_result
        return self.metrics.snapshot(
            target=r.target if r else None,
            assist_state=self.assist.state,
            n_detections=len(r.detections) if r else 0,
            n_tracks=len(r.tracks) if r else 0,
        )

    def run(self, source, max_frames: int | None = None, realtime: bool = False,
            on_result: Callable[[ProcessResult], None] | None = None) -> list[ProcessResult]:
        results: list[ProcessResult] = []
        try:
            self.open()
            source.open()
            i = 0
            while True:
                if max_frames is not None and i >= max_frames:
                    break
                frame = source.read()
                if frame is None:
                    break
                if realtime:
                    elapsed = monotonic_now() - frame.t_capture
                    target_dt = 1.0 / self.cfg.performance.analysis_fps
                    if elapsed < target_dt:
                        time.sleep(target_dt - elapsed)
                res = self.process_frame(frame)
                results.append(res)
                if on_result is not None:
                    on_result(res)
                i += 1
        finally:
            source.close()
            self.close()
        return results


def build_pipeline(
    cfg: AppConfig,
    *,
    crosshair_fn: CrosshairFn = center_crosshair,
    player_hold_fn: BoolFn | None = None,
    enabled_fn: BoolFn | None = None,
) -> Pipeline:
    """Construct a pipeline (detector/tracker/head/selector/engine/sink) from config."""
    return Pipeline(
        cfg,
        detector=make_detector(cfg.detection, cfg.performance, cfg.unreal),
        tracker=make_tracker(cfg.tracking),
        head=make_head_estimator(cfg.head),
        selector=make_selector(cfg.target),
        engine=make_engine(cfg.math),
        sink=make_sink(cfg.control, cfg.unreal),
        crosshair_fn=crosshair_fn,
        player_hold_fn=player_hold_fn,
        enabled_fn=enabled_fn,
    )
