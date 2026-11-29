# Quality audit — defects found and fixed

This audit was run in the headless Linux environment described in
`docs/01-audit-environnement.md`. Every number below comes from a command that was
actually executed; none is a design target.

## Method

1. Read every module against the interface contracts in `docs/05-interface-contracts.md`.
2. Ran the full test suite and the 27 validation checks.
3. Ran targeted experiments where the tests did not cover a claimed behaviour:
   fast motion, direction reversal, occlusion, two-target merge, resolution change,
   partial head occlusion, and frame-rate changes.
4. Fixed only defects with a reproducible symptom; documented residual limits instead
   of hiding them.

## Findings and fixes

### 1. Controller timestep ignored `Frame.dt` (high)

**Symptom.** `Pipeline` fed `1/analysis_fps` to PID/interpolation even when the source
reported a different frame interval. Results were therefore not reproducible at a
forced frame rate, and a 30 fps replay was integrated as if it were 60 fps.

**Fix.** `Frame.dt` is validated (`> 0`), `Pipeline` uses it first, then the previous
timestamp delta, then `1/analysis_fps`; `ProcessResult.dt` exposes the value actually
used. Tests: `test_frame_optional_dt_must_be_positive`,
`test_pipeline_uses_nominal_frame_interval_for_control`.

### 2. Vertical aim used the horizontal FOV scale (high)

**Symptom.** `AimEngine` converted `dy` with `fov_h_deg / frame_width`. At 16:9 this
makes vertical counts ~17.8 % too low (the correct vertical scale is 21.7 % larger),
so a calibrated horizontal sensitivity undershoots vertically.

**Fix.** Per-axis scales: `fov_h_deg / frame_width` and `fov_v_deg / frame_height`;
`fov_v_deg` is explicit or derived by
`tan(fov_v/2) = tan(fov_h/2) * height / width`. Tests:
`test_vertical_fov_derived_from_aspect_ratio`, `test_vertical_counts_use_vertical_fov`,
`test_explicit_vertical_fov_overrides_aspect_ratio` assert the exact ratio
`tan(35°)/tan(53°)*16/9 ≈ 0.783`.

### 3. YOLO post-processing ignored classes and frame bounds (high, adapter path)

**Symptom.** The decoder had no `class_ids` filter, no per-class NMS, and did not clip
boxes to the frame before scaling back. A person model with several classes could
return non-person boxes or negative coordinates.

**Fix.** `class_ids` config (empty = all), per-class NMS, `clip_boxes` before scaling.
Tests: `test_yolo_decode_class_filter`,
`test_nms_per_class_keeps_same_box_of_other_class`, `test_clip_boxes_to_frame`,
`test_yolo_rejects_out_of_range_class_id`. CPU inference is exercised with a
generated ONNX fixture (`test_models.py`); real-model accuracy remains unvalidated.

### 4. Tracker lost fast targets and was frame-rate dependent (high)

**Symptom.** IoU-only association failed at 30 fps for a 56×130 box moving at
1000 px/s (33 px/frame). `max_lost` was a frame count, so the same 30-frame grace was
1 s at 30 fps but 0.25 s at 120 fps.

**Fix.** Centre-distance fallback (`center_gate` × box diagonal, default 0.5) and
`max_lost_ms` (default 1000 ms; `max_lost` frames only when null). Measured with the
default parameters (300-frame sweeps, one target):

| fps | constant velocity stable | fragments |
|---|---|---|
| 30 | ≤800 px/s | 1000 px/s |
| 60 | ≤1600 px/s | 2400 px/s |
| 120 | ≤3200 px/s | 4000 px/s |

Direction reversal every 10 frames: stable at ≤1000 px/s @30, ≤2000 @60, ≥2400 @120;
fragments at 1200 @30 and 2400 @60. These limits are documented in
`docs/04-architecture-detailed.md`; raising `center_gate` extends them but increases
false-association risk.

### 5. Two same-coloured targets changed ids when their blobs merged (high)

**Symptom.** The colour-blob detector returns one box while two bots overlap (they
fuse when the gap is ≤2 px). With frame-based `max_lost=30`, the unmatched track was
removed before the split, so the long session produced 4 ids for 2 bots.

**Fix.** `max_lost_ms=1000` keeps a confirmed track through the merge. The 2000-frame
scenario now yields `[1, 2]` for 2 bots, and a dedicated test merges two bots for
0.74 s then separates them: both ids survive with zero switches
(`tests/synthetic/test_tracking_occlusion.py`). Merges longer than ~1 s can still
fragment one id.

### 6. Resolution change created new ids (high)

**Symptom.** The 1280×720 → 960×540 → 1600×900 scenario produced 3 ids for 1 bot:
the Kalman prediction stayed in the old coordinate system, so IoU and the centre gate
both failed.

**Fix.** `ByteTracker.step(..., frame_size)` rescales every Kalman mean and covariance
when the frame size changes. The scenario now yields 1 id, and validation asserts it.
Tests: `test_kalman_rescale_matches_resolution_change`,
`test_resolution_change_rescales_tracks_and_keeps_id`.

### 7. Head estimate was biased by top occlusion while confidence stayed high (high)

**Symptom.** With a 56×130 bot, a top occluder covering 25 % of the box moved the
anatomical head down by **28.5 px**; 50 % moved it by **56.9 px**. Detection
confidence stayed ~0.97 because it is a contour fill ratio, so `min_conf` did not
reject the estimate. A left/right occluder shifted the head by half the covered width
(8 px at 25 %, 15 px at 50 %).

**Fix.** Temporal shape completion: if the box shrinks by more than
`shape_tolerance` (15 %) and exactly one edge is stable, restore the missing extent
from the median of the last `shape_history` full boxes before computing the head.
The same cases now give **< 1 px** error; completed estimates lower `head_conf` by
`shape_conf_factor` (0.9). Tests:
`test_shape_completion_recovers_top_occlusion`,
`test_shape_completion_recovers_side_occlusion`,
`test_shape_completion_ignores_uniform_scale_change`,
`test_shape_completion_disabled_keeps_bias`,
`test_shape_completion_needs_history`.

**Residual limitation.** Shape completion needs at least three prior full-box frames.
An occlusion present from the first frame cannot be recovered; the synthetic
`partial_occlusion` scenario starts occluded and therefore keeps its bias. This is a
temporal heuristic for rigid, roughly axis-aligned targets, not a substitute for a
pose/head model.

### 8. Threaded runner could hang or leak the source on open/read failure (high)

**Symptom.** If `source.open()` or `read()` raised, the capture thread could exit
without setting the completion flag or closing the source, so `run()` waited until
the join timeout and the backend leaked.

**Fix.** `try/finally` around capture, `close()` always called, `_done` always set,
worker exceptions counted and logged. Tests:
`test_source_open_failure_does_not_hang`, `test_source_read_error_does_not_hang_and_closes`,
`test_source_is_closed_after_run`, `test_worker_errors_are_counted_and_logged`.

### 9. Logging configuration was never applied (medium)

**Symptom.** `LoggingConfig.level/file` existed but `configure_logging` was not
called by the CLI, so the file handler never ran and levels were ignored.

**Fix.** `configure_logging(level, file)` is idempotent and wired into `main`,
`validate`, and `benchmark`; `file=""` disables the file handler. Test:
`test_configure_logging_is_idempotent`.

### 10. Config backup could overwrite a same-second backup (medium)

**Symptom.** The backup name had one-second resolution; two saves in the same second
silently replaced the first backup.

**Fix.** A numeric suffix is added on collision. Tests:
`test_save_backs_up_existing`, `test_save_config_backup_collision_keeps_both`.

## Residual limitations (not fixed)

1. **Blob merge:** while two same-coloured bots overlap, the detector returns one box
   centred between them. Ids survive, but the aim point is the merged centre until
   they separate. Splitting merged blobs would need a width prior or a real detector.
2. **Occlusion from frame 0:** shape completion needs prior full-box observations.
3. **Fast motion:** above the measured limits (table in §5), ids fragment.
4. **YOLO inference:** post-processing and fixture inference are tested; no real
   model is shipped, so accuracy remains unvalidated.
5. **Windows capture/input:** adapters raise `NotValidatedOnTargetError`; no claim.
6. **GUI:** built and tested offscreen; visual/DPI validation on Windows remains open.

## Reproduction

```bash
pytest -q
python -m aimlab.cli validate
python -m aimlab.cli benchmark
```

The sweeps in §5 and §8 were run with the colour-blob detector on the synthetic
scene, using the production defaults (`center_gate=0.5`, `max_lost_ms=1000`,
`shape_completion=true`). They are not claims about the real game.
