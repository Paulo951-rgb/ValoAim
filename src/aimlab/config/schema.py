"""Typed, documented configuration schema (Pydantic v2).

Every field carries a description. Unknown keys are rejected so typos surface
immediately instead of being silently ignored.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class CaptureConfig(_Base):
    source: Literal["synthetic", "replay", "wgc", "dxgi"] = Field(
        "synthetic", description="Capture backend. wgc/dxgi are Windows-only and unvalidated here."
    )
    width: int = Field(1280, gt=0, description="Expected frame width in pixels (hint; real size read from frames).")
    height: int = Field(720, gt=0, description="Expected frame height in pixels.")
    target_fps: float = Field(120.0, gt=0, description="Requested capture rate (Hz).")
    replay_path: str = Field("", description="Directory of images or a video file, for the replay source.")
    loop: bool = Field(True, description="Loop the replay source.")
    stale_ms: float = Field(120.0, gt=0, description="Frames older than this at consumption time are dropped.")
    window_title: str = Field("", description="Window title to capture (wgc/dxgi, Windows only).")


class DetectionConfig(_Base):
    backend: Literal["color_blob", "yolo_onnx"] = Field(
        "color_blob", description="Detector backend. color_blob is the real, CPU-validated detector for the synthetic game."
    )
    conf_threshold: float = Field(0.35, ge=0.0, le=1.0, description="Minimum detection confidence.")
    nms_iou: float = Field(0.5, ge=0.0, le=1.0, description="IoU threshold for non-maximum suppression.")
    model_path: str = Field("", description="ONNX model path (yolo_onnx backend).")
    input_size: int = Field(640, gt=0, description="Square model input size in pixels (yolo_onnx).")
    class_names: list[str] = Field(default_factory=lambda: ["person"], description="Class names for the model.")
    # color_blob parameters (synthetic game): HSV range of the opponent colour.
    blob_hsv_low: list[int] = Field(default_factory=lambda: [0, 120, 90], description="Lower HSV bound (OpenCV H in 0..179).")
    blob_hsv_high: list[int] = Field(default_factory=lambda: [12, 255, 255], description="Upper HSV bound.")
    blob_min_area: int = Field(80, gt=0, description="Minimum blob area in pixels (noise filter).")


class TrackingConfig(_Base):
    high_thresh: float = Field(0.5, ge=0.0, le=1.0, description="ByteTrack high score threshold (first association).")
    low_thresh: float = Field(0.1, ge=0.0, le=1.0, description="ByteTrack low score threshold (second association).")
    match_iou: float = Field(0.3, ge=0.0, le=1.0, description="Minimum IoU to associate a detection with a track.")
    max_lost: int = Field(30, ge=0, description="Frames a track survives unmatched before removal.")
    min_hits: int = Field(3, ge=1, description="Consecutive hits to confirm a tentative track.")
    # Constant-velocity Kalman tuning (process/measurement noise).
    kalman_std_weight_position: float = Field(1.0 / 20.0, gt=0, description="Kalman position std weight.")
    kalman_std_weight_velocity: float = Field(1.0 / 160.0, gt=0, description="Kalman velocity std weight.")


class HeadConfig(_Base):
    mode: Literal["pose", "anatomical"] = Field("anatomical", description="Head estimation strategy.")
    anatomical_ratio: float = Field(0.14, gt=0, le=1.0, description="Head centre offset from box top as fraction of box height.")
    min_conf: float = Field(0.3, ge=0.0, le=1.0, description="Reject head estimates below this confidence.")
    smoothing_alpha: float = Field(0.5, gt=0, le=1.0, description="EMA alpha for temporal head smoothing (1 = no smoothing).")
    smoothing_window: int = Field(5, ge=1, description="Median window for temporal head smoothing.")


class TargetConfig(_Base):
    mode: Literal["nearest", "auto", "zone"] = Field("auto", description="Target selection mode.")
    zone_radius_px: float = Field(300.0, gt=0, description="Selection radius around the crosshair (pixels).")
    max_dist_px: float = Field(600.0, gt=0, description="Hard maximum crosshair-to-head distance (pixels).")
    lock_ms: float = Field(250.0, ge=0, description="Temporary lock: keep the current target this long unless lost.")
    w_distance: float = Field(1.0, ge=0, description="Weight for crosshair distance.")
    w_confidence: float = Field(0.5, ge=0, description="Weight for detection confidence.")
    w_stability: float = Field(0.3, ge=0, description="Weight for track stability (hits).")
    switch_margin: float = Field(0.15, ge=0, description="A challenger must beat the current target score by this fraction.")


class MathConfig(_Base):
    controller: Literal["p", "pid", "interpolation", "curve"] = Field("pid", description="Controller kind.")
    kp: float = Field(0.35, ge=0, description="Proportional gain.")
    ki: float = Field(0.0, ge=0, description="Integral gain.")
    kd: float = Field(0.05, ge=0, description="Derivative gain.")
    integral_clamp: float = Field(200.0, gt=0, description="Integral anti-windup clamp (pixel-seconds).")
    deadzone_px: float = Field(1.5, ge=0, description="Error below this is ignored (pixels).")
    max_step_px: float = Field(60.0, gt=0, description="Maximum correction per tick (pixels).")
    max_speed_px_s: float = Field(4000.0, gt=0, description="Slew-rate limit (pixels/second).")
    curve: Literal["linear", "ease_out_quad", "ease_in_out_cubic", "bezier"] = Field(
        "ease_out_quad", description="Easing curve for the 'curve' controller."
    )
    # Calibration: pixels -> degrees -> mouse counts. counts_per_degree <= 0 means uncalibrated.
    fov_h_deg: float = Field(103.0, gt=0, description="Horizontal field of view in degrees (game-specific).")
    counts_per_degree: float = Field(0.0, ge=0, description="Mouse counts per degree of rotation (calibrated). 0 = uncalibrated.")


class ControlConfig(_Base):
    backend: Literal["recording", "game_api"] = Field(
        "recording", description="Aim sink. 'recording' is a test harness sink; 'game_api' needs the official game API."
    )
    endpoint: str = Field("", description="Official game input endpoint (game_api backend, unvalidated here).")
    max_counts_per_tick: float = Field(2000.0, gt=0, description="Clamp applied to per-tick mouse counts.")
    require_player_hold: bool = Field(True, description="Assist only while the player holds the activation input.")


class PerformanceConfig(_Base):
    analysis_fps: float = Field(120.0, gt=0, description="Target analysis (detect+track) rate.")
    queue_size: int = Field(4, ge=1, description="Bounded queue depth; older frames are dropped.")
    metrics_window: int = Field(600, ge=10, description="Samples kept for percentile latencies.")


class LoggingConfig(_Base):
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = Field("INFO", description="Log level.")
    file: str = Field("logs/aimlab.log", description="Log file path (empty = stderr only).")
    json_lines: bool = Field(False, description="Emit JSON lines instead of human text.")


class AppConfig(_Base):
    capture: CaptureConfig = Field(default_factory=CaptureConfig)
    detection: DetectionConfig = Field(default_factory=DetectionConfig)
    tracking: TrackingConfig = Field(default_factory=TrackingConfig)
    head: HeadConfig = Field(default_factory=HeadConfig)
    target: TargetConfig = Field(default_factory=TargetConfig)
    math: MathConfig = Field(default_factory=MathConfig)
    control: ControlConfig = Field(default_factory=ControlConfig)
    performance: PerformanceConfig = Field(default_factory=PerformanceConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)
