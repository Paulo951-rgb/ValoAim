# Detection model comparison and decision

The brief requires comparing detection approaches before choosing one. This document
records the comparison and the **provisional** decision. Real YOLO11n and
YOLO11n-pose inference latency is measured on real images/video in this container;
**accuracy (mAP/head error) is not claimed** because no labelled clip was supplied.

## Candidates

1. **YOLO (v8/v11, ONNX)** — single-stage box detector.
2. **RT-DETR** — transformer detector with NMS-free decoding.
3. **Pose estimation** (e.g. YOLO-pose / RTMPose) — keypoints incl. head.
4. **Specialised head/point detector** — small model trained on head crops.
5. **Colour blob** (this repo) — classical CV, synthetic scene only.

## Comparison matrix (qualitative; must be validated on target)

| Criterion | YOLO | RT-DETR | Pose | Head detector | Colour blob |
|---|---|---|---|---|---|
| Box accuracy (general) | High | High | High (person) | n/a | n/a (synthetic) |
| Small/occluded targets | Medium | High | Medium | High (head) | Low (occluder splits blob) |
| Head localisation | Via heuristic | Via heuristic | **Native keypoints** | **Native** | Anatomical heuristic |
| CPU latency | Medium | High | Medium | Low (small input) | **Very low** |
| GPU latency | **Low** | Medium | Low | **Very low** | n/a |
| ONNX / runtime support | **Mature** | Good | Good | Good | n/a (OpenCV) |
| Integration effort | **Low** | Medium | Medium | High (needs dataset) | Done |
| Animation robustness | High | High | **High** | Medium | Low |
| Training data needed | Yes | Yes | Yes | Yes (head labels) | No |

## Decision

- **Synthetic harness (validated here):** colour blob. It is real image processing,
  fully CPU, deterministic, and lets the entire pipeline be measured without a GPU.
  It is **not** a person detector and is not proposed for the real game.
- **Real game, provisional primary:** **YOLO (ONNX) person detector + pose-based head
  keypoints** (pose preferred for head stability; anatomical fallback already
  implemented). YOLO has the most mature ONNX path and the lowest integration risk;
  pose gives a native head point instead of a heuristic.
- **Real game, alternative:** **RT-DETR** if a GPU is available and accuracy on
  small/occluded opponents matters more than latency; it removes NMS and tends to do
  better on small objects.
- **Head-only model:** only if pose proves unstable under animation; it needs a
  labelled head dataset and is the highest-effort option.

The `yolo_onnx` adapter (letterbox → decode → NMS → scale-back) is implemented and
tested on real YOLO11n/YOLO11n-pose/TinyYOLOv2 models. Swapping in another compatible
model is a configuration change, not a rewrite. RT-DETR remains unimplemented.

## What must be measured on target before finalising

1. Record a labelled clip from the sanctioned game (`ReplaySource`).
2. For each candidate, measure on that clip: mAP@0.5, head-point error (px), match
   rate at IoU 0.3, P50/P95 latency on the actual CPU/GPU.
3. Fill a table identical to `benchmarks/bench-*.md` and compare.
4. Only then replace "provisional" with a measured decision.

## Measured real-model latency (not accuracy)

120 frames of OpenCV `vtest.avi`, CPU provider, all 120 frames included, no warm-up excluded:

| Input | FPS | P50 | P95 | P99 |
|---:|---:|---:|---:|---:|
| 320 | 72.45 | 13.38 ms | 15.93 ms | 16.22 ms |
| 480 | 33.68 | 29.38 ms | 31.62 ms | 34.17 ms |
| 640 | 19.44 | 50.76 ms | 56.52 ms | 58.54 ms |

YOLO11n-pose has a fixed 640 input in the tested export: 4 detections on `bus.jpg`,
17 keypoints per detection, detection P50 70.2 ms (one frame). TinyYOLOv2 decodes 5
detections at 416.

These are latency measurements, not accuracy measurements. A labelled clip is still
required for mAP@0.5, head-point error and per-class recall.
