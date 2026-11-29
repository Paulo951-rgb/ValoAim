"""Deterministic synthetic scene used for demos and automated tests.

Actors are coloured rectangles whose hue encodes a supported class. The
``SyntheticColorBackend`` reads those hues with real OpenCV code, so the rest of
the pipeline (tracking, head estimation, targeting, assist) runs for real. The
scene is explicitly labelled synthetic in the UI; it is never presented as game
capture.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import cv2
import numpy as np

from valoaim.capture.base import FrameSource
from valoaim.contracts import Frame, SourceInfo

CLASS_HUES: dict[str, int] = {
    "iso": 92,
    "jett": 112,
    "neon": 135,
    "phoenix": 18,
    "raze": 4,
    "reyna": 160,
    "waylay": 30,
    "yoru": 62,
}


@dataclass
class SyntheticActor:
    class_name: str
    x: float
    y: float
    w: float = 46.0
    h: float = 104.0
    vx: float = 0.0
    vy: float = 0.0
    appear_frame: int = 0
    disappear_frame: int | None = None
    hue: int | None = None

    def color_bgr(self) -> tuple[int, int, int]:
        hue = CLASS_HUES.get(self.class_name, 0) if self.hue is None else self.hue
        hsv = np.uint8([[[hue, 230, 240]]])
        b, g, r = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)[0, 0]
        return int(b), int(g), int(r)

    def present(self, frame_index: int) -> bool:
        if frame_index < self.appear_frame:
            return False
        if self.disappear_frame is not None and frame_index >= self.disappear_frame:
            return False
        return True

    def step(self, width: int, height: int) -> None:
        self.x += self.vx
        self.y += self.vy
        if self.x < 0:
            self.x = 0.0
            self.vx = abs(self.vx)
        if self.x + self.w > width:
            self.x = float(width - self.w)
            self.vx = -abs(self.vx)
        if self.y < 0:
            self.y = 0.0
            self.vy = abs(self.vy)
        if self.y + self.h > height:
            self.y = float(height - self.h)
            self.vy = -abs(self.vy)


@dataclass
class Occluder:
    x: float
    y: float
    w: float
    h: float


@dataclass
class SyntheticScenario:
    name: str
    actors: list[SyntheticActor]
    occluders: list[Occluder] = field(default_factory=list)
    width: int = 1280
    height: int = 720
    fps: float = 120.0
    max_frames: int | None = None


def scenario_names() -> tuple[str, ...]:
    return ("demo", "static", "crossing", "occlusion", "disappear", "false_positive")


def build_scenario(name: str = "demo", *, width: int = 1280, height: int = 720, fps: float = 120.0) -> SyntheticScenario:
    if name == "demo":
        return SyntheticScenario(
            name=name,
            width=width,
            height=height,
            fps=fps,
            actors=[
                SyntheticActor("yoru", 300, 420, vx=2.6),
                SyntheticActor("jett", 820, 300, vy=1.4),
                SyntheticActor("reyna", 1040, 480, vx=-1.1),
            ],
        )
    if name == "static":
        return SyntheticScenario(
            name=name,
            width=width,
            height=height,
            fps=fps,
            actors=[
                SyntheticActor("yoru", 300, 420, w=46, h=104),
                SyntheticActor("jett", 820, 300, w=46, h=104),
            ],
        )
    if name == "crossing":
        return SyntheticScenario(
            name=name,
            width=width,
            height=height,
            fps=fps,
            actors=[
                SyntheticActor("yoru", 160, 430, vx=3.2),
                SyntheticActor("jett", 1000, 430, vx=-3.2),
            ],
        )
    if name == "occlusion":
        return SyntheticScenario(
            name=name,
            width=width,
            height=height,
            fps=fps,
            actors=[SyntheticActor("phoenix", 220, 430, vx=3.0)],
            occluders=[Occluder(520, 360, 190, 320)],
        )
    if name == "disappear":
        return SyntheticScenario(
            name=name,
            width=width,
            height=height,
            fps=fps,
            actors=[
                SyntheticActor("neon", 600, 420, vx=0.8, disappear_frame=60),
                SyntheticActor("yoru", 300, 430, vx=1.2),
            ],
        )
    if name == "false_positive":
        return SyntheticScenario(
            name=name,
            width=width,
            height=height,
            fps=fps,
            actors=[
                SyntheticActor("yoru", 620, 420, vx=0.6),
                SyntheticActor("iso", 220, 200, w=14, h=18),
                SyntheticActor("raze", 980, 620, w=16, h=20),
            ],
        )
    raise ValueError(f"unknown synthetic scenario {name!r}")


class SyntheticSource(FrameSource):
    def __init__(
        self,
        scenario: SyntheticScenario | None = None,
        *,
        max_frames: int | None = None,
    ) -> None:
        self.scenario = scenario or build_scenario("demo")
        self.max_frames = max_frames if max_frames is not None else self.scenario.max_frames
        self._frame_id = 0
        self._opened = False
        self._info = SourceInfo(
            kind="synthetic",
            name="synthetic",
            width=self.scenario.width,
            height=self.scenario.height,
            fps=self.scenario.fps,
            is_live=False,
            detail=f"synthetic scenario '{self.scenario.name}'",
        )

    @property
    def info(self) -> SourceInfo:
        return self._info

    def open(self) -> SourceInfo:
        self._opened = True
        self._frame_id = 0
        return self._info

    def read(self) -> Frame | None:
        if not self._opened:
            raise RuntimeError("SyntheticSource.read called before open()")
        if self.max_frames is not None and self._frame_id >= self.max_frames:
            return None
        image = self._render(self._frame_id)
        for actor in self.scenario.actors:
            actor.step(self.scenario.width, self.scenario.height)
        frame = Frame(
            frame_id=self._frame_id,
            t_capture=time.perf_counter(),
            image=image,
            source="synthetic",
            dt=1.0 / self.scenario.fps,
        )
        self._frame_id += 1
        return frame

    def _render(self, frame_index: int) -> np.ndarray:
        width, height = self.scenario.width, self.scenario.height
        image = np.full((height, width, 3), (28, 32, 38), dtype=np.uint8)
        cv2.line(image, (0, height - 80), (width, height - 80), (48, 54, 62), 2)
        cv2.line(image, (0, 120), (width, 120), (40, 45, 52), 1)
        for actor in self.scenario.actors:
            if not actor.present(frame_index):
                continue
            x, y = int(round(actor.x)), int(round(actor.y))
            cv2.rectangle(image, (x, y), (x + int(actor.w), y + int(actor.h)), actor.color_bgr(), -1)
            cv2.rectangle(image, (x, y), (x + int(actor.w), y + int(actor.h)), (245, 245, 245), 1)
        for wall in self.scenario.occluders:
            cv2.rectangle(
                image,
                (int(wall.x), int(wall.y)),
                (int(wall.x + wall.w), int(wall.y + wall.h)),
                (70, 74, 80),
                -1,
            )
        cx, cy = width // 2, height // 2
        cv2.line(image, (cx - 8, cy), (cx + 8, cy), (230, 230, 230), 1)
        cv2.line(image, (cx, cy - 8), (cx, cy + 8), (230, 230, 230), 1)
        return image

    def close(self) -> None:
        self._opened = False
