# Final status — what is done, what is measured, what is not

## Environment of record

Headless Linux container, CPU only, no display, no GPU, no game, no network capture.
All numbers below were produced **here**. They say nothing about Windows, GPU
inference, or the real game until re-measured on target.

## Delivered

- `src/aimlab/` — 15 subpackages, typed contracts, pipeline, async runner, CLI.
- `tests/` — 110 tests (unit + synthetic + replay).
- `config/default.yaml` — generated, documented, hash-stable.
- `docs/01..08` — audit, proposed architecture, blocking questions, detailed
  architecture, interface contracts, detection comparison, controller comparison,
  this status.
- `docs/validation-report.{md,json}` — 26 automatic checks.
- `benchmarks/bench-*.{json,md}` — 10 scenarios, reproducible metadata.
- `scripts/` — install/run for Windows and Linux.

## Verification evidence (all run, not estimated)

### Automated tests
```
110 passed in ~3.6s
```
Covers contracts, config backup/hash, controllers, aim engine, analysis, Kalman,
ByteTrack, head, target, preprocess, synthetic scene, scenarios, capture, detection
(blob + YOLO post-processing), assist machine, metrics, state bus, logging, meta,
pipeline E2E, replay E2E, threaded runner, benchmark writer.

### Automatic validation — 26/26 passed
`docs/validation-report.md`. Highlights:

| Module | Check | Measured |
|---|---|---|
| math | P gain / deadzone / convergence / overshoot / pixel→counts | exact |
| tracking | 1 stable id / same id after gap / 2 ids for 2 targets | pass |
| head | anatomical offset / low-conf rejected / smoothing reduces jitter | 1.03 vs 3.48 px std |
| target | nearest / zone / lock-then-switch | pass |
| detection | single bbox width / 3 targets / occluded lower conf | w=41, 3, 0.62 |
| pipeline | static activation / moving / multi / disappear / reappear / resolution change / 2000-frame session / no-hold gating / stale rejection | all pass |

### Benchmark (synthetic, CPU, 1280×720)
One representative run; the committed artifact is
`benchmarks/bench-20261129-113148-33865202.json`. FPS varies run-to-run on a shared CPU.

| Scenario | Frames | Measured FPS | Det match | Mean IoU | Activation | P50 ms |
|---|---|---|---|---|---|---|
| static | 300 | 146.8 | 1.000 | — | 0.99 | 2.39 |
| moving | 400 | 147.2 | 1.000 | — | 0.99 | 2.39 |
| multi | 400 | 141.3 | 1.000 | — | — | 2.64 |
| direction_change | 400 | 150.5 | 1.000 | — | — | 2.39 |
| partial_occlusion | 300 | 149.7 | 1.000 | — | — | 2.39 |
| close_targets | 300 | 144.3 | 1.000 | — | — | 2.52 |
| disappear | 200 | 154.7 | 1.000 | — | — | 2.11 |
| reappear | 200 | 148.3 | 1.000 | — | — | 2.40 |
| resolution_change | 300 | 141.4 | 1.000 | — | — | 2.39 |
| long_session | 2000 | 146.5 | 0.973 | 0.951 | — | 2.52 |

Long-session match is 0.973 (3890/4000) and produced 4 track ids for 2 bots. Cause:
the colour-blob detector merges two same-coloured opponents when they overlap, so one
detection covers two truth boxes and the tracker may spawn a new id on split. This is a
real, documented limitation of the synthetic detector, not of the pipeline contracts.

### Controller comparison (simulated 100 px step, dt=10 ms)
| Controller | Settle | Overshoot | Final error |
|---|---|---|---|
| P | 110 ms | 0.00 px | 0.000 px |
| PID | 620 ms | 19.00 px | 0.000 px |
| interpolation | 580 ms | 0.00 px | 0.000 px |
| curve (ease-out) | 290 ms | 0.00 px | 0.000 px |

## Status matrix

| Requirement | Status | Evidence / blocker |
|---|---|---|
| Capture abstraction + synthetic + replay | **Done** | tests, benchmark |
| WGC / DXGI capture | **Not done** | needs Windows 11 + game; adapter raises explicit error |
| Real CV detection (blob) | **Done** | detection checks |
| YOLO inference | **Partial** | post-processing tested; inference unvalidated (no model/runtime) |
| RT-DETR / pose / head model | **Not done** | documented, not implemented |
| Head estimation + confidence | **Done** | checks |
| Tracking (Kalman + ByteTrack) | **Done** | checks |
| Target selection + lock + zone | **Done** | checks |
| Math engine + 4 controllers | **Done** | checks + comparison |
| Player-held activation | **Done** | no-hold gating check; no fire path exists |
| Movement controller (real game) | **Not done** | needs official input API |
| Async architecture + staleness | **Done** | threaded runner + stale check |
| Metrics P50/P95/P99 + CPU/RAM | **Done** | benchmark |
| GPU/VRAM metrics | **Not available** | reported as `None` |
| GUI (10 tabs) | **Not done** | no display; CLI exposes data |
| Config persistence + backup + hash | **Done** | tests |
| 10 real scenarios | **Done (synthetic)** | benchmark |
| End-to-end on real game | **Not done** | needs Windows target + game |
| Docs, scripts, tests, benchmarks, logs | **Done** | this repo |

## Explicit non-claims

- No claim that aim assist works in the real game; the input adapter is unimplemented.
- No claim of Windows/GPU performance; numbers are Linux CPU synthetic.
- No claim that the colour-blob detector detects people; it does not.
- No fabricated GPU/VRAM numbers.
- No GUI screenshots or "demo" presented as a working product.

## Reproduce everything

```bash
pip install -e ".[dev]"
pytest -q
python -m aimlab.cli validate
python -m aimlab.cli benchmark
python -m aimlab.cli controllers
```

## To finish on the Windows target

1. **Capture:** implement `capture/windows.py` (WGC primary, DXGI fallback); validate
   FPS/latency at the game's real resolution and refresh.
2. **Detection:** record a labelled clip, run it through `ReplaySource`, and benchmark
   YOLO/pose/RT-DETR per `docs/06-detection-model-comparison.md`.
3. **Head:** enable `head.mode=pose` and compare head-point error vs anatomical.
4. **Calibration:** measure `counts_per_degree` on target; set it in config (never
   guess). Until then `counts=None` and no command is applied.
5. **Input:** implement `control/game_api.py` against the documented API; verify the
   command actually moves the in-game crosshair.
6. **End-to-end:** run the 12-step validation from the brief and record each step.
7. **GUI:** build the 10-tab UI on `MetricsSnapshot`; validate with a display.
8. **Re-run** `aimlab validate` and `aimlab benchmark` on target and replace the
   synthetic tables above with target numbers.
