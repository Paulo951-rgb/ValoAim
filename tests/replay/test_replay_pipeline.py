"""End-to-end on image files: render frames to disk, then run the real pipeline
through the ReplaySource (no access to the scene object during processing)."""

import cv2

from aimlab.capture.replay import ReplaySource
from aimlab.config.schema import AppConfig
from aimlab.contracts import AssistState
from aimlab.pipeline import build_pipeline
from aimlab.sim.scene import Bot, SyntheticScene


def test_pipeline_consumes_replayed_image_files(tmp_path):
    scene = SyntheticScene(width=1280, height=720, bots=[Bot(1, 600, 300, 56, 130)])
    for i in range(40):
        cv2.imwrite(str(tmp_path / f"{i:03d}.png"), scene.render())
        scene.step(1.0 / 120.0)

    cfg = AppConfig()
    cfg.capture.stale_ms = 1000.0
    cfg.math.counts_per_degree = 30.0

    source = ReplaySource(str(tmp_path), loop=False)
    pipe = build_pipeline(cfg)
    results = pipe.run(source, max_frames=40)

    assert len(results) == 40
    assert all(len(r.detections) == 1 for r in results)
    active = [r for r in results if r.assist_state == AssistState.ACTIVE]
    assert active, "assist never activated on replayed frames"
    assert active[-1].command is not None and active[-1].command.applied
