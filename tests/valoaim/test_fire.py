from __future__ import annotations

from dataclasses import replace

from valoaim.contracts import FireStatus, HeadEstimate, HeadMethod, TargetState
from valoaim.fire.controller import FireConfig, TrainingFireController
from valoaim.game.protocol import GamePlayer, GameTraining

TRAINING = GameTraining(active=True, authorized=True)
PLAYER = GamePlayer(alive=True, team="blue", can_fire=True, reloading=False, ammo=30)


def target(conf=0.9, valid=True, distance=10.0, is_bot=None):
    return TargetState(
        valid=valid, t_capture=0.0, track_id=1,
        head=HeadEstimate(100.0, 100.0, conf, HeadMethod.NATIVE, True),
        distance_px=10.0, distance_m=distance, reason="selected",
        class_name="yoru", native_actor_id=101, is_bot=is_bot,
    )


def controller(**kwargs):
    base = dict(enabled=True, fire_interval_s=0.12, min_head_confidence=0.3, max_distance_m=40.0)
    base.update(kwargs)
    return TrainingFireController(FireConfig(**base))


def update(ctrl, tgt=None, training=TRAINING, player=PLAYER, now=0.0, enabled=None):
    return ctrl.update(
        target=tgt if tgt is not None else target(),
        training=training, player=player, now=now, enabled=enabled,
    )


def test_disabled_by_default():
    assert update(controller(enabled=False)).status is FireStatus.DISABLED


def test_training_required():
    decision = update(controller(), training=GameTraining(active=False, authorized=False))
    assert decision.status is FireStatus.NOT_TRAINING
    decision = update(controller(), training=GameTraining(active=True, authorized=False))
    assert decision.status is FireStatus.NOT_TRAINING


def test_no_target():
    decision = update(controller(), tgt=TargetState(valid=False, t_capture=0.0, reason="target_lost"))
    assert decision.status is FireStatus.NO_TARGET


def test_missing_native_actor_id_is_refused():
    decision = update(controller(), tgt=replace(target(), native_actor_id=None))
    assert decision.status is FireStatus.TARGET_INVALID
    assert decision.reason == "native_actor_id_missing"
    assert not decision.should_fire


def test_unreliable_head_is_refused():
    assert update(controller(), tgt=target(conf=0.1)).status is FireStatus.TARGET_INVALID


def test_far_target_is_refused():
    assert update(controller(), tgt=target(distance=50.0)).status is FireStatus.TARGET_INVALID


def test_dead_player_is_refused():
    player = GamePlayer(alive=False, can_fire=True, reloading=False, ammo=30)
    assert update(controller(), player=player).status is FireStatus.WEAPON_BLOCKED


def test_weapon_blocked_is_refused():
    player = GamePlayer(alive=True, can_fire=False, reloading=False, ammo=30)
    assert update(controller(), player=player).status is FireStatus.WEAPON_BLOCKED


def test_reloading_is_refused():
    player = GamePlayer(alive=True, can_fire=True, reloading=True, ammo=30)
    assert update(controller(), player=player).status is FireStatus.WEAPON_BLOCKED


def test_no_ammo_is_refused():
    player = GamePlayer(alive=True, can_fire=True, reloading=False, ammo=0)
    assert update(controller(), player=player).status is FireStatus.NO_AMMO


def test_native_target_without_distance_is_refused():
    decision = update(controller(), tgt=replace(target(), distance_m=None))
    assert decision.status is FireStatus.TARGET_INVALID
    assert decision.reason == "distance_unknown"


def test_ready_request_uses_native_actor_id():
    decision = update(controller())
    assert decision.status is FireStatus.READY
    assert decision.should_fire
    assert decision.request is not None
    assert decision.request.target_id == 101


def test_refused_attempt_still_respects_cadence():
    ctrl = controller(fire_interval_s=0.2)
    ctrl.mark_attempt(0.0)
    assert update(ctrl, now=0.05).status is FireStatus.COOLDOWN
    assert ctrl.shots_requested == 0
    assert update(ctrl, now=0.25).status is FireStatus.READY


def test_cooldown_is_enforced():
    ctrl = controller(fire_interval_s=0.2)
    assert update(ctrl, now=0.0).status is FireStatus.READY
    ctrl.mark_fired(0.0)
    assert update(ctrl, now=0.05).status is FireStatus.COOLDOWN
    assert update(ctrl, now=0.25).status is FireStatus.READY
    assert ctrl.shots_requested == 1


def test_non_bot_target_is_refused():
    decision = update(controller(), tgt=target(is_bot=False))
    assert decision.status is FireStatus.TARGET_INVALID
    assert decision.reason == "not_bot"


def test_invisible_target_is_refused():
    decision = update(controller(), tgt=replace(target(), visible=False))
    assert decision.status is FireStatus.TARGET_INVALID
    assert decision.reason == "not_visible"
