"""Command-line entry point."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from aimlab.config.loader import ensure_default_config, load_config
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

    r = sub.add_parser("run", help="run one scenario and print its report")
    r.add_argument("scenario")
    r.add_argument("--frames", type=int, default=None)
    r.add_argument("--config", default=None)
    r.set_defaults(func=cmd_run)

    c = sub.add_parser("config-default", help="write the default config")
    c.add_argument("--path", default="config/default.yaml")
    c.set_defaults(func=cmd_config_default)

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
