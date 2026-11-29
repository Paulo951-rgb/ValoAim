import numpy as np
import pytest

from aimlab.capture.synthetic import SyntheticSource
from aimlab.config.schema import AppConfig
from aimlab.contracts import AssistState, Frame
from aimlab.evaluation import evaluate_scenario
from aimlab.pipeline import build_pipeline
from aimlab.sim.scenarios import build_scenario
from aimlab.clock import monotonic_now


def _cfg():
    cfg = AppConfig()
    cfg.capture.stale_ms = 1000.0
    cfg.math.counts_per_degree = 30.0
    return cfg


def test_end_to_end_static_target_activates_and_commands():
    cfg = _cfg()
    sc = build_scenario("static")
    source = SyntheticSource(sc.scene, fps=120, on_frame=sc.on_frame)
    pipe = build_pipeline(cfg)
    results = pipe.run(source, max_frames=15)

    assert len(results) == 15
    # detections present from the first frame
    assert len(results[0].detections) == 1
    # after min_hits confirmation the target becomes active
    active = [r for r in results if r.assist_state == AssistState.ACTIVE]
    assert active, "assist never became active"
    last = active[-1]
    assert last.target is not None and last.target.valid
    assert last.target.track_id == 1
    assert last.command is not None and last.command.applied
    assert abs(last.command.dx_counts) + abs(last.command.dy_counts) > 0.0


def test_stale_frame_is_rejected():
    cfg = _cfg()
    pipe = build_pipeline(cfg)
    img = np.zeros((100, 100, 3), dtype=np.uint8)
    old = Frame(t_capture=monotonic_now() - 1.0, image=img)  # 1s old > 120ms budget
    r = pipe.process_frame(old)
    assert r.dropped_stale is True
    assert r.detections == ()
    assert pipe.metrics.dropped_stale == 1


def test_metrics_snapshot_populated():
    cfg = _cfg()
    sc = build_scenario("moving")
    source = SyntheticSource(sc.scene, fps=120, on_frame=sc.on_frame)
    pipe = build_pipeline(cfg)
    pipe.run(source, max_frames=10)
    snap = pipe.snapshot()
    assert snap.latency_total_ms is not None
    assert snap.latency_total_ms.count == 10
    assert snap.latency_detect_ms is not None
    assert snap.resources.ram_mb > 0.0
    assert snap.n_detections >= 0


def test_pipeline_uses_nominal_frame_interval_for_control():
    cfg = _cfg()
    for fps in (60.0, 120.0):
        sc = build_scenario("static")
        source = SyntheticSource(sc.scene, fps=fps, on_frame=sc.on_frame)
        pipe = build_pipeline(cfg)
        results = pipe.run(source, max_frames=15)
        active = [r for r in results if r.assist_state == AssistState.ACTIVE]
        assert active
        assert all(r.dt == pytest.approx(1.0 / fps) for r in active)


def test_disappear_reports_target_lost():
    rep = evaluate_scenario(_cfg(), build_scenario("disappear"))
    assert rep.final_target_valid is False
    assert rep.final_assist_state == "target_lost"
