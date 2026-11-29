# Interface contracts

This is the binding reference for every inter-module interface. If a change
contradicts this document, the document (and `contracts.py`) must be updated first.

## 0. Global conventions

| Topic | Rule |
|---|---|
| Image coordinates | floats, origin **top-left**, `x` right, `y` down, pixels |
| Bounding box | `(x, y, w, h)` top-left + size, `w > 0`, `h > 0` |
| Timestamps | `t_capture` = monotonic seconds (`clock.monotonic_now`), never wall clock |
| Latency | `(now - t_capture) * 1000` ms, or differences of monotonic timestamps |
| Confidence | float in `[0, 1]` |
| Angles | degrees; `fov_h_deg` is horizontal, `fov_v_deg` is vertical |
| Frame interval | `Frame.dt` = nominal source interval in seconds (`1/fps`), optional |
| Mouse delta | raw counts (float); the sink rounds/clamps to integers |
| Array layout | BGR `uint8` HxWx3 for images (OpenCV convention) |

## 1. Core dataclasses (`contracts.py`)

### `Frame`
| Field | Type | Meaning |
|---|---|---|
| `t_capture` | float | monotonic capture time (s) |
| `image` | `np.ndarray` | BGR image, 2D or 3D, non-empty |
| `seq` | int | source sequence number |
| `source` | str | backend name |
| `dt` | float\|None | nominal source interval (s); `None` = unknown |
| `native_state` | object\|None | authoritative game snapshot (`UnrealSnapshot`) when the source is the native bridge |

Derived: `width`, `height`. Raises `ContractError` on non-array/empty/bad-rank image,
or `dt <= 0` when set. `dt` is the controller timestep for that frame; the pipeline
falls back to the previous timestamp delta, then to `1/analysis_fps`.

### `Detection`
| Field | Type | Meaning |
|---|---|---|
| `x, y, w, h` | float | box (px), `w,h > 0` |
| `conf` | float | detection confidence `[0,1]` |
| `temp_id` | int | per-frame temporary id (not a track id) |
| `t_capture` | float | frame timestamp |
| `class_name` | str | optional model class label (e.g. `person`); empty if unknown |
| `keypoints` | tuple[tuple[str,float,float,float], ...] | optional pose keypoints `(name, x, y, conf)` in frame pixels |
| `is_enemy` | bool\|None | game-provided team relation; `None` for pure CV |
| `native_head_x, native_head_y` | float\|None | exact head projection from the game, when available |
| `native_head_conf` | float | confidence of the native head point |
| `native_head_authoritative` | bool | the game owns the head; low confidence is rejected, never guessed |

Derived: `cx`, `cy`, `area`, `as_xyxy()`. Raises `ContractError` on `w/h <= 0` or bad conf.

### `Track`
| Field | Type | Meaning |
|---|---|---|
| `track_id` | int | stable id across frames |
| `x, y, w, h` | float | filtered box (px) |
| `conf` | float | track confidence `[0,1]` |
| `state` | `TrackState` | `tentative/confirmed/lost/removed` |
| `t_capture` | float | timestamp of the update |
| `age, hits, misses` | int | track bookkeeping |
| `head_x, head_y` | float\|None | head point, both set or both None |
| `head_conf` | float | head confidence `[0,1]` |
| `class_name` | str | class label propagated from the detection |
| `keypoints` | tuple[tuple[str,float,float,float], ...] | pose keypoints propagated from the detection, if any |
| `is_enemy` | bool\|None | team relation propagated from the detection |
| `native_head_x, native_head_y` | float\|None | exact head projection propagated from the detection |
| `native_head_conf` | float | native head confidence |
| `native_head_authoritative` | bool | propagate the game-owned head rule |

Derived: `cx`, `cy`, `has_head`. Raises `ContractError` if only one of head_x/head_y is set.

### `TargetState`
| Field | Type | Meaning |
|---|---|---|
| `mode` | `TargetMode` | `nearest/auto/zone` |
| `t_capture` | float | frame timestamp |
| `track_id` | int\|None | selected track |
| `head_x, head_y` | float\|None | aim point |
| `conf` | float | selection confidence |
| `valid` | bool | usable target |
| `reason` | str | `locked`, `no_candidates`, `out_of_zone`, `too_far`, `target_lost`, ... |

Invariant: `valid == True` requires `track_id != None` (`ContractError` otherwise).

### `AimCorrection` / `AimCommand`
| Type | Fields |
|---|---|
| `AimCorrection` | `dx, dy, dist` (px), `t_capture`, `controller: ControllerKind`, `stale: bool` |
| `AimCommand` | `dx_counts, dy_counts` (counts), `dx_deg, dy_deg` (bounded degrees, optional), `target_id`, `t_capture`, `applied: bool`, `note: str` |

### `LatencyStats`
`p50, p95, p99, mean, min, max` (ms) + `count`.

### `MetricsSnapshot`
`t, capture_fps, detect_fps, latency_total_ms, latency_capture_ms,
latency_detect_ms, latency_math_ms (LatencyStats|None), n_detections, n_tracks,
target: TargetState|None, assist_state: AssistState, resources: ResourceUsage,
dropped_stale, dropped_queue, errors, extra`.

### `ResourceUsage`
`cpu_percent, ram_mb, gpu_percent|None, vram_mb|None`.

## 2. Module interfaces

### `FrameSource` (`capture/base.py`)
```python
info: SourceInfo(name, width, height, fps, is_live, validated_here, validated_on_target)
open() -> None            # raises CaptureUnavailableError if unusable
read() -> Frame | None    # None = end of stream
close() -> None
```
- Synthetic: infinite until `max_frames`; `read` advances the scene, renders, stamps time.
- Replay: image directory or video; `loop` controls wrap-around; missing path raises.
- WGC/DXGI: real adapters around optional `windows-capture` / `dxcam`; on a
  non-Windows host, or without the optional package, `open()` raises
  `NotValidatedOnTargetError` / `CaptureUnavailableError` and never fabricates frames.
- Unreal: `UnrealFrameSource` polls the documented bridge, reuses one black viewport
  buffer and attaches `Frame.native_state`; it does not pretend to be a screenshot.

### `Detector` (`detection/base.py`)
```python
detect(frame: Frame) -> list[Detection]   # coordinates in original frame pixels
open() -> None                            # load model (may raise DetectionError)
close() -> None
```
- `color_blob`: always available, CPU, real CV. `conf` = contour fill ratio.
- `yolo_onnx`: `open()` raises `DetectionError` without a model / onnxruntime.
- `unreal_native`: consumes `Frame.native_state`; exact identity, team, box and head;
  invisible/dead actors are excluded. This is not a pixel detector.

### `ByteTracker` (`tracking/bytetrack.py`)
```python
step(detections: list[Detection], t_capture: float,
     frame_size: tuple[int, int] | None = None,
     camera_motion: tuple[float, float] | None = None) -> list[Track]
reset() -> None
```
`frame_size` is the current frame `(width, height)`. When it differs from the previous
call, every Kalman state and covariance is rescaled before prediction, so a window or
resolution change does not break IoU association or create new ids. `None` disables
the rescale (unit tests that do not model resolution).
Raises `TrackingError` if `t_capture` is not monotonic. Association: high-score pass
then low-score pass, IoU ≥ `match_iou`; unmatched pairs get a centre-distance fallback
(`center_gate` × box diagonal) to survive fast motion and direction reversals.
`camera_motion` shifts every predicted Kalman box before association, so a player
turn does not look like fast target motion. `tracking.camera_motion` enables the
phase-correlation estimate in the pipeline.
Tentative→confirmed after `min_hits`. Removal uses `max_lost_ms` when set (wall-clock
grace, frame-rate independent), otherwise `max_lost` consecutive misses.

### `HeadEstimator` (`head/estimator.py`)
```python
update(track: Track) -> Track      # returns track with head_x/head_y/head_conf filled or cleared
prune(active_ids: set[int]) -> None
reset() -> None
```
Modes: `anatomical`, `pose` (falls back to anatomical on low pose confidence).
Temporal EMA + median window. `head_conf < min_conf` ⇒ head cleared.

`shape_completion` (default on) restores a clipped box side from the recent full-box
history when exactly one edge is stable and the box shrank by more than
`shape_tolerance`. It recovers the anatomical head under top/side occlusion after the
target has been seen fully; it cannot recover an occlusion present from the first
frame. Completed estimates get `head_conf *= shape_conf_factor`. This is a temporal
heuristic, validated only on the synthetic scene.

### `TargetSelector` (`target/selector.py`)
```python
select(tracks: list[Track], crosshair_x: float, crosshair_y: float, t_capture: float) -> TargetState
reset() -> None
```
Modes: `nearest`, `auto` (weighted distance/confidence/stability/visibility), `zone`
(hard radius). Candidates below `min_head_conf` or above `max_misses` are rejected.
Lock: keep current target for `lock_ms` unless lost; challenger must beat by
`switch_margin`.

### `Controller` (`math/controllers.py`)
```python
step(err_x: float, err_y: float, dt: float) -> tuple[float, float]   # pixel step this tick
reset() -> None
kind: ControllerKind
```
Fixed post-processing order: dead-zone → magnitude clamp → slew-rate limit.
`kp` is per-tick for P/PID, per-second rate for interpolation/curve. When
`time_based=True`, `kp` is expressed at `reference_fps` and converted to the actual
`dt` as `1 - (1-kp)^(dt*reference_fps)`, so a 60 Hz and a 144 Hz build converge the
same way.

### `AimEngine` (`math/aim_engine.py`)
```python
update(*, crosshair_x, crosshair_y, head_x, head_y, frame_width,
       frame_height=None, t_capture, dt, stale=False,
       head_vx=0.0, head_vy=0.0) -> AimResult
```
`AimResult(correction, step_px, counts|None, calibrated, step_deg|None)`. When
`prediction_ms > 0`, the head is advanced by `(head_vx, head_vy) * prediction_ms`
before the error is computed; the pipeline estimates that velocity from consecutive
observations of the same track.
Conversion is per axis: `deg_per_px_x = fov_h_deg / frame_width`;
`deg_per_px_y = fov_v_deg / frame_height`, where `fov_v_deg` is explicit or derived
from the rectilinear relation `tan(fov_v/2) = tan(fov_h/2) * height / width`.
Using `fov_h/frame_width` for both axes makes vertical counts ~17.8 % too low at
16:9 (the correct vertical scale is 21.7 % larger). `counts` is `None` when `counts_per_degree <= 0` (uncalibrated ⇒ no mouse counts).
`step_deg` is always computed from the FOV and is used by the `unreal` sink; it is
independent of mouse calibration.

### `AssistStateMachine` (`control/assist.py`)
```python
update(*, player_hold: bool, target: TargetState, stale: bool, enabled: bool = True) -> AssistState
```
`ACTIVE` iff enabled ∧ valid target ∧ (player_hold ∨ not require_player_hold) ∧ not stale.

### `AimSink` (`control/base.py`)
```python
supports_degrees: bool                    # false: counts only; true: native degree sink
apply(command: AimCommand) -> AimCommand   # returns command with applied/note set
close() -> None
```
- `recording`: records + clamps, `applied=True`, `note="recorded"`, moves nothing.
- `game_api`: raises `NotConfiguredError` (no endpoint) or `NotValidatedOnTargetError`.
- `unreal`: POSTs bounded `{dx_deg, dy_deg, target_id, t_capture}` to
  `unreal.endpoint`; refuses non-loopback unless configured, requires a training
  session, and returns `applied=false` on a game refusal. It never fires.
- `http_json`: POSTs `{dx_counts, dy_counts, t_capture, command_id}` to `control.endpoint`
  and accepts only a JSON response with a boolean `applied`. It is a documented
  reference transport for a developer-provided harness, not a claim about the game's
  API. HTTP errors, timeouts and missing acknowledgements raise `ControlError`.
  `control.activation_key` is read-only (`GetAsyncKeyState`) and never synthesises input.
  `aimlab.cli e2e` runs this transport against `harness/aim_server.py`, a local
  developer harness (not the game) that moves a synthetic crosshair.

### `Pipeline` (`pipeline.py`)
```python
process_frame(frame: Frame) -> ProcessResult
run(source, max_frames=None, realtime=False, on_result=None) -> list[ProcessResult]
snapshot() -> MetricsSnapshot
reset() -> None
```
`ProcessResult` fields: `t_capture, dt, dropped_stale, detections, tracks, target,
assist_state, aim, command, latency_capture_ms, latency_detect_ms,
latency_math_ms, latency_total_ms`. `dt` is the timestep actually passed to the
controller, so PID/interpolation results are reproducible at a forced frame rate.

### `ThreadedRunner` (`runner.py`)
```python
ThreadedRunner(pipeline, source, max_frames=None, realtime=False, event_logger=None,
               on_result=None, on_info=None, on_error=None)
run(join_timeout=30.0) -> int   # number of processed frames
stop() -> None
```
Capture thread → `LatestSlot` → worker thread → `SnapshotBus` + optional `EventLogger`.
The capture thread always closes the source (`try/finally`) and signals completion even
if `open()` or `read()` raises, so `run()` cannot hang. Optional callbacks let the GUI
receive frames/results, source info and errors without polling. Per-frame worker exceptions are
counted in `metrics.errors` and logged; the slot drops frames rather than growing.

### `PipelineMetrics` (`metrics/aggregator.py`)
Collectors: `latency_total/capture/detect/math`, `capture_rate`, `detect_rate`,
`resources`, counters `dropped_stale/dropped_queue/errors/frames`.
`snapshot(target, assist_state, n_detections, n_tracks) -> MetricsSnapshot`.

## 3. GUI contracts (`gui/`)

```python
AimLabController(config_path: Path | None)
  signals: preview(Frame, ProcessResult), stats(MetricsSnapshot, ProcessResult|None),
           source_info(SourceInfo), error(str), run_state_changed(bool, str)
  start(source_name, scenario_name="multi", replay_path="", hold=True, max_frames=None)
  stop() -> None
  set_hold(bool) -> None
  set_config(AppConfig, save=True) -> Path | None   # atomic save + backup
  reload_config() -> AppConfig
  diagnostic_report() -> dict
```

`RunWorker` owns the pipeline and source inside a `QThread` and delegates the
capture/process split to `ThreadedRunner`. `BenchmarkWorker`
emits `progress(str,int,int)`, `result(ScenarioReport)`, `error(str)` and
`benchmark_finished(dict)`. Both close their resources in `finally`. No GUI page
calls `read()`, `detect()` or `process_frame()` on the GUI thread.

`SourceInfo` fields: `name, width, height, fps, is_live, validated_here,
validated_on_target`. A Windows backend that is not validated raises
`NotValidatedOnTargetError` from `open()`; it never returns synthetic frames.

## 4. Error taxonomy (`errors.py`)

| Error | Raised by | Meaning |
|---|---|---|
| `ConfigError` | config | invalid/unreadable config |
| `ContractError` | dataclasses | invalid field values |
| `CaptureError` | capture | generic capture failure |
| `CaptureUnavailableError` | capture | backend cannot open here |
| `StaleFrameError` | (reserved) | frame beyond staleness budget |
| `DetectionError` | detection | model/tensor/backend failure |
| `TrackingError` | tracking | invariant violation (e.g. time going backwards) |
| `ControlError` | control | sink failed |
| `NotConfiguredError` | game sink | official API not configured |
| `NotValidatedOnTargetError` | WGC/DXGI/game sink | cannot be validated here |

Callers catch the specific subclass, never the base `AimLabError`, unless treating
all failures uniformly.

## 5. Configuration (`config/schema.py`)

All models use `extra="forbid"`. Every field has a description in the schema.

| Section | Fields |
|---|---|
| `capture` | `source, width, height, target_fps, replay_path, loop, stale_ms, window_title, capture_region, capture_timeout_ms, monitor_index, device_index, output_index, cursor_capture, draw_border` |
| `detection` | `backend, task, conf_threshold, nms_iou, model_path, input_size, provider, model_family, class_names, class_names_file, class_ids, keypoint_names, blob_hsv_low, blob_hsv_high, blob_min_area` |
| `tracking` | `high_thresh, low_thresh, match_iou, center_gate, max_lost, max_lost_ms, min_hits, kalman_std_weight_position, kalman_std_weight_velocity, camera_motion, cmc_max_size, cmc_min_response` |
| `head` | `mode, anatomical_ratio, min_conf, smoothing_alpha, smoothing_window, shape_completion, shape_tolerance, shape_history, shape_conf_factor` |
| `target` | `mode, zone_radius_px, max_dist_px, lock_ms, w_distance, w_confidence, w_stability, w_visibility, max_misses, min_head_conf, switch_margin, require_enemy, include_classes, exclude_classes` |
| `math` | `controller, kp, ki, kd, integral_clamp, deadzone_px, max_step_px, max_speed_px_s, curve, time_based, reference_fps, prediction_ms, fov_h_deg, fov_v_deg, counts_per_degree` |
| `control` | `backend, endpoint, http_timeout_ms, auth_token, require_player_hold, activation_key, max_counts_per_tick` |
| `unreal` | `endpoint, auth_token, timeout_ms, allow_remote, require_training_mode, max_deg_per_tick, heartbeat_ms` |
| `version` | integer schema version; missing is treated as 1, future versions are rejected |
| `performance` | `profile, analysis_fps, metrics_window, intra_op_threads, inter_op_threads, execution_mode, graph_optimization` |
| `logging` | `level, file` (`file=""` disables the file handler) |

`config/loader.py`:
- `load_config(path) -> AppConfig` (raises `ConfigError` on bad YAML/validation);
- `save_config(cfg, path)` copies an existing file to
  `<stem>.backup-<YYYYmmdd-HHMMSS><suffix>` first (counter suffix on collision);
- `ensure_default_config(path)` creates a documented default if absent;
- `config_hash(cfg) -> str` stable SHA-256 of the canonical JSON.

## 6. Report schemas

`docs/validation-report.json`:
```
{ "meta": {...}, "summary": {"total","passed","failed"},
  "checks": [{"module","name","expected","tolerance","measured","passed","detail"}] }
```

`benchmarks/bench-*.json`:
```
{ "meta": {timestamp, git_sha, version, config_hash, config, environment, packages},
  "results": { "<scenario>": ScenarioReport } }
```
`ScenarioReport`: `name, n_frames, wall_time_s, measured_fps, truth_considered,
det_matched, det_match_rate, det_mean_iou, activation_fraction,
frames_with_target_fraction, unique_confirmed_ids, id_stability, n_stale,
latency_total_ms, latency_detect_ms, latency_capture_ms, latency_math_ms,
final_assist_state, final_target_valid, id_switches, fragmentation,
false_positive_frames, false_negative_frames, track_continuity, position_error_px,
association_accuracy, notes`.
