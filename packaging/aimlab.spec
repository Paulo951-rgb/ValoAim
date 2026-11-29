# -*- mode: python -*-
# PyInstaller spec for the AimLab desktop application.
# Build on Windows 11 from the repository root:
#   python -m pip install -e ".[gui,windows]"
#   python -m pip install pyinstaller
#   python -m PyInstaller packaging/aimlab.spec --noconfirm --clean

from pathlib import Path

project_root = Path(SPECPATH).resolve().parent
src = project_root / "src"

datas = [
    (str(project_root / "config" / "default.yaml"), "config"),
    (str(project_root / "README.md"), "."),
]
docs = project_root / "docs"
if docs.is_dir():
    datas.append((str(docs), "docs"))
models = project_root / "models"
if models.is_dir():
    datas.append((str(models), "models"))

hidden_imports = [
    "onnxruntime",
    "onnxruntime.capi",
    "onnxruntime.providers",
    "onnxruntime.providers.cpu",
    "onnxruntime.providers.cuda",
    "onnxruntime.providers.dml",
    "onnxruntime.providers.tensorrt",
    "onnxruntime.providers.openvino",
    "PySide6.QtCore",
    "PySide6.QtGui",
    "PySide6.QtWidgets",
    "windows_capture",
    "dxcam",
    "pynvml",
]

a = Analysis(
    [str(src / "aimlab" / "gui" / "app.py")],
    pathex=[str(src)],
    datas=datas,
    hiddenimports=hidden_imports,
    excludes=["pytest", "tkinter", "matplotlib", "IPython", "jupyter"],
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, a.zipfiles)
exe = EXE(
    pyz,
    a.scripts,
    [],
    name="AimLab",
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
    name="AimLab",
)
