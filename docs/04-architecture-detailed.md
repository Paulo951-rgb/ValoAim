# Detailed architecture

## 1. Principles

- **Real over impressive.** Every module either does real work and is tested, or
  raises an explicit "not validated here" error. No silent stubs or fake frames.
- **One contract layer.** All modules exchange the typed dataclasses in
  `src/aimlab/contracts.py`; no module invents its own coordinate or time base.
- **Pure core, thin edges.** Detection/tracking/math are synchronous and
  deterministic; capture and the game sink are the only environment-specific edges.
- **Measured, not asserted.** Latency, FPS and detection quality are produced by
  `evaluation.py` from actual runs and embedded in reports with config hash + git SHA.

## 2. Data flow and timestamping

```
FrameSource.read() ── Frame(t_capture, image)
        │
        ▼
Detector.detect(frame) ── [Detection(x,y,w,h,conf,temp_id,t_capture)]
        │
        ▼
ByteTracker.step(dets, t_capture) ── [Track(track_id, box, state, hits, misses)]
        │
        ▼
HeadEstimator.update(track) ── Track(head_x, head_y, head_conf)
        │
        ▼
TargetSelector.select(tracks, crosshair_x, crosshair_y, t_capture) ── TargetState
        │
        ▼
AssistStateMachine.update(player_hold, target, stale) ── AssistState
        │  (ACTIVE only)
        ▼
AimEngine.update(...) ── AimResult(dx,dy,dist,step_px,counts,correction)
        │
        ▼
AimSink.apply(AimCommand) ── AimCommand(applied, note)
```

`t_capture` is monotonic (`time.perf_counter`) and is copied onto every derived
datum. A correction computed from a frame older than `capture.stale_ms` is rejected
before detection (see §11).

## 3. Modules

| Module | Responsibility | Key types |
|---|---|---|
| `config` | Typed config, YAML load/save, backup + SHA-256 | `AppConfig` |
| `capture` | Frame production (synthetic, replay, WGC/DXGI adapters) | `FrameSource`, `SourceInfo` |
| `preprocess` | Letterbox resizing for model input | — |
| `detection` | Box detection (colour blob, YOLO ONNX adapter) | `Detector`, `Detection` |
| `tracking` | Kalman filter + ByteTrack association | `ByteTracker`, `Track` |
| `head` | Head point estimation + temporal smoothing | `HeadEstimator` |
| `target` | Target scoring, zone, lock | `TargetSelector`, `TargetState` |
| `math` | Error → step → counts, controllers | `AimEngine`, `Controller` |
| `control` | Activation gate + aim sinks | `AssistStateMachine`, `AimSink` |
| `metrics` | Latency percentiles, rates, resources | `LatencyStats`, `MetricsSnapshot` |
| `state` | Bounded latest-wins hand-off | `LatestSlot`, `SnapshotBus` |
| `logging` | Stdlib logging + JSONL event log | `EventLogger` |
| `validation` | 27 automatic checks + report | `ValidationReport` |
| `benchmark` | Reproducible scenario + controller benchmarks | `ScenarioReport` |
| `sim` | Synthetic scene + the 10 scenarios | `SyntheticScene`, `Scenario` |

## 4. Capture backends — comparison and decision

Measured here: synthetic and replay. Windows backends are **not** measured here and
their adapters raise `NotValidatedOnTargetError`.

| Backend | Latency | FPS | Compatibility | CPU | GPU | Stability | Status here |
|---|---|---|---|---|---|---|---|
| Synthetic | ~0 (in-process) | ~145 e2e | any OS | low | none | deterministic | measured |
| Replay (images/video) | ~0 | decode-bound | any OS | low | none | deterministic | measured |
| WGC (Windows.Graphics.Capture) | expected low (per-window, GPU path) | target refresh | Win 10 1903+/11 | low | low | good with borderless | not validated |
| DXGI Desktop Duplication | higher (desktop copy) | target refresh | Win 8+ | medium | medium | output-dependent | not validated |

**Decision.** On the Windows target, use **WGC as the primary** backend: it captures
a single window without a full-desktop copy, which is the lowest-overhead path and
avoids capturing unrelated desktop content. Keep **DXGI as a fallback** for
compatibility. If the game exposes its own capture source, prefer it. This choice is
justified by documented characteristics; it **must be benchmarked on target** before
being claimed as the fastest there. The synthetic and replay sources exist precisely
so the rest of the system can be validated without Windows.

## 5. Detection and de-duplication

- `ColorBlobDetector` runs real HSV thresholding + morphology + contour extraction on
  the rendered frame. Confidence = contour fill ratio, so an occluded (L-shaped)
  blob scores lower. It is a legitimate detector for the synthetic scene, not a
  person detector.
- `YoloOnnxDetector` implements letterbox → tensor → decode → NMS → scale-back.
  Decoding filters by `conf_threshold` and by `class_ids` (e.g. person only), NMS is
  per class (two overlapping boxes of different classes are both kept), and boxes are
  clipped to the frame before scaling back. The post-processing (`decode_yolov8`,
  `nms`, `scale_boxes`, `clip_boxes`) is unit-tested; inference needs a model and
  onnxruntime and is not validated here (`validated_here=False`).
- Duplicate suppression is handled twice: NMS inside YOLO, and ByteTrack's IoU
  association across frames (one confirmed track per opponent).

## 6. Head estimation

`HeadEstimator` supports:
- **anatomical**: head centre at `y + ratio*h`, `x = cx` (default ratio 0.14);
- **pose**: uses supplied keypoints (eyes/nose) and falls back to anatomical when
  the pose confidence is too low;
- **temporal**: EMA + median window to stabilise the point;
- **shape completion**: if a box shrinks by > `shape_tolerance` while exactly one edge
  stays put, the missing extent is restored from the recent full-box median before
  the anatomical head is computed. This fixes the measured bias where a top occluder
  moved the estimated head down by 28.5 px (25 % of the box) or 56.9 px (50 %).
  Completed estimates are flagged by lowering `head_conf` (`shape_conf_factor`).

Low-confidence estimates are rejected (`head_conf < min_conf` ⇒ `has_head == False`).
Limitation: detection confidence is a fill ratio, so a solid but top-clipped box can
still score ~0.97. Shape completion requires at least three prior full-box frames;
an occlusion present from the first frame cannot be recovered. This is why a real
pose/head model remains the target-side recommendation.

## 7. Tracking

- `KalmanBoxFilter`: constant-velocity filter on `(cx, cy, w, h)`; `predict(dt)` then
  `update(box)`; `state_xywh()`.
- `ByteTracker`: two-stage association (high-score, then low-score), IoU matching plus
  a centre-distance fallback (`center_gate` × box diagonal) for fast motion, then a
  low-score pass. Tentative→confirmed after `min_hits`. Removal uses `max_lost_ms`
  (wall-clock, default 1000 ms) or `max_lost` frames when `max_lost_ms=null`.
- Measured limits with the default `center_gate=0.5` and the colour-blob detector
  (300-frame sweeps, one target): constant velocity is stable at ≤800 px/s @30 fps
  (26.7 px/frame), ≤1600 @60, ≤3200 @120; it fragments at 1000/2400/4000 px/s.
  Direction reversal every 10 frames is stable at ≤1000 px/s @30, ≤2000 @60 and
  ≥2400 @120; it fragments at 1200 px/s @30 and 2400 @60. Above those speeds the
  constant-velocity prediction leaves the centre gate and ids fragment. Raising
  `center_gate` extends the limit but increases false-association risk; 0.5 is the
  validated default.
- Frame-based `max_lost` is frame-rate dependent (30 frames = 1 s at 30 fps, 0.25 s
  at 120 fps). `max_lost_ms=1000` removes that dependency: a 0.74 s two-target merge
  keeps both ids at 120 fps, and the 2000-frame session now yields 2 ids for 2 bots
  (previously 4). Merges longer than ~1 s can still fragment one id.
- Resolution changes: `step(..., frame_size)` rescales every Kalman mean/covariance
  when the frame size changes. The 1280×720 → 960×540 → 1600×900 scenario now yields
  1 id for 1 bot (previously 3 ids).

## 8. Target selection

`TargetSelector` supports `nearest`, `auto` (weighted distance/confidence/stability)
and `zone` (hard radius). A temporary lock keeps the current target for `lock_ms`
unless lost, and a challenger must beat it by `switch_margin`. Invalid results carry a
`reason` (`no_candidates`, `out_of_zone`, `too_far`, `locked`, `target_lost`) that the
state machine uses to distinguish `INVALID_TARGET` from `TARGET_LOST`.

## 9. Math engine and calibration

`AimEngine` computes `dx, dy, dist` in pixels, converts each axis to degrees with
its own scale (`fov_h_deg / frame_width`, `fov_v_deg / frame_height`), and to mouse
counts with the configurable `counts_per_degree`. Vertical FOV is explicit
(`fov_v_deg`) or derived by the rectilinear relation
`tan(fov_v/2) = tan(fov_h/2) * height / width`. Using the horizontal scale for both
axes made vertical counts ~17.8 % too low at 16:9 (the correct scale is 21.7 %
larger). **If
`counts_per_degree == 0` the result is uncalibrated**: `counts` is `None` and no
command is applied. This prevents pretending a correction was delivered without a
real on-target calibration.

Controllers: P, PID (with integral clamp), interpolation (rate-limited), and curve
(ease-out). `benchmark/controllers.py` measures settle time, overshoot and residual
error; see `docs/controller-comparison.md`.

## 10. Activation and aim sink

`AssistStateMachine` implements `INACTIVE / AVAILABLE / ACTIVE / INVALID_TARGET /
TARGET_LOST`. `ACTIVE` requires a valid target **and** the player holding activation
(unless `require_player_hold=false`) **and** a non-stale frame. There is no fire
output anywhere in the codebase.

`AimSink` is the only place a correction leaves the system:
- `RecordingSink` records commands (harness/testing) — moves nothing;
- `GameApiSink` is the adapter for the official input API and raises
  `NotConfiguredError` / `NotValidatedOnTargetError` until that API is provided.

## 11. Concurrency and staleness

- `Pipeline.process_frame` is synchronous and pure for tests/benchmarks.
- `ThreadedRunner` runs a capture thread and a processing thread. Frames go through
  `LatestSlot`: a bounded, latest-wins slot that counts drops. The processing thread
  always works on the newest frame; queues never grow.
- Lifecycle: the capture thread closes the source in `finally` and sets `_done` even
  when `open()` or `read()` raises; `run()` therefore returns instead of hanging.
  Worker exceptions increment `metrics.errors` and are logged, not swallowed.
- Staleness: `process_frame` rejects any frame with
  `now - t_capture > stale_ms` before detection, increments `dropped_stale`, and
  returns `dropped_stale=True`. Validation exercises this path.

## 12. Metrics and logging

`PipelineMetrics` records real latency percentiles (P50/P95/P99), capture/detect
rates, and CPU/RAM. GPU/VRAM are `None` here (no telemetry source) — never invented.
`EventLogger` writes JSONL events (timestamp, state, target id, detection count,
staleness), thread-safe. `configure_logging(level, file)` wires the configured
`logging.level`/`logging.file` to a stderr handler plus an optional file handler;
`file=""` disables the file handler.

## 13. Configuration and hardware detection

`config/schema.py` is a Pydantic model with `extra="forbid"` and a description on
every field. `config/loader.py` backs up an existing file before writing and returns
a stable SHA-256 of the effective config. `system.py` reports only the ONNX providers
the runtime actually exposes and never assumes GPU compatibility.

## 14. Extension points

- Real frames: `ReplaySource` on a captured clip; then implement WGC.
- Real detector: implement/point `yolo_onnx` (or add RT-DETR) behind `Detector`.
- Real aim control: implement `GameApiSink.apply` against the documented API.
- UI: read `MetricsSnapshot` from `SnapshotBus`; no core changes required.
