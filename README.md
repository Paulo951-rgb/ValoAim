# AimLab — Computer-Vision Aim-Assist Research Harness

A modular, testable research harness for aim assistance in a **developer-sanctioned
test shooter** that reproduces VALORANT-like mechanics (characters, bots, hitboxes,
weapons, movement, shooting).

> **Scope and ethics.** This project targets the developers' own test environment
> only. It does not target, interact with, or bypass anti-cheat in any commercial
> game. Aim corrections are delivered **exclusively** through the game's documented,
> authorised input interface; that adapter is deliberately unimplemented here because
> the interface specification is not available in this environment. The player always
> keeps control of firing — the system never triggers a shot.

## Status at a glance

This repository was built in a **headless Linux container (CPU only, no display, no
GPU, no game)**. Everything that can be real and tested here *is* real and tested;
everything that needs the Windows target or the game is clearly marked as
unvalidated. Nothing is faked.

| Component | State here | Notes |
|---|---|---|
| Typed contracts, config (backup + hash) | **Implemented, tested** | `contracts.py`, `config/` |
| Math engine + P / PID / interpolation / curve controllers | **Implemented, tested** | `math/` |
| Tracking (Kalman + ByteTrack association) | **Implemented, tested** | `tracking/`; fast-motion gate, time-based loss, resolution rescale |
| Head estimation (anatomical / pose / temporal / shape completion) | **Implemented, tested** | `head/` |
| Target selection (auto / nearest / zone / lock) | **Implemented, tested** | `target/` |
| Activation state machine (player-held) | **Implemented, tested** | `control/assist.py` |
| Detection — colour blob | **Implemented, tested** | real CV on rendered frames |
| Detection — YOLO ONNX (boxes) | CPU inference **tested with a generated ONNX fixture**; real-model accuracy **not validated** | `onnxruntime`; no model shipped |
| Detection — YOLO pose ONNX | **Implemented, tested with fixture** | COCO-17 keypoints propagate to the head estimator |
| Capture — synthetic | **Implemented, tested** | drives the whole pipeline |
| Capture — image/video replay | **Implemented, tested** | seam for real game frames |
| Capture — WGC / DXGI | **Adapters implemented; Windows validation pending** | optional `windows-capture` / `dxcam`; explicit error off Windows |
| Aim sink — recording | **Implemented, tested** | records commands, moves nothing |
| Aim sink — HTTP/JSON reference | **Implemented, tested** | documented POST contract + explicit ACK; local harness proves the transport |
| Aim sink — official game API | **Not implemented / not validated** | needs the official API spec |
| Calibration | **Implemented, tested** | `aimlab calibrate --pairs counts:degrees` |
| Read-only activation | **Implemented, tested off Windows** | `GetAsyncKeyState`; never synthesises input |
| GPU/VRAM telemetry | **Implemented, optional** | NVML when available; otherwise `n/a` |
| Metrics, async runner, staleness rejection | **Implemented, tested** | `metrics/`, `runner.py` |
| Validation + reproducible benchmark | **Implemented, run** | `docs/validation-report.md`, `benchmarks/` |
| GUI (PySide6) | **Implemented, tested offscreen** | `gui/`; 11 pages (incl. Target Selection, Performance, Statistics), live metrics, config editor, benchmarks; not visually validated on Windows |

## Architecture

```
 FrameSource ──► Frame ──► Detector ──► Tracker ──► HeadEstimator
 (synthetic/                 (boxes)     (Kalman +    (head point +
  replay)                                  ByteTrack)   confidence)
                                                             │
                          TargetSelector ◄───────────────────┘
                                 │  TargetState
                    AssistStateMachine (player hold gate)
                                 │  ACTIVE?
                          AimEngine (P/PID/interp/curve)
                                 │  AimCommand (counts + timestamp)
                              AimSink  (recording | official game API*)
```

`*` the game-API sink is intentionally unimplemented (see scope).

The capture and processing threads communicate through a **latest-wins bounded
slot** (`state/bus.py`); frames older than `capture.stale_ms` are rejected before
detection and counted. See `docs/04-architecture-detailed.md`.

## Quickstart (development, Linux/macOS)

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev,gui,onnx]"
pytest -q
python -m aimlab.cli validate
python -m aimlab.cli benchmark
```

Windows install: `scripts/install_windows.ps1` (Python 3.11+; no GPU assumed).

Desktop app:

```bash
python -m aimlab.gui
```

On Linux headless use `QT_QPA_PLATFORM=offscreen`; the Qt runtime also needs `libEGL` (see `docs/09-gui-desktop.md`).

## Commands

| Command | Purpose |
|---|---|
| `python -m aimlab.cli validate` | Run 32 automatic checks → `docs/validation-report.{md,json}` |
| `python -m aimlab.cli benchmark` | Run all 10 scenarios → `benchmarks/bench-*.{json,md}` |
| `python -m aimlab.cli controllers` | Controller comparison → `docs/controller-comparison.md` |
| `python -m aimlab.cli scenarios` | List the 10 mandatory scenarios |
| `python -m aimlab.cli run static --frames 300` | Run one scenario, print its report |
| `python -m aimlab.cli hardware` | Detected CPU/RAM/ONNX providers |
| `python -m aimlab.cli doctor` | Check Windows capture, ONNX and Qt prerequisites |
| `python -m aimlab.cli calibrate --pairs 400:10,200:5 --config config/default.yaml` | Fit counts-per-degree and save it (with backup) |
| `python -m aimlab.cli e2e --frames 120` | Pipeline → HTTP sink → local harness; verifies commands are acknowledged and move the harness crosshair (not the game) |
| `python -m aimlab.cli serve-harness --port 8765` | Run the local reference endpoint for the `http_json` sink |
| `python -m aimlab.gui` | PySide6 desktop app (Dashboard, Capture, Detection, Tracking, Target Selection, Aim Controller, Performance, Statistics, Settings, Logs, Benchmark) |
| `python -m aimlab.cli config-default` | Write `config/default.yaml` |

## Measured results (this environment, CPU only, 1280×720 synthetic)

- **Tests:** 221 passed (headless + 9 GUI/offscreen).
- **Validation:** 32/32 checks passed (`docs/validation-report.md`).
- **Benchmark:** 121–152 measured FPS end-to-end (capture→detect→track→math),
  detection match rate 1.000 on 9/10 scenarios and 0.973 over the 2000-frame
  long session; P50 total latency ≈ 2.2–2.7 ms (one representative run; see
  `benchmarks/`).
- **Tracking:** the 2000-frame two-bot session yields 2 ids (was 4); the
  1280×720 → 960×540 → 1600×900 scenario yields 1 id (was 3).

These numbers describe the synthetic harness on this Linux CPU. They are **not**
claims about Windows, GPU inference, or the real game.

## Configuration

`config/default.yaml` is generated and documented field-by-field in
`docs/05-interface-contracts.md`. Loading never overwrites a file without first
writing a timestamped `*.backup-*.yaml`; the loader also returns a stable SHA-256 of the
effective config, which is embedded in every report.

## Coordinates, units, time

- Image origin top-left; `x` right, `y` down; pixels.
- `Frame.t_capture`, `Detection.t_capture`, `AimCommand.t_capture` are **monotonic
  seconds** from one shared clock (`clock.monotonic_now`).
- Angles are degrees; FOV is horizontal; counts are mouse counts.

Full field-by-field contracts: `docs/05-interface-contracts.md`.

## Project layout

```
src/aimlab/
  contracts.py errors.py clock.py geometry.py meta.py system.py pipeline.py runner.py cli.py
  config/ detection/ capture/ preprocess/ sim/ tracking/ head/ target/ math/
  control/ metrics/ state/ validation/ benchmark/ logging/ gui/
tests/gui (PySide6, offscreen)
tests/unit  tests/synthetic  tests/replay
config/default.yaml   docs/   benchmarks/   scripts/
```

## Known limitations (explicit)

1. WGC/DXGI adapters are implemented around optional libraries but have **not been
   executed on Windows 11** here. They raise `NotValidatedOnTargetError` /
   `CaptureUnavailableError` off target and never fabricate frames. The official
   game input API is still unimplemented; the `http_json` sink is only a documented
   reference transport.
2. YOLO box/pose inference is tested with a generated ONNX fixture, not with a
   real person model or a real game clip. Real-model accuracy and latency remain
   unvalidated. RT-DETR is documented but not implemented.
3. The colour-blob detector is real but only valid for the synthetic scene; it is
   not a person detector.
4. Two same-coloured bots fuse into one blob while they overlap. Ids survive the
   merge (`max_lost_ms=1000`), but the aim point is the merged centre until they
   separate; blobs longer than ~1 s can still fragment one id.
5. Tracking is stable up to the measured motion limits (800/1600/3200 px/s at
   30/60/120 fps; reversals 1000/2000/2400 px/s). Above them ids fragment.
6. Head shape completion needs ≥3 prior full-box frames; an occlusion present
   from the first frame keeps the anatomical bias.
7. GPU/VRAM telemetry requires NVIDIA NVML (`pynvml`). Without it, those metrics
   are reported as `None`, never fabricated.
8. The GUI is implemented and tested offscreen on Linux; it has not been visually
   validated on a Windows 11 display or at non-100% DPI scaling. WGC/DXGI capture
   and the official game API remain blocked in the GUI exactly as in the CLI.
9. Camera-motion compensation is implemented and unit-tested on synthetic shifts;
   it has not been tuned on real game footage.
10. Head/pose accuracy depends on the supplied model; no model is shipped.
9. All benchmark numbers are from the synthetic harness on Linux CPU.

Defects found and fixed during the quality audit (with exact before/after
measurements) are listed in `docs/quality-audit.md`.

## Path to the Windows target

1. Install `.[windows]` (or `.[windows-dml]` on DirectML) on Windows 11 and run
   `aimlab doctor`; validate WGC and DXGI frame rate/latency on the target.
2. Implement `control/game_api.py` against the documented input API; use
   `aimlab calibrate` to measure counts-per-degree on target.
3. Plug a real detector (ONNX YOLO/RT-DETR) and record a real clip into
   `ReplaySource` to validate detection before going live.
4. Re-run `aimlab validate` and `aimlab benchmark` on target; compare to
   `docs/06-detection-model-comparison.md`.

See `docs/08-final-status.md` for the precise done/not-done matrix, `docs/09-gui-desktop.md`
for the desktop architecture, and `docs/10-packaging-windows.md` for packaging.
