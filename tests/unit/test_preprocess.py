import numpy as np

from aimlab.preprocess.ops import letterbox


def test_letterbox_shape_and_ratio():
    img = np.zeros((720, 1280, 3), dtype=np.uint8)
    out, r, pad = letterbox(img, 640)
    assert out.shape == (640, 640, 3)
    assert r == 0.5
    assert pad == (0, 140)  # vertical padding for 16:9


def test_letterbox_preserves_aspect():
    img = np.zeros((100, 200, 3), dtype=np.uint8)
    out, r, pad = letterbox(img, (200, 200))
    assert out.shape == (200, 200, 3)
    assert r == 1.0
    assert pad == (0, 50)
