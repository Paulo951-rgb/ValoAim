"""Packaging and entry-point regression tests (no Windows execution claim)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def test_valoaim_spec_targets_v2_entry_point():
    spec = (ROOT / "packaging" / "valoaim.spec").read_text(encoding="utf-8")
    assert 'name="ValoAim"' in spec
    assert "valoaim_entry.py" in spec
    assert "aimlab" not in spec.lower()
    assert (ROOT / "packaging" / "valoaim_entry.py").is_file()


def test_packaged_entry_point_help_exits_zero():
    env = dict(os.environ)
    env.setdefault("QT_QPA_PLATFORM", "offscreen")
    result = subprocess.run(
        [sys.executable, str(ROOT / "packaging" / "valoaim_entry.py"), "--help"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    assert "usage:" in result.stdout


def test_windows_scripts_use_valoaim():
    build = (ROOT / "packaging" / "build_windows.ps1").read_text(encoding="utf-8")
    msi = (ROOT / "packaging" / "build_msi.ps1").read_text(encoding="utf-8")
    assert "packaging/valoaim.spec" in build
    assert "dist\\ValoAim\\ValoAim.exe" in build
    assert "AimLab" not in build
    assert "ValoAim" in msi
    assert "AimLab" not in msi


def test_ci_uses_v2_package_and_windows_executable():
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "tests/valoaim" in ci
    assert "packaging/valoaim.spec" in ci
    assert "dist\\ValoAim\\ValoAim.exe" in ci
    assert "aimlab.cli" not in ci


def test_cli_help_exits_zero():
    result = subprocess.run(
        [sys.executable, "-m", "valoaim", "--help"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr


def test_gui_help_exits_zero():
    pytest.importorskip("PySide6")
    env = dict(os.environ)
    env.setdefault("QT_QPA_PLATFORM", "offscreen")
    result = subprocess.run(
        [sys.executable, "-m", "valoaim.gui", "--help"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    assert "ValoAim desktop application" in result.stdout
