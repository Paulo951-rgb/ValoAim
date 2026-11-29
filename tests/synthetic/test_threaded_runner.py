import logging
import time

from aimlab.capture.base import FrameSource, SourceInfo
from aimlab.capture.synthetic import SyntheticSource
from aimlab.config.schema import AppConfig
from aimlab.detection.color_blob import ColorBlobDetector
from aimlab.errors import CaptureUnavailableError
from aimlab.pipeline import build_pipeline
from aimlab.runner import ThreadedRunner
from aimlab.sim.scenarios import build_scenario


def _cfg() -> AppConfig:
    cfg = AppConfig()
    cfg.capture.stale_ms = 1000.0
    cfg.math.counts_per_degree = 30.0
    return cfg


def test_threaded_runner_processes_frames():
    sc = build_scenario("moving")
    source = SyntheticSource(sc.scene, fps=120, on_frame=sc.on_frame)
    pipe = build_pipeline(_cfg())
    runner = ThreadedRunner(pipe, source, max_frames=80)
    processed = runner.run(join_timeout=30.0)
    assert processed > 0
    assert pipe.metrics.frames == processed
    snap = runner.snapshots.latest()
    assert snap is not None


class _BrokenSource(FrameSource):
    @property
    def info(self) -> SourceInfo:
        return SourceInfo("broken", 10, 10, 30.0, False, False, False)

    def open(self) -> None:
        raise CaptureUnavailableError("boom")

    def read(self):
        return None


class _ReadErrorSource(FrameSource):
    def __init__(self) -> None:
        self.closed = 0

    @property
    def info(self) -> SourceInfo:
        return SourceInfo("read-error", 10, 10, 30.0, False, False, False)

    def open(self) -> None:
        pass

    def read(self):
        raise CaptureUnavailableError("read failed")

    def close(self) -> None:
        self.closed += 1


class _CountingSource(SyntheticSource):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.closed = 0

    def close(self) -> None:
        self.closed += 1
        super().close()


class _SlowDetector(ColorBlobDetector):
    def detect(self, frame):
        time.sleep(0.005)
        return super().detect(frame)


class _ExplodingDetector(ColorBlobDetector):
    def detect(self, frame):
        raise RuntimeError("detector failure")


def test_source_open_failure_does_not_hang():
    runner = ThreadedRunner(build_pipeline(_cfg()), _BrokenSource(), max_frames=5)
    t0 = time.perf_counter()
    processed = runner.run(join_timeout=2.0)
    elapsed = time.perf_counter() - t0
    assert processed == 0
    assert elapsed < 1.0
    assert not runner._worker_thread.is_alive()
    assert not runner._capture_thread.is_alive()


def test_source_read_error_does_not_hang_and_closes():
    source = _ReadErrorSource()
    runner = ThreadedRunner(build_pipeline(_cfg()), source, max_frames=5)
    t0 = time.perf_counter()
    processed = runner.run(join_timeout=2.0)
    assert processed == 0
    assert time.perf_counter() - t0 < 1.0
    assert source.closed == 1


def test_source_is_closed_after_run():
    sc = build_scenario("static")
    source = _CountingSource(sc.scene, fps=120, max_frames=10, on_frame=sc.on_frame)
    processed = ThreadedRunner(build_pipeline(_cfg()), source, max_frames=10).run(join_timeout=5.0)
    assert processed == 10
    assert source.closed == 1


def test_worker_errors_are_counted_and_logged(caplog):
    sc = build_scenario("static")
    source = SyntheticSource(sc.scene, fps=120, max_frames=5, on_frame=sc.on_frame)
    pipe = build_pipeline(_cfg())
    pipe.detector = _ExplodingDetector([0, 120, 90], [12, 255, 255], min_area=50)
    caplog.set_level(logging.ERROR, logger="aimlab.runner")
    processed = ThreadedRunner(pipe, source, max_frames=5).run(join_timeout=5.0)
    assert processed == 0
    assert pipe.metrics.errors == 5
    assert any("processing failed" in rec.message for rec in caplog.records)


def test_bounded_slot_drops_frames_under_load():
    sc = build_scenario("moving")
    source = SyntheticSource(sc.scene, fps=120, max_frames=120, on_frame=sc.on_frame)
    pipe = build_pipeline(_cfg())
    pipe.detector = _SlowDetector([0, 120, 90], [12, 255, 255], min_area=50)
    runner = ThreadedRunner(pipe, source, max_frames=120)
    processed = runner.run(join_timeout=30.0)
    assert processed < 120
    assert runner.slot.dropped > 0
    assert pipe.metrics.dropped_queue == runner.slot.dropped


def test_callbacks_receive_info_result_and_no_error():
    sc = build_scenario("static")
    source = SyntheticSource(sc.scene, fps=120, max_frames=5, on_frame=sc.on_frame)
    infos, results, errors = [], [], []
    runner = ThreadedRunner(
        build_pipeline(_cfg()), source, max_frames=5,
        on_info=infos.append, on_result=lambda f, r: results.append(r),
        on_error=errors.append,
    )
    processed = runner.run(join_timeout=10.0)
    assert processed == 5
    assert len(infos) == 1
    assert len(results) == 5
    assert errors == []
