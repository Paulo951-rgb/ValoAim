"""Camera-motion compensation for screen-space tracking.

When the player turns, every opponent shifts in the captured image even if nobody
moved in the world. A tracker that only predicts constant velocity then associates
the wrong detection. This module estimates the dominant frame-to-frame translation
with phase correlation on a downscaled grayscale pair. It is intentionally cheap and
returns ``(0, 0)`` when the correlation is weak, so a bad estimate cannot move every
track.
"""

from __future__ import annotations

import cv2
import numpy as np


def estimate_translation(
    previous: np.ndarray,
    current: np.ndarray,
    *,
    max_size: int = 320,
    min_response: float = 0.1,
) -> tuple[float, float]:
    """Estimate the image-space translation between two BGR frames."""
    if previous.shape[:2] != current.shape[:2]:
        return 0.0, 0.0
    prev_gray = cv2.cvtColor(previous, cv2.COLOR_BGR2GRAY) if previous.ndim == 3 else previous
    curr_gray = cv2.cvtColor(current, cv2.COLOR_BGR2GRAY) if current.ndim == 3 else current
    h, w = prev_gray.shape[:2]
    scale = min(1.0, max_size / max(h, w))
    if scale < 1.0:
        size = (max(1, int(w * scale)), max(1, int(h * scale)))
        prev_gray = cv2.resize(prev_gray, size, interpolation=cv2.INTER_AREA)
        curr_gray = cv2.resize(curr_gray, size, interpolation=cv2.INTER_AREA)
    prev_f = prev_gray.astype(np.float32)
    curr_f = curr_gray.astype(np.float32)
    window = cv2.createHanningWindow((prev_f.shape[1], prev_f.shape[0]), cv2.CV_32F)
    try:
        (dx, dy), response = cv2.phaseCorrelate(prev_f, curr_f, window)
    except cv2.error:
        return 0.0, 0.0
    if not np.isfinite(response) or response < min_response:
        return 0.0, 0.0
    if not (np.isfinite(dx) and np.isfinite(dy)):
        return 0.0, 0.0
    return float(dx / scale), float(dy / scale)
