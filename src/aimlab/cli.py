"""Command-line entry point."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from aimlab.config.loader import ensure_default_config, load_config, save_config
from aimlab.config.schema import AppConfig
from aimlab.logging.setup import configure_logging
from aimlab.meta import collect_meta
from aimlab.system import describe_hardware


def _load_or_default(path: str | None) -> AppConfig:
    if path and Path(path).exists():
        return load_config(path)
    return AppConfig()


def cmd_validate(args) -> int:
    from aimlab.validation.runner import run_validation, write_report

    report = run_validation()
    md = args.out or "docs/validation-report.md"
    js = args.json or "docs/validation-report.json"
    write_report(report, md, js)
    print(f"Validation: {report.passed}/{report.total} passed, {report.failed} failed")
    print(f"  report: {md}")
    print(f"  json:   {js}")
    return 0 if report.failed == 0 else 1


def cmd_benchmark(args) -> int:
    from aimlab.benchmark.runner import run_benchmark

    cfg = _load_or_default(args.config)
    configure_logging(cfg.logging.level, cfg.logging.file)
    scenarios = None if args.scenarios in (None, "all") else [s.strip() for s in args.scenarios.split(",")]
    doc = run_benchmark(cfg, scenarios=scenarios, out_dir=args.out or "benchmarks")
    print(f"Benchmark written to {doc['_json_path']}")
    print(f"  summary: {doc['_md_path']}")
    for name, r in doc["results"].items():
        lat = r.get("latency_total_ms") or {}
        print(f"  {name:18s} frames={r['n_frames']:5d} fps={r['measured_fps']:7.1f} "
              f"match={r['det_match_rate']:.3f} p50={lat.get('p50', float('nan')):.2f}ms")
    return 0


def cmd_scenarios(args) -> int:
    from aimlab.sim.scenarios import build_scenario, list_scenarios

    for name in list_scenarios():
        print(f"{name:20s} {build_scenario(name).description}")
    return 0


def cmd_hardware(args) -> int:
    print(json.dumps(describe_hardware(), indent=2))
    return 0


def cmd_serve_harness(args) -> int:
    import threading

    from aimlab.harness.aim_server import make_server

    server, _state = make_server(args.host, args.port)
    url = f"http://{args.host}:{server.server_port}"
    print(f"AimLab local harness listening on {url}")
    print("Set control.backend=http_json and control.endpoint=<url>/aim; Ctrl+C stops.")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        thread.join()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()
    return 0


def cmd_serve_unreal_sim(args) -> int:
    import threading

    from aimlab.harness.unreal_sim import make_unreal_server

    server, _state = make_unreal_server(args.host, args.port, token=args.token)
    url = f"http://{args.host}:{server.server_port}"
    print(f"AimLab Unreal bridge simulator listening on {url}")
    print("Set unreal.endpoint to this URL; this is a simulator, not the game.")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        thread.join()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()
    return 0


def cmd_e2e_unreal(args) -> int:
    import math
    import threading

    from aimlab.config.schema import AppConfig
    from aimlab.harness.unreal_sim import make_unreal_server
    from aimlab.pipeline import build_pipeline
    from aimlab.unreal.source import UnrealFrameSource

    server, state = make_unreal_server("127.0.0.1", 0, token=args.token)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}"
    cfg = AppConfig()
    cfg.capture.source = "unreal"
    cfg.capture.stale_ms = 1000.0
    cfg.detection.backend = "unreal_native"
    cfg.control.backend = "unreal"
    cfg.target.require_enemy = True
    cfg.math.counts_per_degree = 0.0
    cfg.math.fov_h_deg = 103.0
    cfg.unreal.endpoint = url
    cfg.unreal.auth_token = args.token
    source = UnrealFrameSource(cfg.unreal, fps=120.0)
    pipe = build_pipeline(cfg, player_hold_fn=lambda: True)
    initial = final = None
    frames = commands = applied = 0
    try:
        pipe.open()
        source.open()
        for i in range(args.frames):
            frame = source.read()
            if frame is None:
                break
            result = pipe.process_frame(frame)
            frames += 1
            if i == 0:
                target = state.actors[0]
                head_y = target.y - target.h / 2 + target.head_offset * target.h
                initial = math.hypot(target.x - state.width / 2, head_y - state.height / 2)
            if result.command is not None:
                commands += 1
                applied += int(result.command.applied)
            target = state.actors[0]
            head_y = target.y - target.h / 2 + target.head_offset * target.h
            final = math.hypot(target.x - state.width / 2, head_y - state.height / 2)
    finally:
        source.close()
        pipe.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
    report = {
        "frames": frames,
        "commands": commands,
        "applied": applied,
        "initial_screen_error_px": initial,
        "final_screen_error_px": final,
        "converged": initial is not None and final is not None and final < initial,
        "state": state.snapshot(),
        "note": "Unreal protocol simulator, not the game; it proves the command path only",
    }
    print(json.dumps(report, indent=2, default=str))
    return 0 if commands > 0 and applied > 0 and final is not None and initial is not None and final < initial else 1


def cmd_e2e(args) -> int:
    import threading

    from aimlab.capture.synthetic import SyntheticSource
    from aimlab.harness.aim_server import make_server
    from aimlab.pipeline import build_pipeline
    from aimlab.sim.scenarios import build_scenario

    server, state = make_server("127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}/aim"
    cfg = AppConfig()
    cfg.capture.stale_ms = 1000.0
    cfg.math.counts_per_degree = 30.0
    cfg.control.backend = "http_json"
    cfg.control.endpoint = url
    cfg.control.http_timeout_ms = 500.0
    scenario = build_scenario(args.scenario)
    source = SyntheticSource(scenario.scene, fps=120, on_frame=scenario.on_frame,
                             max_frames=args.frames)
    pipe = build_pipeline(cfg, player_hold_fn=lambda: True)
    start = state.snapshot()
    frames = commands = applied = 0
    try:
        pipe.open()
        source.open()
        while frames < args.frames:
            frame = source.read()
            if frame is None:
                break
            result = pipe.process_frame(frame)
            frames += 1
            if result.command is not None:
                commands += 1
                applied += int(result.command.applied)
    finally:
        source.close()
        pipe.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
    end = state.snapshot()
    moved = (end["x"], end["y"]) != (start["x"], start["y"])
    report = {
        "scenario": scenario.name,
        "frames": frames,
        "commands": commands,
        "applied": applied,
        "start": start,
        "end": end,
        "moved": moved,
        "note": "local HTTP transport harness, not the game",
    }
    print(json.dumps(report, indent=2))
    return 0 if commands > 0 and applied > 0 and moved else 1


def cmd_doctor(args) -> int:
    import importlib.util
    import sys

    hw = describe_hardware()
    checks = {
        "platform": sys.platform,
        "python": sys.version.split()[0],
        "cpu_count": hw["cpu_count"],
        "ram_total_mb": hw["ram_total_mb"],
        "onnx_providers": hw["onnx_providers"],
        "windows_capture": importlib.util.find_spec("windows_capture") is not None,
        "dxcam": importlib.util.find_spec("dxcam") is not None,
        "pynvml": importlib.util.find_spec("pynvml") is not None,
        "PySide6": importlib.util.find_spec("PySide6") is not None,
        "unreal_client": importlib.util.find_spec("aimlab.unreal.client") is not None,
    }
    print(json.dumps(checks, indent=2))
    if sys.platform != "win32":
        print("warning: live WGC/DXGI capture and read-only activation require Windows 11.")
    if not checks["onnx_providers"]:
        print("warning: onnxruntime is not installed; YOLO backends are unavailable.")
    print("Unreal bridge: run `python -m aimlab.cli serve-unreal-sim` to test the protocol; "
          "the real game must implement docs/13-unreal-integration.md.")
    return 0


def cmd_analyze(args) -> int:
    from aimlab.analysis import analyze_path

    cfg = _load_or_default(args.config)
    if args.model:
        cfg.detection.backend = "yolo_onnx"
        cfg.detection.model_path = str(Path(args.model).expanduser().resolve())
    if args.pose:
        cfg.detection.backend = "yolo_pose_onnx"
        cfg.detection.model_path = str(Path(args.pose).expanduser().resolve())
    if args.family:
        cfg.detection.model_family = args.family
    if args.class_names:
        cfg.detection.class_names = [x.strip() for x in args.class_names.split(",") if x.strip()]
    if args.class_ids:
        cfg.detection.class_ids = [int(x) for x in args.class_ids.split(",") if x.strip()]
    if args.class_names_file:
        cfg.detection.class_names_file = args.class_names_file
    if args.conf is not None:
        cfg.detection.conf_threshold = float(args.conf)
    if args.input_size:
        cfg.detection.input_size = int(args.input_size)
    if args.provider:
        cfg.detection.provider = args.provider
    if args.intra_op_threads is not None:
        cfg.performance.intra_op_threads = int(args.intra_op_threads)
    if args.inter_op_threads is not None:
        cfg.performance.inter_op_threads = int(args.inter_op_threads)
    out = args.out or str(Path("artifacts") / f"analyze-{Path(args.input).stem}")
    report = analyze_path(args.input, cfg, out, max_frames=args.max_frames,
                          annotate=not args.no_annotate)
    print(json.dumps({
        "input": report.input,
        "model": report.model,
        "backend": report.backend,
        "frames": report.frames,
        "processing_fps": report.processing_fps,
        "unique_track_ids": report.unique_track_ids,
        "total_detections": report.total_detections,
        "latency_p50_ms": report.latency_p50_ms,
        "latency_p95_ms": report.latency_p95_ms,
        "latency_p99_ms": report.latency_p99_ms,
        "detect_p50_ms": report.detect_p50_ms,
        "detect_p95_ms": report.detect_p95_ms,
        "detect_p99_ms": report.detect_p99_ms,
        "report": str(Path(out) / "report.json"),
        "annotated_output": report.annotated_output,
    }, indent=2))
    return 0


def cmd_model_info(args) -> int:
    from aimlab.models import inspect_onnx_model

    info = inspect_onnx_model(args.model)
    print(json.dumps(info.to_dict(), indent=2))
    return 0 if info.valid else 1


def cmd_run(args) -> int:
    from aimlab.evaluation import evaluate_scenario
    from aimlab.sim.scenarios import build_scenario

    cfg = _load_or_default(args.config)
    configure_logging(cfg.logging.level, cfg.logging.file)
    rep = evaluate_scenario(cfg, build_scenario(args.scenario), max_frames=args.frames)
    print(json.dumps(rep.to_dict(), indent=2))
    return 0


def cmd_config_default(args) -> int:
    cfg = ensure_default_config(args.path)
    print(f"Default config at {args.path} (hash {collect_meta(cfg)['config_hash']})")
    return 0


def cmd_calibrate(args) -> int:
    from aimlab.calibration import fit_counts_per_degree, parse_pairs

    result = fit_counts_per_degree(parse_pairs(args.pairs))
    print(json.dumps({
        "counts_per_degree": result.counts_per_degree,
        "intercept_counts": result.intercept_counts,
        "r2": result.r2,
        "rmse_counts": result.rmse_counts,
        "n_samples": result.n_samples,
    }, indent=2))
    if args.config:
        path = Path(args.config)
        cfg = load_config(path) if path.exists() else ensure_default_config(path)
        cfg.math.counts_per_degree = result.counts_per_degree
        backup = save_config(cfg, path, backup=True)
        print(f"updated {path} (backup: {backup})")
    return 0


def cmd_dataset(args) -> int:
    from aimlab.dataset import export_yolo, load_annotations, validate_annotations

    if args.action == "validate":
        report = validate_annotations(load_annotations(args.annotations), args.images)
        print(json.dumps(report, indent=2))
        return 0 if report["ok"] else 1
    manifest = export_yolo(
        args.annotations, args.images, args.out,
        train=args.train, val=args.val, test=args.test, seed=args.seed,
    )
    print(json.dumps(manifest, indent=2))
    return 0


def cmd_profile(args) -> int:
    from aimlab.optimization import PROFILES, apply_profile

    cfg = _load_or_default(args.config)
    if args.name == "custom":
        cfg.performance.profile = "custom"
    else:
        cfg = apply_profile(cfg, args.name)
    backup = None
    if args.config:
        backup = save_config(cfg, args.config, backup=True)
    print(json.dumps({
        "profile": cfg.performance.profile,
        "analysis_fps": cfg.performance.analysis_fps,
        "input_size": cfg.detection.input_size,
        "intra_op_threads": cfg.performance.intra_op_threads,
        "inter_op_threads": cfg.performance.inter_op_threads,
        "graph_optimization": cfg.performance.graph_optimization,
        "camera_motion": cfg.tracking.camera_motion,
        "stale_ms": cfg.capture.stale_ms,
        "config": args.config or None,
        "backup": str(backup) if backup else None,
        "available": sorted(PROFILES),
    }, indent=2))
    return 0


def cmd_controllers(args) -> int:
    from aimlab.benchmark.controllers import compare_controllers, write_markdown

    rows = compare_controllers()
    out = args.out or "docs/controller-comparison.md"
    write_markdown(rows, out)
    for r in rows:
        st = "n/a" if r["settle_time_ms"] is None else f"{r['settle_time_ms']:.0f}ms"
        print(f"  {r['controller']:14s} settle={st:8s} overshoot={r['overshoot_px']:.2f}px "
              f"final={r['final_error_px']:.3f}px converged={r['converged']}")
    print(f"written: {out}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="aimlab", description="AimLab research harness")
    sub = p.add_subparsers(dest="command", required=True)

    v = sub.add_parser("validate", help="run automatic module validation")
    v.add_argument("--out", help="markdown report path")
    v.add_argument("--json", help="json report path")
    v.set_defaults(func=cmd_validate)

    b = sub.add_parser("benchmark", help="run reproducible benchmarks")
    b.add_argument("--config", help="config yaml path")
    b.add_argument("--scenarios", help="comma list or 'all'")
    b.add_argument("--out", help="output directory")
    b.set_defaults(func=cmd_benchmark)

    s = sub.add_parser("scenarios", help="list validation scenarios")
    s.set_defaults(func=cmd_scenarios)

    h = sub.add_parser("hardware", help="print detected hardware/runtime")
    h.set_defaults(func=cmd_hardware)

    d = sub.add_parser("doctor", help="check Windows capture/ONNX/Qt prerequisites")
    d.set_defaults(func=cmd_doctor)

    sh = sub.add_parser("serve-harness", help="run the local HTTP aim-command harness")
    sh.add_argument("--host", default="127.0.0.1")
    sh.add_argument("--port", type=int, default=8765)
    sh.set_defaults(func=cmd_serve_harness)

    e = sub.add_parser("e2e", help="run pipeline -> HTTP sink -> local harness")
    e.add_argument("scenario", nargs="?", default="static")
    e.add_argument("--frames", type=int, default=120)
    e.set_defaults(func=cmd_e2e)

    us = sub.add_parser("serve-unreal-sim", help="run the documented Unreal protocol simulator")
    us.add_argument("--host", default="127.0.0.1")
    us.add_argument("--port", type=int, default=7777)
    us.add_argument("--token", default="")
    us.set_defaults(func=cmd_serve_unreal_sim)

    ue = sub.add_parser("e2e-unreal", help="run pipeline -> Unreal bridge -> simulator")
    ue.add_argument("--frames", type=int, default=80)
    ue.add_argument("--token", default="")
    ue.set_defaults(func=cmd_e2e_unreal)

    r = sub.add_parser("run", help="run one scenario and print its report")
    r.add_argument("scenario")
    r.add_argument("--frames", type=int, default=None)
    r.add_argument("--config", default=None)
    r.set_defaults(func=cmd_run)

    a = sub.add_parser("analyze", help="analyze a local image, image directory or video")
    a.add_argument("--input", required=True, help="image, image directory or video")
    a.add_argument("--model", help="YOLO ONNX model path")
    a.add_argument("--pose", help="YOLO pose ONNX model path (keypoints)")
    a.add_argument("--family", choices=["auto", "yolov8", "yolov5", "yolov2"], default=None)
    a.add_argument("--class-names", help="comma-separated class names")
    a.add_argument("--class-ids", help="comma-separated class ids to keep")
    a.add_argument("--class-names-file", help=".names/.txt/.json class-name sidecar")
    a.add_argument("--conf", type=float, default=None)
    a.add_argument("--input-size", type=int, default=None)
    a.add_argument("--provider", help="auto, cpu, cuda, tensorrt, dml/directml, openvino")
    a.add_argument("--intra-op-threads", type=int, default=None)
    a.add_argument("--inter-op-threads", type=int, default=None)
    a.add_argument("--max-frames", type=int, default=None)
    a.add_argument("--out", help="output directory")
    a.add_argument("--config", help="config yaml path")
    a.add_argument("--no-annotate", action="store_true")
    a.set_defaults(func=cmd_analyze)

    mi = sub.add_parser("model-info", help="inspect an ONNX model without inference")
    mi.add_argument("model")
    mi.set_defaults(func=cmd_model_info)

    c = sub.add_parser("config-default", help="write the default config")
    c.add_argument("--path", default="config/default.yaml")
    c.set_defaults(func=cmd_config_default)

    cal = sub.add_parser("calibrate", help="fit counts-per-degree from measured rotations")
    cal.add_argument("--pairs", required=True, help="comma list of counts:degrees measurements")
    cal.add_argument("--config", help="optional config file to update (a backup is created)")
    cal.set_defaults(func=cmd_calibrate)

    ds = sub.add_parser("dataset", help="validate annotations or export a deterministic YOLO dataset")
    ds.add_argument("action", choices=["validate", "export"])
    ds.add_argument("--annotations", required=True, help="annotation JSON")
    ds.add_argument("--images", required=True, help="root directory containing the images")
    ds.add_argument("--out", default="dataset", help="export directory (export only)")
    ds.add_argument("--train", type=float, default=0.7)
    ds.add_argument("--val", type=float, default=0.15)
    ds.add_argument("--test", type=float, default=0.15)
    ds.add_argument("--seed", type=int, default=0)
    ds.set_defaults(func=cmd_dataset)

    pr = sub.add_parser("profile", help="apply an explicit performance profile")
    pr.add_argument("name", choices=["custom", "balanced", "performance", "eco"])
    pr.add_argument("--config", help="config file to update (a backup is created)")
    pr.set_defaults(func=cmd_profile)

    ctl = sub.add_parser("controllers", help="compare aim controllers (simulated)")
    ctl.add_argument("--out", help="markdown output path")
    ctl.set_defaults(func=cmd_controllers)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    configure_logging()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
