from aimlab.sim.scenarios import build_scenario, list_scenarios


def test_all_ten_required_scenarios_exist():
    assert set(list_scenarios()) == {
        "static", "moving", "multi", "direction_change", "partial_occlusion",
        "close_targets", "disappear", "reappear", "resolution_change", "long_session",
    }


def test_disappear_hides_target_after_60_frames():
    sc = build_scenario("disappear")
    assert len(sc.scene.ground_truth()) == 1
    for i in range(61):
        if sc.on_frame is not None:
            sc.on_frame(sc.scene, i)
        sc.scene.step(1.0 / sc.fps)
    assert sc.scene.ground_truth() == []


def test_reappear_has_a_30_frame_gap():
    sc = build_scenario("reappear")
    visible = []
    for i in range(80):
        if sc.on_frame is not None:
            sc.on_frame(sc.scene, i)
        visible.append(bool(sc.scene.ground_truth()))
        sc.scene.step(1.0 / sc.fps)
    assert visible[29] is True
    assert visible[30] is False
    assert visible[59] is False
    assert visible[60] is True


def test_close_targets_are_really_close():
    sc = build_scenario("close_targets")
    a, b = sc.scene.bots
    gap = b.x - (a.x + a.w)
    assert 0 < gap < 30


def test_partial_occlusion_covers_part_of_the_target():
    sc = build_scenario("partial_occlusion")
    assert len(sc.scene.occluders) == 1
    bot = sc.scene.bots[0]
    ox, oy, ow, oh = sc.scene.occluders[0]
    assert ox < bot.x + bot.w and ox + ow > bot.x
    assert oy < bot.y + bot.h and oy + oh > bot.y


def test_long_session_budget():
    sc = build_scenario("long_session")
    assert sc.max_frames == 2000
