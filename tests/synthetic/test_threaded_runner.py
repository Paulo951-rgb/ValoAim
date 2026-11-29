from aimlab.capture.synthetic import SyntheticSource
from aimlab.config.schema import AppConfig
from aimlab.pipeline import build_pipeline
from aimlab.runner import ThreadedRunner
from aimlab.sim.scenarios import build_scenario


def test_threaded_runner_processes_frames():
    cfg = AppConfig()
    cfg.capture.stale_ms = 1000.0
    cfg.math.counts_per_degree = 30.0
    sc = build_scenario("moving")
    source = SyntheticSource(sc.scene, fps=120, on_frame=sc.on_frame)
    pipe = build_pipeline(cfg)
    runner = ThreadedRunner(pipe, source, max_frames=80)
    processed = runner.run(join_timeout=30.0)
    assert processed > 0
    assert pipe.metrics.frames == processed
    snap = runner.snapshots.latest()
    assert snap is not None
