import numpy as np

from aimlab.sim.scene import Bot, SyntheticScene


def test_bot_bounces_off_wall():
    b = Bot(bot_id=1, x=100, y=100, w=50, h=50, vx=-200)
    b.step(1.0, width=200, height=200)
    assert b.x == 0 and b.vx == 200


def test_render_contains_red_pixels_and_ground_truth_head():
    sc = SyntheticScene(width=400, height=300, bots=[Bot(1, 100, 100, 40, 100)])
    img = sc.render()
    assert img.shape == (300, 400, 3)
    # centre of the bot should be pure red (BGR)
    assert tuple(img[150, 120]) == (0, 0, 255)
    gt = sc.ground_truth()
    assert len(gt) == 1
    assert gt[0].head_x == 120.0
    assert gt[0].head_y == 100 + 0.14 * 100


def test_occlusion_measured():
    sc = SyntheticScene(width=400, height=300, bots=[Bot(1, 100, 100, 40, 100)])
    sc.add_occluder((100, 100, 20, 100))  # covers left half
    gt = sc.ground_truth()
    assert gt[0].occlusion == 0.5


def test_resize_scales_bots():
    sc = SyntheticScene(width=400, height=300, bots=[Bot(1, 100, 100, 40, 100)])
    sc.resize(800, 600)
    assert sc.bots[0].x == 200 and sc.bots[0].w == 80


def test_set_alive_removes_from_truth():
    sc = SyntheticScene(width=400, height=300, bots=[Bot(1, 100, 100, 40, 100)])
    sc.set_alive(1, False)
    assert sc.ground_truth() == []
