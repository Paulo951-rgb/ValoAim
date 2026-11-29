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
    source: Literal["synthetic", "replay", "wgc", "dxgi", "unreal"] = Field(
        "synthetic",
        description="Capture backend. wgc/dxgi are Windows-only; unreal consumes the native "
        "game bridge and never produces fake screenshots.",
    )
    width: int = Field(1280, gt=0, description="Expected frame width in pixels (hint; real size read from frames).")
    height: int = Field(720, gt=0, description="Expected frame height in pixels.")
    target_fps: float = Field(120.0, gt=0, description="Requested capture rate (Hz).")
    replay_path: str = Field("", description="Directory of images or a video file, for the replay source.")
    loop: bool = Field(True, description="Loop the replay source.")
    stale_ms: float = Field(
        30.0, gt=0, description="Frames older than this at consumption time are dropped (aim assist needs fresh frames)."
    )
    window_title: str = Field("", description="Window title to capture (wgc/dxgi, Windows only).")
    capture_region: list[int] = Field(
        default_factory=list,
        description="Optional [left, top, right, bottom] client-area crop in pixels; empty = full frame.",
    )
    capture_timeout_ms: float = Field(
        1000.0, gt=0, description="Maximum wait for a live frame before the source reports an error."
    )
    monitor_index: int | None = Field(
        None, ge=1,
        description="WGC monitor index (1-based, as required by windows-capture) when no window title is set. null = primary monitor.",
    )
    device_index: int = Field(0, ge=0, description="DXGI adapter index.")
    output_index: int = Field(0, ge=0, description="DXGI output index.")
    cursor_capture: bool = Field(False, description="Include the mouse cursor in WGC frames (normally false).")
    draw_border: bool = Field(False, description="Draw the WGC capture border (normally false).")


class DetectionConfig(_Base):
    backend: Literal["color_blob", "yolo_onnx", "yolo_pose_onnx", "unreal_native"] = Field(
        "color_blob",
        description="Detector backend. unreal_native consumes the game bridge's exact actors; "
        "color_blob is the CPU-validated synthetic detector.",
    )
    task: Literal["detect", "pose"] = Field(
        "detect", description="YOLO task: bounding boxes only, or boxes + pose keypoints for head estimation."
    )
    conf_threshold: float = Field(0.35, ge=0.0, le=1.0, description="Minimum detection confidence.")
    nms_iou: float = Field(0.5, ge=0.0, le=1.0, description="IoU threshold for non-maximum suppression.")
    model_path: str = Field("", description="ONNX model path (yolo_onnx backend).")
    input_size: int = Field(640, gt=0, description="Square model input size in pixels (yolo_onnx).")
    provider: str = Field(
        "", description="ONNX Runtime provider preference: auto, cpu, cuda, tensorrt, dml/directml, openvino."
    )
    model_family: Literal["auto", "yolov8", "yolov5", "yolov2"] = Field(
        "auto", description="ONNX detector family. auto reads the output shape (YOLO11 shares the YOLOv8 layout)."
    )
    class_names: list[str] = Field(
        default_factory=list,
        description="Class names in model order. Empty = sidecar/ONNX metadata/COCO-80 fallback.",
    )
    class_names_file: str = Field(
        "", description="Optional .names/.txt/.json sidecar; used when class_names is empty."
    )
    class_ids: list[int] = Field(
        default_factory=list,
        description="Class ids kept by the ONNX backend. Empty = keep all classes.",
    )
    keypoint_names: list[str] = Field(
        default_factory=lambda: [
            "nose", "left_eye", "right_eye", "left_ear", "right_ear",
            "left_shoulder", "right_shoulder", "left_elbow", "right_elbow",
            "left_wrist", "right_wrist", "left_hip", "right_hip",
            "left_knee", "right_knee", "left_ankle", "right_ankle",
        ],
        description="Pose keypoint names in model output order (COCO-17 default).",
    )
    # color_blob parameters (synthetic game): HSV range of the opponent colour.
    blob_hsv_low: list[int] = Field(default_factory=lambda: [0, 120, 90], description="Lower HSV bound (OpenCV H in 0..179).")
    blob_hsv_high: list[int] = Field(default_factory=lambda: [12, 255, 255], description="Upper HSV bound.")
    blob_min_area: int = Field(80, gt=0, description="Minimum blob area in pixels (noise filter).")


class TrackingConfig(_Base):
    high_thresh: float = Field(0.5, ge=0.0, le=1.0, description="ByteTrack high score threshold (first association).")
    low_thresh: float = Field(0.1, ge=0.0, le=1.0, description="ByteTrack low score threshold (second association).")
    match_iou: float = Field(0.3, ge=0.0, le=1.0, description="Minimum IoU to associate a detection with a track.")
    center_gate: float = Field(
        0.5, ge=0.0, le=2.0,
        description="Fallback association: max centre distance as a fraction of box size. 0 disables.",
    )
    max_lost: int = Field(30, ge=0, description="Frames a track survives unmatched before removal (used when max_lost_ms is null).")
    max_lost_ms: float | None = Field(
        1000.0, ge=0.0,
        description="Wall-clock grace period for an unmatched track; null falls back to max_lost frames.",
    )
    min_hits: int = Field(3, ge=1, description="Consecutive hits to confirm a tentative track.")
    # Constant-velocity Kalman tuning (process/measurement noise).
    kalman_std_weight_position: float = Field(1.0 / 20.0, gt=0, description="Kalman position std weight.")
    kalman_std_weight_velocity: float = Field(1.0 / 160.0, gt=0, description="Kalman velocity std weight.")
    camera_motion: bool = Field(
        False, description="Compensate global image translation before association (useful in real games)."
    )
    cmc_max_size: int = Field(320, ge=64, description="Downscaled size used for phase-correlation CMC.")
    cmc_min_response: float = Field(0.1, ge=0.0, le=1.0, description="Minimum phase-correlation response to trust CMC.")


class HeadConfig(_Base):
    mode: Literal["pose", "anatomical"] = Field("anatomical", description="Head estimation strategy.")
    anatomical_ratio: float = Field(0.14, gt=0, le=1.0, description="Head centre offset from box top as fraction of box height.")
    min_conf: float = Field(0.3, ge=0.0, le=1.0, description="Reject head estimates below this confidence.")
    smoothing_alpha: float = Field(0.5, gt=0, le=1.0, description="EMA alpha for temporal head smoothing (1 = no smoothing).")
    smoothing_window: int = Field(5, ge=1, description="Median window for temporal head smoothing.")
    shape_completion: bool = Field(
        True, description="Restore a clipped box side from recent full-box history before placing the head."
    )
    shape_tolerance: float = Field(
        0.15, ge=0.0, le=1.0, description="Relative shrink that triggers shape completion."
    )
    shape_history: int = Field(5, ge=3, description="Frames of full-box history used for shape completion.")
    shape_conf_factor: float = Field(
        0.9, gt=0.0, le=1.0, description="Confidence multiplier when the head comes from a completed box."
    )


class TargetConfig(_Base):
    mode: Literal["nearest", "auto", "zone"] = Field("auto", description="Target selection mode.")
    zone_radius_px: float = Field(300.0, gt=0, description="Selection radius around the crosshair (pixels).")
    max_dist_px: float = Field(600.0, gt=0, description="Hard maximum crosshair-to-head distance (pixels).")
    lock_ms: float = Field(250.0, ge=0, description="Temporary lock: keep the current target this long unless lost.")
    w_distance: float = Field(1.0, ge=0, description="Weight for crosshair distance.")
    w_confidence: float = Field(0.5, ge=0, description="Weight for detection confidence.")
    w_stability: float = Field(0.3, ge=0, description="Weight for track stability (hits).")
    w_visibility: float = Field(0.3, ge=0, description="Weight for visibility (fewer missed associations).")
    max_misses: int = Field(8, ge=0, description="Reject candidates with more consecutive missed associations.")
    min_head_conf: float = Field(0.3, ge=0, le=1.0, description="Reject head estimates below this confidence.")
    switch_margin: float = Field(0.15, ge=0, description="A challenger must beat the current target score by this fraction.")
    require_enemy: bool = Field(
        False,
        description="If true, only tracks explicitly marked as enemies are selectable. "
        "Unknown CV tracks are then ignored; false still excludes known allies.",
    )
    include_classes: list[str] = Field(
        default_factory=list,
        description="Optional class-name allowlist for CV detections (empty = all classes).",
    )
    exclude_classes: list[str] = Field(
        default_factory=list,
        description="Optional class-name denylist (for example ally, teammate).",
    )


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
    time_based: bool = Field(
        True, description="Compensate kp for the actual dt so behaviour does not change with capture FPS."
    )
    reference_fps: float = Field(120.0, gt=0, description="Reference FPS at which kp is expressed.")
    prediction_ms: float = Field(
        0.0, ge=0, description="Advance the target by its measured velocity before computing the correction."
    )
    # Calibration: pixels -> degrees -> mouse counts. counts_per_degree <= 0 means uncalibrated.
    fov_h_deg: float = Field(103.0, gt=0, description="Horizontal field of view in degrees (game-specific).")
    fov_v_deg: float | None = Field(
        None, gt=0,
        description="Vertical FOV in degrees. None = derive from fov_h and frame aspect (rectilinear).",
    )
    counts_per_degree: float = Field(0.0, ge=0, description="Mouse counts per degree of rotation (calibrated). 0 = uncalibrated.")


class ControlConfig(_Base):
    backend: Literal["recording", "game_api", "http_json", "unreal"] = Field(
        "recording",
        description="Aim sink. 'recording' records only; 'http_json' is a documented generic transport; "
        "'unreal' sends bounded degrees to the Unreal bridge; 'game_api' is reserved.",
    )
    endpoint: str = Field("", description="Game input endpoint for the http_json/game_api backend.")
    http_timeout_ms: float = Field(250.0, gt=0, description="HTTP command timeout in milliseconds.")
    auth_token: str = Field("", description="Optional bearer token for the http_json endpoint (protect the config file).")
    max_counts_per_tick: float = Field(2000.0, gt=0, description="Clamp applied to per-tick mouse counts.")
    require_player_hold: bool = Field(True, description="Assist only while the player holds the activation input.")
    activation_key: str = Field(
        "mouse_right", description="Read-only activation key/mouse button (mouse_right, shift, f1, ...)."
    )


class PerformanceConfig(_Base):
    profile: Literal["custom", "balanced", "performance", "eco"] = Field(
        "custom",
        description="Named tuning preset. 'custom' keeps every field below unchanged; "
        "apply a preset explicitly with the Performance page or aimlab profile.",
    )
    analysis_fps: float = Field(120.0, gt=0, description="Target analysis (detect+track) rate.")
    metrics_window: int = Field(600, ge=10, description="Samples kept for percentile latencies.")
    intra_op_threads: int = Field(0, ge=0, description="ONNX Runtime intra-op threads; 0 = runtime default.")
    inter_op_threads: int = Field(0, ge=0, description="ONNX Runtime inter-op threads; 0 = runtime default.")
    execution_mode: Literal["sequential", "parallel"] = Field(
        "sequential", description="ONNX Runtime execution mode for models with independent branches."
    )
    graph_optimization: Literal["all", "basic", "extended", "disabled"] = Field(
        "all", description="ONNX Runtime graph optimization level."
    )


class UnrealConfig(_Base):
    endpoint: str = Field(
        "http://127.0.0.1:7777",
        description="Base URL of the Unreal AimLab bridge. Loopback only unless allow_remote is true.",
    )
    auth_token: str = Field("", description="Shared local token. Set a non-empty value in production.")
    timeout_ms: float = Field(500.0, gt=0, description="HTTP timeout for bridge calls.")
    allow_remote: bool = Field(False, description="Permit a non-loopback endpoint (not recommended).")
    require_training_mode: bool = Field(
        True, description="Refuse state/commands unless the game reports a training session."
    )
    max_deg_per_tick: float = Field(
        2.0, gt=0, le=30.0, description="Hard cap on a single camera correction, in degrees per axis."
    )
    heartbeat_ms: float = Field(1000.0, gt=0, description="Heartbeat interval used by the GUI/diagnostics.")


class LoggingConfig(_Base):
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = Field("INFO", description="Log level.")
    file: str = Field("", description="Optional log file path (empty = stderr only).")


class AppConfig(_Base):
    version: int = Field(1, ge=1, description="Configuration schema version; used for migrations.")
    capture: CaptureConfig = Field(default_factory=CaptureConfig)
    detection: DetectionConfig = Field(default_factory=DetectionConfig)
    tracking: TrackingConfig = Field(default_factory=TrackingConfig)
    head: HeadConfig = Field(default_factory=HeadConfig)
    target: TargetConfig = Field(default_factory=TargetConfig)
    math: MathConfig = Field(default_factory=MathConfig)
    control: ControlConfig = Field(default_factory=ControlConfig)
    unreal: UnrealConfig = Field(default_factory=UnrealConfig)
    performance: PerformanceConfig = Field(default_factory=PerformanceConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)
