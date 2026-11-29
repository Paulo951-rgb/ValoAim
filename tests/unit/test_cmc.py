from __future__ import annotations

import cv2
import numpy as np
import pytest

from aimlab.tracking.cmc import estimate_translation


def test_translation_is_recovered():
    base = np.zeros((160, 220, 3), dtype=np.uint8)
    base[40:100, 50:130] = 255
    shifted = cv2.warpAffine(base, np.float32([[1, 0, 8], [0, 1, -5]]), (220, 160))
    dx, dy = estimate_translation(base, shifted)
    assert dx == pytest.approx(8.0, abs=0.5)
    assert dy == pytest.approx(-5.0, abs=0.5)


def test_flat_images_are_not_trusted():
    base = np.zeros((80, 100, 3), dtype=np.uint8)
    assert estimate_translation(base, base.copy()) == (0.0, 0.0)


def test_size_change_returns_zero():
    a = np.zeros((80, 100, 3), dtype=np.uint8)
    b = np.zeros((90, 100, 3), dtype=np.uint8)
    assert estimate_translation(a, b) == (0.0, 0.0)
