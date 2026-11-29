# AimLab desktop application (PySide6)

## What this is

`src/aimlab/gui/` is a real Qt desktop front-end over the existing pipeline. It does
not reimplement computer vision, tracking or math. Every number it displays comes
from `MetricsSnapshot` or `ProcessResult` produced by a real frame; the only
simulation in the UI is the controller step-response page, which is labelled as a
controller-dynamics simulation and uses the same controller classes as the pipeline.

## Process and thread model

```
GUI thread                         Worker QThread
----------                         --------------
MainWindow                         RunWorker.run()
  AimLabController  <-- signals --    ThreadedRunner
    latest_snapshot                     capture thread: source.read()
    latest_result                       worker thread: process_frame()
    latest_frame                        snapshot() + callbacks
```

- `RunWorker` owns the pipeline and frame source and delegates capture/processing
  to `ThreadedRunner` (bounded latest-wins slot). It emits `preview`, `stats`,
  `info_ready`, `error` and `run_finished` through Qt signals.
- `AimLabController` owns the config and the `QThread`, and exposes the latest
  values for pages that are opened later.
- `stop()` sets the worker's stop event and waits up to 5 s. The worker closes the
  source then the pipeline in `finally`.
- The GUI never calls `detect()`, `process_frame()` or `read()` on the GUI thread.
- `BenchmarkWorker` runs scenarios sequentially in its own `QThread`; it is separate
  from the live pipeline and the UI warns if both would run at once.
- `AnalysisWorker` runs `aimlab.analysis.analyze_path` in a `QThread` for the
  Capture page's **Analyze file → report** button. It writes the annotated artifact
  and JSON report without touching the live pipeline or injecting input.

## Pages and real data

| Page | Data source | What is real |
|---|---|---|
| Dashboard | `MetricsSnapshot`, `ProcessResult` | FPS, P50/P95/P99, CPU/RAM, detections, tracks, target head, error, controller step, assist state |
| Capture | `SourceInfo` + `list_windows` + `list_monitors` | backend, resolution, reported FPS, `validated_here`, `validated_on_target`; Windows window and monitor pickers, optional crop, and offline **Analyze file → report**; WGC/DXGI fail explicitly; Unreal source is explicit |
| Detection | live snapshot + `inspect_onnx_model` | backend, threshold, inference P50, count, ONNX inputs/outputs/opset/providers/family/class names; model-folder picker and **Load names** |
| Tracking | `ProcessResult.tracks` | per-track id, state, box, confidence, head confidence, hits/misses, target lock |
| Target Selection | `ProcessResult.target` + config | policy controls (mode, zone, lock, weights, visibility, head-confidence gate, enemy/class filters), live selected target |
| Aim Controller | `simulate_step_response` | settle time, overshoot, final error, convergence, plotted trajectory |
| Performance | `MetricsSnapshot` + `optimization.py` | capture/detect FPS, P50/P95/P99, mean/min/max, per-stage latency, drops/errors, CPU/RAM/GPU/VRAM, total-latency history graph, explicit balanced/performance/eco profiles |
| Statistics | `ProcessResult` stream | session frames, detections, unique tracks, target acquisitions/switches, commands, applied commands, duration, average FPS, JSON export |
| Settings | `AppConfig` schema | every field with its Pydantic description as a tooltip; atomic save with backup |
| Logs | `logging` records + `build_diagnostic_report` | live records, export, redacted diagnostic JSON |
| Benchmark | `evaluate_scenario` | 10 mandatory scenarios, measured FPS/latency/match/continuity/ID metrics, JSON/CSV/HTML export |
| Unreal Bridge | `UnrealProbeWorker` + `ProcessResult` | read-only hello/state/heartbeat probe, actor table, endpoint/token/training settings, native pipeline start; no aim sent by the probe |

The Dashboard's hold checkbox is a manual fallback. On Windows the configured
read-only `control.activation_key` (default `mouse_right`) is also read with
`GetAsyncKeyState`; the software never synthesises input and never fires. With the
default `counts_per_degree = 0` the correction is uncalibrated, so no mouse command
is applied; the recording sink still records the computed correction.

## Running

```bash
python -m aimlab.gui                 # desktop app
python -m aimlab.gui --no-onboarding # skip first-run dialog
python -m aimlab.gui --config path/to/config.yaml
python -m aimlab.gui --reset-onboarding
```

On Linux CI/headless use `QT_QPA_PLATFORM=offscreen`. Qt's `libEGL` is a system
dependency; this repository's Linux container supplies it through
`/home/openhands/qtlibs/usr/lib/x86_64-linux-gnu/` for local runs.

## Configuration and profiles

- Default user config: `%LOCALAPPDATA%\AimLab\config\config.yaml` on Windows;
  `~/.local/share/aimlab/config/config.yaml` on Linux.
- First launch copies `config/default.yaml`; later launches never overwrite it.
- Every save is atomic and leaves a timestamped `*.backup-*.yaml`.
- Profiles live in `<config-dir>/profiles/<name>.yaml` and are validated names.
- Import/export uses YAML; invalid schema values are rejected before writing.
- The Settings page is generated from `AppConfig.model_fields`, so a new schema
  field appears automatically with its description.

## Diagnostics and privacy

`build_diagnostic_report` redacts replay paths, window titles, model paths, the game
API endpoint, `control.auth_token`, `unreal.auth_token` and the log path. It contains versions, providers, config hash,
counters and recent errors. It does not include image content. See
`tests/unit/test_diagnostics.py`.

## Validation performed here

- 265 tests pass in the Linux container (including 12 GUI tests and 5 real-model
  integration tests when the optional assets are present).
- GUI tests instantiate the full window, run a 30-frame synthetic pipeline, read the
  Dashboard cards, exercise Settings save/backup, run controller simulation,
  execute `BenchmarkWorker` directly, verify log delivery and verify onboarding
  state. The window picker returns an empty list off Windows; the analysis button
  is exercised through the same `AnalysisWorker` path in manual runs.
- The Unreal page is constructed offscreen; its read-only probe and native start
  are exercised against `harness/unreal_sim.py` in unit tests, not in the game.
- The Qt window has been instantiated and rendered with `QT_QPA_PLATFORM=offscreen`.
  It has **not** been visually inspected on a Windows 11 display.

## Known GUI limitations

1. Windows display rendering and DPI scaling are not validated here; validate on
   the target.
2. WGC/DXGI capture adapters exist, but this Linux container cannot run them; on
   Windows they still need target validation. Off target they fail explicitly and
   never generate fake frames.
3. GPU/VRAM cards show `n/a` when no telemetry source exists; they are never
   estimated.
4. The benchmark page runs one scenario at a time and stops only between scenarios.
5. A running pipeline must be stopped before starting a benchmark to avoid CPU
   contention.
6. The Unreal page cannot validate the real plugin; it only probes the documented
   contract. A refused command is shown as `applied=false`, never as success.
