"""Reproducible benchmark runner.

Runs every scenario through the real pipeline and records, for each result, the
config hash, git SHA, software version, environment and package versions — so a
result can always be tied to the exact software and configuration that produced it.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from aimlab.config.schema import AppConfig
from aimlab.evaluation import evaluate_scenario
from aimlab.meta import collect_meta
from aimlab.sim.scenarios import build_scenario, list_scenarios


def _summary_markdown(meta: dict, results: dict) -> str:
    lines = [
        "# Benchmark report",
        "",
        f"- Timestamp: {meta['timestamp']}",
        f"- Version: {meta['version']} (git {str(meta['git_sha'])[:12]}"
        f"{', dirty' if meta.get('git_dirty') else ''})",
        f"- Config hash: `{meta['config_hash']}`",
        f"- Platform: {meta['environment']['platform']}",
        f"- ONNX providers: {meta['environment']['hardware'].get('onnx_providers')}",
        "",
        "| Scenario | Frames | Measured FPS | Det match | Mean IoU | Activation | ID stability | P50 ms | P95 ms | P99 ms |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for name, r in results.items():
        lat = r.get("latency_total_ms") or {}
        stab = "n/a" if r.get("id_stability") is None else f"{r['id_stability']:.2f}"
        lines.append(
            f"| {name} | {r['n_frames']} | {r['measured_fps']:.1f} | {r['det_match_rate']:.3f} | "
            f"{r['det_mean_iou']:.3f} | {r['activation_fraction']:.3f} | {stab} | "
            f"{lat.get('p50', float('nan')):.3f} | {lat.get('p95', float('nan')):.3f} | "
            f"{lat.get('p99', float('nan')):.3f} |"
        )
    return "\n".join(lines) + "\n"


def run_benchmark(
    cfg: AppConfig,
    scenarios: list[str] | None = None,
    out_dir: str | Path = "benchmarks",
    max_frames: int | None = None,
) -> dict:
    meta = collect_meta(cfg)
    names = scenarios or list_scenarios()
    results: dict[str, dict] = {}
    for name in names:
        scenario = build_scenario(name)
        report = evaluate_scenario(cfg, scenario, max_frames=max_frames)
        results[name] = report.to_dict()

    doc = {"meta": meta, "results": results}
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S") + f"-{time.time_ns() // 1_000_000 % 1000:03d}"
    sha8 = str(meta["git_sha"])[:8] + ("-dirty" if meta.get("git_dirty") else "")
    json_path = out / f"bench-{stamp}-{sha8}.json"
    md_path = out / f"bench-{stamp}-{sha8}.md"
    json_path.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    md_path.write_text(_summary_markdown(meta, results), encoding="utf-8")
    doc["_json_path"] = str(json_path)
    doc["_md_path"] = str(md_path)
    return doc
