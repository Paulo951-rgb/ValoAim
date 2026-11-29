"""Colour-blob detector — a real, CPU-validated detector for the synthetic game.

Pipeline: BGR -> HSV -> inRange(colour) -> morphological open/close -> external
contours -> bounding boxes. Confidence is the contour fill ratio
(contour_area / bbox_area): a solid rectangle scores ~1.0, an occluded L-shape
scores lower. This is genuine image processing on the rendered frame, not a lookup
of the ground truth.
"""

from __future__ import annotations

import cv2
import numpy as np

from aimlab.contracts import Detection, Frame
from aimlab.detection.base import Detector


class ColorBlobDetector(Detector):
    name = "color_blob"
    validated_here = True
    validated_on_target = False

    def __init__(
        self,
        hsv_low: list[int],
        hsv_high: list[int],
        min_area: int,
        conf_threshold: float = 0.0,
    ) -> None:
        self._low = np.array(hsv_low, dtype=np.uint8)
        self._high = np.array(hsv_high, dtype=np.uint8)
        self._min_area = int(min_area)
        self._conf_threshold = float(conf_threshold)
        self._kernel = np.ones((3, 3), np.uint8)

    def detect(self, frame: Frame) -> list[Detection]:
        hsv = cv2.cvtColor(frame.image, cv2.COLOR_BGR2HSV)
        mask = cv2.inRange(hsv, self._low, self._high)
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, self._kernel)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, self._kernel)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        dets: list[Detection] = []
        for idx, c in enumerate(contours):
            area = cv2.contourArea(c)
            if area < self._min_area:
                continue
            x, y, w, h = cv2.boundingRect(c)
            if w <= 0 or h <= 0:
                continue
            conf = float(min(1.0, area / float(w * h)))
            if conf < self._conf_threshold:
                continue
            dets.append(Detection(x=float(x), y=float(y), w=float(w), h=float(h),
                                  conf=conf, temp_id=idx, t_capture=frame.t_capture))
        return dets
