"""Synthetic test scene — the controlled stand-in for the game.

Renders a dark canvas with solid red rectangular "opponents" and optional grey
occluders. It exposes ground truth (bounding boxes, head positions, occlusion) so
the pipeline can be validated with real measurements against a known truth.

This is a genuine renderer (real pixels produced with OpenCV), not a mock: the
colour-blob detector runs on the rendered image, not on the ground truth.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

BOT_COLOR = (0, 0, 255)  # BGR red
OCCLUDER_COLOR = (128, 128, 128)


@dataclass
class Bot:
    bot_id: int
    x: float
    y: float
    w: float
    h: float
    vx: float = 0.0
    vy: float = 0.0
    alive: bool = True

    def step(self, dt: float, width: int, height: int) -> None:
        if not self.alive:
            return
        self.x += self.vx * dt
        self.y += self.vy * dt
        if self.x < 0:
            self.x = 0
            self.vx = abs(self.vx)
        elif self.x + self.w > width:
            self.x = width - self.w
            self.vx = -abs(self.vx)
        if self.y < 0:
            self.y = 0
            self.vy = abs(self.vy)
        elif self.y + self.h > height:
            self.y = height - self.h
            self.vy = -abs(self.vy)


@dataclass(frozen=True, slots=True)
class BotTruth:
    bot_id: int
    x: float
    y: float
    w: float
    h: float
    head_x: float
    head_y: float
    alive: bool
    occlusion: float


@dataclass
class SyntheticScene:
    width: int = 1280
    height: int = 720
    bots: list[Bot] = field(default_factory=list)
    occluders: list[tuple[int, int, int, int]] = field(default_factory=list)
    bg: tuple[int, int, int] = (30, 30, 30)
    head_ratio: float = 0.14
    noise_std: float = 0.0
    seed: int = 0
    _rng: np.random.Generator = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._rng = np.random.default_rng(self.seed)

    def step(self, dt: float) -> None:
        for b in self.bots:
            b.step(dt, self.width, self.height)

    def set_alive(self, bot_id: int, alive: bool) -> None:
        for b in self.bots:
            if b.bot_id == bot_id:
                b.alive = alive

    def add_occluder(self, rect: tuple[int, int, int, int]) -> None:
        self.occluders.append(rect)

    def resize(self, width: int, height: int, scale_bots: bool = True) -> None:
        if scale_bots:
            sx = width / self.width
            sy = height / self.height
            for b in self.bots:
                b.x *= sx
                b.y *= sy
                b.w *= sx
                b.h *= sy
                b.vx *= sx
                b.vy *= sy
        self.width, self.height = width, height

    def render(self) -> np.ndarray:
        canvas = np.full((self.height, self.width, 3), self.bg, dtype=np.uint8)
        for b in self.bots:
            if not b.alive:
                continue
            x1, y1 = int(round(b.x)), int(round(b.y))
            x2, y2 = int(round(b.x + b.w)), int(round(b.y + b.h))
            cv2.rectangle(canvas, (x1, y1), (x2, y2), BOT_COLOR, -1)
        for (ox, oy, ow, oh) in self.occluders:
            cv2.rectangle(canvas, (ox, oy), (ox + ow, oy + oh), OCCLUDER_COLOR, -1)
        if self.noise_std > 0:
            noise = self._rng.normal(0, self.noise_std, canvas.shape)
            canvas = np.clip(canvas.astype(np.float32) + noise, 0, 255).astype(np.uint8)
        return canvas

    def _occlusion_of(self, b: Bot) -> float:
        bx1, by1, bx2, by2 = b.x, b.y, b.x + b.w, b.y + b.h
        area = max(1e-6, b.w * b.h)
        covered = 0.0
        for (ox, oy, ow, oh) in self.occluders:
            ix1, iy1 = max(bx1, ox), max(by1, oy)
            ix2, iy2 = min(bx2, ox + ow), min(by2, oy + oh)
            if ix2 > ix1 and iy2 > iy1:
                covered += (ix2 - ix1) * (iy2 - iy1)
        return float(min(1.0, covered / area))

    def ground_truth(self) -> list[BotTruth]:
        out: list[BotTruth] = []
        for b in self.bots:
            if not b.alive:
                continue
            out.append(
                BotTruth(
                    bot_id=b.bot_id,
                    x=b.x,
                    y=b.y,
                    w=b.w,
                    h=b.h,
                    head_x=b.x + b.w / 2.0,
                    head_y=b.y + self.head_ratio * b.h,
                    alive=b.alive,
                    occlusion=self._occlusion_of(b),
                )
            )
        return out
