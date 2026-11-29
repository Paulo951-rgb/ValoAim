"""Detector that consumes exact actors from the Unreal bridge.

This is not a computer-vision detector: when the game exposes identity, team,
projection and head position, AimLab must use those authoritative values instead of
guessing from pixels. It is therefore only selected explicitly with
``detection.backend = unreal_native``.
"""

from __future__ import annotations

from aimlab.config.schema import UnrealConfig
from aimlab.contracts import Detection, Frame
from aimlab.detection.base import Detector
from aimlab.errors import DetectionError
from aimlab.unreal.client import UnrealLink
from aimlab.unreal.protocol import UnrealSnapshot


class UnrealNativeDetector(Detector):
    name = "unreal_native"
    validated_here = True
    validated_on_target = False

    def __init__(self, cfg: UnrealConfig, *, link: UnrealLink | None = None) -> None:
        self.cfg = cfg
        self._link = link

    @property
    def link(self) -> UnrealLink:
        if self._link is None:
            self._link = UnrealLink(
                self.cfg.endpoint,
                auth_token=self.cfg.auth_token,
                timeout_ms=self.cfg.timeout_ms,
                allow_remote=self.cfg.allow_remote,
                require_training_mode=self.cfg.require_training_mode,
                max_deg_per_tick=self.cfg.max_deg_per_tick,
            )
        return self._link

    def open(self) -> None:
        self.link.connect()

    def close(self) -> None:
        if self._link is not None:
            self._link.close()

    def detect(self, frame: Frame) -> list[Detection]:
        snap = frame.native_state
        if snap is None:
            snap = self.link.state()
        if isinstance(snap, dict):
            try:
                snap = UnrealSnapshot.from_dict(snap)
            except Exception as exc:  # noqa: BLE001 - convert to a detection error
                raise DetectionError(f"invalid native state: {exc}") from exc
        if not isinstance(snap, UnrealSnapshot):
            raise DetectionError("unreal_native detector requires an UnrealSnapshot on the frame")
        dets: list[Detection] = []
        for actor in snap.actors:
            if not actor.alive or not actor.visible:
                continue
            if actor.head_confidence <= 0.0:
                continue
            x, y, w, h = actor.screen_box
            if w <= 0.0 or h <= 0.0:
                continue
            dets.append(Detection(
                x=float(x), y=float(y), w=float(w), h=float(h),
                conf=float(actor.head_confidence),
                temp_id=int(actor.actor_id),
                t_capture=frame.t_capture,
                class_name=actor.class_name or actor.team or "actor",
                is_enemy=actor.is_enemy,
                native_head_x=float(actor.head_screen[0]),
                native_head_y=float(actor.head_screen[1]),
                native_head_conf=float(actor.head_confidence),
                native_head_authoritative=True,
            ))
        return dets
