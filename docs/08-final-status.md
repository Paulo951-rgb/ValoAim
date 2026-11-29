# Final status — what is done, what is measured, what is not

## Environment of record

Headless Linux container, CPU only, no display, no GPU, no game, no network capture.
All numbers below were produced **here**. They say nothing about Windows, GPU
inference, or the real game until re-measured on target.

## Delivered

- `src/aimlab/` — 15 subpackages, typed contracts, pipeline, async runner, CLI.
- `tests/` — 265 tests (unit + synthetic + replay + GUI/offscreen + real-model integration).
- `config/default.yaml` — generated, documented, hash-stable.
- `docs/01..10` — audit, proposed architecture, blocking questions, detailed
  architecture, interface contracts, detection comparison, controller comparison,
  this status, GUI architecture, packaging, plus `docs/quality-audit.md`.
- `packaging/` — PyInstaller spec, portable-zip build script and WiX MSI script.
- `docs/validation-report.{md,json}` — 34 automatic checks.
- `benchmarks/bench-*.{json,md}` — 10 scenarios, reproducible metadata.
- `scripts/` — install/run for Windows and Linux.

## Verification evidence (all run, not estimated)

### Automated tests
```
265 passed, 5 skipped
```

Covers contracts, config backup/hash, controllers, aim engine, analysis, Kalman
(including resolution rescale), ByteTrack (fast motion, time-based loss, occlusion
re-identification, merge survival), head (including shape completion), target,
preprocess, synthetic scene, scenarios, capture, detection (blob + YOLO
post-processing incl. class filter/clip/per-class NMS), assist machine, metrics,
state bus, logging, meta, pipeline E2E, replay E2E, threaded runner, benchmark writer,
ONNX model inspection + fixture inference, diagnostics redaction, and the PySide6
window/live worker/config/simulation/logs/benchmark GUI paths.

### Automatic validation — 34/34 passed
`docs/validation-report.md`. Highlights:

| Module | Check | Measured |
|---|---|---|
| math | P gain / deadzone / convergence / overshoot / pixel→counts / vertical FOV / FPS-independent gain | exact |
| calibration | slope / R² on synthetic pairs | 40 counts/deg, R²=1 |
| control | read-only activation reader | pressed=True |
| tracking | 1 stable id / same id after gap / 2 ids for 2 targets / camera-motion shift | pass |
| head | anatomical offset / low-conf rejected / smoothing reduces jitter / top-occlusion shape completion | 1.03 vs 3.48 px std; head error < 1 px after completion |
| target | nearest / zone / lock-then-switch | pass |
| detection | single bbox width / 3 targets / occluded lower conf | w=41, 3, 0.62 |
| pipeline | static activation / moving / multi / disappear / reappear / resolution change (1 id) / 2000-frame session (≤2 ids) / no-hold gating / stale rejection | all pass |

### Benchmark (synthetic, CPU, 1280×720)
Clean artifact: `benchmarks/bench-20261129-144146-077-a8c2df7e.json` (clean commit
`a8c2df7`; FPS varies run-to-run on a shared CPU). All values below are measured,
not estimated.

| Scenario | Frames | Measured FPS | Det match | Activation | Ids | Continuity | P50 ms |
|---|---|---|---|---|---|---|---|
| static | 300 | 147.9 | 1.000 | 0.993 | 1 | 1.00 | 2.408 |
| moving | 400 | 147.6 | 1.000 | 0.995 | 1 | 1.00 | 2.417 |
| multi | 400 | 139.1 | 1.000 | 0.995 | 3 | n/a | 2.697 |
| direction_change | 400 | 145.7 | 1.000 | 0.995 | 1 | 1.00 | 2.412 |
| partial_occlusion | 300 | 147.8 | 1.000 | 0.993 | 1 | 1.00 | 2.418 |
| close_targets | 300 | 144.4 | 1.000 | 0.993 | 2 | n/a | 2.556 |
| disappear | 200 | 153.5 | 1.000 | 0.290 | 1 | 1.00 | 2.197 |
| reappear | 200 | 143.3 | 1.000 | 0.840 | 1 | 1.00 | 2.414 |
| resolution_change | 300 | 121.5 | 1.000 | 0.993 | 1 | 1.00 | 2.419 |
| long_session | 2000 | 144.7 | 0.973 | 0.997 | 2 | n/a | 2.550 |

Long-session match is 0.973 (3890/4000): the colour-blob detector fuses two
same-coloured opponents into one blob while they overlap, so the second truth box is
temporarily unmatched. The tracker keeps 2 confirmed ids for 2 bots, with 2 id
switches and 1 fragmentation over 2000 frames (the merge is the residual failure
mode; it is measured, not hidden). Resolution changes yield 1 id for 1 bot thanks to
Kalman state rescaling. `disappear` activation is 0.29 because the target is absent
for the second half by design.

### Controller comparison (simulated 100 px step, dt=10 ms)
| Controller | Settle | Overshoot | Final error |
|---|---|---|---|
| P | 110 ms | 0.00 px | 0.000 px |
| PID | 620 ms | 19.00 px | 0.000 px |
| interpolation | 580 ms | 0.00 px | 0.000 px |
| curve (ease-out) | 290 ms | 0.00 px | 0.000 px |

### Local transport end-to-end (not the game)
`python -m aimlab.cli e2e --frames 60` ran the real pipeline with
`control.backend=http_json` against `harness/aim_server.py`:

```
frames=60, commands=58, applied=11 (47 deadzone/zero commands), moved=true
```

This proves the command serialisation, HTTP transport, acknowledgement handling and
crosshair movement in a developer-controlled harness. It does **not** prove anything
about the test game's input API; `control/game_api.py` remains reserved, and the
game-side Unreal plugin is a reference contract, not a validated adapter.

### Quality audit — real defects fixed

Full evidence is in `docs/quality-audit.md`. Summary:

| Defect | Before | After |
|---|---|---|
| PID/interp ignored `Frame.dt` | forced `1/analysis_fps` | per-frame `dt`, exposed in `ProcessResult` |
| Vertical aim used horizontal FOV | −17.8 % vertical counts at 16:9 | per-axis FOV (explicit or rectilinear) |
| YOLO post-processing | no class filter, global NMS, unclipped boxes | `class_ids`, per-class NMS, clip before scale |
| Fast motion / frame-rate loss | 30 fps @1000 px/s fragmented; `max_lost` frame-based | centre gate; `max_lost_ms=1000` |
| Two-bot merge | 4 ids for 2 bots (2000 frames) | 2 ids |
| Resolution change | 3 ids for 1 bot | 1 id (Kalman rescale) |
| Top-occluded head | +28.5 px (25 %), +56.9 px (50 %) | < 1 px after shape completion |
| Runner lifecycle | possible hang/leak on open failure | `finally` close + completion flag |
| Logging config | never applied | wired, idempotent |
| Config backup collision | same-second backup overwritten | counter suffix |

## Status matrix

| Requirement | Status | Evidence / blocker |
|---|---|---|
| Capture abstraction + synthetic + replay | **Done** | tests, benchmark |
| WGC / DXGI capture | **Partial** | real adapters around optional libraries; Windows 11 target validation pending; explicit error off target |
| Real CV detection (blob) | **Done** | detection checks |
| YOLO inference | **Done (real models)** | YOLO11n boxes and YOLO11n-pose tested on real image/video; TinyYOLOv2 tested; YOLOv5 decoder unit-tested only |
| RT-DETR | **Not done** | documented, not implemented |
| Pose/keypoint head pipeline | **Done (real model)** | YOLO11n-pose keypoints propagate through tracker and head estimator; fixed 640 input detected |
| Head estimation + confidence | **Done (synthetic)** | checks; shape completion needs prior full box; pose not validated |
| Tracking (Kalman + ByteTrack) | **Done** | checks; measured motion limits documented |
| Target selection + lock + zone | **Done** | checks |
| Math engine + 4 controllers | **Done** | checks + comparison |
| Player-held activation | **Done** | no-hold gating check; read-only Windows key reader; no fire path exists |
| Movement controller (real game) | **Partial** | Unreal client/sink tested against a protocol simulator; game-side plugin not provided/validated |
| Async architecture + staleness | **Done** | threaded runner + stale check |
| Metrics P50/P95/P99 + CPU/RAM | **Done** | benchmark |
| GPU/VRAM metrics | **Optional** | NVML (`pynvml`) when available; otherwise `None` |
| GUI (12 pages) | **Done, tested offscreen** | live threaded pipeline, target/performance/statistics/Unreal pages, config editor, benchmarks; Windows display/DPI not validated |
| Config persistence + backup + hash | **Done** | tests |
| 10 real scenarios | **Done (synthetic)** | benchmark |
| End-to-end on real game | **Not done** | needs Windows target + game |
| Generic offline image/video analysis | **Done** | `aimlab analyze`, annotated artifact + JSON report, real YOLO11n video |
| Docs, scripts, tests, benchmarks, logs | **Done** | this repo |

## Generic vision update (2026-11-29)

The project direction is now a **generic computer-vision workbench**, independent of
any commercial game. The real-data evidence is in
`docs/11-generic-vision-analysis.md`: YOLO11n at 320/480/640 on 120 real video
frames, a full 120-frame annotated analysis (601 detections, 11 track ids), real
pose keypoints, and real TinyYOLOv2 decoding. The 34-check validation includes
class-name sidecars and offline analysis.

## Unreal bridge update (2026-11-29)

The native path is now explicit and testable without claiming the game works:

- `aimlab.unreal.v1` protocol, loopback client with bearer token, bounded degree clamp;
- `unreal_native` detector consuming `Frame.native_state` (exact actor/team/head);
- `unreal` aim sink sending `dx_deg/dy_deg/target_id` and surfacing `applied=false`;
- `harness/unreal_sim.py` + `aimlab e2e-unreal` (60 frames, head error 174.0 → 0.12 px);
- GUI **Unreal Bridge** page with a read-only probe and native pipeline start.

The Unreal plugin itself is **not delivered**: `unreal/AimLabBridge/` is a reference
contract/skeleton, not compiled code. The real 12-step validation still requires the
game and a Windows 11 target.

## Explicit non-claims

- No claim that aim assist works in the real game; the game-side Unreal plugin is not
  implemented or validated here. The simulator proves the AimLab command path only.
- No claim of Windows/GPU performance; numbers are Linux CPU synthetic.
- No claim that the colour-blob detector detects people; it does not.
- No fabricated GPU/VRAM numbers.
- No fabricated GUI screenshots; the GUI is real and tested offscreen, but its Windows
  visual/DPI behaviour is not yet validated.

## Reproduce everything

```bash
pip install -e ".[dev,gui,onnx]"
pytest -q
python -m aimlab.cli validate
python -m aimlab.cli benchmark
python -m aimlab.cli controllers
```

## To finish on the Windows target

1. **Capture:** validate the existing WGC/DXGI adapters on Windows 11 (FPS/latency at
   the game's real resolution and refresh); fix adapter issues found on target.
2. **Detection:** record a labelled clip, run it through `ReplaySource`, and benchmark
   YOLO/pose/RT-DETR per `docs/06-detection-model-comparison.md`.
3. **Head:** enable `head.mode=pose` and compare head-point error vs anatomical.
4. **Calibration:** measure `counts_per_degree` on target with
   `aimlab calibrate --pairs ... --config ...` (never guess). Until then `counts=None`
   and no command is applied.
5. **Input:** implement the Unreal plugin from `docs/13-unreal-integration.md`; verify
   the command actually moves the in-game crosshair. `control/game_api.py` remains
   reserved for another documented API.
6. **End-to-end:** run the 12-step validation from the brief and record each step.
7. **GUI:** validate the implemented desktop UI on a Windows 11 display and at
   non-100% DPI; build the PyInstaller zip and MSI with `packaging/`.
8. **Re-run** `aimlab validate` and `aimlab benchmark` on target and replace the
   synthetic tables above with target numbers.
