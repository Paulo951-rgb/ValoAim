"""The ten mandatory validation scenarios, expressed as synthetic scenes.

Each scenario returns a ``Scenario`` (scene + optional per-frame script + frame
budget). They mirror the required list in the brief: static, moving, multiple,
fast direction changes, partial occlusion, close targets, disappear, reappear,
resolution changes and a long session.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from aimlab.sim.scene import Bot, SyntheticScene

OnFrame = Callable[[SyntheticScene, int], None]


@dataclass
class Scenario:
    name: str
    scene: SyntheticScene
    max_frames: int
    fps: float = 120.0
    on_frame: OnFrame | None = None
    description: str = ""


def _bot(bid: int, x: float, y: float, vx: float = 0.0, vy: float = 0.0,
         w: float = 56.0, h: float = 130.0) -> Bot:
    return Bot(bot_id=bid, x=x, y=y, w=w, h=h, vx=vx, vy=vy)


def static_target() -> Scenario:
    return Scenario(
        name="static",
        scene=SyntheticScene(bots=[_bot(1, 600, 300)]),
        max_frames=300,
        description="One immobile opponent.",
    )


def moving_target() -> Scenario:
    return Scenario(
        name="moving",
        scene=SyntheticScene(bots=[_bot(1, 200, 300, vx=180.0)]),
        max_frames=400,
        description="One opponent moving horizontally.",
    )


def multiple_targets() -> Scenario:
    return Scenario(
        name="multi",
        scene=SyntheticScene(bots=[_bot(1, 200, 300, vx=60), _bot(2, 600, 260), _bot(3, 950, 320, vx=-50)]),
        max_frames=400,
        description="Three opponents, mixed motion.",
    )


def direction_change() -> Scenario:
    scene = SyntheticScene(bots=[_bot(1, 300, 300, vx=220.0)])
    bot = scene.bots[0]
    state = {"n": 0}

    def on_frame(sc: SyntheticScene, i: int) -> None:
        state["n"] += 1
        if state["n"] % 15 == 0:
            bot.vx = -bot.vx

    return Scenario(name="direction_change", scene=scene, max_frames=400,
                    on_frame=on_frame, description="Opponent reverses direction every 15 frames.")


def partial_occlusion() -> Scenario:
    scene = SyntheticScene(bots=[_bot(1, 600, 300)])
    scene.add_occluder((600, 285, 24, 120))  # covers the left portion of the bot
    return Scenario(name="partial_occlusion", scene=scene, max_frames=300,
                    description="Opponent partially hidden behind an occluder.")


def close_targets() -> Scenario:
    return Scenario(
        name="close_targets",
        scene=SyntheticScene(bots=[_bot(1, 560, 300), _bot(2, 640, 305)]),
        max_frames=300,
        description="Two opponents very close together.",
    )


def disappear() -> Scenario:
    scene = SyntheticScene(bots=[_bot(1, 600, 300)])

    def on_frame(sc: SyntheticScene, i: int) -> None:
        sc.set_alive(1, i < 60)

    return Scenario(name="disappear", scene=scene, max_frames=200,
                    on_frame=on_frame, description="Target disappears after 60 frames.")


def reappear() -> Scenario:
    scene = SyntheticScene(bots=[_bot(1, 600, 300)])

    def on_frame(sc: SyntheticScene, i: int) -> None:
        sc.set_alive(1, not (30 <= i < 60))

    return Scenario(name="reappear", scene=scene, max_frames=200,
                    on_frame=on_frame, description="Target vanishes then reappears (30-frame gap).")


def resolution_change() -> Scenario:
    scene = SyntheticScene(bots=[_bot(1, 500, 250, vx=90.0)])
    state = {"done1": False, "done2": False}

    def on_frame(sc: SyntheticScene, i: int) -> None:
        if i >= 100 and not state["done1"]:
            sc.resize(960, 540)
            state["done1"] = True
        if i >= 200 and not state["done2"]:
            sc.resize(1600, 900)
            state["done2"] = True

    return Scenario(name="resolution_change", scene=scene, max_frames=300,
                    on_frame=on_frame, description="Resolution changes mid-session (1280x720 -> 960x540 -> 1600x900).")


def long_session() -> Scenario:
    return Scenario(
        name="long_session",
        scene=SyntheticScene(bots=[_bot(1, 150, 300, vx=140), _bot(2, 900, 320, vx=-120)]),
        max_frames=2000,
        description="Extended session with two moving opponents.",
    )


_BUILDERS = {
    "static": static_target,
    "moving": moving_target,
    "multi": multiple_targets,
    "direction_change": direction_change,
    "partial_occlusion": partial_occlusion,
    "close_targets": close_targets,
    "disappear": disappear,
    "reappear": reappear,
    "resolution_change": resolution_change,
    "long_session": long_session,
}


def list_scenarios() -> list[str]:
    return list(_BUILDERS)


def build_scenario(name: str) -> Scenario:
    if name not in _BUILDERS:
        raise KeyError(f"unknown scenario {name!r}; known: {list(_BUILDERS)}")
    return _BUILDERS[name]()


def default_scene() -> SyntheticScene:
    return SyntheticScene(bots=[_bot(1, 600, 300, vx=120.0), _bot(2, 300, 320, vx=-80.0)])
