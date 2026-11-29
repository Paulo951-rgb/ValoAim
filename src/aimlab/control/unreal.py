"""Aim sink for the Unreal bridge.

The game applies the delta to the player's camera through its own authorized
training API. AimLab only sends a bounded, timestamped command and never fires.
"""

from __future__ import annotations

from dataclasses import replace

from aimlab.config.schema import UnrealConfig
from aimlab.contracts import AimCommand
from aimlab.control.base import AimSink
from aimlab.errors import ControlError, UnrealError, UnrealRefusedError
from aimlab.unreal.client import UnrealLink


class UnrealAimSink(AimSink):
    name = "unreal"
    supports_degrees = True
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

    def apply(self, command: AimCommand) -> AimCommand:
        if command.dx_deg is None or command.dy_deg is None:
            raise ControlError(
                "UnrealAimSink requires degree-space correction (dx_deg/dy_deg); "
                "the pipeline computes it from the configured FOV"
            )
        if abs(command.dx_deg) < 1e-6 and abs(command.dy_deg) < 1e-6:
            return replace(command, applied=False, note="deadzone")
        try:
            ack = self.link.send_aim(
                command.dx_deg,
                command.dy_deg,
                target_id=command.target_id,
                t_capture=command.t_capture,
            )
        except UnrealRefusedError as exc:
            return replace(command, applied=False, note=str(exc))
        except UnrealError as exc:
            raise ControlError(f"Unreal aim command failed: {exc}") from exc
        return replace(command, applied=ack.applied, note=ack.note or "unreal")

    def close(self) -> None:
        if self._link is not None:
            self._link.close()
