import pytest

from aimlab.capture.synthetic import SyntheticSource
from aimlab.sim.scenarios import build_scenario, list_scenarios


def test_all_scenarios_listed():
    names = list_scenarios()
    assert set(names) >= {
        "static", "moving", "multi", "direction_change", "partial_occlusion",
        "close_targets", "disappear", "reappear", "resolution_change", "long_session",
    }


@pytest.mark.parametrize("name", list_scenarios())
def test_scenario_runs_frames(name):
    sc = build_scenario(name)
    src = SyntheticSource(sc.scene, fps=120, max_frames=15, on_frame=sc.on_frame)
    src.open()
    count = 0
    while (f := src.read()) is not None:
        assert f.image.ndim == 3 and f.image.size > 0
        count += 1
    assert count == 15
