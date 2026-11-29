"""Adapter for the official, documented game input interface.

This is intentionally NOT implemented: the game's authorised input API is unknown
in this environment. We do not invent an API and we do not fake one. The adapter
raises a precise error so no code path can pretend aim control works.

When the game's documented input interface is provided (endpoint/device + schema),
implement ``apply`` against it and validate on the Windows target.
"""

from __future__ import annotations

from aimlab.contracts import AimCommand
from aimlab.control.base import AimSink
from aimlab.errors import NotConfiguredError, NotValidatedOnTargetError


class GameApiSink(AimSink):
    name = "game_api"
    validated_here = False
    validated_on_target = False

    def __init__(self, endpoint: str, max_counts_per_tick: float = 2000.0) -> None:
        self.endpoint = endpoint
        self.max_counts_per_tick = max_counts_per_tick

    def apply(self, command: AimCommand) -> AimCommand:
        if not self.endpoint:
            raise NotConfiguredError(
                "GameApiSink: no endpoint configured. Provide the game's documented input interface."
            )
        raise NotValidatedOnTargetError(
            "GameApiSink: the official game input interface is not implemented/validated here. "
            "Provide the API specification and run on the Windows target."
        )
