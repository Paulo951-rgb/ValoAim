"""Constant-velocity Kalman filter for bounding boxes.

State: ``[cx, cy, aspect, h, vcx, vcy, vaspect, vh]`` with ``aspect = w / h``.
Measurement: ``[cx, cy, aspect, h]``. This is the standard SORT/ByteTrack
formulation with noise scaled by box height.
"""

from __future__ import annotations

import numpy as np

from valoaim.contracts import BBox

_STD_ASPECT = 1e-2
_STD_ASPECT_VEL = 1e-5


class KalmanBoxFilter:
    def __init__(
        self,
        bbox: BBox,
        std_weight_position: float = 1.0 / 20.0,
        std_weight_velocity: float = 1.0 / 160.0,
    ) -> None:
        self._wp = float(std_weight_position)
        self._wv = float(std_weight_velocity)
        cx, cy = bbox.center.as_tuple()
        aspect = bbox.w / bbox.h
        self.mean = np.array([cx, cy, aspect, bbox.h, 0.0, 0.0, 0.0, 0.0], dtype=float)
        std = [
            self._wp * bbox.h, self._wp * bbox.h, _STD_ASPECT, self._wp * bbox.h,
            self._wv * bbox.h, self._wv * bbox.h, _STD_ASPECT_VEL, self._wv * bbox.h,
        ]
        self.cov = np.diag(np.square(std))

    def predict(self, dt: float = 1.0) -> None:
        dt = max(1e-3, float(dt))
        h = float(self.mean[3])
        std_pos = [self._wp * h, self._wp * h, _STD_ASPECT, self._wp * h]
        std_vel = [self._wv * h, self._wv * h, _STD_ASPECT_VEL, self._wv * h]
        transition = np.eye(8)
        transition[0, 4] = dt
        transition[1, 5] = dt
        transition[2, 6] = dt
        transition[3, 7] = dt
        process = np.diag(np.square(np.array(std_pos + std_vel) * np.sqrt(dt)))
        self.mean = transition @ self.mean
        self.cov = transition @ self.cov @ transition.T + process

    def update(self, bbox: BBox) -> None:
        cx, cy = bbox.center.as_tuple()
        aspect = bbox.w / bbox.h
        measurement = np.array([cx, cy, aspect, bbox.h], dtype=float)
        observation = np.eye(4, 8)
        noise = np.diag(np.square([self._wp * bbox.h, self._wp * bbox.h, _STD_ASPECT, self._wp * bbox.h]))
        innovation = observation @ self.cov @ observation.T + noise
        gain = self.cov @ observation.T @ np.linalg.inv(innovation)
        self.mean = self.mean + gain @ (measurement - observation @ self.mean)
        residual = np.eye(8) - gain @ observation
        self.cov = residual @ self.cov @ residual.T + gain @ noise @ gain.T

    def translate(self, dx: float, dy: float) -> None:
        self.mean[0] += float(dx)
        self.mean[1] += float(dy)

    def rescale(self, sx: float, sy: float) -> None:
        if sx <= 0.0 or sy <= 0.0:
            return
        self.mean[0] *= sx
        self.mean[1] *= sy
        self.mean[3] *= sy
        self.mean[4] *= sx
        self.mean[5] *= sy
        self.mean[7] *= sy
        scale = np.array([sx, sy, 1.0, sy, sx, sy, 1.0, sy], dtype=float)
        self.cov = self.cov * scale[:, None] * scale[None, :]

    @property
    def bbox(self) -> BBox:
        cx, cy, aspect, height = self.mean[:4]
        height = max(float(height), 1e-6)
        width = max(float(aspect * height), 1e-6)
        return BBox(float(cx - width / 2.0), float(cy - height / 2.0), width, height)

    @property
    def velocity(self) -> tuple[float, float]:
        return float(self.mean[4]), float(self.mean[5])
