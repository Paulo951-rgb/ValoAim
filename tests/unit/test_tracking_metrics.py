from __future__ import annotations

import pytest

from aimlab.config.schema import AppConfig
from aimlab.contracts import Track, TrackState
from aimlab.evaluation import evaluate_scenario, match_truth_to_tracks
from aimlab.sim.scene import BotTruth
from aimlab.sim.scenarios import build_scenario


def _truth(bot_id=1, x=100.0, y=100.0, occ=0.0):
    return BotTruth(bot_id=bot_id, x=x, y=y, w=50.0, h=100.0,
                    head_x=x + 25.0, head_y=y + 14.0, alive=True, occlusion=occ)


def _track(track_id=7, x=100.0, y=100.0, state=TrackState.CONFIRMED):
    return Track(track_id=track_id, x=x, y=y, w=50.0, h=100.0, conf=0.9,
                 state=state, t_capture=0.0, hits=5)


def test_match_truth_to_tracks_counts_fp_fn_and_error():
    mapping, fp, fn, err = match_truth_to_tracks([_truth()], [_track()])
    assert mapping[1].track_id == 7
    assert (fp, fn) == (0, 0)
    assert err == pytest.approx(0.0)


def test_unmatched_confirmed_track_is_false_positive():
    mapping, fp, fn, _ = match_truth_to_tracks([], [_track()])
    assert mapping == {}
    assert (fp, fn) == (1, 0)


def test_unmatched_truth_is_false_negative_and_occluded_truth_is_ignored():
    mapping, fp, fn, _ = match_truth_to_tracks([_truth(occ=0.96)], [_track(x=900.0)])
    assert mapping == {}
    assert (fp, fn) == (1, 0)


def test_static_scenario_metrics_are_measured_not_guessed():
    cfg = AppConfig()
    scenario = build_scenario("static")
    report = evaluate_scenario(cfg, scenario, max_frames=40)
    assert report.n_frames == 40
    assert report.measured_fps > 0
    assert report.truth_considered > 0
    assert report.det_match_rate > 0.5
    assert report.track_continuity > 0.5
    assert report.false_positive_frames >= 0
    assert report.false_negative_frames >= 0
    assert report.latency_total_ms["p50"] >= 0
    data = report.to_dict()
    for key in ("id_switches", "fragmentation", "track_continuity", "position_error_px"):
        assert key in data
