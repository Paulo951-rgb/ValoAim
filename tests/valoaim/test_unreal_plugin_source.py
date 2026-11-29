"""Static regression checks for the Unreal bridge source.

These tests do not compile the plugin and do not claim it runs in Unreal. They
guard the contract fixes found during the v2 audit: HTTP handler signatures,
game-thread lifetime, command ordering/expiry, bot/training guards and honest
head confidence.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLUGIN = ROOT / "unreal" / "ValoAimBridge" / "Source" / "ValoAimBridge"


def _read(relative: str) -> str:
    return (PLUGIN / relative).read_text(encoding="utf-8")


def test_http_handlers_use_engine_result_callback():
    header = _read("Public/ValoAimBridgeSubsystem.h")
    source = _read("Private/ValoAimBridgeSubsystem.cpp")
    assert "const FHttpResultCallback& OnComplete" in header
    assert "const FHttpServerResponse*&" not in header
    assert "const FHttpServerResponse*&" not in source
    assert "FHttpResultCallback" in header
    assert "TPair<FString, FString>& Header" in source
    assert "EHttpServerResponseCodes::Unauthorized" in source
    assert "EHttpServerResponseCodes::ServiceUnavailable" in source


def test_http_response_is_unique_pointer():
    source = _read("Private/ValoAimBridgeSubsystem.cpp")
    assert "TUniquePtr<FHttpServerResponse>" in source
    assert "FHttpServerResponse::Create(Body" in source
    assert "OnComplete(JsonResponse(" in source


def test_routes_are_stored_and_unbound():
    source = _read("Private/ValoAimBridgeSubsystem.cpp")
    assert "TArray<FHttpRouteHandle> RouteHandles" in _read("Public/ValoAimBridgeSubsystem.h")
    assert "RouteHandles.Add(Handle)" in source
    assert "Router->UnbindRoute(Handle)" in source


def test_game_thread_work_uses_owned_promise_state():
    source = _read("Private/ValoAimBridgeSubsystem.cpp")
    assert "TPromise<FGameThreadOutcome>" in source
    assert "TFuture<FGameThreadOutcome>" in source
    assert "TSharedPtr<FGameThreadState> State" in source
    assert "State->Promise.SetValue(MoveTemp(Outcome))" in source
    assert "FScopeLock Lock(&State->Lock)" in source
    assert "&bApplied" not in source
    assert "&bFired" not in source


def test_aim_and_fire_require_active_authorized_training_and_bot():
    source = _read("Private/ValoAimBridgeSubsystem.cpp")
    assert "Execute_IsTrainingRangeActive(Provider)" in source
    assert "Execute_IsTrainingRangeAuthorized(Provider)" in source
    assert "Target.IsUsableForAssist()" in source
    assert "bIsBot" in _read("Public/ValoAimTypes.h")
    assert "duplicate or out-of-order command" in source
    assert "command expired" in source
    assert 'TEXT("last_command_seq")' in source


def test_fire_checks_weapon_and_player_state():
    source = _read("Private/ValoAimBridgeSubsystem.cpp")
    assert "Execute_GetValoAimPlayerState" in source
    assert "Execute_GetValoAimWeaponState" in source
    assert "Weapon.bReloading" in source
    assert "Weapon.Ammo" in source


def test_components_guard_training_and_provider_interface():
    assist = _read("Private/ValoAimAimAssistComponent.cpp")
    fire = _read("Private/ValoAimTrainingFireComponent.cpp")
    for source in (assist, fire):
        assert "FindValoAimProvider" in source
        assert "Execute_IsTrainingRangeActive" in source
        assert "Execute_IsTrainingRangeAuthorized" in source
    assert "external command expired" in assist
    assert "Execute_GetValoAimPlayerState" in fire


def test_head_confidence_is_not_fabricated():
    types = _read("Public/ValoAimTypes.h")
    target = _read("Private/ValoAimTargetComponent.cpp")
    assert "bHeadAuthoritative" in types
    assert "bHeadFromSocket" in target
    assert "bHeadFromSocket ? 1.0f : 0.5f" in target


def test_external_aim_revalidates_target_every_tick():
    assist = _read("Private/ValoAimAimAssistComponent.cpp")
    header = _read("Public/ValoAimAimAssistComponent.h")
    assert "ApplyExternalCorrection(int32 TargetId" in header
    assert "ExternalTargetId" in assist
    assert "external target invalid" in assist
    assert "Execute_GetValoAimTargets" in assist


def test_distance_is_optional_and_not_fabricated():
    types = _read("Public/ValoAimTypes.h")
    target = _read("Private/ValoAimTargetComponent.cpp")
    source = _read("Private/ValoAimBridgeSubsystem.cpp")
    assert "bHasDistance" in types
    assert "OutData.bHasDistance = true" in target
    assert 'Actor->SetField(TEXT("distance_m"), MakeShared<FJsonValueNull>())' in source


def test_no_invented_crosshair_or_fov():
    assist = _read("Private/ValoAimAimAssistComponent.cpp")
    fire = _read("Private/ValoAimTrainingFireComponent.cpp")
    for source in (assist, fire):
        assert "provider returned no valid crosshair" in source
        assert "Crosshair = FVector2D(Width * 0.5f" not in source
    assert "no camera manager or horizontal FOV" in assist


def test_safe_target_component_defaults():
    header = _read("Public/ValoAimTargetComponent.h")
    assert "bool bIsEnemy = false;" in header
    assert "bool bIsBot = false;" in header
    assert "bool bAlive = false;" in header
    assert 'FString Team;' in header


def test_provider_lookup_covers_game_state_and_actors():
    lookup = _read("Public/ValoAimProviderLookup.h")
    assert "World->GetGameState()" in lookup
    assert "TActorIterator<AActor>" in lookup


def test_camera_actions_are_local_only():
    assist = _read("Private/ValoAimAimAssistComponent.cpp")
    fire = _read("Private/ValoAimTrainingFireComponent.cpp")
    assert "IsLocalController()" in assist
    assert "IsLocalController()" in fire


def test_plugin_docs_require_loopback_listener():
    readme = (PLUGIN.parents[1] / "README.md").read_text(encoding="utf-8")
    assert "DefaultBindAddress=127.0.0.1" in readme
    assert "netstat" in readme
