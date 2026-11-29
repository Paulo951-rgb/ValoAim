#include "ValoAimBridgeSubsystem.h"

#include "Async/Async.h"
#include "Async/Future.h"
#include "Engine/GameInstance.h"
#include "Engine/World.h"
#include "GameFramework/Pawn.h"
#include "GameFramework/PlayerController.h"
#include "HAL/PlatformProcess.h"
#include "HAL/PlatformTime.h"
#include "HttpPath.h"
#include "HttpServerModule.h"
#include "HttpServerRequest.h"
#include "HttpServerResponse.h"
#include "Json.h"
#include "Misc/DateTime.h"
#include "Misc/FileHelper.h"
#include "Templates/Function.h"

#include <atomic>
#include "ValoAimAimAssistComponent.h"
#include "ValoAimProviderLookup.h"
#include "ValoAimTargetProvider.h"

namespace
{
    struct FGameThreadOutcome
    {
        bool bCompleted = false;
        bool bOk = false;
        bool bRefused = false;
        FString Text;
        FString Reason;
    };

    struct FGameThreadState
    {
        TPromise<FGameThreadOutcome> Promise;
        FCriticalSection Lock;
        bool bCompleted = false;
    };

    /**
     * Run Work on the game thread with a bounded wait. The promise owns the
     * result state, so a late game-thread task can never write to a dead stack
     * frame after the HTTP timeout.
     */
    FGameThreadOutcome RunOnGameThread(TFunction<FGameThreadOutcome()> Work, double TimeoutSeconds)
    {
        if (IsInGameThread())
        {
            FGameThreadOutcome Outcome = Work();
            Outcome.bCompleted = true;
            return Outcome;
        }

        // TFunction (used by AsyncTask) requires a copyable callable. The lock
        // makes the timeout and the game-thread work mutually exclusive: after
        // the HTTP thread returns a timeout, no late aim/fire command can apply.
        TSharedPtr<FGameThreadState> State = MakeShared<FGameThreadState>();
        TFuture<FGameThreadOutcome> Future = State->Promise.GetFuture();
        AsyncTask(ENamedThreads::GameThread,
            [State, Work = MoveTemp(Work)]() mutable
            {
                FScopeLock Lock(&State->Lock);
                if (State->bCompleted)
                {
                    return;
                }
                FGameThreadOutcome Outcome = Work();
                Outcome.bCompleted = true;
                State->bCompleted = true;
                State->Promise.SetValue(MoveTemp(Outcome));
            });

        const FTimespan Timeout = FTimespan::FromSeconds(FMath::Max(0.01, TimeoutSeconds));
        if (Future.WaitFor(Timeout))
        {
            return Future.Get();
        }

        // If the game thread is still inside Work, wait for it rather than
        // returning a timeout and letting the command land afterwards.
        FScopeLock Lock(&State->Lock);
        if (State->bCompleted)
        {
            return Future.Get();
        }
        FGameThreadOutcome TimedOut;
        TimedOut.bCompleted = false;
        TimedOut.bOk = false;
        TimedOut.Reason = TEXT("game thread timeout");
        State->bCompleted = true;
        State->Promise.SetValue(TimedOut);
        return TimedOut;
    }

    double WallClockSeconds()
    {
        const FDateTime Now = FDateTime::UtcNow();
        return static_cast<double>(Now.ToUnixTimestamp()) +
               static_cast<double>(Now.GetMillisecond()) / 1000.0;
    }

    FString HeaderValue(const FHttpServerRequest& Request, const FString& Name)
    {
        for (const TPair<FString, FString>& Header : Request.Headers)
        {
            if (Header.Key.Equals(Name, ESearchCase::IgnoreCase))
            {
                return Header.Value;
            }
        }
        return FString();
    }

    bool ParseBody(const FHttpServerRequest& Request, TSharedPtr<FJsonObject>& OutJson)
    {
        if (Request.Body.Num() == 0 || Request.Body.Num() > 64 * 1024)
        {
            return false;
        }
        FString Body;
        if (!FFileHelper::BufferToString(Body, Request.Body.GetData(), Request.Body.Num()))
        {
            return false;
        }
        const TSharedRef<TJsonReader<>> Reader = TJsonReaderFactory<>::Create(Body);
        return FJsonSerializer::Deserialize(Reader, OutJson) && OutJson.IsValid();
    }

    FString Serialize(const TSharedPtr<FJsonObject>& Object)
    {
        FString Out;
        const TSharedRef<TJsonWriter<>> Writer = TJsonWriterFactory<>::Create(&Out);
        FJsonSerializer::Serialize(Object.ToSharedRef(), Writer);
        return Out;
    }

    TUniquePtr<FHttpServerResponse> JsonResponse(const FString& Body, EHttpServerResponseCodes Code)
    {
        TUniquePtr<FHttpServerResponse> Response =
            FHttpServerResponse::Create(Body, TEXT("application/json"));
        if (Response.IsValid())
        {
            Response->Code = Code;
        }
        return Response;
    }

    void SendJson(const FHttpResultCallback& OnComplete, const FString& Body, EHttpServerResponseCodes Code)
    {
        OnComplete(JsonResponse(Body, Code));
    }

    TArray<TSharedPtr<FJsonValue>> Vector2Json(const FVector2D& Value)
    {
        TArray<TSharedPtr<FJsonValue>> Array;
        Array.Add(MakeShared<FJsonValueNumber>(Value.X));
        Array.Add(MakeShared<FJsonValueNumber>(Value.Y));
        return Array;
    }
}

void UValoAimBridgeSubsystem::Initialize(FSubsystemCollectionBase& Collection)
{
    Super::Initialize(Collection);
    if (bAutoStart)
    {
        StartBridge();
    }
}

void UValoAimBridgeSubsystem::Deinitialize()
{
    StopBridge();
    Super::Deinitialize();
}

void UValoAimBridgeSubsystem::ResetSessionState()
{
    Sequence = 0;
    LastCommandSeq = 0;
    FireCount = 0;
    LastFireTime = -1000.0;
    AimTimes.Reset();
}

void UValoAimBridgeSubsystem::StartBridge()
{
    if (Router.IsValid())
    {
        return;
    }
    if (bRequireToken && Token.IsEmpty())
    {
        UE_LOG(LogTemp, Error, TEXT("ValoAim bridge: token is required but empty; bridge not started"));
        return;
    }
    if (Port < 1 || Port > 65535)
    {
        UE_LOG(LogTemp, Error, TEXT("ValoAim bridge: invalid port %d"), Port);
        return;
    }
    // Get() loads the HTTPServer module on first use; StartBridge runs on the
    // game thread (Initialize or a Blueprint call).
    FHttpServerModule& Module = FHttpServerModule::Get();
    Router = Module.GetHttpRouter(static_cast<uint32>(Port));
    if (!Router.IsValid())
    {
        UE_LOG(LogTemp, Error, TEXT("ValoAim bridge: cannot bind 127.0.0.1:%d"), Port);
        return;
    }

    ResetSessionState();
    SessionId = FGuid::NewGuid().ToString(EGuidFormats::Digits).Left(16);

    auto Bind = [this](const TCHAR* Path, EHttpServerRequestVerbs Verb, FHttpRequestHandler Handler)
    {
        FHttpRouteHandle Handle = Router->BindRoute(FHttpPath(FString(Path)), Verb, MoveTemp(Handler));
        if (Handle.IsValid())
        {
            RouteHandles.Add(Handle);
        }
        return Handle.IsValid();
    };

    const bool bBound =
        Bind(TEXT("/valoaim/v2/hello"), EHttpServerRequestVerbs::VERB_GET,
            FHttpRequestHandler::CreateUObject(this, &UValoAimBridgeSubsystem::HandleHello)) &&
        Bind(TEXT("/valoaim/v2/state"), EHttpServerRequestVerbs::VERB_GET,
            FHttpRequestHandler::CreateUObject(this, &UValoAimBridgeSubsystem::HandleState)) &&
        Bind(TEXT("/valoaim/v2/aim"), EHttpServerRequestVerbs::VERB_POST,
            FHttpRequestHandler::CreateUObject(this, &UValoAimBridgeSubsystem::HandleAim)) &&
        Bind(TEXT("/valoaim/v2/fire"), EHttpServerRequestVerbs::VERB_POST,
            FHttpRequestHandler::CreateUObject(this, &UValoAimBridgeSubsystem::HandleFire)) &&
        Bind(TEXT("/valoaim/v2/health"), EHttpServerRequestVerbs::VERB_GET,
            FHttpRequestHandler::CreateUObject(this, &UValoAimBridgeSubsystem::HandleHealth));

    if (!bBound)
    {
        UE_LOG(LogTemp, Error, TEXT("ValoAim bridge: failed to bind one or more routes"));
        StopBridge();
        return;
    }

    // FHttpServerModule binds using the project's HTTPServer.Listeners config.
    // Set it to 127.0.0.1:<Port>; this module cannot override the bind address.
    Module.StartAllListeners();
    UE_LOG(LogTemp, Log, TEXT("ValoAim bridge requested on 127.0.0.1:%d (verify HTTPServer.Listeners)"), Port);
}

void UValoAimBridgeSubsystem::StopBridge()
{
    if (Router.IsValid())
    {
        for (const FHttpRouteHandle& Handle : RouteHandles)
        {
            if (Handle.IsValid())
            {
                Router->UnbindRoute(Handle);
            }
        }
        // StopAllListeners is the only public stop API. If another plugin shares
        // the HTTPServer module, it must restart its listener after this stops.
        if (FHttpServerModule::IsAvailable())
        {
            FHttpServerModule::Get().StopAllListeners();
        }
        Router.Reset();
    }
    RouteHandles.Reset();
    SessionId.Empty();
    ResetSessionState();
}

bool UValoAimBridgeSubsystem::ValidateAuth(const FHttpServerRequest& Request) const
{
    if (!bRequireToken)
    {
        return true;
    }
    return HeaderValue(Request, TEXT("Authorization")) == FString::Printf(TEXT("Bearer %s"), *Token);
}

bool UValoAimBridgeSubsystem::ValidateSession(const FHttpServerRequest& Request) const
{
    return !SessionId.IsEmpty() && HeaderValue(Request, TEXT("X-ValoAim-Session")) == SessionId;
}

UObject* UValoAimBridgeSubsystem::FindProviderObject() const
{
    UWorld* World = GetGameInstance() ? GetGameInstance()->GetWorld() : nullptr;
    return FindValoAimProvider(World);
}

bool UValoAimBridgeSubsystem::BuildHelloJson(FString& OutBody, FString& OutReason)
{
    bool bActive = false;
    bool bAuthorized = false;
    if (UObject* Provider = FindProviderObject())
    {
        bActive = IValoAimTargetProvider::Execute_IsTrainingRangeActive(Provider);
        bAuthorized = IValoAimTargetProvider::Execute_IsTrainingRangeAuthorized(Provider);
    }

    TSharedPtr<FJsonObject> Root = MakeShared<FJsonObject>();
    Root->SetStringField(TEXT("protocol"), TEXT("valoaim.game.v2"));
    Root->SetNumberField(TEXT("protocol_version"), 2);
    Root->SetStringField(TEXT("game_version"), TEXT("unreal-bridge-2.1"));
    Root->SetStringField(TEXT("session_id"), SessionId);
    Root->SetNumberField(TEXT("server_time"), WallClockSeconds());
    Root->SetBoolField(TEXT("training_mode"), bActive);
    Root->SetBoolField(TEXT("training_authorized"), bAuthorized);
    Root->SetStringField(TEXT("game_name"), TEXT("Unreal training range"));
    Root->SetNumberField(TEXT("last_command_seq"), LastCommandSeq);

    TArray<TSharedPtr<FJsonValue>> Capabilities;
    Capabilities.Add(MakeShared<FJsonValueString>(TEXT("state")));
    Capabilities.Add(MakeShared<FJsonValueString>(TEXT("aim")));
    Capabilities.Add(MakeShared<FJsonValueString>(TEXT("fire")));
    Capabilities.Add(MakeShared<FJsonValueString>(TEXT("head_projection")));
    Capabilities.Add(MakeShared<FJsonValueString>(TEXT("head_authoritative")));
    Capabilities.Add(MakeShared<FJsonValueString>(TEXT("visibility")));
    Capabilities.Add(MakeShared<FJsonValueString>(TEXT("bot_filter")));
    Capabilities.Add(MakeShared<FJsonValueString>(TEXT("command_envelope")));
    Root->SetArrayField(TEXT("capabilities"), Capabilities);

    OutBody = Serialize(Root);
    OutReason = TEXT("ok");
    return true;
}

bool UValoAimBridgeSubsystem::BuildStateJson(FString& OutBody, FString& OutReason)
{
    UWorld* World = GetGameInstance() ? GetGameInstance()->GetWorld() : nullptr;
    UObject* Provider = FindProviderObject();
    if (!Provider)
    {
        OutReason = TEXT("no IValoAimTargetProvider");
        return false;
    }

    TArray<FValoAimTargetData> Targets;
    IValoAimTargetProvider::Execute_GetValoAimTargets(Provider, Targets);
    FValoAimCameraData Camera = IValoAimTargetProvider::Execute_GetValoAimCamera(Provider);
    if (Camera.Width <= 0 || Camera.Height <= 0)
    {
        OutReason = TEXT("provider returned an invalid camera viewport");
        return false;
    }
    if (!(Camera.HorizontalFovDegrees > 1.0f && Camera.HorizontalFovDegrees < 179.0f))
    {
        OutReason = TEXT("provider returned an invalid horizontal FOV");
        return false;
    }
    if (Camera.VerticalFovDegrees > 0.0f &&
        !(Camera.VerticalFovDegrees > 1.0f && Camera.VerticalFovDegrees < 179.0f))
    {
        OutReason = TEXT("provider returned an invalid vertical FOV");
        return false;
    }
    if (!FMath::IsFinite(Camera.Crosshair.X) || !FMath::IsFinite(Camera.Crosshair.Y) ||
        Camera.Crosshair.IsNearlyZero() ||
        Camera.Crosshair.X < 0.0f || Camera.Crosshair.X >= Camera.Width ||
        Camera.Crosshair.Y < 0.0f || Camera.Crosshair.Y >= Camera.Height)
    {
        OutReason = TEXT("provider returned a crosshair outside the viewport");
        return false;
    }

    const bool bActive = IValoAimTargetProvider::Execute_IsTrainingRangeActive(Provider);
    const bool bAuthorized = IValoAimTargetProvider::Execute_IsTrainingRangeAuthorized(Provider);
    const FValoAimPlayerState PlayerState =
        IValoAimTargetProvider::Execute_GetValoAimPlayerState(Provider);

    TSharedPtr<FJsonObject> Root = MakeShared<FJsonObject>();
    Root->SetStringField(TEXT("session_id"), SessionId);
    Root->SetNumberField(TEXT("seq"), ++Sequence);
    Root->SetNumberField(TEXT("timestamp"), WallClockSeconds());
    Root->SetStringField(TEXT("map_name"), World ? World->GetMapName() : TEXT(""));
    Root->SetStringField(TEXT("game_name"), TEXT("Unreal training range"));

    TSharedPtr<FJsonObject> CameraJson = MakeShared<FJsonObject>();
    CameraJson->SetNumberField(TEXT("width"), Camera.Width);
    CameraJson->SetNumberField(TEXT("height"), Camera.Height);
    CameraJson->SetNumberField(TEXT("fov_h_deg"), Camera.HorizontalFovDegrees);
    if (Camera.VerticalFovDegrees > 0.0f)
    {
        CameraJson->SetNumberField(TEXT("fov_v_deg"), Camera.VerticalFovDegrees);
    }
    else
    {
        CameraJson->SetField(TEXT("fov_v_deg"), MakeShared<FJsonValueNull>());
    }
    CameraJson->SetArrayField(TEXT("crosshair"), Vector2Json(Camera.Crosshair));
    Root->SetObjectField(TEXT("camera"), CameraJson);

    TSharedPtr<FJsonObject> PlayerJson = MakeShared<FJsonObject>();
    bool bCanFire = false;
    bool bReloading = false;
    int32 Ammo = 0;
    if (World)
    {
        if (APlayerController* Controller = World->GetFirstPlayerController())
        {
            if (APawn* Pawn = Controller->GetPawn())
            {
                if (Pawn->GetClass()->ImplementsInterface(UValoAimWeaponUser::StaticClass()))
                {
                    const FValoAimWeaponState Weapon =
                        IValoAimWeaponUser::Execute_GetValoAimWeaponState(Pawn);
                    bCanFire = Weapon.bCanFire;
                    bReloading = Weapon.bReloading;
                    Ammo = Weapon.Ammo;
                }
            }
        }
    }
    PlayerJson->SetBoolField(TEXT("alive"), PlayerState.bAlive);
    PlayerJson->SetStringField(TEXT("team"), PlayerState.Team);
    PlayerJson->SetBoolField(TEXT("can_fire"), bCanFire);
    PlayerJson->SetBoolField(TEXT("reloading"), bReloading);
    PlayerJson->SetNumberField(TEXT("ammo"), Ammo);
    Root->SetObjectField(TEXT("player"), PlayerJson);

    TSharedPtr<FJsonObject> TrainingJson = MakeShared<FJsonObject>();
    TrainingJson->SetBoolField(TEXT("active"), bActive);
    TrainingJson->SetBoolField(TEXT("authorized"), bAuthorized);
    Root->SetObjectField(TEXT("training"), TrainingJson);

    TArray<TSharedPtr<FJsonValue>> Actors;
    TSet<int32> SeenActorIds;
    for (const FValoAimTargetData& Target : Targets)
    {
        if (Target.ActorId == INDEX_NONE || SeenActorIds.Contains(Target.ActorId) ||
            !FMath::IsFinite(Target.ScreenBoxOrigin.X) || !FMath::IsFinite(Target.ScreenBoxOrigin.Y) ||
            !FMath::IsFinite(Target.ScreenBoxSize.X) || !FMath::IsFinite(Target.ScreenBoxSize.Y) ||
            Target.ScreenBoxSize.X <= 0.0f || Target.ScreenBoxSize.Y <= 0.0f)
        {
            continue;
        }
        if (!FMath::IsFinite(Target.HeadConfidence) ||
            Target.HeadConfidence < 0.0f || Target.HeadConfidence > 1.0f ||
            !FMath::IsFinite(Target.HeadScreen.X) || !FMath::IsFinite(Target.HeadScreen.Y))
        {
            continue;
        }
        if (Target.bHasDistance &&
            (!FMath::IsFinite(Target.DistanceMeters) || Target.DistanceMeters < 0.0f))
        {
            continue;
        }
        if (Target.HeadConfidence > 0.0f &&
            (Target.HeadScreen.X < 0.0f || Target.HeadScreen.Y < 0.0f ||
             Target.HeadScreen.X >= Camera.Width || Target.HeadScreen.Y >= Camera.Height))
        {
            continue;
        }
        SeenActorIds.Add(Target.ActorId);
        TSharedPtr<FJsonObject> Actor = MakeShared<FJsonObject>();
        Actor->SetNumberField(TEXT("actor_id"), Target.ActorId);
        Actor->SetStringField(TEXT("class_name"), Target.CharacterName.ToLower());
        Actor->SetStringField(TEXT("team"), Target.Team);
        Actor->SetBoolField(TEXT("is_enemy"), Target.bIsEnemy);
        Actor->SetBoolField(TEXT("is_bot"), Target.bIsBot);
        Actor->SetBoolField(TEXT("alive"), Target.bAlive);
        Actor->SetBoolField(TEXT("visible"), Target.bVisible);
        TArray<TSharedPtr<FJsonValue>> Box;
        Box.Add(MakeShared<FJsonValueNumber>(Target.ScreenBoxOrigin.X));
        Box.Add(MakeShared<FJsonValueNumber>(Target.ScreenBoxOrigin.Y));
        Box.Add(MakeShared<FJsonValueNumber>(Target.ScreenBoxSize.X));
        Box.Add(MakeShared<FJsonValueNumber>(Target.ScreenBoxSize.Y));
        Actor->SetArrayField(TEXT("screen_box"), Box);
        Actor->SetArrayField(TEXT("head_screen"), Vector2Json(Target.HeadScreen));
        Actor->SetNumberField(TEXT("head_confidence"), Target.HeadConfidence);
        Actor->SetBoolField(TEXT("head_authoritative"), Target.bHeadAuthoritative);
        if (Target.bHasDistance)
        {
            Actor->SetNumberField(TEXT("distance_m"), Target.DistanceMeters);
        }
        else
        {
            Actor->SetField(TEXT("distance_m"), MakeShared<FJsonValueNull>());
        }
        Actors.Add(MakeShared<FJsonValueObject>(Actor));
    }
    Root->SetArrayField(TEXT("actors"), Actors);

    OutBody = Serialize(Root);
    OutReason = TEXT("ok");
    return true;
}

bool UValoAimBridgeSubsystem::FindTarget(int32 ActorId, FValoAimTargetData& OutTarget) const
{
    UObject* Provider = FindProviderObject();
    if (!Provider)
    {
        return false;
    }
    TArray<FValoAimTargetData> Targets;
    IValoAimTargetProvider::Execute_GetValoAimTargets(Provider, Targets);
    for (const FValoAimTargetData& Target : Targets)
    {
        if (Target.ActorId == ActorId)
        {
            OutTarget = Target;
            return true;
        }
    }
    return false;
}

bool UValoAimBridgeSubsystem::ValidateCommand(int32 CommandSeq, double Timestamp, double TtlMs,
                                              FString& OutReason)
{
    if (CommandSeq < 1)
    {
        OutReason = TEXT("invalid command sequence");
        return false;
    }
    if (CommandSeq <= LastCommandSeq)
    {
        OutReason = TEXT("duplicate or out-of-order command");
        return false;
    }
    if (!FMath::IsFinite(Timestamp) || !FMath::IsFinite(TtlMs))
    {
        OutReason = TEXT("non-finite command timestamp");
        return false;
    }
    if (TtlMs < 1.0 || TtlMs > 2000.0)
    {
        OutReason = TEXT("invalid command TTL");
        return false;
    }
    const double AgeSeconds = WallClockSeconds() - Timestamp;
    if (AgeSeconds < -0.5 || AgeSeconds > TtlMs / 1000.0)
    {
        OutReason = TEXT("command expired");
        return false;
    }
    LastCommandSeq = CommandSeq;
    return true;
}

bool UValoAimBridgeSubsystem::ApplyAim(int32 ActorId, int32 CommandSeq, double Timestamp, double TtlMs,
                                       float Yaw, float Pitch, FString& OutReason)
{
    UObject* Provider = FindProviderObject();
    if (!Provider ||
        !IValoAimTargetProvider::Execute_IsTrainingRangeActive(Provider) ||
        !IValoAimTargetProvider::Execute_IsTrainingRangeAuthorized(Provider))
    {
        OutReason = TEXT("training not active or not authorized");
        return false;
    }
    if (!ValidateCommand(CommandSeq, Timestamp, TtlMs, OutReason))
    {
        return false;
    }
    if (!FMath::IsFinite(Yaw) || !FMath::IsFinite(Pitch) ||
        FMath::Abs(Yaw) > MaxCommandDegrees || FMath::Abs(Pitch) > MaxCommandDegrees)
    {
        OutReason = TEXT("invalid correction amplitude");
        return false;
    }

    FValoAimTargetData Target;
    if (!FindTarget(ActorId, Target) || !Target.IsUsableForAssist() ||
        Target.HeadConfidence < MinHeadConfidence || Target.DistanceMeters > MaxAimDistanceMeters)
    {
        OutReason = TEXT("target is not a valid visible bot");
        return false;
    }

    UWorld* World = GetGameInstance() ? GetGameInstance()->GetWorld() : nullptr;
    APlayerController* Controller = World ? World->GetFirstPlayerController() : nullptr;
    if (!Controller)
    {
        OutReason = TEXT("no player controller");
        return false;
    }
    UValoAimAimAssistComponent* Assist = Controller->FindComponentByClass<UValoAimAimAssistComponent>();
    if (!Assist || !Assist->bEnabled)
    {
        OutReason = TEXT("aim assist component is missing or disabled");
        return false;
    }

    const double Now = FPlatformTime::Seconds();
    AimTimes.RemoveAll([Now](double Time) { return Now - Time > 1.0; });
    if (AimTimes.Num() >= FMath::Max(1, MaxAimRequestsPerSecond))
    {
        OutReason = TEXT("rate limit");
        return false;
    }
    AimTimes.Add(Now);

    Assist->bExternalControl = true;
    Assist->ApplyExternalCorrection(
        ActorId,
        FMath::Clamp(static_cast<float>(Yaw), -MaxDegreesPerTick, MaxDegreesPerTick),
        FMath::Clamp(static_cast<float>(Pitch), -MaxDegreesPerTick, MaxDegreesPerTick));
    OutReason = TEXT("ok");
    return true;
}

bool UValoAimBridgeSubsystem::ApplyFire(int32 ActorId, int32 CommandSeq, double Timestamp, double TtlMs,
                                        FString& OutReason, bool& bOutRefused)
{
    bOutRefused = true;
    UObject* Provider = FindProviderObject();
    if (!Provider ||
        !IValoAimTargetProvider::Execute_IsTrainingRangeActive(Provider) ||
        !IValoAimTargetProvider::Execute_IsTrainingRangeAuthorized(Provider))
    {
        OutReason = TEXT("training not active or not authorized");
        return false;
    }
    if (!ValidateCommand(CommandSeq, Timestamp, TtlMs, OutReason))
    {
        return false;
    }

    FValoAimTargetData Target;
    if (!FindTarget(ActorId, Target) || !Target.IsUsableForAssist() ||
        Target.HeadConfidence < MinHeadConfidence || Target.DistanceMeters > MaxFireDistanceMeters)
    {
        OutReason = TEXT("target is not a valid visible bot");
        return false;
    }
    const FValoAimPlayerState PlayerState =
        IValoAimTargetProvider::Execute_GetValoAimPlayerState(Provider);
    if (!PlayerState.bAlive)
    {
        OutReason = TEXT("player is not alive");
        return false;
    }

    UWorld* World = GetGameInstance() ? GetGameInstance()->GetWorld() : nullptr;
    APlayerController* Controller = World ? World->GetFirstPlayerController() : nullptr;
    APawn* Pawn = Controller ? Controller->GetPawn() : nullptr;
    if (!Pawn || !Pawn->GetClass()->ImplementsInterface(UValoAimWeaponUser::StaticClass()))
    {
        OutReason = TEXT("no weapon user");
        return false;
    }
    const FValoAimWeaponState Weapon = IValoAimWeaponUser::Execute_GetValoAimWeaponState(Pawn);
    if (!Weapon.bCanFire || Weapon.bReloading || Weapon.Ammo <= 0)
    {
        OutReason = TEXT("weapon cannot fire");
        return false;
    }

    const double Now = FPlatformTime::Seconds();
    const double Interval = FMath::Max(static_cast<double>(MinFireIntervalSeconds),
                                       static_cast<double>(Weapon.SecondsBetweenShots));
    if (Now - LastFireTime < Interval)
    {
        bOutRefused = false;
        OutReason = TEXT("cooldown");
        return false;
    }

    bOutRefused = false;
    if (IValoAimWeaponUser::Execute_TryValoAimFire(Pawn))
    {
        LastFireTime = Now;
        ++FireCount;
        OutReason = TEXT("ok");
        return true;
    }
    OutReason = TEXT("weapon refused");
    return false;
}

bool UValoAimBridgeSubsystem::HandleHello(const FHttpServerRequest& Request,
                                          const FHttpResultCallback& OnComplete)
{
    if (!ValidateAuth(Request))
    {
        SendJson(OnComplete, TEXT("{\"error\":\"unauthorized\"}"), EHttpServerResponseCodes::Unauthorized);
        return true;
    }

    const TWeakObjectPtr<UValoAimBridgeSubsystem> WeakThis(this);
    const FGameThreadOutcome Outcome = RunOnGameThread([WeakThis]()
    {
        FGameThreadOutcome Result;
        UValoAimBridgeSubsystem* Self = WeakThis.Get();
        if (!Self)
        {
            Result.Reason = TEXT("bridge stopped");
            return Result;
        }
        FString Body;
        FString Reason;
        if (!Self->BuildHelloJson(Body, Reason))
        {
            Result.Reason = Reason;
            return Result;
        }
        Result.bOk = true;
        Result.Text = MoveTemp(Body);
        Result.Reason = TEXT("ok");
        return Result;
    }, GameThreadTimeoutSeconds);

    if (!Outcome.bCompleted)
    {
        SendJson(OnComplete, TEXT("{\"error\":\"game thread timeout\"}"),
                 EHttpServerResponseCodes::ServiceUnavailable);
        return true;
    }
    if (!Outcome.bOk)
    {
        SendJson(OnComplete, FString::Printf(TEXT("{\"error\":\"%s\"}"), *Outcome.Reason),
                 EHttpServerResponseCodes::ServiceUnavailable);
        return true;
    }
    SendJson(OnComplete, Outcome.Text, EHttpServerResponseCodes::Ok);
    return true;
}

bool UValoAimBridgeSubsystem::HandleState(const FHttpServerRequest& Request,
                                          const FHttpResultCallback& OnComplete)
{
    if (!ValidateAuth(Request))
    {
        SendJson(OnComplete, TEXT("{\"error\":\"unauthorized\"}"), EHttpServerResponseCodes::Unauthorized);
        return true;
    }
    if (!ValidateSession(Request))
    {
        SendJson(OnComplete, TEXT("{\"error\":\"unknown session\"}"), EHttpServerResponseCodes::Conflict);
        return true;
    }

    const TWeakObjectPtr<UValoAimBridgeSubsystem> WeakThis(this);
    const FGameThreadOutcome Outcome = RunOnGameThread([WeakThis]()
    {
        FGameThreadOutcome Result;
        UValoAimBridgeSubsystem* Self = WeakThis.Get();
        if (!Self)
        {
            Result.Reason = TEXT("bridge stopped");
            return Result;
        }
        FString Body;
        FString Reason;
        if (!Self->BuildStateJson(Body, Reason))
        {
            Result.Reason = Reason;
            return Result;
        }
        Result.bOk = true;
        Result.Text = MoveTemp(Body);
        Result.Reason = TEXT("ok");
        return Result;
    }, GameThreadTimeoutSeconds);

    if (!Outcome.bCompleted)
    {
        SendJson(OnComplete, TEXT("{\"error\":\"game thread timeout\"}"),
                 EHttpServerResponseCodes::ServiceUnavailable);
        return true;
    }
    if (!Outcome.bOk)
    {
        SendJson(OnComplete, FString::Printf(TEXT("{\"error\":\"%s\"}"), *Outcome.Reason),
                 EHttpServerResponseCodes::ServiceUnavailable);
        return true;
    }
    SendJson(OnComplete, Outcome.Text, EHttpServerResponseCodes::Ok);
    return true;
}

bool UValoAimBridgeSubsystem::HandleAim(const FHttpServerRequest& Request,
                                        const FHttpResultCallback& OnComplete)
{
    if (!ValidateAuth(Request))
    {
        SendJson(OnComplete, TEXT("{\"error\":\"unauthorized\"}"), EHttpServerResponseCodes::Unauthorized);
        return true;
    }
    if (!ValidateSession(Request))
    {
        SendJson(OnComplete, TEXT("{\"error\":\"unknown session\"}"), EHttpServerResponseCodes::Conflict);
        return true;
    }

    TSharedPtr<FJsonObject> Json;
    if (!ParseBody(Request, Json))
    {
        SendJson(OnComplete, TEXT("{\"error\":\"invalid JSON\"}"), EHttpServerResponseCodes::BadRequest);
        return true;
    }

    FString BodySession;
    int32 TargetId = INDEX_NONE;
    int32 CommandSeq = 0;
    double Timestamp = 0.0;
    double TtlMs = 0.0;
    double Yaw = 0.0;
    double Pitch = 0.0;
    if (!Json->TryGetStringField(TEXT("session_id"), BodySession) ||
        !Json->TryGetNumberField(TEXT("target_id"), TargetId) ||
        !Json->TryGetNumberField(TEXT("command_seq"), CommandSeq) ||
        !Json->TryGetNumberField(TEXT("timestamp"), Timestamp) ||
        !Json->TryGetNumberField(TEXT("ttl_ms"), TtlMs) ||
        !Json->TryGetNumberField(TEXT("dx_deg"), Yaw) ||
        !Json->TryGetNumberField(TEXT("dy_deg"), Pitch))
    {
        SendJson(OnComplete, TEXT("{\"error\":\"missing or invalid field\"}"),
                 EHttpServerResponseCodes::BadRequest);
        return true;
    }
    if (BodySession != HeaderValue(Request, TEXT("X-ValoAim-Session")))
    {
        SendJson(OnComplete, TEXT("{\"error\":\"body session mismatch\"}"),
                 EHttpServerResponseCodes::Conflict);
        return true;
    }
    if (!FMath::IsFinite(Yaw) || !FMath::IsFinite(Pitch) ||
        FMath::Abs(Yaw) > MaxCommandDegrees || FMath::Abs(Pitch) > MaxCommandDegrees)
    {
        SendJson(OnComplete, TEXT("{\"error\":\"non-finite or excessive correction\"}"),
                 EHttpServerResponseCodes::BadRequest);
        return true;
    }
    if (TtlMs < 1.0 || TtlMs > 2000.0)
    {
        SendJson(OnComplete, TEXT("{\"error\":\"invalid ttl_ms\"}"),
                 EHttpServerResponseCodes::BadRequest);
        return true;
    }

    const TWeakObjectPtr<UValoAimBridgeSubsystem> WeakThis(this);
    const FGameThreadOutcome Outcome = RunOnGameThread(
        [WeakThis, TargetId, CommandSeq, Timestamp, TtlMs, Yaw, Pitch]()
        {
            FGameThreadOutcome Result;
            UValoAimBridgeSubsystem* Self = WeakThis.Get();
            if (!Self)
            {
                Result.Reason = TEXT("bridge stopped");
                Result.bRefused = true;
                return Result;
            }
            FString Reason;
            Result.bOk = Self->ApplyAim(TargetId, CommandSeq, Timestamp, TtlMs,
                                        static_cast<float>(Yaw), static_cast<float>(Pitch), Reason);
            Result.bRefused = !Result.bOk;
            Result.Reason = Reason;
            return Result;
        }, GameThreadTimeoutSeconds);

    if (!Outcome.bCompleted)
    {
        SendJson(OnComplete, TEXT("{\"error\":\"game thread timeout\"}"),
                 EHttpServerResponseCodes::ServiceUnavailable);
        return true;
    }
    if (!Outcome.bOk)
    {
        const EHttpServerResponseCodes Code = Outcome.Reason == TEXT("rate limit")
            ? EHttpServerResponseCodes::TooManyRequests
            : EHttpServerResponseCodes::Forbidden;
        SendJson(OnComplete, FString::Printf(TEXT("{\"error\":\"%s\"}"), *Outcome.Reason), Code);
        return true;
    }
    SendJson(OnComplete,
             FString::Printf(TEXT("{\"applied\":true,\"reason\":\"ok\",\"seq\":%d}"), CommandSeq),
             EHttpServerResponseCodes::Ok);
    return true;
}

bool UValoAimBridgeSubsystem::HandleFire(const FHttpServerRequest& Request,
                                         const FHttpResultCallback& OnComplete)
{
    if (!ValidateAuth(Request))
    {
        SendJson(OnComplete, TEXT("{\"error\":\"unauthorized\"}"), EHttpServerResponseCodes::Unauthorized);
        return true;
    }
    if (!ValidateSession(Request))
    {
        SendJson(OnComplete, TEXT("{\"error\":\"unknown session\"}"), EHttpServerResponseCodes::Conflict);
        return true;
    }

    TSharedPtr<FJsonObject> Json;
    if (!ParseBody(Request, Json))
    {
        SendJson(OnComplete, TEXT("{\"error\":\"invalid JSON\"}"), EHttpServerResponseCodes::BadRequest);
        return true;
    }

    FString BodySession;
    int32 TargetId = INDEX_NONE;
    int32 CommandSeq = 0;
    double Timestamp = 0.0;
    double TtlMs = 0.0;
    if (!Json->TryGetStringField(TEXT("session_id"), BodySession) ||
        !Json->TryGetNumberField(TEXT("target_id"), TargetId) ||
        !Json->TryGetNumberField(TEXT("command_seq"), CommandSeq) ||
        !Json->TryGetNumberField(TEXT("timestamp"), Timestamp) ||
        !Json->TryGetNumberField(TEXT("ttl_ms"), TtlMs))
    {
        SendJson(OnComplete, TEXT("{\"error\":\"missing or invalid field\"}"),
                 EHttpServerResponseCodes::BadRequest);
        return true;
    }
    if (BodySession != HeaderValue(Request, TEXT("X-ValoAim-Session")))
    {
        SendJson(OnComplete, TEXT("{\"error\":\"body session mismatch\"}"),
                 EHttpServerResponseCodes::Conflict);
        return true;
    }
    if (TtlMs < 1.0 || TtlMs > 2000.0)
    {
        SendJson(OnComplete, TEXT("{\"error\":\"invalid ttl_ms\"}"),
                 EHttpServerResponseCodes::BadRequest);
        return true;
    }

    const TWeakObjectPtr<UValoAimBridgeSubsystem> WeakThis(this);
    const FGameThreadOutcome Outcome = RunOnGameThread(
        [WeakThis, TargetId, CommandSeq, Timestamp, TtlMs]()
        {
            FGameThreadOutcome Result;
            UValoAimBridgeSubsystem* Self = WeakThis.Get();
            if (!Self)
            {
                Result.Reason = TEXT("bridge stopped");
                Result.bRefused = true;
                return Result;
            }
            FString Reason;
            bool bRefused = true;
            Result.bOk = Self->ApplyFire(TargetId, CommandSeq, Timestamp, TtlMs, Reason, bRefused);
            Result.bRefused = bRefused;
            Result.Reason = Reason;
            return Result;
        }, GameThreadTimeoutSeconds);

    if (!Outcome.bCompleted)
    {
        SendJson(OnComplete, TEXT("{\"error\":\"game thread timeout\"}"),
                 EHttpServerResponseCodes::ServiceUnavailable);
        return true;
    }
    if (Outcome.bRefused)
    {
        SendJson(OnComplete, FString::Printf(TEXT("{\"error\":\"%s\"}"), *Outcome.Reason),
                 EHttpServerResponseCodes::Forbidden);
        return true;
    }
    SendJson(OnComplete,
             FString::Printf(TEXT("{\"fired\":%s,\"reason\":\"%s\",\"shots\":%d,\"seq\":%d}"),
                             Outcome.bOk ? TEXT("true") : TEXT("false"), *Outcome.Reason,
                             FireCount, CommandSeq),
             EHttpServerResponseCodes::Ok);
    return true;
}

bool UValoAimBridgeSubsystem::HandleHealth(const FHttpServerRequest& Request,
                                           const FHttpResultCallback& OnComplete)
{
    const TWeakObjectPtr<UValoAimBridgeSubsystem> WeakThis(this);
    const FGameThreadOutcome Outcome = RunOnGameThread([WeakThis]()
    {
        FGameThreadOutcome Result;
        UValoAimBridgeSubsystem* Self = WeakThis.Get();
        if (!Self)
        {
            Result.Reason = TEXT("bridge stopped");
            return Result;
        }
        bool bActive = false;
        if (UObject* Provider = Self->FindProviderObject())
        {
            bActive = IValoAimTargetProvider::Execute_IsTrainingRangeActive(Provider);
        }
        Result.bOk = true;
        Result.Text = FString::Printf(
            TEXT("{\"ok\":true,\"game\":\"Unreal training range\",\"training\":%s}"),
            bActive ? TEXT("true") : TEXT("false"));
        Result.Reason = TEXT("ok");
        return Result;
    }, GameThreadTimeoutSeconds);

    if (!Outcome.bCompleted || !Outcome.bOk)
    {
        SendJson(OnComplete, TEXT("{\"ok\":false,\"error\":\"game thread unavailable\"}"),
                 EHttpServerResponseCodes::ServiceUnavailable);
        return true;
    }
    SendJson(OnComplete, Outcome.Text, EHttpServerResponseCodes::Ok);
    return true;
}
