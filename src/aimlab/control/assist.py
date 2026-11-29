"""Activation state machine.

The player keeps control of firing; this module only decides whether aim assist may
act. It never triggers a shot. States:

* INACTIVE        — assist disabled / not requested.
* AVAILABLE       — a valid target exists but the player is not holding activation.
* ACTIVE          — valid target + player holding activation + frame not stale.
* INVALID_TARGET  — no candidate target in view.
* TARGET_LOST     — the previously selected target disappeared.
"""

from __future__ import annotations

from aimlab.contracts import AssistState, TargetState


class AssistStateMachine:
    def __init__(self, require_player_hold: bool = True) -> None:
        self.require_player_hold = require_player_hold
        self.state = AssistState.INACTIVE

    def reset(self) -> None:
        self.state = AssistState.INACTIVE

    def update(self, *, player_hold: bool, target: TargetState, stale: bool, enabled: bool = True) -> AssistState:
        if not enabled:
            self.state = AssistState.INACTIVE
            return self.state

        if not target.valid:
            self.state = AssistState.TARGET_LOST if target.reason == "target_lost" else AssistState.INVALID_TARGET
            return self.state

        holding = player_hold or not self.require_player_hold
        if holding and not stale:
            self.state = AssistState.ACTIVE
        else:
            self.state = AssistState.AVAILABLE
        return self.state

    @property
    def is_active(self) -> bool:
        return self.state == AssistState.ACTIVE
