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
- Coordinates: top-left origin, `(x, y, w, h)` px. Internal pipeline timestamps:
  monotonic seconds; `valoaim.game.v2` command/state timestamps: wall-clock epoch
  seconds for TTL and freshness checks. Confidence in `[0,1]`. Camera corrections
  in degrees.
- The model recognises only 8 classes: iso, jett, neon, phoenix, raze, reyna,
  waylay, yoru. Anything else is `unknown`, never invented.
- Head priority: native game data > pose keypoints > anatomical approximation.
  An invalid authoritative native head is reported unavailable, not replaced by
  a guess; a non-authoritative game projection stays preferred over a CV guess.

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

## Native bridge invariants (audit pass)
- `GameHello.last_command_seq` lets a reconnecting client continue the game's
  monotonic `command_seq`; do not reset it to 0 on reconnect.
- `distance_m: null` means the game could not measure distance. Native targets
  without a distance are rejected for assist/fire; never substitute 0.
- An unsupported native character name stays `unknown`; never replace it with a
  CV class. A model's class count alone is not evidence of identity: without
  names, report `class_0..class_n`.
- `_process_frame` drops a cached native state if the game client is no longer
  connected, so a frame started before a disconnect cannot act on stale targets.
- The Unreal handler waits for already-running game-thread work to avoid a late
  command; a stuck game thread can delay HTTP (documented limitation, not a
  hidden timeout).
- `GameClient` refuses a state older than 5 s and refuses to send commands when
  its cached state is older than 2 s. The game remains the final validator.
- `merge_native` keeps visible native actors even when CV misses them; the game
  identity/team/head stays authoritative.
- Current suites: 200 v2 tests + 270 legacy tests (470 total).
