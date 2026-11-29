# Windows packaging

Target: Windows 11 x64, Python 3.11–3.13. The build is an onedir PyInstaller bundle;
the MSI is optional and requires WiX Toolset 3.11.

## Build and verify

On a Windows 11 machine:

```powershell
.\packaging\build_windows.ps1
.\dist\AimLab\AimLab.exe --no-onboarding
```

The script installs `.[gui,windows,dev]`, runs the full test suite, refuses to
package if tests fail, and writes `dist\AimLab-windows-x64.zip`.

For an MSI:

```powershell
.\packaging\build_msi.ps1 -Version 0.1.0
```

Clean-machine acceptance checklist (must be performed on the target, not inferred):

1. Copy the zip to a clean Windows 11 VM without Python installed.
2. Extract and launch `AimLab.exe --no-onboarding`.
3. The Dashboard must show a running synthetic demo with non-zero detections.
4. Open Settings, save a change, confirm `%LOCALAPPDATA%\AimLab\config\config.yaml`
   exists and a timestamped backup was created.
5. Run Benchmark with `full scenario` for at least `static`; confirm measured FPS
   and P50 latency are non-zero.
6. Export a diagnostic report from Logs; confirm no window title, replay path or
   username appears in the JSON.
7. Record the Windows build, CPU, GPU and driver in the release notes.

## Status in this repository

The PyInstaller spec was exercised on Linux (PyInstaller 6.22.3, Python 3.13): the
bundle built and `AimLab --help` ran, which validates the spec and bundled config
path. The Linux container cannot execute Windows binaries or WiX, so the Windows
executable and MSI have **not** been built or run here. Do not claim Windows
packaging is validated until the checklist above passes.
