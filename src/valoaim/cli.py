"""Command-line interface for ValoAim (headless use, diagnostics, benchmarks)."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
import sys
import time
from pathlib import Path

import cv2

from valoaim import __version__
from valoaim.app.controller import ApplicationController
from valoaim.capture.video import VideoSource
from valoaim.contracts import HeadMethod, Point
from valoaim.detection.factory import build_engine, export_onnx
from valoaim.detection.model_registry import discover_models
from valoaim.game.client import GameClient
from valoaim.game.simulator import SimulatorServer
from valoaim.head.estimator import HeadEstimator
from valoaim.metrics.collector import MetricsCollector
from valoaim.settings import Settings, SettingsStore
from valoaim.system import describe_hardware, model_search_dirs
from valoaim.targeting.evaluator import TargetConfig, TargetEvaluator
from valoaim.tracking.tracker import TargetTracker, TrackingConfig


def _print_json(payload: object) -> None:
    print(json.dumps(payload, indent=2, default=str))


def _settings(args: argparse.Namespace) -> Settings:
    base = SettingsStore().load()
    overrides: dict[str, object] = {}
    if getattr(args, "model", None):
        overrides["model_path"] = args.model
    if getattr(args, "input_size", None):
        overrides["input_size"] = args.input_size
    if getattr(args, "conf", None) is not None:
        overrides["confidence_threshold"] = args.conf
    if getattr(args, "source", None):
        overrides["capture_source"] = args.source
    if getattr(args, "video", None):
        overrides["video_path"] = args.video
    if getattr(args, "endpoint", None):
        overrides["game_endpoint"] = args.endpoint
    if getattr(args, "token", None):
        overrides["game_token"] = args.token
    payload = base.to_dict()
    payload.pop("settings_version", None)
    payload.update(overrides)
    return Settings.from_dict(payload)


def cmd_check(args: argparse.Namespace) -> int:
    settings = _settings(args)
    print(f"ValoAim {__version__}")
    print("\nHardware / runtime")
    _print_json(describe_hardware())
    print("\nModel candidates")
    candidates = discover_models(model_search_dirs(settings.model_path or None))
    if not candidates:
        print("  none. Put best.onnx or best.pt in models/.")
    for candidate in candidates:
        print(f"  {candidate.kind:12s} {candidate.path}")
    print("\nSelf-checks")
    controller = ApplicationController(settings, allow_synthetic_fallback=True)
    for item in controller.component_report():
        mark = "OK  " if item["ok"] else "FAIL"
        print(f"  [{mark}] {item['name']}: {item['detail']}")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    settings = _settings(args)
    controller = ApplicationController(
        settings, scenario=args.scenario, allow_synthetic_fallback=True,
    )
    if not controller.start():
        print(f"cannot start: {controller.last_error}", file=sys.stderr)
        return 1
    started = time.perf_counter()
    last = 0.0
    try:
        while controller.running and time.perf_counter() - started < args.seconds:
            time.sleep(0.1)
            if args.frames is not None and (
                controller.frames_processed >= args.frames or controller.capture_finished
            ):
                break
            now = time.perf_counter()
            if now - last >= 0.5:
                last = now
                snap = controller.latest_snapshot
                if snap is not None:
                    p50 = f"{snap.latency_total_ms.p50:.1f} ms" if snap.latency_total_ms else "—"
                    print(
                        f"\r{snap.detect_fps:5.1f} fps · det {snap.n_detections} · tracks {snap.n_tracks} · {p50}",
                        end="",
                        flush=True,
                    )
    except KeyboardInterrupt:
        pass
    finally:
        controller.stop()
    snap = controller.snapshot()
    print("\n\nSession summary")
    _print_json(snap.session.to_dict())
    if args.export:
        print(f"stats written to {controller.export_stats(args.export)}")
    return 0 if not controller.errors else 2


def cmd_export_model(args: argparse.Namespace) -> int:
    target = export_onnx(args.checkpoint, args.output, args.input_size)
    print(f"exported {target}")
    return 0


def cmd_serve_sim(args: argparse.Namespace) -> int:
    server = SimulatorServer(port=args.port, token=args.token).start()
    print(f"valoaim.game.v2 simulator listening on {server.url}")
    if args.token:
        print("bearer token required (value not printed)")
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.stop()
    return 0


def _annotate(image, tracks, target, crosshair, show_debug=True):
    out = image.copy()
    for track in tracks:
        x, y, w, h = int(track.bbox.x), int(track.bbox.y), int(track.bbox.w), int(track.bbox.h)
        cv2.rectangle(out, (x, y), (x + w, y + h), (80, 220, 120), 2)
        if show_debug:
            cv2.putText(out, f"{track.class_name} {track.confidence:.2f} #{track.track_id}",
                        (x, max(12, y - 5)), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (80, 220, 120), 1, cv2.LINE_AA)
        if track.head is not None:
            cv2.circle(out, (int(track.head.x), int(track.head.y)), 4, (255, 255, 255), -1)
    if target is not None and target.head is not None:
        head = (int(target.head.x), int(target.head.y))
        cv2.line(out, (int(crosshair.x), int(crosshair.y)), head, (120, 240, 200), 1)
        cv2.circle(out, head, 7, (120, 240, 200), 2)
    cv2.drawMarker(out, (int(crosshair.x), int(crosshair.y)), (230, 230, 230), cv2.MARKER_CROSS, 16, 1)
    return out


def cmd_analyze(args: argparse.Namespace) -> int:
    settings = _settings(args)
    engine = build_engine(settings, model_path=args.model, allow_synthetic_fallback=False)
    info = engine.load()
    source = VideoSource(args.input, loop=False)
    tracker = TargetTracker(TrackingConfig())
    head = HeadEstimator()
    evaluator = TargetEvaluator(TargetConfig(activation_radius_px=400.0))
    metrics = MetricsCollector()
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    source.open()
    report: list[dict] = []
    annotated_frames = []
    frame_count = 0
    try:
        while args.max_frames is None or frame_count < args.max_frames:
            frame = source.read()
            if frame is None:
                break
            t0 = time.perf_counter()
            detections = engine.detect(frame)
            t1 = time.perf_counter()
            tracks = tracker.step(detections, frame.t_capture, frame.size)
            for track in tracks:
                head.update(track, frame.size)
            t2 = time.perf_counter()
            crosshair = (frame.width / 2.0, frame.height / 2.0)
            target = evaluator.evaluate(tracks, Point(*crosshair), frame.t_capture)
            total = (t2 - frame.t_capture) * 1000.0
            metrics.record_frame(
                t_capture=frame.t_capture,
                detect_ms=(t1 - t0) * 1000.0,
                track_ms=(t2 - t1) * 1000.0,
                total_ms=total,
                n_detections=len(detections),
                n_tracks=len(tracks),
            )
            annotated = _annotate(frame.image, tracks, target, Point(*crosshair))
            annotated_frames.append(annotated)
            report.append({
                "frame": frame.frame_id,
                "detections": [
                    {"class": d.class_name, "conf": d.confidence, "bbox": [d.bbox.x, d.bbox.y, d.bbox.w, d.bbox.h]}
                    for d in detections
                ],
                "tracks": [
                    {
                        "id": t.track_id, "class": t.class_name, "conf": t.confidence,
                        "bbox": [t.bbox.x, t.bbox.y, t.bbox.w, t.bbox.h],
                        "head": None if t.head is None else [t.head.x, t.head.y, t.head.confidence, t.head.method.value],
                    }
                    for t in tracks
                ],
                "target": None if target is None or not target.valid else {
                    "track_id": target.track_id, "class": target.class_name,
                    "distance_px": target.distance_px,
                },
                "detect_ms": (t1 - t0) * 1000.0,
                "total_ms": total,
            })
            frame_count += 1
    finally:
        source.close()
        engine.close()
    if annotated_frames:
        height, width = annotated_frames[0].shape[:2]
        writer = cv2.VideoWriter(str(out_dir / "annotated.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 30.0, (width, height))
        for image in annotated_frames:
            writer.write(image)
        writer.release()
        cv2.imwrite(str(out_dir / "annotated_first.jpg"), annotated_frames[0])
    payload = {
        "model": asdict(info),
        "frames": frame_count,
        "metrics": metrics.export_json(out_dir / "metrics.json").read_text(),
        "frames_detail": report,
    }
    (out_dir / "report.json").write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    print(f"analyzed {frame_count} frames with {info.backend} on {info.device}")
    print(f"report: {out_dir / 'report.json'}")
    print(f"annotated: {out_dir / 'annotated.mp4'}")
    return 0


def cmd_benchmark(args: argparse.Namespace) -> int:
    settings = _settings(args)
    engine = build_engine(settings, model_path=args.model, allow_synthetic_fallback=False)
    info = engine.load()
    source = VideoSource(args.input, loop=False)
    source.open()
    latencies: list[float] = []
    detections_total = 0
    frames = 0
    started = time.perf_counter()
    try:
        while args.max_frames is None or frames < args.max_frames:
            frame = source.read()
            if frame is None:
                break
            t0 = time.perf_counter()
            detections = engine.detect(frame)
            latencies.append((time.perf_counter() - t0) * 1000.0)
            detections_total += len(detections)
            frames += 1
    finally:
        source.close()
        engine.close()
    elapsed = time.perf_counter() - started
    if not latencies:
        print("no frames", file=sys.stderr)
        return 1
    import numpy as np
    arr = np.array(latencies)
    payload = {
        "model": asdict(info),
        "frames": frames,
        "elapsed_s": elapsed,
        "fps": frames / elapsed if elapsed > 0 else 0.0,
        "inference_ms": {
            "mean": float(arr.mean()), "p50": float(np.percentile(arr, 50)),
            "p95": float(np.percentile(arr, 95)), "p99": float(np.percentile(arr, 99)),
            "min": float(arr.min()), "max": float(arr.max()),
        },
        "detections_total": detections_total,
        "detections_per_frame": detections_total / frames,
    }
    out = Path(args.out) if args.out else Path("benchmarks") / f"valoaim-{int(time.time())}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    print(json.dumps(payload, indent=2, default=str))
    print(f"written to {out}")
    return 0


def cmd_gui(_args: argparse.Namespace) -> int:
    from valoaim.gui.app import main as gui_main

    return gui_main()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="valoaim", description="ValoAim native aim lab")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    check = sub.add_parser("check", help="print hardware, model candidates and self-checks")
    check.add_argument("--model")
    check.add_argument("--endpoint")
    check.add_argument("--token")
    check.set_defaults(func=cmd_check)

    run = sub.add_parser("run", help="run the pipeline headlessly")
    run.add_argument("--seconds", type=float, default=5.0)
    run.add_argument("--frames", type=int)
    run.add_argument("--scenario", default="demo")
    run.add_argument("--source")
    run.add_argument("--video")
    run.add_argument("--model")
    run.add_argument("--input-size", type=int)
    run.add_argument("--conf", type=float)
    run.add_argument("--endpoint")
    run.add_argument("--token")
    run.add_argument("--export")
    run.set_defaults(func=cmd_run)

    analyze = sub.add_parser("analyze", help="detect/track on an image or video and write a report")
    analyze.add_argument("--input", required=True)
    analyze.add_argument("--model", required=True)
    analyze.add_argument("--input-size", type=int, default=640)
    analyze.add_argument("--conf", type=float, default=0.5)
    analyze.add_argument("--max-frames", type=int)
    analyze.add_argument("--out", default="artifacts/analysis")
    analyze.set_defaults(func=cmd_analyze)

    bench = sub.add_parser("benchmark", help="measure inference latency on a real input")
    bench.add_argument("--input", required=True)
    bench.add_argument("--model", required=True)
    bench.add_argument("--input-size", type=int, default=640)
    bench.add_argument("--conf", type=float, default=0.5)
    bench.add_argument("--max-frames", type=int)
    bench.add_argument("--out")
    bench.set_defaults(func=cmd_benchmark)

    export = sub.add_parser("export-model", help="export a .pt checkpoint to ONNX")
    export.add_argument("checkpoint")
    export.add_argument("--output")
    export.add_argument("--input-size", type=int, default=640)
    export.set_defaults(func=cmd_export_model)

    sim = sub.add_parser("serve-sim", help="run the valoaim.game.v2 simulator")
    sim.add_argument("--port", type=int, default=7777)
    sim.add_argument("--token", default="")
    sim.set_defaults(func=cmd_serve_sim)

    gui = sub.add_parser("gui", help="open the desktop interface")
    gui.set_defaults(func=cmd_gui)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
