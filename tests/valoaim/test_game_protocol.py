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
from valoaim.game.protocol import GamePlayer, GameState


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
    with pytest.raises(GameProtocolError, match="player"):
        GamePlayer.from_dict(None)
    with pytest.raises(GameProtocolError, match="missing required fields"):
        GamePlayer.from_dict({"alive": True})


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


# --- command envelope: ordering, expiry, bot and training guards ----------


def _aim_payload(server, **overrides):
    import time

    from valoaim.game.protocol import AimPayload

    values = {
        "session_id": server.game.session_id,
        "command_seq": 1,
        "timestamp": time.time(),
        "ttl_ms": 250.0,
        "target_id": 101,
        "dx_deg": 0.1,
        "dy_deg": 0.0,
    }
    values.update(overrides)
    return AimPayload(**values)


def _fire_payload(server, **overrides):
    import time

    from valoaim.game.protocol import FirePayload

    values = {
        "session_id": server.game.session_id,
        "command_seq": 1,
        "timestamp": time.time(),
        "ttl_ms": 250.0,
        "target_id": 101,
    }
    values.update(overrides)
    return FirePayload(**values)


def test_duplicate_aim_command_is_refused(server):
    payload = _aim_payload(server)
    assert server.game.apply_aim(payload).applied
    with pytest.raises(GameRefusedError, match="duplicate"):
        server.game.apply_aim(payload)
    assert server.game.applied == 1


def test_out_of_order_aim_command_is_refused(server):
    assert server.game.apply_aim(_aim_payload(server, command_seq=2)).applied
    with pytest.raises(GameRefusedError, match="duplicate or out-of-order"):
        server.game.apply_aim(_aim_payload(server, command_seq=1))


def test_expired_aim_command_is_refused(server):
    import time

    with pytest.raises(GameRefusedError, match="expired"):
        server.game.apply_aim(_aim_payload(server, timestamp=time.time() - 5.0, ttl_ms=100.0))


def test_future_aim_command_is_refused(server):
    import time

    with pytest.raises(GameRefusedError, match="expired"):
        server.game.apply_aim(_aim_payload(server, timestamp=time.time() + 5.0, ttl_ms=100.0))


def test_non_bot_target_is_refused(server):
    server.game.add_actor(SimulatedActor(105, "yoru", "red", True, False, True, True))
    with pytest.raises(GameRefusedError, match="not a bot"):
        server.game.apply_aim(_aim_payload(server, target_id=105))


def test_aim_requires_active_training(server, client):
    server.game.set_training(False, True)
    with pytest.raises(GameRefusedError):
        client.send_aim(AimRequest(target_id=101, dx_deg=0.1, dy_deg=0.0, t_capture=0.0))


def test_client_refuses_commands_when_cached_state_is_not_active(client):
    from dataclasses import replace
    from valoaim.game.protocol import GameTraining

    state = client.state()
    client.last_state = replace(state, training=GameTraining(active=False, authorized=True))
    with pytest.raises(GameRefusedError, match="not in an active training"):
        client.send_aim(AimRequest(target_id=101, dx_deg=0.1, dy_deg=0.0, t_capture=0.0))
    with pytest.raises(GameRefusedError, match="not in an active training"):
        client.send_fire(FireRequest(target_id=101, t_capture=0.0))


def test_fire_requires_active_training(server, client):
    server.game.set_training(False, True)
    with pytest.raises(GameRefusedError):
        client.send_fire(FireRequest(target_id=101, t_capture=0.0))


def test_fire_command_carries_sequence(server):
    ack = server.game.fire(_fire_payload(server, command_seq=7))
    assert ack.fired and ack.seq == 7


def test_client_command_sequence_increments(client):
    assert client.last_command_seq == 0
    client.send_aim(AimRequest(target_id=101, dx_deg=0.1, dy_deg=0.0, t_capture=0.0))
    client.send_fire(FireRequest(target_id=101, t_capture=0.0))
    assert client.last_command_seq == 2


def test_stale_state_sequence_is_rejected(client):
    state = client.state()
    client.last_state = replace(state, seq=state.seq + 100)
    with pytest.raises(GameProtocolError, match="stale state"):
        client.state()
    with pytest.raises(GameUnavailableError, match="unavailable"):
        client.send_aim(AimRequest(target_id=101, dx_deg=0.1, dy_deg=0.0, t_capture=0.0))


def test_reconnect_continues_command_sequence(client):
    client.send_aim(AimRequest(target_id=101, dx_deg=0.1, dy_deg=0.0, t_capture=0.0))
    assert client.last_command_seq == 1
    client.connect()
    assert client.last_command_seq == 1
    assert client.last_state is None
    client.send_aim(AimRequest(target_id=101, dx_deg=0.1, dy_deg=0.0, t_capture=0.0))
    assert client.last_command_seq == 2


def test_state_rejects_duplicate_actor_ids():
    from valoaim.game.protocol import GameActor, GameCamera, GamePlayer, GameState, GameTraining
    from valoaim.contracts import BBox, Point

    actor = GameActor(
        actor_id=1, class_name="jett", team="red", is_enemy=True, is_bot=True,
        alive=True, visible=True, screen_box=BBox(0, 0, 10, 20),
        head_screen=Point(5, 2), head_confidence=1.0, head_authoritative=True,
    )
    with pytest.raises(GameProtocolError, match="duplicate actor_id"):
        GameState(
            session_id="s", seq=1, timestamp=1.0,
            camera=GameCamera(1920, 1080, 103.0, 70.0, Point(960, 540)),
            player=GamePlayer(), training=GameTraining(True, True), actors=(actor, actor),
        )


def test_actor_rejects_negative_id():
    from valoaim.game.protocol import GameActor
    from valoaim.contracts import BBox, Point

    with pytest.raises(GameProtocolError, match="actor_id must be >= 0"):
        GameActor(
            actor_id=-1, class_name="jett", team="red", is_enemy=True, is_bot=True,
            alive=True, visible=True, screen_box=BBox(0, 0, 10, 20),
            head_screen=Point(5, 2), head_confidence=1.0, head_authoritative=True,
        )


def test_state_rejects_head_outside_viewport():
    from valoaim.game.protocol import GameActor, GameCamera, GamePlayer, GameState, GameTraining
    from valoaim.contracts import BBox, Point

    actor = GameActor(
        actor_id=1, class_name="jett", team="red", is_enemy=True, is_bot=True,
        alive=True, visible=True, screen_box=BBox(0, 0, 10, 20),
        head_screen=Point(5000, 2), head_confidence=1.0, head_authoritative=True,
    )
    with pytest.raises(GameProtocolError, match="outside the viewport"):
        GameState(
            session_id="s", seq=1, timestamp=1.0,
            camera=GameCamera(1920, 1080, 103.0, 70.0, Point(960, 540)),
            player=GamePlayer(), training=GameTraining(True, True), actors=(actor,),
        )


def test_actor_head_authoritative_is_parsed_and_defaults_false():
    from valoaim.game.protocol import GameActor

    raw = {
        "actor_id": 1,
        "class_name": "jett",
        "team": "red",
        "is_enemy": True,
        "is_bot": True,
        "alive": True,
        "visible": True,
        "screen_box": [0.0, 0.0, 10.0, 20.0],
        "head_screen": [5.0, 2.0],
        "head_confidence": 1.0,
    }
    assert GameActor.from_dict(raw).head_authoritative is False
    raw["head_authoritative"] = True
    assert GameActor.from_dict(raw).head_authoritative is True


def test_command_envelope_rejects_missing_or_invalid_fields():
    from valoaim.game.protocol import AimPayload, FirePayload

    with pytest.raises(GameProtocolError):
        AimPayload.from_dict({"session_id": "x"})
    with pytest.raises(GameProtocolError):
        FirePayload.from_dict({"session_id": "x"})
    with pytest.raises(GameProtocolError, match="45"):
        _aim_payload_for_validation(dx_deg=46.0)
    with pytest.raises(GameProtocolError, match="ttl_ms"):
        _aim_payload_for_validation(ttl_ms=5000.0)
    with pytest.raises(GameProtocolError, match="command_seq"):
        _aim_payload_for_validation(command_seq=0)
    with pytest.raises(GameProtocolError, match="command_seq"):
        _aim_payload_for_validation(command_seq=1.5)
    with pytest.raises(GameProtocolError, match="target_id"):
        _aim_payload_for_validation(target_id=True)


def _aim_payload_for_validation(**overrides):
    import time

    from valoaim.game.protocol import AimPayload

    values = {
        "session_id": "s",
        "command_seq": 1,
        "timestamp": time.time(),
        "ttl_ms": 250.0,
        "target_id": 1,
        "dx_deg": 0.1,
        "dy_deg": 0.0,
    }
    values.update(overrides)
    return AimPayload(**values)


def test_stale_state_timestamp_is_rejected(client, server, monkeypatch):
    import time

    original = server.game.state

    def stale_state():
        return replace(original(), timestamp=time.time() - 10.0)

    monkeypatch.setattr(server.game, "state", stale_state)
    with pytest.raises(GameProtocolError, match="timestamp is not fresh"):
        client.state()
    assert not client.connected


def test_stale_cached_state_blocks_commands(client):
    import time

    state = client.state()
    client.last_state = replace(state, timestamp=time.time() - 10.0)
    with pytest.raises(GameUnavailableError, match="cached game state is stale"):
        client.send_aim(AimRequest(target_id=101, dx_deg=0.1, dy_deg=0.0, t_capture=0.0))
    with pytest.raises(GameUnavailableError, match="cached game state is stale"):
        client.send_fire(FireRequest(target_id=101, t_capture=0.0))
