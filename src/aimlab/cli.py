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
    }
    print(json.dumps(checks, indent=2))
    if sys.platform != "win32":
        print("warning: live WGC/DXGI capture and read-only activation require Windows 11.")
    if not checks["onnx_providers"]:
        print("warning: onnxruntime is not installed; YOLO backends are unavailable.")
    return 0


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

    r = sub.add_parser("run", help="run one scenario and print its report")
    r.add_argument("scenario")
    r.add_argument("--frames", type=int, default=None)
    r.add_argument("--config", default=None)
    r.set_defaults(func=cmd_run)

    c = sub.add_parser("config-default", help="write the default config")
    c.add_argument("--path", default="config/default.yaml")
    c.set_defaults(func=cmd_config_default)

    cal = sub.add_parser("calibrate", help="fit counts-per-degree from measured rotations")
    cal.add_argument("--pairs", required=True, help="comma list of counts:degrees measurements")
    cal.add_argument("--config", help="optional config file to update (a backup is created)")
    cal.set_defaults(func=cmd_calibrate)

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
