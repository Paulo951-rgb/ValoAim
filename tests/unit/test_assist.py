from aimlab.contracts import AssistState, TargetMode, TargetState
from aimlab.control.assist import AssistStateMachine


def valid_target():
    return TargetState(mode=TargetMode.AUTO, t_capture=0.0, track_id=1, head_x=10, head_y=10, conf=0.9, valid=True)


def invalid(reason):
    return TargetState(mode=TargetMode.AUTO, t_capture=0.0, valid=False, reason=reason)


def test_inactive_when_disabled():
    sm = AssistStateMachine()
    assert sm.update(player_hold=True, target=valid_target(), stale=False, enabled=False) == AssistState.INACTIVE


def test_invalid_target_state():
    sm = AssistStateMachine()
    assert sm.update(player_hold=True, target=invalid("no_candidates"), stale=False) == AssistState.INVALID_TARGET


def test_target_lost_state():
    sm = AssistStateMachine()
    assert sm.update(player_hold=True, target=invalid("target_lost"), stale=False) == AssistState.TARGET_LOST


def test_available_without_hold():
    sm = AssistStateMachine(require_player_hold=True)
    assert sm.update(player_hold=False, target=valid_target(), stale=False) == AssistState.AVAILABLE


def test_active_with_hold():
    sm = AssistStateMachine(require_player_hold=True)
    assert sm.update(player_hold=True, target=valid_target(), stale=False) == AssistState.ACTIVE
    assert sm.is_active


def test_stale_blocks_activation():
    sm = AssistStateMachine(require_player_hold=True)
    assert sm.update(player_hold=True, target=valid_target(), stale=True) == AssistState.AVAILABLE
