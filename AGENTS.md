# AGENTS.md — repository knowledge

## Purpose and scope
ValoAim v2 (`src/valoaim`) is a computer-vision aim-assist **research application**
for the developer's own game and training range. It must never target commercial
games or bypass anti-cheat. Aim corrections and fire leave only through the
versioned local protocol `valoaim.game.v2`; the game remains the final authority.
The legacy `src/aimlab` package is kept read-only for rollback and is not used by
the v2 entry points.

## Golden rules
- Never claim a feature works before it is tested in its real environment.
- Windows-only pieces (WGC/DXGI capture) must fail explicitly off Windows.
- The Unreal plugin is source-only and **uncompiled/untested**; never describe it
  as validated in a real game.
- Never announce a GPU backend without the actual ONNX/Torch provider.
- Do not commit model weights or dataset images; see `THIRD_PARTY_NOTICES.md`.
- Coordinates: top-left origin, `(x, y, w, h)` px. Timestamps: monotonic seconds.
  Confidence in `[0,1]`. Camera corrections in degrees.
- The model recognises only 8 classes: iso, jett, neon, phoenix, raze, reyna,
  waylay, yoru. Anything else is `unknown`, never invented.
- Head priority: native game data > pose keypoints > anatomical approximation.
  An invalid native head is reported unavailable, not replaced by a guess.

## Commands
```bash
QT_QPA_PLATFORM=offscreen python -m pytest tests/valoaim -q
python -m valoaim check
python -m valoaim gui
python -m valoaim run --seconds 10 --source synthetic
python -m valoaim analyze --input images/ --model models/best.onnx --out artifacts/analysis
python -m valoaim benchmark --input images/ --model models/best.onnx --input-size 640
python -m valoaim export-model models/best.pt --output models/best.onnx --input-size 640
python -m valoaim serve-sim --port 7777 --token dev-token
```

## Layout (`src/valoaim`)
- `contracts.py` — authoritative dataclasses/enums.
- `settings.py` — persisted user settings, validation, atomic 0600 save.
- `capture/` — `LatestSlot`, synthetic, video/images, Windows screen, factory.
- `detection/` — `DetectionEngine`, ONNX/Ultralytics/synthetic backends, model
  registry, postprocess, factory.
- `tracking/` — Kalman box filter + Hungarian IoU tracker.
- `head/` — `HeadEstimator` with native/pose/anatomical priority.
- `targeting/` — `TargetEvaluator`, distance/radius/lock/team/visibility rules.
- `game/` — `valoaim.game.v2` protocol, loopback client, simulator, native merge.
- `assist/` — bounded deterministic correction controller.
- `fire/` — training-only fire controller.
- `metrics/` — latency windows, rates, session stats, JSON/CSV export.
- `app/` — `ApplicationController` pipeline and worker threads.
- `gui/` — PySide6 3-page app (Accueil, Analyse, Paramètres).
- `cli.py`, `system.py`, `errors.py`.

## Environment of record
Headless Linux, 4 vCPU, 16 GB RAM, CPU only, no display/GPU/game. Real ONNX model
metrics are Linux CPU numbers. GUI tests use Qt offscreen. Windows visual/DPI and
real Unreal validation remain open.
