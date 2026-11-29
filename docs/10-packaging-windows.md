# Windows 11 packaging and clean-machine installation

## Artifacts

| Artifact | Produced by | State here |
|---|---|---|
| `dist/AimLab/AimLab.exe` onedir bundle | `packaging/build_windows.ps1` (PyInstaller spec) | Script and spec provided; not built in the Linux container |
| `dist/AimLab-windows-x64.zip` | same script | Not built here |
| `dist/AimLab-<version>-x64.msi` | `packaging/build_msi.ps1` + WiX 3.11 | Script provided; not built here |

The build script installs `.[gui,windows,dev]`, runs the full test suite, and refuses
to package if tests fail. The `windows` extra includes `windows-capture` (WGC),
`dxcam` (DXGI), `pynvml` (NVIDIA telemetry), PySide6 and ONNX Runtime. On a
DirectML-only machine use `.[windows-dml]` instead, which installs
`onnxruntime-directml`. PyInstaller collects Qt plugins, OpenCV, numpy, ONNX Runtime,
the optional capture modules, `config/default.yaml`, `docs/` and any `.onnx` files
present in `models/` at build time. Models are not downloaded by the application.

## Clean-machine procedure

1. Use a Windows 11 x64 VM with no Python, no Visual Studio and no GPU assumptions.
2. Copy `AimLab-windows-x64.zip`, extract, run `AimLab.exe --no-onboarding`.
3. Confirm the Dashboard starts a synthetic demo and shows non-zero detections.
4. In the build virtual environment run `python -m aimlab.cli doctor` and confirm
   `windows_capture`, `dxcam`, `pynvml` and the expected ONNX providers are
   reported. (The packaged GUI executable has no console; use the source checkout
   for this diagnostic.)
5. Confirm `%LOCALAPPDATA%\AimLab\config\config.yaml` is created on first run and
   that saving from Settings creates `*.backup-*.yaml`.
6. Run Benchmark for `static` and `multi`; record FPS, P50/P95/P99 and match rate.
7. Put `yolo11n.onnx` in `models/`, open Detection, press **Inspect model** and
   **Load names**, then analyse a real video with **Analyze file → report**; confirm
   the annotated MP4 and `report.json` are produced.
8. Run `python -m aimlab.cli analyze --input ... --model ...` from the source
   checkout and compare its P50/P95/P99 with the GUI numbers.
9. Export the diagnostic JSON and confirm no window title, replay path, model path,
   endpoint, activation key value, `control.auth_token`, `unreal.auth_token` or
   username appears.
10. Record OS build, CPU, GPU, driver and whether ONNX Runtime selected CPU or a GPU
    provider in the release notes.
11. Optional Unreal path: run `python -m aimlab.cli serve-unreal-sim --port 7777`
    and confirm the GUI **Unreal Bridge** probe sees hello/state and that
    `python -m aimlab.cli e2e-unreal --frames 60` converges. This validates the
    AimLab client and simulator only; it does not validate the game plugin.
12. Install the game-side plugin described in `docs/13-unreal-integration.md` only in
    a training build, then run the 12-step end-to-end checklist and record the
    observed camera movement. Do not ship the plugin with a competitive client.

## Installer notes

- The MSI is per-machine (`ProgramFiles64Folder`) and uses a stable `UpgradeCode`;
  `MajorUpgrade` blocks downgrades.
- WiX 3.11 is required. WiX 4/5 syntax is different; the script intentionally does
  not pretend to support both.
- Code signing is not configured. Sign `AimLab.exe` and the MSI with the
  organisation certificate before distribution.

## What was and was not verified

The PyInstaller spec was exercised in this Linux container (PyInstaller 6.22.3,
Python 3.13; 244 tests passed at build time, current suite 265): it produced `dist/AimLab/AimLab`, bundled
`_internal/config/default.yaml`, and `AimLab --help` ran successfully. That validates
the spec mechanics and the data-file path, not Windows behaviour.

The Linux development environment cannot execute Windows binaries or WiX. The
Windows portable bundle and MSI have **not** been built or run here. WGC/DXGI and
the read-only activation key also remain unvalidated on Windows 11. Until the
clean-machine checklist passes, treat Windows packaging as prepared but unvalidated.
