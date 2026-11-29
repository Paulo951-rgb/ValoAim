from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_pyproject_has_gui_and_windows_extras():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "[project.optional-dependencies]" in text
    assert "PySide6" in text
    assert "windows-capture" in text
    assert "onnxruntime-directml" in text
    assert "valoaim = \"valoaim.cli:main\"" in text


def test_pyinstaller_spec_includes_gui_entry():
    text = (ROOT / "packaging" / "valoaim.spec").read_text(encoding="utf-8")
    assert "valoaim.gui" in text
    assert "valoaim.cli" in text
    assert "valoaim.game" not in text


def test_ci_only_runs_v3_suite():
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "tests/valoaim" in workflow
    assert "tests/aimlab" not in workflow


def test_windows_build_script_installs_gui_and_windows_extras():
    text = (ROOT / "packaging" / "build_windows.ps1").read_text(encoding="utf-8")
    assert ".[gui,windows,dev]" in text
    assert "PyInstaller" in text


def test_source_tree_has_no_game_protocol_references():
    forbidden = (
        "valoaim.game",
        "GameClient",
        "GameHello",
        "GameState",
        "valoaim.game.v2",
        "localhost:7777",
    )
    for path in (ROOT / "src" / "valoaim").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        for token in forbidden:
            assert token not in text, f"{token} still referenced in {path}"
    assert not (ROOT / "src" / "valoaim" / "game").exists()


def test_model_notice_documents_third_party_weights():
    text = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    assert "Valorant" in text
    assert "dataset" in text.lower()
