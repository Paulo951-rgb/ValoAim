from pathlib import Path

from aimlab.benchmark.controllers import compare_controllers
from aimlab.benchmark.runner import run_benchmark
from aimlab.config.schema import AppConfig
from aimlab.meta import collect_meta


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


def test_benchmark_deterministic_fields_match(tmp_path):
    first = run_benchmark(_cfg(), scenarios=["static"], out_dir=tmp_path, max_frames=20)
    second = run_benchmark(_cfg(), scenarios=["static"], out_dir=tmp_path, max_frames=20)
    deterministic = (
        "n_frames", "det_matched", "det_match_rate", "det_mean_iou",
        "activation_fraction", "unique_confirmed_ids", "id_stability",
        "final_assist_state", "final_target_valid",
    )
    a, b = first["results"]["static"], second["results"]["static"]
    for key in deterministic:
        assert a[key] == b[key], key


def test_benchmark_runs_do_not_overwrite(tmp_path):
    first = run_benchmark(_cfg(), scenarios=["static"], out_dir=tmp_path, max_frames=5)
    second = run_benchmark(_cfg(), scenarios=["static"], out_dir=tmp_path, max_frames=5)
    assert first["_json_path"] != second["_json_path"]
    assert Path(first["_json_path"]).exists()
    assert Path(second["_json_path"]).exists()


def test_meta_records_dirty_state_and_packages():
    meta = collect_meta(_cfg())
    assert isinstance(meta["git_dirty"], bool)
    assert "yaml" in meta["packages"]
    assert "numpy" in meta["packages"]
    assert meta["packages"]["aimlab"]
