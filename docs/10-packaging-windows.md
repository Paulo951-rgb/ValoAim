# Windows 11 packaging and clean-machine installation

## Artifacts

| Artifact | Produced by | State here |
|---|---|---|
| `dist/AimLab/AimLab.exe` onedir bundle | `packaging/build_windows.ps1` (PyInstaller spec) | Script and spec provided; not built in the Linux container |
| `dist/AimLab-windows-x64.zip` | same script | Not built here |
| `dist/AimLab-<version>-x64.msi` | `packaging/build_msi.ps1` + WiX 3.11 | Script provided; not built here |

The build script installs `.[gui,windows,dev]`, runs the full test suite, and refuses
to package if tests fail. PyInstaller collects Qt plugins, OpenCV, numpy, ONNX Runtime
and the `config/default.yaml` data file.

## Clean-machine procedure

1. Use a Windows 11 x64 VM with no Python, no Visual Studio and no GPU assumptions.
2. Copy `AimLab-windows-x64.zip`, extract, run `AimLab.exe --no-onboarding`.
3. Confirm the Dashboard starts a synthetic demo and shows non-zero detections.
4. Confirm `%LOCALAPPDATA%\AimLab\config\config.yaml` is created on first run and
   that saving from Settings creates `*.backup-*.yaml`.
5. Run Benchmark for `static` and `multi`; record FPS, P50/P95/P99 and match rate.
6. Export the diagnostic JSON and confirm no window title, replay path, model path,
   endpoint or username appears.
7. Record OS build, CPU, GPU, driver and whether ONNX Runtime selected CPU or a GPU
   provider in the release notes.

## Installer notes

- The MSI is per-machine (`ProgramFiles64Folder`) and uses a stable `UpgradeCode`;
  `MajorUpgrade` blocks downgrades.
- WiX 3.11 is required. WiX 4/5 syntax is different; the script intentionally does
  not pretend to support both.
- Code signing is not configured. Sign `AimLab.exe` and the MSI with the
  organisation certificate before distribution.

## What was and was not verified

The PyInstaller spec was exercised in this Linux container (PyInstaller 6.22.3,
Python 3.13): it produced `dist/AimLab/AimLab`, bundled
`_internal/config/default.yaml`, and `AimLab --help` ran successfully. That validates
the spec mechanics and the data-file path, not Windows behaviour.

The Linux development environment cannot execute Windows binaries or WiX. The
Windows portable bundle and MSI have **not** been built or run here. Until the
clean-machine checklist passes, treat Windows packaging as prepared but unvalidated.
