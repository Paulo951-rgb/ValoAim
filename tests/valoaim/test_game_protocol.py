from __future__ import annotations

from dataclasses import replace

import pytest

from valoaim.contracts import AimRequest, FireRequest
from valoaim.errors import (
    GameAuthError,
    GameProtocolError,
    GameRefusedError,
    GameUnavailableError,
    ValoAimError,
)
from valoaim.game import GameClient, SimulatedActor, SimulatedGame, SimulatorServer
from valoaim.game.protocol import GameState


@pytest.fixture()
def server():
    srv = SimulatorServer(token="secret").start()
    try:
        yield srv
    finally:
        srv.stop()


@pytest.fixture()
def client(server):
    c = GameClient(server.url, token="secret", require_training=False)
    c.connect()
    try:
        yield c
    finally:
        c.close()


def test_connect_and_state(client):
    hello = client.hello
    assert hello is not None
    assert hello.protocol == "valoaim.game.v2"
    assert hello.protocol_version == 2
    assert hello.training_mode
    state = client.state()
    assert state.session_id == hello.session_id
    assert len(state.actors) == 3
    assert state.camera.crosshair.x == 960.0
    assert state.training.active and state.training.authorized


def test_wrong_token_is_rejected(server):
    c = GameClient(server.url, token="wrong", require_training=False)
    with pytest.raises(GameAuthError):
        c.connect()


def test_unreachable_game(server):
    c = GameClient(server.url, token="secret", require_training=False, timeout_ms=100)
    server.stop()
    with pytest.raises(GameUnavailableError):
        c.connect()
    assert not c.connected


def test_incompatible_protocol_version():
    game = SimulatedGame(token="secret", protocol_version=1)
    srv = SimulatorServer(game=game).start()
    try:
        c = GameClient(srv.url, token="secret", require_training=False)
        with pytest.raises(GameProtocolError):
            c.connect()
    finally:
        srv.stop()


def test_invalid_state_payload_is_rejected():
    with pytest.raises(GameProtocolError):
        GameState.from_dict({})
    with pytest.raises(GameProtocolError):
        GameState.from_dict({"session_id": "x"})


def test_session_mismatch_is_rejected(client):
    assert client.hello is not None
    client.hello = replace(client.hello, session_id="wrong-session")
    with pytest.raises(GameProtocolError):
        client.state()


def test_aim_on_ally_is_refused(client):
    with pytest.raises(GameRefusedError):
        client.send_aim(AimRequest(target_id=102, dx_deg=0.1, dy_deg=0.0, t_capture=0.0))


def test_aim_on_invisible_is_refused(client):
    with pytest.raises(GameRefusedError):
        client.send_aim(AimRequest(target_id=103, dx_deg=0.1, dy_deg=0.0, t_capture=0.0))


def test_aim_on_dead_is_refused(client, server):
    server.game.add_actor(SimulatedActor(104, "yoru", "red", True, True, False, True))
    with pytest.raises(GameRefusedError):
        client.send_aim(AimRequest(target_id=104, dx_deg=0.1, dy_deg=0.0, t_capture=0.0))


def test_aim_and_fire_when_training_read_only(client, server):
    server.game.set_training(True, False)
    with pytest.raises(GameRefusedError):
        client.send_aim(AimRequest(target_id=101, dx_deg=0.1, dy_deg=0.0, t_capture=0.0))
    with pytest.raises(GameRefusedError):
        client.send_fire(FireRequest(target_id=101, t_capture=0.0))


def test_valid_aim_is_applied(client, server):
    ack = client.send_aim(AimRequest(target_id=101, dx_deg=0.5, dy_deg=-0.2, t_capture=0.0))
    assert ack.applied
    assert server.game.applied == 1
    assert server.game.commands == 1


def test_fire_cadence_is_enforced(client, server):
    first = client.send_fire(FireRequest(target_id=101, t_capture=0.0))
    assert first.fired
    second = client.send_fire(FireRequest(target_id=101, t_capture=0.0))
    assert not second.fired
    assert second.reason == "cooldown"
    assert server.game.fire_shots == 1


def test_fire_stops_on_empty_magazine(client, server):
    server.game.set_player(ammo=1)
    assert client.send_fire(FireRequest(target_id=101, t_capture=0.0)).fired
    assert client.state().player.reloading
    again = client.send_fire(FireRequest(target_id=101, t_capture=0.0))
    assert not again.fired
    assert again.reason in ("reloading", "no_ammo")


def test_client_close_invalidates_connection(client):
    assert client.connected
    client.close()
    assert not client.connected
    assert client.hello is None


def test_endpoint_must_be_loopback():
    with pytest.raises(GameProtocolError):
        GameClient("http://example.com:7777", require_training=False)
    assert GameClient("http://example.com:7777", require_training=False, allow_remote=True)


def test_non_finite_aim_is_rejected(client):
    with pytest.raises(ValoAimError):
        client.send_aim(AimRequest(target_id=101, dx_deg=float("nan"), dy_deg=0.0, t_capture=0.0))
