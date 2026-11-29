"""Constant-velocity Kalman filter for bounding boxes (8-D state).

State: ``[cx, cy, aspect, h, vcx, vcy, vaspect, vh]`` where ``aspect = w/h``.
Measurement: ``[cx, cy, aspect, h]``. The predict step uses a per-frame ``dt`` of
1.0 (standard SORT/ByteTrack convention); wall-clock timestamps are used for
staleness, not for the filter dynamics.

Math follows the DeepSORT/ByteTrack formulation with position/velocity noise
weights relative to box height.
"""

from __future__ import annotations

import numpy as np

_STD_ASPECT = 1e-2
_STD_ASPECT_VEL = 1e-5


class KalmanBoxFilter:
    def __init__(
        self,
        bbox_xywh: tuple[float, float, float, float],
        std_weight_position: float = 1.0 / 20.0,
        std_weight_velocity: float = 1.0 / 160.0,
    ) -> None:
        x, y, w, h = bbox_xywh
        cx = x + w / 2.0
        cy = y + h / 2.0
        aspect = w / h if h > 0 else 1.0
        self._std_wp = std_weight_position
        self._std_wv = std_weight_velocity
        self.mean = np.array([cx, cy, aspect, h, 0.0, 0.0, 0.0, 0.0], dtype=float)
        std = [
            std_weight_position * h,
            std_weight_position * h,
            _STD_ASPECT,
            std_weight_position * h,
            std_weight_velocity * h,
            std_weight_velocity * h,
            _STD_ASPECT_VEL,
            std_weight_velocity * h,
        ]
        self.cov = np.diag(np.square(std))

    def predict(self, dt: float = 1.0) -> None:
        h = self.mean[3]
        wp, wv = self._std_wp, self._std_wv
        std_pos = [wp * h, wp * h, _STD_ASPECT, wp * h]
        std_vel = [wv * h, wv * h, _STD_ASPECT_VEL, wv * h]
        f = np.eye(8)
        f[0, 4] = dt
        f[1, 5] = dt
        f[2, 6] = dt
        f[3, 7] = dt
        q = np.diag(np.square(np.array(std_pos + std_vel) * np.sqrt(dt)))
        self.mean = f @ self.mean
        self.cov = f @ self.cov @ f.T + q

    def update(self, bbox_xywh: tuple[float, float, float, float]) -> None:
        x, y, w, h = bbox_xywh
        cx = x + w / 2.0
        cy = y + h / 2.0
        aspect = w / h if h > 0 else 1.0
        z = np.array([cx, cy, aspect, h], dtype=float)
        h_mat = np.eye(4, 8)
        wp = self._std_wp
        r = np.diag(np.square([wp * h, wp * h, _STD_ASPECT, wp * h]))
        s = h_mat @ self.cov @ h_mat.T + r
        k = self.cov @ h_mat.T @ np.linalg.inv(s)
        self.mean = self.mean + k @ (z - h_mat @ self.mean)
        i_kh = np.eye(8) - k @ h_mat
        self.cov = i_kh @ self.cov @ i_kh.T + k @ r @ k.T

    def translate(self, dx: float, dy: float) -> None:
        """Shift the state after camera motion compensation (pixels)."""
        self.mean[0] += float(dx)
        self.mean[1] += float(dy)

    def rescale(self, sx: float, sy: float) -> None:
        """Rescale the state and covariance after a frame-resolution change."""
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

    def state_xywh(self) -> tuple[float, float, float, float]:
        cx, cy, aspect, h = self.mean[:4]
        w = max(aspect * h, 1e-6)
        h = max(h, 1e-6)
        return cx - w / 2.0, cy - h / 2.0, w, h

    def state_xyxy(self) -> tuple[float, float, float, float]:
        x, y, w, h = self.state_xywh()
        return x, y, x + w, y + h
