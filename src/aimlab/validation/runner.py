"""Automatic per-module validation with expected values, tolerances and a report.

Each check runs real code and compares a measured value to an expected value within
a stated tolerance. The report is emitted as JSON and Markdown and embeds the git
SHA, version and config hash so results are reproducible.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

from aimlab.calibration import CalibrationSample, fit_counts_per_degree
from aimlab.clock import monotonic_now
from aimlab.control.activation import KeyboardActivation
from aimlab.config.schema import AppConfig
from aimlab.contracts import Detection, Frame, Track, TrackState
from aimlab.detection.color_blob import ColorBlobDetector
from aimlab.detection.labels import resolve_class_names
from aimlab.evaluation import evaluate_scenario
from aimlab.head.estimator import HeadEstimator, HeadParams, anatomical_head
from aimlab.math.aim_engine import AimEngine, AimParams
from aimlab.math.analysis import simulate_step_response
from aimlab.math.controllers import ControllerParams, PController
from aimlab.meta import collect_meta
from aimlab.sim.scene import Bot, SyntheticScene
from aimlab.sim.scenarios import build_scenario
from aimlab.target.selector import TargetParams, TargetSelector
from aimlab.tracking.bytetrack import ByteTracker, TrackingParams


@dataclass
class CheckResult:
    module: str
    name: str
    expected: str
    tolerance: str
    measured: str
    passed: bool
    detail: str = ""


@dataclass
class ValidationReport:
    meta: dict
    checks: list[CheckResult] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.checks)

    @property
    def passed(self) -> int:
        return sum(1 for c in self.checks if c.passed)

    @property
    def failed(self) -> int:
        return self.total - self.passed

    def to_dict(self) -> dict:
        return {"meta": self.meta, "summary": {"total": self.total, "passed": self.passed,
                                               "failed": self.failed}, "checks": [asdict(c) for c in self.checks]}

    def to_markdown(self) -> str:
        m = self.meta
        lines = [
            "# Validation report",
            "",
            f"- Timestamp: {m.get('timestamp')}",
            f"- Version: {m.get('version')}  (git {str(m.get('git_sha'))[:12]})",
            f"- Config hash: {m.get('config_hash')}",
            f"- Platform: {m.get('environment', {}).get('platform')}",
            "",
            f"**Summary: {self.passed}/{self.total} passed, {self.failed} failed.**",
            "",
            "| Module | Check | Expected | Tolerance | Measured | Result |",
            "|---|---|---|---|---|---|",
        ]
        for c in self.checks:
            status = "PASS" if c.passed else "**FAIL**"
            lines.append(f"| {c.module} | {c.name} | {c.expected} | {c.tolerance} | {c.measured} | {status} |")
        return "\n".join(lines) + "\n"


def _cfg() -> AppConfig:
    cfg = AppConfig()
    cfg.capture.stale_ms = 1000.0
    cfg.math.counts_per_degree = 30.0
    return cfg


def _det(cx, cy, conf=0.9, w=40.0, h=80.0, t=0.0):
    return Detection(x=cx - w / 2, y=cy - h / 2, w=w, h=h, conf=conf, temp_id=0, t_capture=t)


def _mk_track(tid, hx, hy, conf=0.9, hits=5):
    return Track(track_id=tid, x=hx - 20, y=hy - 40, w=40, h=80, conf=0.9,
                 state=TrackState.CONFIRMED, t_capture=0.0, age=hits, hits=hits,
                 misses=0, head_x=hx, head_y=hy, head_conf=conf)


# ---------------------------------------------------------------- math checks
def _math_checks() -> list[CheckResult]:
    out: list[CheckResult] = []
    c = PController(ControllerParams(kp=0.5, deadzone_px=0.0, max_step_px=1e9, max_speed_px_s=1e12))
    sx, _ = c.step(100.0, 0.0, 0.01)
    out.append(CheckResult("math", "p_gain", "50.0", "1e-6", f"{sx:.6f}", abs(sx - 50.0) < 1e-6))

    c2 = PController(ControllerParams(kp=1.0, deadzone_px=2.0, max_step_px=1e9, max_speed_px_s=1e12))
    sx2, _ = c2.step(1.0, 1.0, 0.01)
    out.append(CheckResult("math", "deadzone", "0.0", "0", f"{sx2:.6f}", sx2 == 0.0))

    m = simulate_step_response(PController(ControllerParams(kp=0.5, deadzone_px=0.0, max_step_px=1e9,
                                                            max_speed_px_s=1e12)),
                               initial_error_px=100.0, dt=0.01, max_ticks=400)
    out.append(CheckResult("math", "p_convergence", "converged, final<1px", "-",
                           f"converged={m.converged}, final={m.final_error_px:.4f}",
                           m.converged and m.final_error_px < 1.0))
    out.append(CheckResult("math", "p_overshoot", "0.0", "1e-6", f"{m.overshoot_px:.6f}",
                           abs(m.overshoot_px) < 1e-6))

    eng = AimEngine(AimParams(fov_h_deg=90.0, counts_per_degree=10.0),
                    PController(ControllerParams(kp=0.5, deadzone_px=0.0, max_step_px=1e9, max_speed_px_s=1e12)))
    r = eng.update(crosshair_x=0, crosshair_y=0, head_x=100, head_y=0, frame_width=900,
                   t_capture=0.0, dt=0.01)
    counts = r.counts[0] if r.counts else float("nan")
    out.append(CheckResult("math", "pixel_to_counts", "50.0", "1e-6", f"{counts:.6f}", abs(counts - 50.0) < 1e-6))

    def remaining(fps: float) -> float:
        ctrl = PController(ControllerParams(kp=0.35, deadzone_px=0.0, max_step_px=1e9,
                                            max_speed_px_s=1e12, time_based=True, reference_fps=120.0))
        err = 100.0
        for _ in range(int(round(fps))):
            step, _ = ctrl.step(err, 0.0, 1.0 / fps)
            err -= step
        return err

    r60, r144 = remaining(60.0), remaining(144.0)
    out.append(CheckResult("math", "fps_independent_gain", "60Hz ~= 144Hz", "0.01px",
                           f"60Hz={r60:.6f}, 144Hz={r144:.6f}", abs(r60 - r144) < 0.01))
    return out


# --------------------------------------------------------- calibration checks
def _calibration_checks() -> list[CheckResult]:
    out: list[CheckResult] = []
    result = fit_counts_per_degree([
        CalibrationSample(200.0, 5.0),
        CalibrationSample(400.0, 10.0),
        CalibrationSample(600.0, 15.0),
    ])
    out.append(CheckResult("calibration", "slope", "40 counts/deg", "1e-6",
                           f"{result.counts_per_degree:.6f}",
                           abs(result.counts_per_degree - 40.0) < 1e-6))
    out.append(CheckResult("calibration", "fit_quality", "r2=1", "1e-9",
                           f"{result.r2:.9f}", abs(result.r2 - 1.0) < 1e-9))
    activation = KeyboardActivation("shift", reader=lambda vk: vk == 0x10)
    out.append(CheckResult("control", "read_only_activation", "pressed=True", "exact",
                           f"pressed={activation.pressed()}", activation.pressed()))
    return out


# ------------------------------------------------------------ tracking checks
def _tracking_checks() -> list[CheckResult]:
    out: list[CheckResult] = []
    p = TrackingParams(min_hits=3, max_lost=30, match_iou=0.3)
    trk = ByteTracker(p)
    ids: set[int] = set()
    for i in range(20):
        tracks = trk.step([_det(100 + 2 * i, 200, t=i * 0.01)], t_capture=i * 0.01)
        ids.update(t.track_id for t in tracks if t.state == TrackState.CONFIRMED)
    out.append(CheckResult("tracking", "single_id_stable", "1 unique id", "exact", f"{len(ids)} ids", len(ids) == 1))

    trk = ByteTracker(p)
    tid = None
    for i in range(5):
        tracks = trk.step([_det(300, 200, t=i * 0.01)], t_capture=i * 0.01)
        tid = tracks[0].track_id
    for i in range(5, 10):
        trk.step([], t_capture=i * 0.01)
    for i in range(10, 15):
        tracks = trk.step([_det(300, 200, t=i * 0.01)], t_capture=i * 0.01)
    same = any(t.track_id == tid and t.state == TrackState.CONFIRMED for t in tracks)
    out.append(CheckResult("tracking", "occlusion_reappearance", "same id", "exact",
                           f"same={same}", same))

    import cv2

    from aimlab.tracking.cmc import estimate_translation

    base = np.zeros((120, 160, 3), dtype=np.uint8)
    base[30:70, 40:90] = 255
    shifted = cv2.warpAffine(base, np.float32([[1, 0, 6], [0, 1, -4]]), (160, 120))
    dx, dy = estimate_translation(base, shifted)
    out.append(CheckResult("tracking", "camera_motion", "dx~6, dy~-4", "0.5px",
                           f"dx={dx:.2f}, dy={dy:.2f}", abs(dx - 6) < 0.5 and abs(dy + 4) < 0.5))

    trk = ByteTracker(p)
    for i in range(10):
        tracks = trk.step([_det(100 + i, 200, t=i * 0.01), _det(500 + i, 200, t=i * 0.01)],
                          t_capture=i * 0.01)
    confirmed = [t for t in tracks if t.state == TrackState.CONFIRMED]
    out.append(CheckResult("tracking", "two_targets_two_ids", "2 ids", "exact",
                           f"{len({t.track_id for t in confirmed})} ids",
                           len({t.track_id for t in confirmed}) == 2))
    return out


# ---------------------------------------------------------------- head checks
def _head_checks() -> list[CheckResult]:
    out: list[CheckResult] = []
    t = Track(track_id=1, x=80, y=160, w=40, h=80, conf=0.9, state=TrackState.CONFIRMED,
              t_capture=0.0, age=5, hits=5, misses=0)
    _, hy = anatomical_head(t, 0.14)
    expected_y = 160 + 0.14 * 80
    out.append(CheckResult("head", "anatomical_offset", f"y={expected_y:.2f}", "1e-6",
                           f"y={hy:.6f}", abs(hy - expected_y) < 1e-6))

    est = HeadEstimator(HeadParams(mode="anatomical", min_conf=0.5, smoothing_alpha=1.0))
    low = Track(track_id=2, x=0, y=0, w=40, h=80, conf=0.2, state=TrackState.CONFIRMED,
                t_capture=0.0, age=5, hits=5, misses=0)
    low_out = est.update(low)
    out.append(CheckResult("head", "low_conf_rejected", "head absent", "-",
                           f"has_head={low_out.has_head}", not low_out.has_head))

    rng = np.random.default_rng(0)
    est2 = HeadEstimator(HeadParams(mode="anatomical", min_conf=0.1, smoothing_alpha=0.3, smoothing_window=5))
    raw, smooth = [], []
    for _ in range(40):
        cx = 100.0 + rng.normal(0, 5.0)
        tr = Track(track_id=3, x=cx - 20, y=160, w=40, h=80, conf=0.9, state=TrackState.CONFIRMED,
                   t_capture=0.0, age=5, hits=5, misses=0)
        out_tr = est2.update(tr)
        raw.append(cx)
        smooth.append(out_tr.head_x)
    rs = float(np.std(raw[20:]))
    ss = float(np.std(smooth[20:]))
    out.append(CheckResult("head", "smoothing_reduces_jitter", "smooth_std < raw_std", "-",
                           f"smooth={ss:.3f} raw={rs:.3f}", ss < rs))

    est3 = HeadEstimator(HeadParams(mode="anatomical", min_conf=0.3, smoothing_alpha=1.0, smoothing_window=1))
    for _ in range(5):
        est3.update(Track(track_id=4, x=400, y=300, w=56, h=130, conf=0.97,
                          state=TrackState.CONFIRMED, t_capture=0.0, age=5, hits=5, misses=0))
    occ = est3.update(Track(track_id=4, x=400, y=333, w=57, h=98, conf=0.97,
                            state=TrackState.CONFIRMED, t_capture=0.0, age=6, hits=6, misses=0))
    err = abs(occ.head_y - 318.2) if occ.head_y is not None else float("inf")
    out.append(CheckResult("head", "shape_completion_top", "head_y error<1px", "1.0",
                           f"err={err:.2f}px, conf={occ.head_conf:.3f}",
                           err < 1.0 and occ.head_conf < 0.97))
    return out


# -------------------------------------------------------------- target checks
def _target_checks() -> list[CheckResult]:
    out: list[CheckResult] = []
    sel = TargetSelector(TargetParams(mode="nearest", max_dist_px=600))
    ts = sel.select([_mk_track(1, 100, 0), _mk_track(2, 50, 0)], 0, 0, 0.0)
    out.append(CheckResult("target", "nearest", "id=2", "exact", f"id={ts.track_id}", ts.track_id == 2))

    sel = TargetSelector(TargetParams(mode="zone", zone_radius_px=80, max_dist_px=600))
    ts = sel.select([_mk_track(1, 100, 0), _mk_track(2, 50, 0)], 0, 0, 0.0)
    out.append(CheckResult("target", "zone_excludes", "id=2", "exact", f"id={ts.track_id}", ts.track_id == 2))

    sel = TargetSelector(TargetParams(mode="auto", lock_ms=100.0, switch_margin=0.0, max_dist_px=600))
    a, b = _mk_track(1, 100, 0), _mk_track(2, 10, 0)
    sel.select([a], 0, 0, 0.0)
    ts1 = sel.select([a, b], 0, 0, 0.05)
    ts2 = sel.select([a, b], 0, 0, 0.2)
    ok = ts1.track_id == 1 and ts1.reason == "locked" and ts2.track_id == 2
    out.append(CheckResult("target", "lock_then_switch", "lock then switch", "-",
                           f"{ts1.reason}->id{ts2.track_id}", ok))
    return out


# ----------------------------------------------------------- detection checks
def _detection_checks() -> list[CheckResult]:
    out: list[CheckResult] = []
    det = ColorBlobDetector([0, 120, 90], [12, 255, 255], min_area=50)
    sc = SyntheticScene(width=400, height=300, bots=[Bot(1, 100, 100, 40, 100)])
    dets = det.detect(Frame(t_capture=1.0, image=sc.render()))
    ok = len(dets) == 1 and abs(dets[0].w - 40) <= 3
    out.append(CheckResult("detection", "single_bbox_width", "40 +/-3", "3px",
                           f"n={len(dets)}, w={dets[0].w if dets else 'n/a'}", ok))

    sc2 = SyntheticScene(width=800, height=400, bots=[Bot(1, 100, 100, 40, 100),
                                                     Bot(2, 400, 100, 40, 100), Bot(3, 650, 100, 40, 100)])
    dets2 = det.detect(Frame(t_capture=1.0, image=sc2.render()))
    out.append(CheckResult("detection", "multi_count", "3", "exact", f"{len(dets2)}", len(dets2) == 3))

    sc3 = build_scenario("partial_occlusion")
    dets3 = det.detect(Frame(t_capture=1.0, image=sc3.scene.render()))
    conf = dets3[0].conf if dets3 else 0.0
    out.append(CheckResult("detection", "occluded_lower_conf", "< 0.9", "-", f"{conf:.3f}", 0 < conf < 0.9))
    return out


# ------------------------------------------------------------ pipeline checks
def _pipeline_checks() -> list[CheckResult]:
    out: list[CheckResult] = []
    cfg = _cfg()

    rep = evaluate_scenario(cfg, build_scenario("static"))
    ok = rep.activation_fraction > 0.5 and rep.final_target_valid and rep.det_match_rate > 0.9
    out.append(CheckResult("pipeline", "static_activation", "act>0.5, valid, match>0.9", "-",
                           f"act={rep.activation_fraction:.2f}, match={rep.det_match_rate:.2f}", ok))

    rep = evaluate_scenario(cfg, build_scenario("moving"))
    ok = rep.det_match_rate > 0.8 and rep.activation_fraction > 0.3
    out.append(CheckResult("pipeline", "moving_detection", "match>0.8, act>0.3", "-",
                           f"match={rep.det_match_rate:.2f}, act={rep.activation_fraction:.2f}", ok))

    rep = evaluate_scenario(cfg, build_scenario("multi"))
    ok = len(rep.unique_confirmed_ids) == 3 and rep.det_match_rate > 0.95
    out.append(CheckResult("pipeline", "multi_tracks", "3 ids, match>0.95", "exact",
                           f"{len(rep.unique_confirmed_ids)} ids, match={rep.det_match_rate:.2f}", ok))

    rep = evaluate_scenario(cfg, build_scenario("disappear"))
    ok = (not rep.final_target_valid) and rep.final_assist_state == "target_lost"
    out.append(CheckResult("pipeline", "disappear_lost", "invalid + target_lost", "-",
                           f"valid={rep.final_target_valid}, state={rep.final_assist_state}", ok))

    rep = evaluate_scenario(cfg, build_scenario("reappear"))
    ok = rep.id_stability == 1.0
    out.append(CheckResult("pipeline", "reappear_same_id", "stability=1.0", "-",
                           f"stability={rep.id_stability}", ok))

    rep = evaluate_scenario(cfg, build_scenario("resolution_change"))
    ok = (rep.n_frames == 300 and rep.det_match_rate > 0.9
          and len(rep.unique_confirmed_ids) == 1)
    out.append(CheckResult("pipeline", "resolution_change", "300 frames, match>0.9, 1 id", "-",
                           f"n={rep.n_frames}, match={rep.det_match_rate:.2f}, "
                           f"ids={len(rep.unique_confirmed_ids)}", ok))

    rep = evaluate_scenario(cfg, build_scenario("long_session"))
    ok = (rep.n_frames == 2000 and rep.det_match_rate > 0.9
          and len(rep.unique_confirmed_ids) <= 2)
    out.append(CheckResult("pipeline", "long_session", "2000 frames, match>0.9, <=2 ids", "-",
                           f"n={rep.n_frames}, match={rep.det_match_rate:.2f}, "
                           f"ids={len(rep.unique_confirmed_ids)}", ok))

    rep = evaluate_scenario(cfg, build_scenario("static"), player_hold=False)
    out.append(CheckResult("pipeline", "no_hold_no_activation", "act=0.0", "1e-9",
                           f"act={rep.activation_fraction:.3f}", rep.activation_fraction == 0.0))

    # stale rejection
    from aimlab.pipeline import build_pipeline
    pipe = build_pipeline(cfg)
    img = np.zeros((100, 100, 3), dtype=np.uint8)
    r = pipe.process_frame(Frame(t_capture=monotonic_now() - 1.0, image=img))
    out.append(CheckResult("pipeline", "stale_rejected", "dropped=True", "-",
                           f"dropped={r.dropped_stale}", r.dropped_stale))
    return out


def _generic_checks() -> list[CheckResult]:
    import tempfile

    import cv2

    from aimlab.analysis import analyze_path

    out: list[CheckResult] = []
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        model = root / "model.onnx"
        model.write_bytes(b"not-an-onnx-graph")
        model.with_suffix(".names").write_text("alpha\nbeta\n", encoding="utf-8")
        names = resolve_class_names(model)
        out.append(CheckResult("generic", "class_name_sidecar", "alpha,beta", "exact",
                               ",".join(names), names == ["alpha", "beta"]))

        cfg = _cfg()
        cfg.detection.backend = "color_blob"
        cfg.detection.blob_hsv_low = [0, 120, 90]
        cfg.detection.blob_hsv_high = [12, 255, 255]
        cfg.detection.blob_min_area = 20
        cfg.tracking.min_hits = 1
        image = np.zeros((160, 240, 3), dtype=np.uint8)
        cv2.rectangle(image, (100, 40), (140, 130), (0, 0, 255), -1)
        image_path = root / "frame.png"
        cv2.imwrite(str(image_path), image)
        report = analyze_path(image_path, cfg, root / "out")
        ok = report.frames == 1 and report.total_detections >= 1 and bool(report.annotated_output)
        out.append(CheckResult("generic", "offline_analysis", "1 frame, >=1 detection, artifact", "-",
                               f"frames={report.frames}, detections={report.total_detections}",
                               ok))
    return out


def run_validation() -> ValidationReport:
    cfg = _cfg()
    report = ValidationReport(meta=collect_meta(cfg))
    for group in (_math_checks, _calibration_checks, _tracking_checks, _head_checks,
                  _target_checks, _detection_checks, _pipeline_checks, _generic_checks):
        try:
            report.checks.extend(group())
        except Exception as exc:  # robustness: a crashed group is a failed check, not a crash
            report.checks.append(CheckResult(group.__name__, "group_error", "no error", "-",
                                             f"{type(exc).__name__}: {exc}", False))
    return report


def write_report(report: ValidationReport, md_path: str | Path, json_path: str | Path | None = None) -> None:
    Path(md_path).parent.mkdir(parents=True, exist_ok=True)
    Path(md_path).write_text(report.to_markdown(), encoding="utf-8")
    if json_path is not None:
        Path(json_path).parent.mkdir(parents=True, exist_ok=True)
        Path(json_path).write_text(json.dumps(report.to_dict(), indent=2), encoding="utf-8")
