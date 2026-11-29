"""Reproducibility metadata: git SHA, software version, config hash, environment.

Every benchmark and validation report embeds this so a result can be tied to the
exact software version and configuration that produced it.
"""

from __future__ import annotations

import platform
import subprocess
import sys

from aimlab import __version__
from aimlab.clock import wallclock_iso
from aimlab.config.loader import config_hash
from aimlab.config.schema import AppConfig
from aimlab.system import describe_hardware


def git_sha() -> str:
    try:
        out = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, timeout=5)
        return out.stdout.strip() or "unknown"
    except Exception:
        return "unknown"


def git_dirty() -> bool:
    """True when tracked files differ from HEAD (uncommitted changes)."""
    try:
        out = subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True, timeout=5)
        return bool(out.stdout.strip())
    except Exception:
        return False


def package_versions() -> dict[str, str]:
    versions = {"aimlab": __version__, "python": sys.version.split()[0]}
    for name in ("numpy", "cv2", "pydantic", "scipy", "psutil", "PIL", "yaml", "pytest", "onnxruntime"):
        try:
            mod = __import__(name)
            versions[name] = getattr(mod, "__version__", "unknown")
        except Exception:
            versions[name] = "missing"
    return versions


def environment_info() -> dict[str, object]:
    return {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "python": sys.version.split()[0],
        "hardware": describe_hardware(),
    }


def collect_meta(cfg: AppConfig) -> dict[str, object]:
    return {
        "timestamp": wallclock_iso(),
        "git_sha": git_sha(),
        "git_dirty": git_dirty(),
        "version": __version__,
        "config_hash": config_hash(cfg),
        "config": cfg.model_dump(mode="json"),
        "environment": environment_info(),
        "packages": package_versions(),
    }
