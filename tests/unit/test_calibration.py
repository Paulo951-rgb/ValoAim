from __future__ import annotations

import pytest

from aimlab.calibration import CalibrationSample, fit_counts_per_degree, parse_pairs
from aimlab.errors import ConfigError


def test_fit_recovers_slope_and_intercept():
    samples = [CalibrationSample(100, 5), CalibrationSample(200, 10), CalibrationSample(300, 15)]
    result = fit_counts_per_degree(samples)
    assert result.counts_per_degree == pytest.approx(20.0)
    assert result.intercept_counts == pytest.approx(0.0, abs=1e-9)
    assert result.r2 == pytest.approx(1.0)
    assert result.n_samples == 3


def test_fit_rejects_degenerate_input():
    with pytest.raises(ConfigError):
        fit_counts_per_degree([CalibrationSample(100, 5)])
    with pytest.raises(ConfigError):
        fit_counts_per_degree([CalibrationSample(100, 5), CalibrationSample(200, 5)])
    with pytest.raises(ConfigError):
        fit_counts_per_degree([CalibrationSample(100, 5), CalibrationSample(-200, 10)])


def test_parse_pairs():
    samples = parse_pairs("400:10, 200:5")
    assert [s.counts for s in samples] == [400, 200]
    assert [s.degrees for s in samples] == [10, 5]
    with pytest.raises(ConfigError):
        parse_pairs("400-10")
    with pytest.raises(ConfigError):
        parse_pairs("")


def test_sample_rejects_zero_rotation():
    with pytest.raises(ConfigError):
        CalibrationSample(10, 0)
