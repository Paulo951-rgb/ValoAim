from pathlib import Path

from aimlab.benchmark.controllers import compare_controllers
from aimlab.benchmark.runner import run_benchmark
from aimlab.config.schema import AppConfig


def _cfg():
    cfg = AppConfig()
    cfg.capture.stale_ms = 1000.0
    cfg.math.counts_per_degree = 30.0
    return cfg


def test_benchmark_writes_reproducible_files(tmp_path):
    doc = run_benchmark(_cfg(), scenarios=["static"], out_dir=tmp_path, max_frames=20)
    assert Path(doc["_json_path"]).exists()
    assert Path(doc["_md_path"]).exists()
    assert doc["meta"]["config_hash"]
    assert doc["meta"]["git_sha"]
    assert doc["results"]["static"]["n_frames"] == 20


def test_controller_comparison_converges():
    rows = compare_controllers()
    assert len(rows) == 4
    for r in rows:
        assert r["converged"] is True
        assert r["final_error_px"] < 1.0
