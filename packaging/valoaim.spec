# -*- mode: python -*-
# PyInstaller spec for ValoAim v3 (Windows onedir build).
# Build on Windows 11 from the repository root:
#   python -m pip install -e ".[gui,windows]"
#   python -m pip install pyinstaller
#   python -m PyInstaller packaging/valoaim.spec --noconfirm --clean

from pathlib import Path

project_root = Path(SPECPATH).resolve().parent
src = project_root / "src"

datas = [
    (str(project_root / "README.md"), "."),
    (str(project_root / "THIRD_PARTY_NOTICES.md"), "."),
]
docs = project_root / "docs"
if docs.is_dir():
    datas.append((str(docs), "docs"))
models = project_root / "models"
if models.is_dir():
    datas.append((str(models), "models"))

hidden_imports = [
    "valoaim",
    "valoaim.cli",
    "valoaim.gui",
    "valoaim.gui.app",
    "valoaim.gui.main_window",
    "valoaim.gui.pages.home",
    "valoaim.gui.pages.analysis",
    "valoaim.gui.pages.settings",
    "onnxruntime",
    "onnxruntime.capi",
    "onnxruntime.capi._pybind_state",
    "PySide6.QtCore",
    "PySide6.QtGui",
    "PySide6.QtWidgets",
    "windows_capture",
    "windows_capture.windows_capture",
    "dxcam",
    "pynvml",
]

a = Analysis(
    [str(project_root / "packaging" / "valoaim_entry.py")],
    pathex=[str(src)],
    datas=datas,
    hiddenimports=hidden_imports,
    excludes=["pytest", "tkinter", "matplotlib", "IPython", "jupyter"],
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data)
exe = EXE(
    pyz,
    a.scripts,
    [],
    name="ValoAim",
    debug=False,
    bootstrap=False,
    upx=True,
    console=False,
    icon=None,
    exclude_binaries=True,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    name="ValoAim",
)
