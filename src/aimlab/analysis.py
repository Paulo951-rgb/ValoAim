"""Offline image/video analysis with the real capture/detection/tracking pipeline.

This module is deliberately independent from live window capture: it decodes a local
image, image directory or video, runs the configured ONNX detector and tracker, writes
an annotated artifact and a JSON report. It never injects input and never claims a
result it did not measure.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

import cv2
import numpy as np

from aimlab.capture.replay import ReplaySource
from aimlab.clock import monotonic_now
from aimlab.config.schema import AppConfig
from aimlab.contracts import Frame, TrackState
from aimlab.errors import CaptureUnavailableError
from aimlab.pipeline import Pipeline, ProcessResult, build_pipeline

_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff"}


@dataclass(slots=True)
class FrameReport:
    index: int
    t_capture: float
    width: int
    height: int
    latency_detect_ms: float
    latency_math_ms: float
    latency_total_ms: float
    detections: list[dict] = field(default_factory=list)
    tracks: list[dict] = field(default_factory=list)
    target_id: int | None = None
    assist_state: str = ""
    dropped_stale: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(slots=True)
class AnalysisReport:
    input: str
    model: str
    backend: str
    frames: int
    elapsed_s: float
    processing_fps: float
    unique_track_ids: int
    total_detections: int
    latency_p50_ms: float
    latency_p95_ms: float
    latency_p99_ms: float
    detect_p50_ms: float
    detect_p95_ms: float
    detect_p99_ms: float
    per_frame: list[FrameReport] = field(default_factory=list)
    annotated_output: str = ""
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        data = asdict(self)
        return data


def _percentiles(values: list[float]) -> tuple[float, float, float]:
    if not values:
        return 0.0, 0.0, 0.0
    arr = np.asarray(values, dtype=float)
    return (float(np.percentile(arr, 50)), float(np.percentile(arr, 95)),
            float(np.percentile(arr, 99)))


def _track_dict(track) -> dict:
    return {
        "track_id": track.track_id,
        "state": track.state.value,
        "class_name": track.class_name,
        "x": round(track.x, 2),
        "y": round(track.y, 2),
        "w": round(track.w, 2),
        "h": round(track.h, 2),
        "conf": round(track.conf, 4),
        "head": None if not track.has_head else {
            "x": round(track.head_x, 2), "y": round(track.head_y, 2),
            "conf": round(track.head_conf, 4),
        },
        "hits": track.hits,
        "misses": track.misses,
    }


def _detection_dict(det) -> dict:
    return {
        "class_name": det.class_name,
        "x": round(det.x, 2), "y": round(det.y, 2),
        "w": round(det.w, 2), "h": round(det.h, 2),
        "conf": round(det.conf, 4),
        "keypoints": [
            {"name": name, "x": round(x, 2), "y": round(y, 2), "conf": round(conf, 4)}
            for name, x, y, conf in det.keypoints
        ],
    }


class FrameAnnotator:
    """Draw boxes, ids, heads, poses and short trajectories on a BGR frame."""

    def __init__(self, trail_length: int = 45) -> None:
        self.trail_length = trail_length
        self._trails: dict[int, list[tuple[float, float]]] = {}

    def render(self, frame: Frame, result: ProcessResult) -> np.ndarray:
        out = frame.image.copy()
        if out.ndim == 2:
            out = cv2.cvtColor(out, cv2.COLOR_GRAY2BGR)
        target_id = result.target.track_id if result.target and result.target.valid else None

        for det in result.detections:
            cv2.rectangle(out, (int(det.x), int(det.y)),
                          (int(det.x + det.w), int(det.y + det.h)), (150, 90, 40), 1)
            for name, x, y, conf in det.keypoints:
                if conf >= 0.3:
                    cv2.circle(out, (int(x), int(y)), 2, (0, 200, 255), -1)

        live_ids: set[int] = set()
        for track in result.tracks:
            live_ids.add(track.track_id)
            color = (0, 220, 120) if track.state == TrackState.CONFIRMED else (0, 180, 255)
            if track.track_id == target_id:
                color = (255, 220, 0)
            x1, y1, x2, y2 = int(track.x), int(track.y), int(track.x + track.w), int(track.y + track.h)
            cv2.rectangle(out, (x1, y1), (x2, y2), color, 2 if track.track_id == target_id else 1)
            label = f"#{track.track_id} {track.class_name or 'object'} {track.conf:.2f}"
            if track.state == TrackState.LOST:
                label += " LOST"
            cv2.putText(out, label, (x1 + 2, max(12, y1 - 5)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, color, 1, cv2.LINE_AA)
            if track.has_head:
                hx, hy = int(track.head_x), int(track.head_y)
                cv2.drawMarker(out, (hx, hy), (0, 255, 255), cv2.MARKER_CROSS, 12, 2)
                self._trails.setdefault(track.track_id, []).append((track.head_x, track.head_y))
            else:
                cx, cy = track.x + track.w / 2.0, track.y + track.h / 2.0
                self._trails.setdefault(track.track_id, []).append((cx, cy))
            trail = self._trails[track.track_id][-self.trail_length:]
            for a, b in zip(trail, trail[1:]):
                cv2.line(out, (int(a[0]), int(a[1])), (int(b[0]), int(b[1])), color, 1)

        for tid in list(self._trails):
            if tid not in live_ids:
                del self._trails[tid]

        cx, cy = int(frame.width / 2), int(frame.height / 2)
        cv2.drawMarker(out, (cx, cy), (255, 255, 255), cv2.MARKER_CROSS, 18, 1)
        cv2.putText(out, f"frame {frame.seq}  det {len(result.detections)}  tracks {len(result.tracks)}",
                    (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (230, 230, 230), 1, cv2.LINE_AA)
        return out


def _make_pipeline(cfg: AppConfig) -> Pipeline:
    cfg.control.backend = "recording"
    cfg.capture.stale_ms = max(cfg.capture.stale_ms, 60_000)
    return build_pipeline(cfg, enabled_fn=lambda: False)


def _write_json(path: Path, report: AnalysisReport) -> None:
    path.write_text(json.dumps(report.to_dict(), indent=2), encoding="utf-8")


def analyze_path(
    input_path: str | Path,
    cfg: AppConfig,
    output_dir: str | Path,
    *,
    max_frames: int | None = None,
    annotate: bool = True,
) -> AnalysisReport:
    """Run the real pipeline over an image, image directory or video.

    The output directory receives ``report.json`` and, when ``annotate`` is true,
    ``annotated.mp4`` (or ``annotated_000000.jpg`` for a single image).
    """
    source_path = Path(input_path)
    if not source_path.exists():
        raise CaptureUnavailableError(f"input does not exist: {source_path}")
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cfg = cfg.model_copy(deep=True)
    pipeline = _make_pipeline(cfg)
    annotator = FrameAnnotator()
    reports: list[FrameReport] = []
    total_latency: list[float] = []
    detect_latency: list[float] = []
    unique_ids: set[int] = set()
    total_detections = 0
    annotated_path = ""

    if source_path.is_file() and source_path.suffix.lower() in _IMAGE_EXTS:
        image = cv2.imread(str(source_path))
        if image is None:
            raise CaptureUnavailableError(f"cannot read image: {source_path}")
        frame = Frame(t_capture=monotonic_now(), image=image, seq=0, source="image", dt=None)
        try:
            pipeline.open()
            result = pipeline.process_frame(frame)
        finally:
            pipeline.close()
        reports.append(_frame_report(0, frame, result))
        total_latency.append(result.latency_total_ms)
        detect_latency.append(result.latency_detect_ms)
        unique_ids.update(t.track_id for t in result.tracks)
        total_detections += len(result.detections)
        if annotate:
            out = annotator.render(frame, result)
            annotated_path = str(out_dir / "annotated_000000.jpg")
            cv2.imwrite(annotated_path, out)
        elapsed = max(1e-6, sum(total_latency) / 1000.0)
    else:
        source = ReplaySource(str(source_path), loop=False, fps=cfg.capture.target_fps)
        writer = None
        start = time.perf_counter()
        try:
            pipeline.open()
            source.open()
            index = 0
            while max_frames is None or index < max_frames:
                frame = source.read()
                if frame is None:
                    break
                result = pipeline.process_frame(frame)
                reports.append(_frame_report(index, frame, result))
                total_latency.append(result.latency_total_ms)
                detect_latency.append(result.latency_detect_ms)
                unique_ids.update(t.track_id for t in result.tracks)
                total_detections += len(result.detections)
                if annotate:
                    out = annotator.render(frame, result)
                    if writer is None:
                        annotated_path = str(out_dir / "annotated.mp4")
                        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
                        writer = cv2.VideoWriter(annotated_path, fourcc, max(1.0, source.info.fps),
                                                 (frame.width, frame.height))
                        if not writer.isOpened():
                            writer.release()
                            annotated_path = str(out_dir / "annotated.avi")
                            writer = cv2.VideoWriter(annotated_path, cv2.VideoWriter_fourcc(*"MJPG"),
                                                     max(1.0, source.info.fps), (frame.width, frame.height))
                    writer.write(out)
                index += 1
        finally:
            source.close()
            pipeline.close()
            if writer is not None:
                writer.release()
        elapsed = time.perf_counter() - start

    p50, p95, p99 = _percentiles(total_latency)
    d50, d95, d99 = _percentiles(detect_latency)
    report = AnalysisReport(
        input=str(source_path), model=cfg.detection.model_path, backend=cfg.detection.backend,
        frames=len(reports), elapsed_s=round(elapsed, 6),
        processing_fps=round(len(reports) / elapsed, 3) if elapsed > 0 else 0.0,
        unique_track_ids=len(unique_ids), total_detections=total_detections,
        latency_p50_ms=round(p50, 3), latency_p95_ms=round(p95, 3), latency_p99_ms=round(p99, 3),
        detect_p50_ms=round(d50, 3), detect_p95_ms=round(d95, 3), detect_p99_ms=round(d99, 3),
        per_frame=reports, annotated_output=annotated_path,
        notes=["Latency is wall-clock processing time in this container; it is not a Windows/GPU measurement."],
    )
    _write_json(out_dir / "report.json", report)
    return report


def _frame_report(index: int, frame: Frame, result: ProcessResult) -> FrameReport:
    return FrameReport(
        index=index,
        t_capture=round(result.t_capture, 6),
        width=frame.width,
        height=frame.height,
        latency_detect_ms=round(result.latency_detect_ms, 3),
        latency_math_ms=round(result.latency_math_ms, 3),
        latency_total_ms=round(result.latency_total_ms, 3),
        detections=[_detection_dict(d) for d in result.detections],
        tracks=[_track_dict(t) for t in result.tracks],
        target_id=(result.target.track_id if result.target and result.target.valid else None),
        assist_state=result.assist_state.value,
        dropped_stale=result.dropped_stale,
    )
