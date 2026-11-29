# AimLab implementation roadmap

Status date: 2026-11-29. This document is the Phase A audit for the finalisation
mission. It records what exists, what is partial, what is absent, and the order in
which the remaining work is delivered. It is deliberately factual: an item is only
"done" when a test or a measured run in this repository proves it.

## 1. Verified baseline

| Area | State in repository | Evidence |
|---|---|---|
| Data contracts | Complete | `contracts.py`, contract tests |
| Typed configuration | Complete for current fields | Pydantic schema, config tests |
| Config backup/hash | Complete | backup-collision and hash tests |
| Synthetic capture | Complete | scenario/render tests |
| Replay capture | Complete for images/video | replay E2E test |
| WGC / DXGI capture | Not implemented on target | adapter raises explicit error |
| Colour-blob detection | Complete for synthetic scene | detection and benchmark checks |
| YOLO ONNX adapter | Post-processing complete; inference path unvalidated | unit tests; no model at baseline |
| ByteTrack + Kalman | Complete with residual limits | tracking tests |
| Head estimation | Anatomical + shape completion | head tests |
| Target selection | Complete | target tests |
| Math engine + 4 controllers | Complete | math tests, controller report |
| Activation state machine | Complete, no fire path | assist tests |
| Recording sink | Complete | pipeline/benchmark tests |
| Official game API sink | Absent by design | raises `NotValidatedOnTargetError` |
| Async runner | Complete, bounded latest-wins | runner tests |
| Metrics | CPU/RAM real; GPU/VRAM honestly `None` | metrics tests |
| CLI | Complete | `validate`, `benchmark`, `run`, etc. |
| Desktop GUI | Delivered, tested offscreen | `aimlab/gui`, 12 GUI tests |
| Installer / executable | Scripts delivered; Windows not built | `packaging/`, CI workflow |
| User documentation | Delivered | `docs/09`, `docs/10`, README |

Historical measurements (157 tests, 27 validation checks, 10 benchmark scenarios,
141.5–153.4 FPS on this CPU) were reproduced before this phase. They are not
guarantees for Windows or GPU hardware.

## 2. Confirmed defects and gaps found in this audit

1. `Pipeline` never calls `Detector.open()`. The YOLO adapter therefore cannot run
   through `Pipeline`, `ThreadedRunner` or `evaluate_scenario`, even with a valid
   model. This is a real integration defect.
2. `YoloOnnxDetector` has no model inspection or metadata reporting. A bad file only
   fails at session creation with an opaque error.
3. Config saves are not atomic (a crash mid-write can truncate the file) and there is
   no schema version/migration path.
4. There are no user profiles or import/export helpers.
5. Tracking quality metrics (ID switches, fragmentation, false positives/negatives,
   continuity, position error) are not reported by `evaluate_scenario`.
6. No GUI exists, so no start/stop control, live preview, configuration editor,
   diagnostics, logs viewer, simulation page or benchmark page.
7. No user-facing error boundary around long operations; a benchmark blocks the
   caller.
8. No packaging, installer, icon, first-run experience or Windows CI workflow.
9. Windows capture adapters are placeholders; they must either be implemented with
   an optional real backend or remain explicitly blocked.
10. Documentation does not describe installation, GUI use, model management,
    troubleshooting or release procedure.

## 3. Required dependencies

Already used and Windows-compatible: `numpy`, `opencv-python-headless`, `pydantic`,
`PyYAML`, `psutil`, `scipy`, `pillow`.

New, optional:

- `PySide6` for the desktop GUI (`[gui]` extra).
- `onnxruntime` for real ONNX inference (`[onnx]` extra). CPU is the fallback;
  CUDA/DirectML providers are used only when the runtime reports them.
- `onnx` for model inspection in development/tests (`[dev]` extra); the GUI works
  without it but reports reduced metadata.
- `pytest-cov` for coverage (`[dev]` extra); GUI tests use the Qt offscreen platform
  and a small `QApplication` fixture instead of `pytest-qt`.
- `pyinstaller` and WiX Toolset 3.11 for Windows packaging (build-time only).

No model is downloaded automatically. The user supplies an ONNX file and the
application validates its provenance-independent structure (path, size, ONNX
checker, input/output shapes). Licence and accuracy remain the user's responsibility
and are displayed as such.

## 4. Delivery order

### Phase B — core stabilisation
- Add `Detector.open()/close()` lifecycle to `Pipeline`, `ThreadedRunner`,
  `evaluate_scenario` and GUI workers.
- Add `aimlab/models.py`: model discovery, ONNX inspection, provider reporting.
- Make config saves atomic; add `version` and migration; add profile helpers.
- Add tracking quality metrics to evaluation and tests.
- Add diagnostics report builder.
- Validation: all previous tests plus new regression tests; no changed metric may be
  presented without a run.

### Phase C — desktop GUI
- `aimlab/gui` package: application, main window, 12 pages (Dashboard, Capture,
  Detection, Tracking, Target Selection, Aim Controller, Performance, Statistics,
  Settings, Logs, Benchmark).
- Real start/stop pipeline worker, live preview, status/metrics from
  `MetricsSnapshot`, no fabricated values.
- Offscreen GUI smoke tests and interaction tests.
- Validation: GUI starts headless, all pages instantiate, demo runs frames, stop
  releases threads, config save/restore and simulation actions work.

### Phase D — model integration
- Model file picker and inspector in Detection page.
- YOLO inference path exercised with a generated tiny ONNX fixture in tests.
- CPU provider default; GPU providers only if `onnxruntime.get_available_providers()`
  reports them. No accuracy claim without a real model.
- Validation: inference returns detections on the fixture; bad/missing model shows a
  clear error; no network access.

### Phase E — tracking/detection quality
- Report ID switches, fragmentation, false positives/negatives, continuity, position
  error and association accuracy against synthetic ground truth.
- Add tests for crossing/merging/fast targets; keep documented residuals visible.
- Validation: benchmark report contains the new fields; old tests still pass.

### Phase F — Windows capture (open)
- Keep synthetic/replay as validated.
- WGC/DXGI are adapters around optional libraries; they remain unvalidated on target.
  Do not add an unverified input library
  adapter until it can be run and measured on the Windows 11 target.
- Validation performed: the GUI surfaces the error; no fake frames are produced.

### Phase G — standalone demo and API boundary
- Demo mode works with no game: synthetic scenes, multiple bots, occlusion,
  resolution changes, reproducible seeds.
- Define an explicit `GameApiSink` contract (connect/read/command/confirm/timeout/
  reconnect) but do not invent an endpoint. Without a spec it remains non-functional.
- Validation: demo E2E with no external service; API sink errors are actionable.

### Phase H — UX, logs, diagnostics
- First-run onboarding, tooltips, status indicators, confirmation for destructive
  actions, integrated help.
- Log viewer with filtering/search/export; diagnostic report without personal data.
- Validation: GUI tests for onboarding, log capture, diagnostic export.

### Phase I — Windows packaging
- PyInstaller one-dir build, portable zip, optional WiX 3.11 MSI, GitHub Actions
  Windows workflow.
- Configuration lives in the user profile so upgrades never overwrite it.
- Validation: workflow YAML lint/parse; build script static checks. A real `.exe` is
  only claimed when the workflow has produced it.

### Phase J — final verification
- Full test suite, coverage, validation, benchmark, GUI smoke, docs review.
- Final status table with three states: tested, implemented-but-not-target-validated,
  not implemented.

## 5. Acceptance criteria per feature

| Feature | Criterion |
|---|---|
| Detector lifecycle | YOLO detector can be opened/closed through pipeline; errors surface |
| Model inspection | Valid ONNX fixture accepted; missing/bad file rejected with message |
| Config | Save is atomic, backup exists, version migrates, profile import/export round-trips |
| Tracking metrics | Truth-based metrics computed and present in benchmark JSON |
| GUI dashboard | Starts offscreen, updates from real `MetricsSnapshot` |
| GUI demo | Start/stop a synthetic run; frames processed > 0; no thread left alive |
| GUI pages | All 12 pages instantiate; every primary button has a connected action |
| Simulation | Controller step response computed by real math module and plotted |
| Logs | Real logger records appear in table; export writes a file |
| Benchmark | Runs selected scenarios off the GUI thread; JSON/CSV/HTML exports |
| Packaging | Workflow and installer scripts parse; no fake binary committed |
| Docs | User guide, install, troubleshooting, model, GUI, release, limitations |

## 6. Delivery update (2026-11-29)

- Full suite: **265 passed, 5 skipped** (headless + 12 GUI/offscreen).
- Validation: **32/32**; benchmarks: 10 scenarios, measured on this CPU.
- GUI: 12 pages, threaded live worker, config editor with backup, simulation, logs,
  diagnostics, benchmark export (JSON/CSV/HTML).
- Packaging: PyInstaller spec built and `AimLab --help` smoke-tested on Linux;
  Windows `.exe` and MSI are prepared but not built here.
- Remaining unvalidated: Windows display/DPI, WGC/DXGI capture, game input API,
  GPU inference, Windows clean-machine install.

## 7. Risks

- PySide6 cannot be exercised on a Windows desktop from this Linux container; the
  offscreen platform validates construction and logic, not native look-and-feel.
- ONNX Runtime GPU providers are absent here; GPU acceleration remains
  implemented-but-not-validated.
- WGC/DXGI capture and the official game API require the target game and Windows;
  they remain blocked and are labelled as such.
- Colour-blob detection is a demo detector, not a neural model. Two same-coloured
  opponents can merge visually; the tracker keeps identities but the aim point is
  the merged blob.
- Installer creation is delegated to GitHub Actions; this environment cannot produce
  or execute a Windows `.exe`.
