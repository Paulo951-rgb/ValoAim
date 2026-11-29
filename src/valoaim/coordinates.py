"""Explicit coordinate transforms between game viewport, frame and screen.

All points are pixels with a top-left origin. The game protocol reports viewport
coordinates; the detector reports frame coordinates. When the captured frame is a
scaled copy of the whole viewport, a uniform scale is enough. A capture region is
a crop: its origin must be supplied, otherwise native coordinates cannot be
mapped safely and the caller must not merge them.
"""

from __future__ import annotations

from dataclasses import dataclass

from valoaim.contracts import BBox, Point


@dataclass(frozen=True, slots=True)
class ViewportTransform:
    viewport_width: int
    viewport_height: int
    frame_width: int
    frame_height: int
    offset_x: float = 0.0
    offset_y: float = 0.0

    def __post_init__(self) -> None:
        if min(self.viewport_width, self.viewport_height, self.frame_width, self.frame_height) <= 0:
            raise ValueError("viewport and frame dimensions must be positive")

    @property
    def scale_x(self) -> float:
        return self.frame_width / self.viewport_width

    @property
    def scale_y(self) -> float:
        return self.frame_height / self.viewport_height

    def viewport_to_frame(self, point: Point) -> Point:
        return Point(
            (point.x - self.offset_x) * self.scale_x,
            (point.y - self.offset_y) * self.scale_y,
        )

    def frame_to_viewport(self, point: Point) -> Point:
        return Point(
            point.x / self.scale_x + self.offset_x,
            point.y / self.scale_y + self.offset_y,
        )

    def box_to_frame(self, box: BBox) -> BBox:
        return BBox(
            (box.x - self.offset_x) * self.scale_x,
            (box.y - self.offset_y) * self.scale_y,
            box.w * self.scale_x,
            box.h * self.scale_y,
        )

    def box_to_viewport(self, box: BBox) -> BBox:
        return BBox(
            box.x / self.scale_x + self.offset_x,
            box.y / self.scale_y + self.offset_y,
            box.w / self.scale_x,
            box.h / self.scale_y,
        )


def viewport_to_screen(point: Point, window_origin: Point) -> Point:
    return Point(point.x + window_origin.x, point.y + window_origin.y)


def screen_to_viewport(point: Point, window_origin: Point) -> Point:
    return Point(point.x - window_origin.x, point.y - window_origin.y)


def pixels_to_degrees(dx_px: float, dy_px: float, width: int, height: int,
                      fov_h_deg: float, fov_v_deg: float) -> tuple[float, float]:
    """Convert a viewport pixel offset to camera degrees (right/up positive)."""
    if width <= 0 or height <= 0:
        raise ValueError("viewport dimensions must be positive")
    return (dx_px * fov_h_deg / width, -dy_px * fov_v_deg / height)
