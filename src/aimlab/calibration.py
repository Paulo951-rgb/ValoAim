"""Mouse-count calibration from measured rotations.

AimLab works in pixels, then converts degrees to raw mouse counts. The missing
constant is the game's counts-per-degree for the current sensitivity/weapon. This
module fits it from at least two measured ``(counts, degrees)`` pairs instead of
asking the operator to guess.

The fit is a straight line ``counts = slope * degrees + intercept``. The intercept
absorbs a small measurement offset; the slope is the value stored in
``math.counts_per_degree``. A low R² is reported rather than hidden.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from aimlab.errors import ConfigError


@dataclass(frozen=True, slots=True)
class CalibrationSample:
    counts: float
    degrees: float

    def __post_init__(self) -> None:
        if not np.isfinite(self.counts) or not np.isfinite(self.degrees):
            raise ConfigError("calibration values must be finite")
        if abs(self.degrees) < 1e-9:
            raise ConfigError("calibration rotation must be non-zero")


@dataclass(frozen=True, slots=True)
class CalibrationResult:
    counts_per_degree: float
    intercept_counts: float
    r2: float
    rmse_counts: float
    n_samples: int


def fit_counts_per_degree(samples: list[CalibrationSample]) -> CalibrationResult:
    """Fit ``counts ~ degrees`` and return the slope and quality metrics."""
    if len(samples) < 2:
        raise ConfigError("at least two calibration samples are required")
    degrees = np.array([s.degrees for s in samples], dtype=float)
    counts = np.array([s.counts for s in samples], dtype=float)
    if np.ptp(degrees) < 1e-9:
        raise ConfigError("calibration samples need at least two distinct rotations")
    slope, intercept = np.polyfit(degrees, counts, 1)
    if not np.isfinite(slope) or slope <= 0:
        raise ConfigError(f"invalid counts-per-degree slope: {slope!r}")
    predicted = slope * degrees + intercept
    residual = counts - predicted
    ss_res = float(np.sum(residual**2))
    ss_tot = float(np.sum((counts - counts.mean()) ** 2))
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else 1.0
    return CalibrationResult(
        counts_per_degree=float(slope),
        intercept_counts=float(intercept),
        r2=float(r2),
        rmse_counts=float(np.sqrt(np.mean(residual**2))),
        n_samples=len(samples),
    )


def parse_pairs(text: str) -> list[CalibrationSample]:
    """Parse ``counts:degrees,counts:degrees`` into samples."""
    samples: list[CalibrationSample] = []
    for item in text.split(","):
        item = item.strip()
        if not item:
            continue
        parts = item.split(":")
        if len(parts) != 2:
            raise ConfigError(f"invalid calibration pair {item!r}; expected counts:degrees")
        try:
            counts, degrees = float(parts[0]), float(parts[1])
        except ValueError as exc:
            raise ConfigError(f"invalid calibration pair {item!r}") from exc
        samples.append(CalibrationSample(counts=counts, degrees=degrees))
    if not samples:
        raise ConfigError("no calibration pairs supplied")
    return samples
