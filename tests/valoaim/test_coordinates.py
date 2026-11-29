from __future__ import annotations

import pytest

from valoaim.contracts import BBox, Detection, Point
from valoaim.coordinates import (
    ViewportTransform,
    pixels_to_degrees,
    screen_to_viewport,
    viewport_to_screen,
)
from valoaim.game.native import detections_from_state, merge_native
from valoaim.game.protocol import GameActor, GameCamera, GamePlayer, GameState, GameTraining


def state(actor_box=BBox(960, 540, 192, 216), head=Point(1056, 648)) -> GameState:
    return GameState(
        session_id="s", seq=1, timestamp=1.0,
        camera=GameCamera(width=1920, height=1080, fov_h_deg=103.0, fov_v_deg=70.0, crosshair=Point(960, 540)),
        player=GamePlayer(alive=True, team="blue", can_fire=True, reloading=False, ammo=30),
        training=GameTraining(active=True, authorized=True),
        actors=(GameActor(
            actor_id=101, class_name="yoru", team="red", is_enemy=True, is_bot=True,
            alive=True, visible=True, screen_box=actor_box, head_screen=head,
            head_confidence=1.0, distance_m=10.0,
        ),),
    )


def test_scaled_viewport_roundtrip():
    transform = ViewportTransform(1920, 1080, 1280, 720)
    assert transform.scale_x == pytest.approx(2 / 3)
    frame = transform.viewport_to_frame(Point(960, 540))
    assert frame == pytest.approx(Point(640, 360))
    back = transform.frame_to_viewport(frame)
    assert back == pytest.approx(Point(960, 540))


def test_box_scaling_and_offset():
    transform = ViewportTransform(1920, 1080, 960, 540, offset_x=100, offset_y=50)
    box = transform.box_to_frame(BBox(300, 150, 200, 100))
    assert box == pytest.approx(BBox(100, 50, 100, 50))


def test_screen_offsets():
    origin = Point(1920, 0)
    assert viewport_to_screen(Point(100, 50), origin) == Point(2020, 50)
    assert screen_to_viewport(Point(2020, 50), origin) == Point(100, 50)


def test_pixels_to_degrees_signs():
    dx, dy = pixels_to_degrees(96, -54, 1920, 1080, 103.0, 70.0)
    assert dx == pytest.approx(5.15)
    assert dy == pytest.approx(3.5)


def test_native_merge_scales_viewport_to_frame():
    game = state()
    detection = Detection(
        frame_id=1, t_capture=1.0, class_id=7, class_name="yoru", confidence=0.9,
        bbox=BBox(640, 360, 128, 144),
    )
    merged = merge_native([detection], game, frame_size=(1280, 720))
    assert len(merged) == 1
    assert merged[0].native_actor_id == 101
    assert merged[0].native_head is not None
    assert merged[0].native_head.x == pytest.approx(704)
    assert merged[0].native_head.y == pytest.approx(432)


def test_native_merge_without_scaling_keeps_raw_coordinates():
    game = state()
    detection = Detection(
        frame_id=1, t_capture=1.0, class_id=7, class_name="yoru", confidence=0.9,
        bbox=BBox(960, 540, 192, 216),
    )
    merged = merge_native([detection], game)
    assert merged[0].native_actor_id == 101
    assert merged[0].native_head.x == pytest.approx(1056)


def test_native_only_detections_scale():
    detections = detections_from_state(state(), frame_size=(1280, 720))
    assert len(detections) == 1
    assert detections[0].bbox == pytest.approx(BBox(640, 360, 128, 144))
    assert detections[0].native_head is not None
    assert detections[0].native_head.x == pytest.approx(704)
