"""Native game integration layer (``valoaim.game.v2``)."""

from valoaim.game.client import GameClient
from valoaim.game.protocol import (
    PROTOCOL,
    PROTOCOL_VERSION,
    GameActor,
    GameCamera,
    GameHello,
    GamePlayer,
    GameState,
    GameTraining,
)
from valoaim.game.simulator import SimulatedActor, SimulatedGame, SimulatorServer

__all__ = [
    "GameClient", "PROTOCOL", "PROTOCOL_VERSION", "GameActor", "GameCamera",
    "GameHello", "GamePlayer", "GameState", "GameTraining",
    "SimulatedActor", "SimulatedGame", "SimulatorServer",
]
