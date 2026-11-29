"""Recording aim sink.

A legitimate harness component (not a fake game): it records the commands the
pipeline *would* deliver so tests and benchmarks can verify the controller output.
It does not move anything and never claims to.
"""

from __future__ import annotations

from dataclasses import replace

from aimlab.contracts import AimCommand
from aimlab.control.base import AimSink


class RecordingSink(AimSink):
    name = "recording"
    validated_here = True
    validated_on_target = False

    def __init__(self, max_counts_per_tick: float = 2000.0) -> None:
        self.max_counts_per_tick = max_counts_per_tick
        self.commands: list[AimCommand] = []

    def apply(self, command: AimCommand) -> AimCommand:
        c = max(-self.max_counts_per_tick, min(self.max_counts_per_tick, command.dx_counts))
        c2 = max(-self.max_counts_per_tick, min(self.max_counts_per_tick, command.dy_counts))
        clamped = replace(command, dx_counts=c, dy_counts=c2, applied=True, note="recorded")
        self.commands.append(clamped)
        return clamped

    def clear(self) -> None:
        self.commands.clear()
