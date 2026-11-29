from __future__ import annotations

from aimlab.capture.synthetic import SyntheticSource
from aimlab.config.schema import AppConfig
from aimlab.contracts import Detection, Frame
from aimlab.detection.base import Detector
from aimlab.pipeline import build_pipeline
from aimlab.sim.scenarios import build_scenario


class _SpyDetector(Detector):
    name = "spy"

    def __init__(self) -> None:
        self.opened = 0
        self.closed = 0
        self.frames = 0

    def open(self) -> None:
        self.opened += 1

    def close(self) -> None:
        self.closed += 1

    def detect(self, frame: Frame) -> list[Detection]:
        self.frames += 1
        return []


def test_pipeline_opens_and_closes_detector_once():
    cfg = AppConfig()
    pipeline = build_pipeline(cfg)
    spy = _SpyDetector()
    pipeline.detector = spy
    scenario = build_scenario("static")
    source = SyntheticSource(scenario.scene, fps=120, max_frames=5)
    results = list(pipeline.run(source, max_frames=5))
    assert spy.opened == 1
    assert spy.closed == 1
    assert spy.frames == 5
    assert len(results) == 5
