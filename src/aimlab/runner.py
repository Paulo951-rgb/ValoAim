"""Asynchronous runner: capture thread + processing thread + latest-wins hand-off.

The capture thread produces frames into a ``LatestSlot`` (bounded, drop-oldest).
The processing thread consumes the newest frame, runs the pipeline (which rejects
stale frames), and publishes a snapshot. Queues never grow without bound.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Callable

from aimlab.capture.base import FrameSource
from aimlab.contracts import Frame, MetricsSnapshot
from aimlab.logging.setup import EventLogger
from aimlab.pipeline import Pipeline
from aimlab.state.bus import LatestSlot, SnapshotBus

_log = logging.getLogger("aimlab.runner")


class ThreadedRunner:
    def __init__(
        self,
        pipeline: Pipeline,
        source: FrameSource,
        max_frames: int | None = None,
        realtime: bool = False,
        event_logger: EventLogger | None = None,
        on_result: Callable[[Frame, object], None] | None = None,
        on_info: Callable[[object], None] | None = None,
        on_error: Callable[[str], None] | None = None,
    ) -> None:
        self.pipeline = pipeline
        self.source = source
        self.max_frames = max_frames
        self.realtime = realtime
        self.event_logger = event_logger
        self.on_result = on_result
        self.on_info = on_info
        self.on_error = on_error
        self.slot: LatestSlot[Frame] = LatestSlot()
        self.snapshots: SnapshotBus[MetricsSnapshot] = SnapshotBus()
        self.processed = 0
        self._stop = threading.Event()
        self._done = threading.Event()
        self._capture_thread: threading.Thread | None = None
        self._worker_thread: threading.Thread | None = None
        self._dropped_reported = 0

    def _capture(self) -> None:
        i = 0
        try:
            self.pipeline.open()
            self.source.open()
            if self.on_info is not None:
                self.on_info(self.source.info)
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
        except Exception as exc:
            _log.exception("capture thread failed")
            if self.on_error is not None:
                self.on_error(f"{type(exc).__name__}: {exc}")
        finally:
            try:
                self.source.close()
            except Exception:
                _log.exception("capture source close failed")
            self._done.set()

    def _worker(self) -> None:
        try:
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
                    if self.on_result is not None:
                        self.on_result(frame, result)
                    if self.event_logger is not None:
                        self.event_logger.log(
                            "frame",
                            t_capture=result.t_capture,
                            state=result.assist_state.value,
                            target=(result.target.track_id if result.target and result.target.valid else None),
                            n_det=len(result.detections),
                            dropped_stale=result.dropped_stale,
                        )
                except Exception as exc:
                    self.pipeline.metrics.errors += 1
                    _log.exception("processing failed for frame seq=%s", frame.seq)
                    if self.on_error is not None:
                        self.on_error(f"{type(exc).__name__}: {exc}")
        finally:
            self.pipeline.close()

    def run(self, join_timeout: float = 30.0) -> int:
        self._stop.clear()
        self._done.clear()
        self.processed = 0
        self._capture_thread = threading.Thread(target=self._capture, daemon=True)
        self._worker_thread = threading.Thread(target=self._worker, daemon=True)
        self._capture_thread.start()
        self._worker_thread.start()
        self._capture_thread.join(timeout=join_timeout)
        self._worker_thread.join(timeout=join_timeout)
        if self._capture_thread.is_alive() or self._worker_thread.is_alive():
            _log.warning("runner threads still alive after %.1fs; requesting stop", join_timeout)
            self.stop()
            self._capture_thread.join(timeout=1.0)
            self._worker_thread.join(timeout=1.0)
        self.pipeline.metrics.dropped_queue += self.slot.dropped - self._dropped_reported
        self._dropped_reported = self.slot.dropped
        return self.processed

    def stop(self) -> None:
        self._stop.set()
