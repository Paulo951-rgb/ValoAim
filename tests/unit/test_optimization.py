from __future__ import annotations

import pytest

from aimlab.config.schema import AppConfig
from aimlab.optimization import apply_profile


def test_profiles_change_explicit_knobs_only():
    cfg = AppConfig()
    out = apply_profile(cfg, "eco")
    assert out.performance.profile == "eco"
    assert out.performance.analysis_fps == 60.0
    assert out.detection.input_size == 320
    assert out.performance.intra_op_threads == 1
    assert out.capture.stale_ms == 60.0
    assert cfg.performance.analysis_fps == 120.0


def test_custom_does_not_change_values():
    cfg = AppConfig()
    cfg.detection.input_size = 512
    out = apply_profile(cfg, "custom")
    assert out.performance.profile == "custom"
    assert out.detection.input_size == 512


def test_unknown_profile_is_rejected():
    with pytest.raises(ValueError, match="unknown"):
        apply_profile(AppConfig(), "turbo")
