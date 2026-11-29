# Third-party notices

ValoAim v3 references the following external resources. This file records what
is known; it is not legal advice.

## 1. `aleyaneez/Valorant-Characters-Detection`

- URL: https://github.com/aleyaneez/Valorant-Characters-Detection
- Contents used: `best.pt` (YOLO11s checkpoint), `test.py` (reference only),
  `requirements.txt`, notebook, dataset export.
- License of the repository: **none declared** (GitHub API reports no license).
- Model weights: derived from Ultralytics YOLO11s. Ultralytics code and
  derivatives are distributed under **AGPL-3.0**; the checkpoint metadata must be
  checked before redistribution.
- Dataset: Roboflow export `valorant-char-detection.v3i.yolov11`; its `data.yaml`
  declares **CC BY 4.0**. The images are Valorant gameplay captures; game assets
  remain the property of their owners.
- ValoAim does **not** commit or redistribute `best.pt`, `best.onnx`, the
  dataset, or dataset images. They are ignored by `.gitignore` and must be
  obtained by the user.
- Before distributing a build that bundles the model, verify AGPL-3.0
  obligations and dataset attribution/permission.

## 2. Ultralytics YOLO

- Used only if the user installs `ultralytics` and loads a `.pt` checkpoint, or
  for the one-time ONNX export.
- License: AGPL-3.0 (see https://github.com/ultralytics/ultralytics).
- ONNX Runtime is used under its own MIT license for the exported `.onnx`.

## 3. Windows capture libraries

| Package | License (typical) | Role |
|---|---|---|
| `windows-capture` | MIT | Windows Graphics Capture backend |
| `dxcam` | MIT | DXGI Desktop Duplication fallback |
| Win32 GDI (`ctypes`) | Windows API | last-resort capture |

These libraries are optional. ValoAim reports which backend actually started.

## 4. Python dependencies

| Package | License (typical) |
|---|---|
| NumPy | BSD-3-Clause |
| OpenCV | Apache-2.0 |
| PySide6 / Qt | LGPL-3.0 / commercial |
| ONNX Runtime | MIT |
| ONNX Runtime DirectML | MIT |
| psutil | BSD-3-Clause |
| pytest | MIT |

Check the installed versions for the exact terms.

## 5. Removed components

ValoAim v3 no longer contains or uses Unreal Engine code, a game protocol, a
game session/token, a local game simulator, native actor data, an aim-correction
controller or a fire controller. No Unreal Engine license is required by this
repository.
