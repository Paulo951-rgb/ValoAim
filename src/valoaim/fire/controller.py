"""Training-range fire decision.

Firing is never simulated with Windows clicks. The controller asks the game, and
the game calls its normal weapon/fire system after re-checking every condition.
Disabled by default at first launch.
"""

from __future__ import annotations

from dataclasses import dataclass

from valoaim.contracts import FireDecision, FireRequest, FireStatus, TargetState
from valoaim.game.protocol import GamePlayer, GameTraining


@dataclass(frozen=True, slots=True)
class FireConfig:
    enabled: bool = False
    fire_interval_s: float = 0.12
    min_head_confidence: float = 0.30
    max_distance_m: float = 40.0


class TrainingFireController:
    def __init__(self, config: FireConfig | None = None) -> None:
        self.config = config or FireConfig()
        self._last_fire: float | None = None
        self.shots_requested = 0

    def reset(self) -> None:
        self._last_fire = None
        self.shots_requested = 0

    def update(
        self,
        *,
        target: TargetState | None,
        training: GameTraining | None,
        player: GamePlayer | None,
        now: float,
        enabled: bool | None = None,
    ) -> FireDecision:
        enabled = self.config.enabled if enabled is None else bool(enabled)
        if not enabled:
            return FireDecision(FireStatus.DISABLED, now, reason="auto fire disabled")
        if training is None or not training.active or not training.authorized:
            return FireDecision(FireStatus.NOT_TRAINING, now, reason="training not authorized")
        if target is None or not target.valid or target.head is None:
            return FireDecision(FireStatus.NO_TARGET, now, reason="no valid target")
        if target.native_actor_id is None:
            return FireDecision(FireStatus.TARGET_INVALID, now, reason="native_actor_id_missing")
        if target.distance_m is None:
            return FireDecision(FireStatus.TARGET_INVALID, now, reason="distance_unknown")
        if target.is_bot is False:
            return FireDecision(FireStatus.TARGET_INVALID, now, reason="not_bot")
        if target.visible is False:
            return FireDecision(FireStatus.TARGET_INVALID, now, reason="not_visible")
        if target.head.confidence < self.config.min_head_confidence:
            return FireDecision(FireStatus.TARGET_INVALID, now, reason="head unreliable")
        if target.distance_m is not None and target.distance_m > self.config.max_distance_m:
            return FireDecision(FireStatus.TARGET_INVALID, now, reason="target too far")
        if player is None:
            return FireDecision(FireStatus.WEAPON_BLOCKED, now, reason="no player state")
        if not player.alive:
            return FireDecision(FireStatus.WEAPON_BLOCKED, now, reason="player dead")
        if not player.can_fire:
            return FireDecision(FireStatus.WEAPON_BLOCKED, now, reason="weapon cannot fire")
        if player.reloading:
            return FireDecision(FireStatus.WEAPON_BLOCKED, now, reason="reloading")
        if player.ammo <= 0:
            return FireDecision(FireStatus.NO_AMMO, now, reason="no ammo")
        if self._last_fire is not None and now - self._last_fire < self.config.fire_interval_s:
            return FireDecision(FireStatus.COOLDOWN, now, reason="cooldown")
        request = FireRequest(
            target_id=target.native_actor_id,
            t_capture=now,
            confidence=target.head.confidence,
        )
        return FireDecision(FireStatus.READY, now, request=request, reason="ok")

    def mark_attempt(self, now: float) -> None:
        """Record a refused attempt so the next one respects the cadence."""
        self._last_fire = now

    def mark_fired(self, now: float) -> None:
        self.mark_attempt(now)
        self.shots_requested += 1
