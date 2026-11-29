#!/usr/bin/env python3
"""Reproducible benchmark on real image/video assets with a real ONNX model.

Example:
    python scripts/benchmark_real.py --model /tmp/yolo11n.onnx \
        --video /tmp/vtest.avi --sizes 320,480,640 --frames 60
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

from aimlab.contracts import Frame
from aimlab.detection.yolo_onnx import YoloOnnxDetector


def load_frames(path: Path, max_frames: int) -> list[np.ndarray]:
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise SystemExit(f"cannot open video: {path}")
    frames = []
    while len(frames) < max_frames:
        ok, img = cap.read()
        if not ok:
            break
        frames.append(img)
    cap.release()
    if not frames:
        raise SystemExit(f"no frames decoded from {path}")
    return frames


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _git_sha() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def _runtime_versions() -> dict:
    try:
        import onnxruntime
        ort = onnxruntime.__version__
    except ImportError:
        ort = "missing"
    return {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "processor": platform.processor(),
        "opencv": cv2.__version__,
        "onnxruntime": ort,
    }


def measure(model: Path, frames: list[np.ndarray], size: int, conf: float) -> dict:
    detector = YoloOnnxDetector(str(model), size, conf, 0.5, [], [],
                                ["CPUExecutionProvider"])
    detector.open()
    times: list[float] = []
    counts: list[int] = []
    try:
        for img in frames:
            t0 = time.perf_counter()
            dets = detector.detect(Frame(t_capture=0.0, image=img, seq=0, source="bench", dt=None))
            times.append((time.perf_counter() - t0) * 1000.0)
            counts.append(len(dets))
    finally:
        detector.close()
    arr = np.asarray(times, dtype=float)
    return {
        "input_size": detector.input_size,
        "frames": len(frames),
        "fps": round(1000.0 / float(arr.mean()), 2) if arr.mean() > 0 else 0.0,
        "p50_ms": round(float(np.percentile(arr, 50)), 3),
        "p95_ms": round(float(np.percentile(arr, 95)), 3),
        "p99_ms": round(float(np.percentile(arr, 99)), 3),
        "mean_detections": round(float(np.mean(counts)), 2),
        "max_detections": int(max(counts)),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--video", required=True)
    parser.add_argument("--sizes", default="320,480,640")
    parser.add_argument("--frames", type=int, default=60)
    parser.add_argument("--conf", type=float, default=0.30)
    parser.add_argument("--out", default="benchmarks")
    args = parser.parse_args()
    model = Path(args.model)
    video = Path(args.video)
    frames = load_frames(video, args.frames)
    sizes = [int(s) for s in args.sizes.split(",") if s.strip()]
    results = {str(size): measure(model, frames, size, args.conf) for size in sizes}
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")[:-3]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    payload = {
        "model": str(model),
        "model_sha256": _sha256(model),
        "video": str(video),
        "video_sha256": _sha256(video),
        "frames": len(frames),
        "conf": args.conf,
        "git_sha": _git_sha(),
        "runtime": _runtime_versions(),
        "results": results,
        "platform_note": "Linux CPU container; not a Windows/GPU measurement.",
    }
    json_path = out / f"real-bench-{stamp}.json"
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    md = [f"# Real-model benchmark {stamp}", "",
          f"Model: `{model}`  ", f"Video: `{video}`  ",
          f"Frames per size: {len(frames)}  ", f"Confidence: {args.conf}", "",
          "| Input | FPS | P50 ms | P95 ms | P99 ms | Mean detections |",
          "|---:|---:|---:|---:|---:|---:|"]
    for size, r in results.items():
        md.append(f"| {r['input_size']} | {r['fps']:.2f} | {r['p50_ms']:.2f} | "
                  f"{r['p95_ms']:.2f} | {r['p99_ms']:.2f} | {r['mean_detections']:.2f} |")
    md += ["", "Platform: Linux CPU container. Not a Windows/GPU measurement."]
    md_path = out / f"real-bench-{stamp}.md"
    md_path.write_text("\n".join(md) + "\n", encoding="utf-8")
    print(json.dumps({"json": str(json_path), "md": str(md_path), "results": results}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
