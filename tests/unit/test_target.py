import pytest

from aimlab.contracts import Track, TrackState
from aimlab.target.selector import TargetParams, TargetSelector


def mk(tid, hx, hy, conf=0.9, hits=5):
    return Track(track_id=tid, x=hx - 20, y=hy - 40, w=40, h=80, conf=0.9,
                 state=TrackState.CONFIRMED, t_capture=0.0, age=hits, hits=hits,
                 misses=0, head_x=hx, head_y=hy, head_conf=conf)


def test_single_candidate_selected():
    sel = TargetSelector(TargetParams(mode="auto"))
    ts = sel.select([mk(1, 100, 0)], 0, 0, 0.0)
    assert ts.valid and ts.track_id == 1


def test_nearest_picks_closest():
    sel = TargetSelector(TargetParams(mode="nearest", max_dist_px=600))
    ts = sel.select([mk(1, 100, 0), mk(2, 50, 0)], 0, 0, 0.0)
    assert ts.track_id == 2


def test_max_distance_excludes():
    sel = TargetSelector(TargetParams(mode="nearest", max_dist_px=60))
    ts = sel.select([mk(1, 100, 0), mk(2, 50, 0)], 0, 0, 0.0)
    assert ts.track_id == 2
    ts2 = sel.select([mk(1, 100, 0)], 0, 0, 0.0)
    assert ts2.valid is False


def test_zone_excludes_outside():
    sel = TargetSelector(TargetParams(mode="zone", zone_radius_px=80, max_dist_px=600))
    ts = sel.select([mk(1, 100, 0), mk(2, 50, 0)], 0, 0, 0.0)
    assert ts.track_id == 2


def test_lock_prevents_switch_then_allows_after_expiry():
    sel = TargetSelector(TargetParams(mode="auto", lock_ms=100.0, switch_margin=0.0, max_dist_px=600))
    a = mk(1, 100, 0)
    b = mk(2, 10, 0)  # clearly closer
    ts0 = sel.select([a], 0, 0, 0.0)
    assert ts0.track_id == 1
    ts1 = sel.select([a, b], 0, 0, 0.05)  # inside lock window
    assert ts1.track_id == 1 and ts1.reason == "locked"
    ts2 = sel.select([a, b], 0, 0, 0.2)  # lock expired -> switch to closer B
    assert ts2.track_id == 2 and ts2.reason == "switched"


def test_target_lost_reason():
    sel = TargetSelector(TargetParams(mode="auto"))
    assert sel.select([mk(1, 100, 0)], 0, 0, 0.0).valid
    ts = sel.select([], 0, 0, 0.1)
    assert ts.valid is False and ts.reason == "target_lost"


def test_target_lost_persists_until_reacquired():
    sel = TargetSelector(TargetParams(mode="auto"))
    assert sel.select([mk(1, 100, 0)], 0, 0, 0.0).valid
    assert sel.select([], 0, 0, 0.1).reason == "target_lost"
    assert sel.select([], 0, 0, 0.2).reason == "target_lost"
    assert sel.select([], 0, 0, 0.3).reason == "target_lost"
    reacquired = sel.select([mk(2, 50, 0)], 0, 0, 0.4)
    assert reacquired.valid and reacquired.track_id == 2
    assert sel.select([], 0, 0, 0.5).reason == "target_lost"


def test_no_candidates_before_any_target():
    sel = TargetSelector(TargetParams(mode="auto"))
    ts = sel.select([], 0, 0, 0.0)
    assert ts.valid is False and ts.reason == "no_candidates"


def test_ignores_unconfirmed_and_headless():
    sel = TargetSelector(TargetParams(mode="nearest"))
    t = mk(1, 50, 0)
    t_tent = Track(track_id=2, x=0, y=0, w=40, h=80, conf=0.9, state=TrackState.TENTATIVE,
                   t_capture=0.0, age=1, hits=1, misses=0, head_x=10, head_y=0, head_conf=0.9)
    t_nohead = Track(track_id=3, x=0, y=0, w=40, h=80, conf=0.9, state=TrackState.CONFIRMED,
                     t_capture=0.0, age=5, hits=5, misses=0)
    ts = sel.select([t_tent, t_nohead, t], 0, 0, 0.0)
    assert ts.track_id == 1


def test_rejects_low_head_confidence_and_heavily_missed_tracks():
    sel = TargetSelector(TargetParams(mode="auto", min_head_conf=0.5, max_misses=3))
    low = mk(1, 10, 0, conf=0.4)
    missed = Track(track_id=2, x=0, y=-40, w=40, h=80, conf=0.9, state=TrackState.CONFIRMED,
                   t_capture=0.0, age=5, hits=5, misses=4, head_x=20, head_y=0, head_conf=0.9)
    assert sel.select([low, missed], 0, 0, 0.0).valid is False


def test_known_ally_is_never_selected():
    from dataclasses import replace

    from aimlab.target.selector import TargetParams, TargetSelector

    ally = replace(mk(1, 10, 0), is_enemy=False)
    enemy = mk(2, 50, 0)
    sel = TargetSelector(TargetParams(mode="nearest", max_dist_px=600))
    result = sel.select([ally, enemy], 0, 0, 0.0)
    assert result.track_id == 2


def test_require_enemy_rejects_unknown_cv_track():
    from aimlab.target.selector import TargetParams, TargetSelector

    unknown = mk(1, 10, 0)
    sel = TargetSelector(TargetParams(mode="nearest", max_dist_px=600, require_enemy=True))
    assert sel.select([unknown], 0, 0, 0.0).valid is False


def test_class_allowlist_and_denylist():
    from dataclasses import replace

    from aimlab.target.selector import TargetParams, TargetSelector

    enemy = replace(mk(1, 10, 0), class_name="enemy")
    ally = replace(mk(2, 20, 0), class_name="ally")
    sel = TargetSelector(TargetParams(mode="nearest", max_dist_px=600, exclude_classes=("ally",)))
    assert sel.select([enemy, ally], 0, 0, 0.0).track_id == 1
    sel = TargetSelector(TargetParams(mode="nearest", max_dist_px=600, include_classes=("enemy",)))
    assert sel.select([ally], 0, 0, 0.0).valid is False
