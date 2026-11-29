# Windows packaging (ValoAim v2)

Target: Windows 11 x64, Python 3.11–3.13. The build is an onedir PyInstaller
bundle of the v2 application (`valoaim`), not the legacy `aimlab` package.
The MSI is optional and requires WiX Toolset 3.11.

## Build and verify

On a Windows 11 machine:

```powershell
.\packaging\build_windows.ps1
.\dist\ValoAim\ValoAim.exe --help
.\dist\ValoAim\ValoAim.exe
```

The script installs `.[gui,windows,dev]`, runs the full test suite, refuses to
package if tests fail, runs `ValoAim.exe --help` as an exit-code smoke test, and writes
`dist\ValoAim-windows-x64.zip`.

For an MSI:

```powershell
.\packaging\build_msi.ps1 -Version 2.0.0
```

Clean-machine acceptance checklist (must be performed on the target, not inferred):

1. Copy the zip to a clean Windows 11 VM without Python installed.
2. Extract and launch `ValoAim.exe --help`; it must exit 0. The windowed
   executable has no attached console, so verify the exit code rather than
   expecting printed usage.
3. Launch `ValoAim.exe`; the home page must show the three pages and the
   component report (capture, model, game bridge, interface).
4. Start the analysis with a real model; confirm FPS, inference time and
   latency are measured, not placeholders.
5. Run `python -m valoaim serve-sim` separately and connect the GUI to it;
   confirm the game status becomes connected and commands are acknowledged.
6. Confirm no credentials appear in the log or exported diagnostics.
7. Record the Windows build, CPU, GPU and driver in the release notes.

## Status in this repository

The spec copies `models/` into the bundle when it exists. Model weights and the
upstream dataset have their own licensing terms (see `THIRD_PARTY_NOTICES.md`);
do not distribute a bundle containing them until those terms are satisfied.
The spec also copies `THIRD_PARTY_NOTICES.md`.

The spec and entry point are validated by `tests/valoaim/test_packaging.py`
and by a Linux PyInstaller smoke build when PyInstaller is installed. The Linux
container cannot execute Windows binaries or WiX, so the Windows executable and
MSI have **not** been built or run here. Do not claim Windows packaging is
validated until the checklist above passes.

The legacy `aimlab.spec` is kept only for rollback and is not used by CI.
