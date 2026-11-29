"""Scenario evaluation against ground truth (shared by validation and benchmarks).

Runs a scenario through the real pipeline and measures detection match rate / IoU,
track id stability, activation fraction and real latency/FPS. Every number here is
measured from the run, not estimated.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

import numpy as np

from aimlab.capture.synthetic import SyntheticSource
from aimlab.config.schema import AppConfig
from aimlab.contracts import LatencyStats
from aimlab.geometry import iou_matrix
from aimlab.pipeline import build_pipeline
from aimlab.sim.scene import BotTruth
from aimlab.sim.scenarios import Scenario


def match_detections(dets, truth: list[BotTruth], iou_thr: float = 0.3):
    """Return (matched_count, mean_iou, n_truth_considered)."""
    considered = [t for t in truth if t.occlusion < 0.95]
    if not considered:
        return 0, 0.0, 0
    tboxes = np.array([[t.x, t.y, t.x + t.w, t.y + t.h] for t in considered], dtype=float)
    if not dets:
        return 0, 0.0, len(considered)
    dboxes = np.array([d.as_xyxy() for d in dets], dtype=float)
    m = iou_matrix(dboxes, tboxes)  # dets x truth
    matched = 0
    ious: list[float] = []
    used: set[int] = set()
    for ti in range(len(considered)):
        col = m[:, ti]
        if col.size == 0:
            continue
        di = int(col.argmax())
        if col[di] >= iou_thr and di not in used:
            matched += 1
            ious.append(float(col[di]))
            used.add(di)
    return matched, (sum(ious) / len(ious) if ious else 0.0), len(considered)


def _stats_dict(s: LatencyStats | None) -> dict | None:
    return asdict(s) if s is not None else None


@dataclass
class ScenarioReport:
    name: str
    n_frames: int
    wall_time_s: float
    measured_fps: float
    truth_considered: int
    det_matched: int
    det_match_rate: float
    det_mean_iou: float
    activation_fraction: float
    frames_with_target_fraction: float
    unique_confirmed_ids: list[int]
    id_stability: float | None
    n_stale: int
    latency_total_ms: dict | None
    latency_detect_ms: dict | None
    latency_capture_ms: dict | None
    latency_math_ms: dict | None
    final_assist_state: str
    final_target_valid: bool
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def evaluate_scenario(
    cfg: AppConfig,
    scenario: Scenario,
    max_frames: int | None = None,
    player_hold: bool = True,
) -> ScenarioReport:
    pipe = build_pipeline(cfg, player_hold_fn=lambda: player_hold)
    source = SyntheticSource(scenario.scene, fps=scenario.fps, on_frame=scenario.on_frame)
    budget = max_frames if max_frames is not None else scenario.max_frames

    from aimlab.clock import monotonic_now

    source.open()
    n = 0
    truth_total = 0
    det_matched_total = 0
    iou_sum = 0.0
    iou_count = 0
    active_frames = 0
    target_frames = 0
    confirmed_ids: set[int] = set()
    max_truth_count = 0
    last_state = None
    last_target_valid = False
    t0 = monotonic_now()
    try:
        while n < budget:
            frame = source.read()
            if frame is None:
                break
            truth = scenario.scene.ground_truth()
            max_truth_count = max(max_truth_count, len(truth))
            r = pipe.process_frame(frame)
            matched, mean_iou, considered = match_detections(list(r.detections), truth)
            truth_total += considered
            det_matched_total += matched
            if matched > 0:
                iou_sum += mean_iou
                iou_count += 1
            if r.assist_state.value == "active":
                active_frames += 1
            if r.target is not None and r.target.valid:
                target_frames += 1
            for tr in r.tracks:
                if tr.state.value == "confirmed":
                    confirmed_ids.add(tr.track_id)
            last_state = r.assist_state.value
            last_target_valid = bool(r.target and r.target.valid)
            n += 1
    finally:
        source.close()
    elapsed = monotonic_now() - t0

    snap = pipe.snapshot()
    stability: float | None = None
    if max_truth_count <= 1 and confirmed_ids:
        stability = 1.0 / len(confirmed_ids)

    notes: list[str] = []
    if max_truth_count > 1:
        notes.append("multi-target scenario: id_stability not computed")

    return ScenarioReport(
        name=scenario.name,
        n_frames=n,
        wall_time_s=elapsed,
        measured_fps=(n / elapsed if elapsed > 0 else 0.0),
        truth_considered=truth_total,
        det_matched=det_matched_total,
        det_match_rate=(det_matched_total / truth_total if truth_total else 0.0),
        det_mean_iou=(iou_sum / iou_count if iou_count else 0.0),
        activation_fraction=(active_frames / n if n else 0.0),
        frames_with_target_fraction=(target_frames / n if n else 0.0),
        unique_confirmed_ids=sorted(confirmed_ids),
        id_stability=stability,
        n_stale=pipe.metrics.dropped_stale,
        latency_total_ms=_stats_dict(snap.latency_total_ms),
        latency_detect_ms=_stats_dict(snap.latency_detect_ms),
        latency_capture_ms=_stats_dict(snap.latency_capture_ms),
        latency_math_ms=_stats_dict(snap.latency_math_ms),
        final_assist_state=last_state if last_state is not None else "none",
        final_target_valid=last_target_valid,
        notes=notes,
    )
