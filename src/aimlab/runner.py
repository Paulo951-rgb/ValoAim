"""Asynchronous runner: capture thread + processing thread + latest-wins hand-off.

The capture thread produces frames into a ``LatestSlot`` (bounded, drop-oldest).
The processing thread consumes the newest frame, runs the pipeline (which rejects
stale frames), and publishes a snapshot. Queues never grow without bound.
"""

from __future__ import annotations

import threading
import time

from aimlab.capture.base import FrameSource
from aimlab.contracts import Frame, MetricsSnapshot
from aimlab.logging.setup import EventLogger
from aimlab.pipeline import Pipeline
from aimlab.state.bus import LatestSlot, SnapshotBus


class ThreadedRunner:
    def __init__(self, pipeline: Pipeline, source: FrameSource, max_frames: int | None = None,
                 realtime: bool = False, event_logger: EventLogger | None = None) -> None:
        self.pipeline = pipeline
        self.source = source
        self.max_frames = max_frames
        self.realtime = realtime
        self.event_logger = event_logger
        self.slot: LatestSlot[Frame] = LatestSlot()
        self.snapshots: SnapshotBus[MetricsSnapshot] = SnapshotBus()
        self.processed = 0
        self._stop = threading.Event()
        self._done = threading.Event()
        self._capture_thread: threading.Thread | None = None
        self._worker_thread: threading.Thread | None = None

    def _capture(self) -> None:
        self.source.open()
        i = 0
        try:
            while not self._stop.is_set():
                if self.max_frames is not None and i >= self.max_frames:
                    break
                frame = self.source.read()
                if frame is None:
                    break
                self.slot.put(frame)
                if self.realtime:
                    target_dt = 1.0 / self.pipeline.cfg.performance.analysis_fps
                    elapsed = time.perf_counter() - frame.t_capture
                    if elapsed < target_dt:
                        time.sleep(target_dt - elapsed)
                i += 1
        finally:
            self._done.set()

    def _worker(self) -> None:
        while not self._stop.is_set():
            frame = self.slot.get()
            if frame is None:
                if self._done.is_set() and self.slot.peek() is None:
                    break
                time.sleep(0.001)
                continue
            try:
                result = self.pipeline.process_frame(frame)
                self.processed += 1
                self.snapshots.publish(self.pipeline.snapshot())
                if self.event_logger is not None:
                    self.event_logger.log(
                        "frame",
                        t_capture=result.t_capture,
                        state=result.assist_state.value,
                        target=(result.target.track_id if result.target and result.target.valid else None),
                        n_det=len(result.detections),
                        dropped_stale=result.dropped_stale,
                    )
            except Exception:
                self.pipeline.metrics.errors += 1

    def run(self, join_timeout: float = 30.0) -> int:
        self._stop.clear()
        self._done.clear()
        self._capture_thread = threading.Thread(target=self._capture, daemon=True)
        self._worker_thread = threading.Thread(target=self._worker, daemon=True)
        self._capture_thread.start()
        self._worker_thread.start()
        self._capture_thread.join(timeout=join_timeout)
        self._worker_thread.join(timeout=join_timeout)
        self.pipeline.metrics.dropped_queue += self.slot.dropped
        return self.processed

    def stop(self) -> None:
        self._stop.set()
