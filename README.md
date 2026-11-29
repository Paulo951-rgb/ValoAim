# AimLab — generic computer-vision analysis and aim research harness

AimLab is a modular Windows/Linux desktop application for **real computer-vision
analysis** of images, videos and captured windows: object detection, pose/keypoint
extraction, multi-object tracking, target selection, a measured aim controller,
performance instrumentation and a PySide6 GUI.

The project is deliberately **game-agnostic**. It does not contain a Valorant,
Roblox or other commercial-game aimbot, does not bypass anti-cheat, and does not
synthesise game input. Movement leaves only through an explicitly configured
`AimSink`: a recording sink, a local HTTP reference harness, or the documented
`aimlab.unreal.v1` bridge. The Unreal plugin itself must be implemented and validated
by the game's developers; this repository ships the Python client, native actor
detector, bounded degree sink and a protocol simulator.

## What is real and measured here

| Component | State | Evidence |
|---|---|---|
| Capture — image/video replay | **Implemented, tested** | `tests/replay`, `aimlab analyze` |
| Capture — synthetic test scene | **Implemented, tested** | `tests/synthetic`, benchmark |
| Capture — WGC / DXGI adapters | **Implemented; Windows validation pending** | real adapters around optional `windows-capture`/`dxcam`; explicit error off Windows |
| Detection — colour blob | **Implemented, tested** | synthetic scene, validation |
| Detection — YOLOv8/YOLO11 boxes | **Implemented, tested on real YOLO11n** | COCO-80 image/video inference |
| Detection — YOLOv8/YOLO11 pose | **Implemented, tested on real YOLO11n-pose** | COCO-17 keypoints |
| Detection — YOLOv5 | **Decoder implemented, unit-tested** | no real YOLOv5 model was supplied |
| Detection — YOLOv2 | **Implemented, tested on real TinyYOLOv2** | 416×416 grid decode |
| Class-name resolution | **Implemented, tested** | config → sidecar → ONNX metadata → COCO-80/VOC-20 |
| Head estimation | **Implemented, tested** | anatomical + pose keypoints + temporal smoothing + shape completion |
| Tracking | **Implemented, tested** | Kalman + ByteTrack association, time-based loss, resolution rescale |
| Target selection | **Implemented, tested** | nearest / zone / auto, confidence, visibility, lock |
| Math engine | **Implemented, tested** | P, PID, interpolation, curve controllers |
| Player-held activation | **Implemented, tested off Windows** | read-only key reader; no fire path exists |
| Aim sink | **Recording + local HTTP reference + Unreal client** | `aimlab e2e` moves a local harness crosshair; `aimlab e2e-unreal` moves the protocol simulator crosshair |
| Unreal native detector | **Implemented, tested against simulator** | `unreal_native` consumes exact actors; no pixel guessing |
| Unreal bridge plugin (game side) | **Reference contract only** | `docs/13-unreal-integration.md`; not compiled or run in the real game |
| Metrics | **Implemented, measured** | capture/detect/total latency P50/P95/P99, FPS, CPU, RAM, NVML GPU/VRAM when available |
| GUI | **Implemented, tested offscreen** | 12 pages, live preview, model picker, window picker, Unreal bridge, analysis export, benchmark |
| Offline analysis | **Implemented, tested** | annotated image/video + JSON report, no input injection |
| Packaging | **PyInstaller spec + Windows scripts** | not built/validated on a Windows 11 machine here |

## Quickstart

```bash
python -m venv .venv
. .venv/bin/activate              # Windows: .venv\Scripts\activate
pip install -e ".[dev,gui,onnx]"
pytest -q
python -m aimlab.cli validate
```

Windows install: `scripts/install_windows.ps1`. For a DirectML-only GPU use
`pip install -e ".[windows-dml]"` instead of the CUDA-oriented extra.

### Add a model

No model is downloaded at runtime. Put `.onnx` files in `models/` or fetch the
optional test assets:

```bash
python scripts/fetch_test_assets.py --out models
python -m aimlab.cli model-info models/yolo11n.onnx
```

The GUI **Detection** page lists `models/*.onnx`, resolves class names from a
`.names`/`.txt`/`.json` sidecar or ONNX metadata, and shows the model family and
input shape before inference.

### Analyse an image or video

```bash
python -m aimlab.cli analyze \
  --input clip.mp4 \
  --model models/yolo11n.onnx \
  --class-ids 0 \
  --conf 0.30 \
  --max-frames 120 \
  --out artifacts/clip
```

Outputs:

- `artifacts/clip/report.json` — per-frame detections, tracks, heads, target and
  latency;
- `artifacts/clip/annotated.mp4` (or `annotated_000000.jpg` for an image).

The same operation is available from the GUI **Capture** page: choose a replay
video/image, press **Analyze file → report**.

## Commands

| Command | Purpose |
|---|---|
| `python -m aimlab.cli analyze --input ... --model ...` | Real detector + tracker + report on an image, directory or video |
| `python -m aimlab.cli model-info model.onnx` | Inspect input/output shapes, opset, providers, family, class names |
| `python -m aimlab.cli validate` | Run 34 automatic module checks → `docs/validation-report.{md,json}` |
| `python -m aimlab.cli benchmark` | Run the 10 synthetic scenarios → `benchmarks/bench-*.{json,md}` |
| `python -m aimlab.cli controllers` | Controller comparison → `docs/controller-comparison.md` |
| `python -m aimlab.cli run static --frames 300` | One scenario, printed report |
| `python -m aimlab.cli hardware` / `doctor` | Runtime/providers and Windows capture/ONNX/Qt prerequisites |
| `python -m aimlab.cli e2e --frames 120` | Pipeline → local HTTP sink → harness; proves transport, not a game |
| `python -m aimlab.cli e2e-unreal --frames 60` | Pipeline → Unreal client → protocol simulator; proves the native command path, not the game |
| `python -m aimlab.cli serve-unreal-sim --port 7777` | Local `aimlab.unreal.v1` protocol simulator |
| `python -m aimlab.cli dataset validate/export ...` | Validate annotations or export deterministic YOLO splits |
| `python -m aimlab.cli profile balanced\|performance\|eco` | Apply explicit performance knobs |
| `python -m aimlab.cli serve-harness --port 8765` | Local reference endpoint for the `http_json` sink |
| `python -m aimlab.gui` | Desktop application |
| `python scripts/benchmark_real.py --model ... --video ...` | Reproducible real-model benchmark at 320/480/640 |
| `python scripts/fetch_test_assets.py` | Optional test images/models; checksums printed |

## Architecture

```
FrameSource ──► Frame ──► Detector ──► Tracker ──► HeadEstimator
(image/video/               (blob,       (Kalman +    (anatomical, pose
 synthetic/WGC/DXGI/         YOLO ONNX/   ByteTrack)    or native head)
 Unreal native state)        Unreal)
                                                   │
                    TargetSelector ◄───────────────┘
                           │
                 AssistStateMachine (player-held, read-only)
                           │
                    AimEngine (P/PID/interp/curve)
                           │
                    AimSink (recording | local HTTP | Unreal bounded degrees)
```

Capture and processing are asynchronous through a latest-wins bounded slot; frames
older than `capture.stale_ms` are rejected and counted. All timestamps use one
monotonic clock. See `docs/04-architecture-detailed.md`.

## Measured results (Linux CPU container, not Windows/GPU)

### Real YOLO11n on real assets

Assets: Ultralytics `yolo11n.onnx` (SHA-256 `634279b4…c053b`), `bus.jpg`, OpenCV
`vtest.avi` (120 frames). Run `scripts/benchmark_real.py`; each size processes all 120 frames.

| Input size | FPS | P50 | P95 | P99 | Mean detections |
|---:|---:|---:|---:|---:|---:|
| 320 | 73.97 | 13.33 ms | 14.21 ms | 15.22 ms | 7.63 |
| 480 | 33.22 | 29.56 ms | 32.87 ms | 33.85 ms | 7.15 |
| 640 | 19.65 | 50.34 ms | 54.92 ms | 59.01 ms | 7.01 |

Full 120-frame analysis at 640 with `--class-ids 0`: **601 detections, 11 track ids,
17.2 FPS end-to-end, total P50 51.3 ms, P95 60.2 ms, P99 85.0 ms**. The annotated
MP4 decodes to 120 frames (768×576).

Pose model `yolo11n-pose.onnx` on `bus.jpg`: 4 detections, 3 tracks, 17 COCO
keypoints per detection, detection P50 70.2 ms. Its fixed 640 input is detected and
overrides a conflicting config value instead of failing at inference.

TinyYOLOv2 on `bus.jpg`: 5 detections after the 416×416 grid decode.

### Synthetic pipeline benchmark

Latest run: 121.5–153.5 FPS, P50 2.2–2.7 ms, detection match 1.000 on 9/10
scenarios and 0.973 over 2000 frames (two same-coloured bots merge while overlapping).
Artifacts: `benchmarks/bench-*.{json,md}`.

These numbers describe this Linux CPU container. They are not Windows, GPU or
real-game measurements.

## Configuration

`config/default.yaml` is generated from the typed Pydantic schema and documented
field-by-field in `docs/05-interface-contracts.md`. Loading never overwrites an
existing file without a timestamped backup; the loader returns a stable SHA-256 of
the effective configuration. Important generic fields:

- `detection.model_path`, `model_family` (`auto`, `yolov8`, `yolov5`, `yolov2`);
- `detection.class_names`, `class_names_file`, `class_ids`;
- `detection.input_size`, `provider` (`auto`, `cpu`, `cuda`, `tensorrt`, `dml`,
  `openvino`);
- `performance.intra_op_threads`, `inter_op_threads`, `execution_mode`,
  `graph_optimization`;
- `capture.source` (`replay`, `wgc`, `dxgi`, `synthetic`, `unreal`),
  `capture_region`, `window_title`, `monitor_index` (1-based, `null` = primary);
- `unreal.endpoint`, `unreal.auth_token`, `unreal.allow_remote`,
  `unreal.require_training_mode`, `unreal.max_deg_per_tick`;
- `target.require_enemy`, `target.include_classes`, `target.exclude_classes`;
- tracking/head/target/math/control parameters.

## Known limitations

1. **No Windows execution here.** WGC/DXGI adapters and the packaged `.exe` are
   implemented but not validated on Windows 11; they raise explicit errors rather
   than fabricating frames.
2. **No validated game plugin.** Aim corrections can be recorded, sent to the local
   HTTP harness, or sent through the documented Unreal bridge. The game-side plugin
   is a reference contract only and has not been compiled/run against the real game.
3. **YOLOv5 has no real-model test.** The decoder is unit-tested; supply a YOLOv5
   ONNX file to validate it end to end.
4. **Pose model input is fixed at 640** in the tested export. AimLab detects and
   applies the model's static shape, but cannot make a fixed-shape model accept 320.
5. **CPU measurements only.** CUDA/TensorRT/DirectML provider selection is
   implemented and refuses unavailable providers, but no GPU was present here.
6. **Tracking is not perfect.** Two overlapping same-coloured synthetic bots merge;
   the long-session match rate is 0.973. Fast motion and occlusion limits are
   documented in `docs/quality-audit.md`.
7. **No model shipped.** COCO/VOC names are built in, but weights are not; check the
   model licence before redistribution.
8. **GUI visual/DPI validation pending.** It is tested offscreen on Linux.
9. **RT-DETR is documented but not implemented.** See
   `docs/06-detection-model-comparison.md`.

## Project layout

```
src/aimlab/
  contracts.py errors.py clock.py geometry.py meta.py system.py pipeline.py runner.py cli.py
  analysis.py models.py
  config/ capture/ detection/ preprocess/ sim/ tracking/ head/ target/ math/
  control/ metrics/ state/ validation/ benchmark/ logging/ gui/ unreal/ harness/
tests/unit  tests/synthetic  tests/replay  tests/gui  tests/integration
models/  config/default.yaml  docs/  benchmarks/  scripts/  packaging/
```

See `docs/08-final-status.md` for the precise done/not-done matrix,
`docs/13-unreal-integration.md` for the native bridge contract, and
`docs/14-audit-corrections.md` for the correction audit,
`docs/11-generic-vision-analysis.md` for the generic analysis workflow,
`docs/09-gui-desktop.md` for the GUI, and `docs/10-packaging-windows.md` for Windows
packaging.
