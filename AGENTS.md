# AGENTS.md — repository knowledge (ValoAim v3)

## Purpose and scope
ValoAim v3 (`src/valoaim`) is an **external Windows vision application**. It
observes screen pixels only: no game endpoint, no token, no session, no Unreal
plugin, no `valoaim.game.v2` protocol, no native actors, no mouse movement and no
fire command. The game is never modified.

## Golden rules
- Never claim a feature works before it is tested in its real environment.
- Windows-only pieces (WGC/DXGI/GDI, screen/window enumeration) must fail
  explicitly off Windows. Never return fake frames or fake window entries.
- The model recognises only 8 classes: iso, jett, neon, phoenix, raze, reyna,
  waylay, yoru. Anything else is `unknown`, never invented.
- The model returns boxes only. The head is a **geometric estimate**, labelled
  `HeadMethod.ANATOMICAL` with `authoritative=False` and a confidence below 0.7.
  Never describe it as an anatomical/keypoint detection.
- DirectML is announced only when `onnxruntime-directml` is actually installed.
  CPU remains the fallback. No GPU speed-up is claimed without measurement.
- Never commit model weights or dataset images; see `THIRD_PARTY_NOTICES.md`.
- Coordinates: top-left origin, `(x, y, w, h)` px. Internal timestamps are
  monotonic seconds. Confidence in `[0,1]`. Distances in pixels.
- Crosshair = frame centre + configured offset, clamped to the frame.
- Latest-frame capture only: `LatestSlot` drops stale frames; never build a
  growing queue.

## Commands
```bash
QT_QPA_PLATFORM=offscreen python -m pytest tests/valoaim -q
python -m valoaim check
python -m valoaim sources
python -m valoaim gui
python -m valoaim run --seconds 10 --source synthetic
python -m valoaim run --seconds 10 --source screen --monitor 1
python -m valoaim run --seconds 10 --source window --window "Chrome"
python -m valoaim analyze --input images/ --model models/best.onnx --out artifacts/analysis
python -m valoaim benchmark --input images/ --model models/best.onnx --input-size 640
python -m valoaim export-model models/best.pt --output models/best.onnx --input-size 640
```

## Layout (`src/valoaim`)
- `contracts.py` — dataclasses/enums: Frame, Detection, Track, HeadEstimate,
  CrosshairAnalysis, MetricsSnapshot, SourceInfo, ModelInfo, RunState.
- `settings.py` — settings_version=3, pixel-only fields, atomic 0600 save.
- `capture/` — `LatestSlot`, synthetic, video/images, Windows `ScreenSource`
  (WGC → DXGI → GDI), `targets.py` Win32 screen/window enumeration, factory.
- `detection/` — `DetectionEngine`, ONNX/Ultralytics/synthetic backends, model
  registry, postprocess, factory.
- `tracking/` — Kalman box filter + Hungarian IoU tracker.
- `head/` — `HeadEstimator`, geometric estimate only.
- `targeting/` — `CrosshairAnalyzer`: nearest head, distance, variation,
  stability, switch margin.
- `metrics/` — latency windows, rates, session stats, JSON/CSV export.
- `app/` — `ApplicationController` pipeline and worker threads.
- `gui/` — PySide6 3-page app (Accueil, Analyse, Paramètres).
- `cli.py`, `system.py`, `errors.py`, `geometry.py`.

## Windows capture invariants
- `ScreenSource` refuses to construct off Windows with
  `CaptureUnavailableError`; it never falls back to synthetic.
- `capture_backend="auto"` tries WGC first, then DXGI for monitors, then GDI.
  The chosen backend is reported in `SourceInfo.backend`.
- Window mode accepts any titled top-level window. A closed window raises
  `CaptureError`; the controller publishes `RunState.ERROR` and the GUI stays
  usable. Minimized windows are marked and may use the GDI fallback.
- WGC frames arrive asynchronously. If no frame arrives for 1 s, the source may
  switch to GDI once and reports the fallback in its detail.
- `GdiCapture` uses `PrintWindow(PW_RENDERFULLCONTENT)` then `BitBlt`, and crops
  to the client area.

## Environment of record
Headless Linux, 4 vCPU, 16 GB RAM, CPU only, no display/GPU/game. Real ONNX model
metrics are Linux CPU numbers. GUI tests use Qt offscreen. Windows visual/DPI,
real WGC capture and DirectML remain to be validated on the target PC.

## Model
- Source: `aleyaneez/Valorant-Characters-Detection`, `best.pt` (YOLO11s,
  8 classes, 960×960).
- Export: ONNX opset via Ultralytics, `input_size=640` for ValoAim.
- Validated: ValoAim and Ultralytics agree on class, confidence and box for a
  real test frame.
- Tests: set `VALOAIM_TEST_MODEL` and `VALOAIM_TEST_DATASET` to run real-model
  and real-image tests; otherwise they skip explicitly.

## Current suites
115 tests in `tests/valoaim`; the real-model test skips explicitly when
`VALOAIM_TEST_MODEL` / `VALOAIM_TEST_DATASET` are absent. The legacy `aimlab`
tree, the Unreal plugin, `assist`, `fire`, `game` and `coordinates` have been
removed.
