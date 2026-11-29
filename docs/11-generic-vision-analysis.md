# Generic vision analysis workflow

## Purpose

AimLab is a game-independent computer-vision workbench. It accepts:

- a single image;
- a directory of images;
- a video file;
- a synthetic test scene (for repeatable regression tests);
- on Windows, a WGC or DXGI capture of a window/desktop.

It runs the same real detector → tracker → head estimator → target selector →
math pipeline used by the live GUI and writes an annotated artifact plus a JSON
report. It never injects keyboard or mouse input during offline analysis.

## Supported ONNX families

| Family | Output layout | Status |
|---|---|---|
| YOLOv8 / YOLO11 boxes | `[1, 4+classes, anchors]` (transposed when needed) | Real YOLO11n tested |
| YOLOv8 / YOLO11 pose | `[1, 4+1+3*keypoints, anchors]` | Real YOLO11n-pose tested |
| YOLOv5 | `[1, anchors, 5+classes]` | Decoder + unit tests; no real model supplied |
| YOLOv2 | `[1, anchors*(5+classes), grid, grid]` | Real TinyYOLOv2 tested at 416 |

`model_family: auto` reads the output rank/shape. A static model input size is read
from the ONNX graph and overrides a conflicting config value; a non-square input is
rejected with a clear error because AimLab uses square letterboxing.

## Class names

Priority:

1. explicit `detection.class_names`;
2. `detection.class_names_file`;
3. sibling `<model>.names`, `.txt` or `.json`;
4. ONNX metadata `names` / `class_names`;
5. COCO-80 for a box model with 80 classes, VOC-20 for a YOLOv2 model with 20.

The GUI's **Detection → Load names** button performs the same resolution and fills
the editable list. `model-info` prints the resolved list.

## Command

```bash
python -m aimlab.cli analyze \
  --input /path/to/video.mp4 \
  --model models/yolo11n.onnx \
  --family auto \
  --class-ids 0 \
  --conf 0.30 \
  --input-size 640 \
  --provider auto \
  --intra-op-threads 0 \
  --max-frames 120 \
  --out artifacts/video
```

For pose:

```bash
python -m aimlab.cli analyze --input frame.jpg \
  --pose models/yolo11n-pose.onnx --conf 0.35 --out artifacts/pose
```

Use `--no-annotate` to skip writing the media artifact.

## Outputs

`report.json` contains:

- `input`, `model`, `backend`, `frames`, `elapsed_s`, `processing_fps`;
- `unique_track_ids`, `total_detections`;
- total and detection latency P50/P95/P99;
- `annotated_output` path;
- `per_frame`: frame index, capture timestamp, frame size, detect/math/total latency,
  detections (class, box, confidence, keypoints), tracks (id, state, class, box,
  confidence, head, hits, misses), selected target id, assist state, stale flag.

The annotated image/video draws detection boxes, track ids, class names, head
crosses, pose keypoints, target highlight and short trajectories.

## Real-data evidence

Environment: Linux CPU container, `onnxruntime` CPU provider, no GPU. Assets were
downloaded explicitly with `scripts/fetch_test_assets.py`; they are not committed.

| Asset | SHA-256 |
|---|---|
| `yolo11n.onnx` | `634279b40c07c6391472c51ad45b81ebc48706a9a1fe72dd3396322acd0c053b` |
| `yolo11n-pose.onnx` | `93e2866b0ce678f99b4dd88af0c12e9ea2edf079a361dc2ecbc6226b77ff6408` |
| `tinyyolov2.onnx` | `583fb7fdc948435ceac9fa82efc7708701efe8382a859a3dd46526b155f5f2ae` |
| `bus.jpg` | `c02019c4979c191eb739ddd944445ef408dad5679acab6fd520ef9d434bfbc63` |
| `vtest.avi` | `45cddc9490be69345cbdab64ca583be65987e864ca408038e648db99e10516cf` |

### Detection-only benchmark (120 frames of `vtest.avi`)

| Input | FPS | P50 | P95 | P99 | Mean detections |
|---:|---:|---:|---:|---:|---:|
| 320 | 72.45 | 13.38 ms | 15.93 ms | 16.22 ms | 7.63 |
| 480 | 33.68 | 29.38 ms | 31.62 ms | 34.17 ms | 7.15 |
| 640 | 19.44 | 50.76 ms | 56.52 ms | 58.54 ms | 7.01 |

Artifact: `benchmarks/real-bench-20261129-143324-068.{json,md}`.

### Full analysis at 640 (`--class-ids 0`)

```
frames=120  processing_fps=16.724
detections=601  unique_track_ids=11
total p50=50.864 ms  p95=84.945 ms  p99=86.487 ms
detect p50=50.174 ms  p95=84.223 ms  p99=85.768 ms
annotated.mp4: 120 frames, 768x576
```

### Pose at 640 on `bus.jpg`

4 detections, 3 tracks, 17 COCO keypoints per detection, detection P50 110.8 ms
(one-frame run; startup included in total). The fixed 640 input is applied
automatically.

### YOLOv2 at 416 on `bus.jpg`

5 detections after the grid decode; `bus` and `person` class names resolve from
VOC-20.

## GUI workflow

1. Open **Detection**, pick a model from `models/` or browse, press **Inspect
   model**, then **Load names**.
2. Open **Capture**, choose `replay`, select the video/image/directory, press
   **Start** for live processing, or **Analyze file → report** for the offline
   annotated artifact.
3. Use **Tracking**, **Target Selection**, **Aim Controller** and **Performance**
   to inspect the same frames.
4. `Settings` exposes every schema field, including ONNX thread counts and graph
   optimization; saving creates a backup.

## Limits

- The tested pose export has a static 640 input; resizing is not possible without
  re-exporting the model.
- YOLOv5 has unit tests but no real model in this environment.
- GPU/DirectML providers are selected only when reported by ONNX Runtime; no GPU
  measurement exists here.
- Colour-blob detection is a synthetic-scene tool, not a person detector.
- Tracker identity can fragment under extreme motion or long occlusion; see
  `docs/quality-audit.md`.
