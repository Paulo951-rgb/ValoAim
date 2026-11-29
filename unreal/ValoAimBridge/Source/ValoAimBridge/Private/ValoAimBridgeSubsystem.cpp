#include "ValoAimBridgeSubsystem.h"

#include "Async/Async.h"
#include "HAL/Event.h"
#include "HAL/PlatformProcess.h"
#include "Templates/Function.h"

#include "Engine/GameInstance.h"
#include "Engine/World.h"
#include "GameFramework/GameModeBase.h"
#include "GameFramework/Pawn.h"
#include "GameFramework/PlayerController.h"
#include "HttpPath.h"
#include "HttpServerModule.h"
#include "HttpServerRequest.h"
#include "HttpServerResponse.h"
#include "IHttpRouter.h"
#include "Json.h"
#include "Misc/FileHelper.h"
#include "ValoAimAimAssistComponent.h"
#include "ValoAimTargetProvider.h"

namespace
{
    void RunOnGameThread(TFunction<void()> Function)
    {
        if (IsInGameThread())
        {
            Function();
            return;
        }
        FEvent* Done = FPlatformProcess::GetSynchEventFromPool();
        AsyncTask(ENamedThreads::GameThread, [Function = MoveTemp(Function), Done]()
        {
            Function();
            Done->Trigger();
        });
        Done->Wait(2000);
        FPlatformProcess::ReturnSynchEventToPool(Done);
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
        if (Request.Body.Num() == 0)
        {
            return false;
        }
        FString Body;
        FFileHelper::BufferToString(Body, Request.Body.GetData(), Request.Body.Num());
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

    FHttpServerResponse* JsonResponse(const FString& Body, int32 Code = 200)
    {
        return FHttpServerResponse::Create(Body, TEXT("application/json"), Code);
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
    FHttpServerModule& Module = FHttpServerModule::Get();
    Router = Module.GetHttpRouter(Port);
    if (!Router.IsValid())
    {
        UE_LOG(LogTemp, Error, TEXT("ValoAim bridge: cannot bind 127.0.0.1:%d"), Port);
        return;
    }
    SessionId = FGuid::NewGuid().ToString(EGuidFormats::Digits).Left(16);
    Router->BindRoute(FHttpPath(TEXT("/valoaim/v2/hello")), EHttpServerRequestVerbs::VERB_GET,
        FHttpRequestHandler::CreateUObject(this, &UValoAimBridgeSubsystem::HandleHello));
    Router->BindRoute(FHttpPath(TEXT("/valoaim/v2/state")), EHttpServerRequestVerbs::VERB_GET,
        FHttpRequestHandler::CreateUObject(this, &UValoAimBridgeSubsystem::HandleState));
    Router->BindRoute(FHttpPath(TEXT("/valoaim/v2/aim")), EHttpServerRequestVerbs::VERB_POST,
        FHttpRequestHandler::CreateUObject(this, &UValoAimBridgeSubsystem::HandleAim));
    Router->BindRoute(FHttpPath(TEXT("/valoaim/v2/fire")), EHttpServerRequestVerbs::VERB_POST,
        FHttpRequestHandler::CreateUObject(this, &UValoAimBridgeSubsystem::HandleFire));
    Router->BindRoute(FHttpPath(TEXT("/valoaim/v2/health")), EHttpServerRequestVerbs::VERB_GET,
        FHttpRequestHandler::CreateUObject(this, &UValoAimBridgeSubsystem::HandleHealth));
    // FHttpServerModule binds using the project's HttpServer.Listeners config.
    // Set it to 127.0.0.1:<Port>; this module cannot override the bind address.
    Module.StartAllListeners();
    UE_LOG(LogTemp, Log, TEXT("ValoAim bridge requested on 127.0.0.1:%d (verify HttpServer.Listeners)"), Port);
}

void UValoAimBridgeSubsystem::StopBridge()
{
    if (Router.IsValid())
    {
        FHttpServerModule::Get().StopAllListeners();
        Router.Reset();
    }
    AimTimes.Reset();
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
    if (!World)
    {
        return nullptr;
    }
    if (APlayerController* Controller = World->GetFirstPlayerController())
    {
        if (Controller->GetClass()->ImplementsInterface(UValoAimTargetProvider::StaticClass()))
        {
            return Controller;
        }
        if (APawn* Pawn = Controller->GetPawn())
        {
            if (Pawn->GetClass()->ImplementsInterface(UValoAimTargetProvider::StaticClass()))
            {
                return Pawn;
            }
        }
    }
    if (AGameModeBase* GameMode = World->GetAuthGameMode())
    {
        if (GameMode->GetClass()->ImplementsInterface(UValoAimTargetProvider::StaticClass()))
        {
            return GameMode;
        }
    }
    return nullptr;
}

FString UValoAimBridgeSubsystem::BuildHelloJson()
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
    Root->SetStringField(TEXT("game_version"), TEXT("unreal-bridge-2.0"));
    Root->SetStringField(TEXT("session_id"), SessionId);
    Root->SetNumberField(TEXT("server_time"), FPlatformTime::Seconds());
    Root->SetBoolField(TEXT("training_mode"), bActive);
    Root->SetBoolField(TEXT("training_authorized"), bAuthorized);
    Root->SetStringField(TEXT("game_name"), TEXT("Unreal training range"));
    TArray<TSharedPtr<FJsonValue>> Capabilities;
    Capabilities.Add(MakeShared<FJsonValueString>(TEXT("state")));
    Capabilities.Add(MakeShared<FJsonValueString>(TEXT("aim")));
    Capabilities.Add(MakeShared<FJsonValueString>(TEXT("fire")));
    Capabilities.Add(MakeShared<FJsonValueString>(TEXT("head_projection")));
    Capabilities.Add(MakeShared<FJsonValueString>(TEXT("visibility")));
    Root->SetArrayField(TEXT("capabilities"), Capabilities);
    return Serialize(Root);
}

FString UValoAimBridgeSubsystem::BuildStateJson()
{
    UWorld* World = GetGameInstance() ? GetGameInstance()->GetWorld() : nullptr;
    UObject* Provider = FindProviderObject();
    TArray<FValoAimTargetData> Targets;
    FValoAimCameraData Camera;
    bool bActive = false;
    bool bAuthorized = false;
    if (Provider)
    {
        IValoAimTargetProvider::Execute_GetValoAimTargets(Provider, Targets);
        Camera = IValoAimTargetProvider::Execute_GetValoAimCamera(Provider);
        bActive = IValoAimTargetProvider::Execute_IsTrainingRangeActive(Provider);
        bAuthorized = IValoAimTargetProvider::Execute_IsTrainingRangeAuthorized(Provider);
    }

    TSharedPtr<FJsonObject> Root = MakeShared<FJsonObject>();
    Root->SetStringField(TEXT("session_id"), SessionId);
    Root->SetNumberField(TEXT("seq"), ++Sequence);
    Root->SetNumberField(TEXT("timestamp"), FPlatformTime::Seconds());
    Root->SetStringField(TEXT("map_name"), World ? World->GetMapName() : TEXT(""));
    Root->SetStringField(TEXT("game_name"), TEXT("Unreal training range"));

    TSharedPtr<FJsonObject> CameraJson = MakeShared<FJsonObject>();
    CameraJson->SetNumberField(TEXT("width"), Camera.Width);
    CameraJson->SetNumberField(TEXT("height"), Camera.Height);
    CameraJson->SetNumberField(TEXT("fov_h_deg"), Camera.HorizontalFovDegrees);
    CameraJson->SetNumberField(TEXT("fov_v_deg"), Camera.VerticalFovDegrees);
    CameraJson->SetArrayField(TEXT("crosshair"), Vector2Json(Camera.Crosshair));
    Root->SetObjectField(TEXT("camera"), CameraJson);

    TSharedPtr<FJsonObject> PlayerJson = MakeShared<FJsonObject>();
    bool bAlive = true;
    bool bCanFire = true;
    bool bReloading = false;
    int32 Ammo = 30;
    if (World)
    {
        if (APlayerController* Controller = World->GetFirstPlayerController())
        {
            if (APawn* Pawn = Controller->GetPawn())
            {
                bAlive = IsValid(Pawn);
                if (Pawn->GetClass()->ImplementsInterface(UValoAimWeaponUser::StaticClass()))
                {
                    const FValoAimWeaponState Weapon = IValoAimWeaponUser::Execute_GetValoAimWeaponState(Pawn);
                    bCanFire = Weapon.bCanFire;
                    bReloading = Weapon.bReloading;
                    Ammo = Weapon.Ammo;
                }
            }
        }
    }
    PlayerJson->SetBoolField(TEXT("alive"), bAlive);
    PlayerJson->SetStringField(TEXT("team"), TEXT("blue"));
    PlayerJson->SetBoolField(TEXT("can_fire"), bCanFire);
    PlayerJson->SetBoolField(TEXT("reloading"), bReloading);
    PlayerJson->SetNumberField(TEXT("ammo"), Ammo);
    Root->SetObjectField(TEXT("player"), PlayerJson);

    TSharedPtr<FJsonObject> TrainingJson = MakeShared<FJsonObject>();
    TrainingJson->SetBoolField(TEXT("active"), bActive);
    TrainingJson->SetBoolField(TEXT("authorized"), bAuthorized);
    Root->SetObjectField(TEXT("training"), TrainingJson);

    TArray<TSharedPtr<FJsonValue>> Actors;
    for (const FValoAimTargetData& Target : Targets)
    {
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
        Actor->SetNumberField(TEXT("distance_m"), Target.DistanceMeters);
        Actors.Add(MakeShared<FJsonValueObject>(Actor));
    }
    Root->SetArrayField(TEXT("actors"), Actors);
    return Serialize(Root);
}

bool UValoAimBridgeSubsystem::FindTarget(int32 ActorId, bool& bOutAlive, bool& bOutEnemy, bool& bOutVisible) const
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
            bOutAlive = Target.bAlive;
            bOutEnemy = Target.bIsEnemy;
            bOutVisible = Target.bVisible;
            return true;
        }
    }
    return false;
}

bool UValoAimBridgeSubsystem::ApplyAim(int32 ActorId, float Yaw, float Pitch, FString& OutReason)
{
    UObject* Provider = FindProviderObject();
    if (!Provider || !IValoAimTargetProvider::Execute_IsTrainingRangeAuthorized(Provider))
    {
        OutReason = TEXT("training not authorized");
        return false;
    }
    bool bAlive = false;
    bool bEnemy = false;
    bool bVisible = false;
    if (!FindTarget(ActorId, bAlive, bEnemy, bVisible) || !bAlive || !bEnemy || !bVisible)
    {
        OutReason = TEXT("target is invalid");
        return false;
    }
    const double Now = FPlatformTime::Seconds();
    AimTimes.RemoveAll([Now](double Time) { return Now - Time > 1.0; });
    if (AimTimes.Num() >= MaxAimRequestsPerSecond)
    {
        OutReason = TEXT("rate limit");
        return false;
    }
    AimTimes.Add(Now);

    UWorld* World = GetGameInstance() ? GetGameInstance()->GetWorld() : nullptr;
    APlayerController* Controller = World ? World->GetFirstPlayerController() : nullptr;
    if (!Controller)
    {
        OutReason = TEXT("no player controller");
        return false;
    }
    UValoAimAimAssistComponent* Assist = Controller->FindComponentByClass<UValoAimAimAssistComponent>();
    if (!Assist)
    {
        OutReason = TEXT("no aim assist component");
        return false;
    }
    Assist->bExternalControl = true;
    Assist->ApplyExternalCorrection(
        FMath::Clamp(Yaw, -MaxDegreesPerTick, MaxDegreesPerTick),
        FMath::Clamp(Pitch, -MaxDegreesPerTick, MaxDegreesPerTick));
    OutReason = TEXT("ok");
    return true;
}

bool UValoAimBridgeSubsystem::ApplyFire(int32 ActorId, FString& OutReason, bool& bOutRefused)
{
    bOutRefused = true;
    UObject* Provider = FindProviderObject();
    if (!Provider || !IValoAimTargetProvider::Execute_IsTrainingRangeAuthorized(Provider))
    {
        OutReason = TEXT("training not authorized");
        return false;
    }
    bool bAlive = false;
    bool bEnemy = false;
    bool bVisible = false;
    if (!FindTarget(ActorId, bAlive, bEnemy, bVisible) || !bAlive || !bEnemy || !bVisible)
    {
        OutReason = TEXT("target is invalid");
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
    bOutRefused = false;
    if (IValoAimWeaponUser::Execute_TryValoAimFire(Pawn))
    {
        ++FireCount;
        OutReason = TEXT("ok");
        return true;
    }
    OutReason = TEXT("weapon refused");
    return false;
}

bool UValoAimBridgeSubsystem::HandleHello(const FHttpServerRequest& Request, const FHttpServerResponse*& OutResponse)
{
    if (!ValidateAuth(Request))
    {
        OutResponse = JsonResponse(TEXT("{\"error\":\"unauthorized\"}"), 401);
        return true;
    }
    OutResponse = JsonResponse(BuildHelloJson());
    return true;
}

bool UValoAimBridgeSubsystem::HandleState(const FHttpServerRequest& Request, const FHttpServerResponse*& OutResponse)
{
    if (!ValidateAuth(Request))
    {
        OutResponse = JsonResponse(TEXT("{\"error\":\"unauthorized\"}"), 401);
        return true;
    }
    if (!ValidateSession(Request))
    {
        OutResponse = JsonResponse(TEXT("{\"error\":\"unknown session\"}"), 409);
        return true;
    }
    FString Body;
    RunOnGameThread([this, &Body]() { Body = BuildStateJson(); });
    OutResponse = JsonResponse(Body);
    return true;
}

bool UValoAimBridgeSubsystem::HandleHealth(const FHttpServerRequest& Request, const FHttpServerResponse*& OutResponse)
{
    bool bActive = false;
    if (UObject* Provider = FindProviderObject())
    {
        bActive = IValoAimTargetProvider::Execute_IsTrainingRangeActive(Provider);
    }
    OutResponse = JsonResponse(FString::Printf(
        TEXT("{\"ok\":true,\"game\":\"Unreal training range\",\"training\":%s}"),
        bActive ? TEXT("true") : TEXT("false")));
    return true;
}

bool UValoAimBridgeSubsystem::HandleAim(const FHttpServerRequest& Request, const FHttpServerResponse*& OutResponse)
{
    if (!ValidateAuth(Request))
    {
        OutResponse = JsonResponse(TEXT("{\"error\":\"unauthorized\"}"), 401);
        return true;
    }
    if (!ValidateSession(Request))
    {
        OutResponse = JsonResponse(TEXT("{\"error\":\"unknown session\"}"), 409);
        return true;
    }
    TSharedPtr<FJsonObject> Json;
    if (!ParseBody(Request, Json))
    {
        OutResponse = JsonResponse(TEXT("{\"error\":\"invalid JSON\"}"), 400);
        return true;
    }
    const int32 TargetId = Json->GetIntegerField(TEXT("target_id"));
    const double Yaw = Json->GetNumberField(TEXT("dx_deg"));
    const double Pitch = Json->GetNumberField(TEXT("dy_deg"));
    if (!FMath::IsFinite(Yaw) || !FMath::IsFinite(Pitch))
    {
        OutResponse = JsonResponse(TEXT("{\"error\":\"non-finite correction\"}"), 400);
        return true;
    }
    FString Reason;
    bool bApplied = false;
    RunOnGameThread([this, TargetId, Yaw, Pitch, &bApplied, &Reason]()
    {
        bApplied = ApplyAim(TargetId, static_cast<float>(Yaw), static_cast<float>(Pitch), Reason);
    });
    if (!bApplied)
    {
        const int32 Code = Reason == TEXT("rate limit") ? 429 : 403;
        OutResponse = JsonResponse(FString::Printf(TEXT("{\"error\":\"%s\"}"), *Reason), Code);
        return true;
    }
    OutResponse = JsonResponse(FString::Printf(TEXT("{\"applied\":true,\"reason\":\"ok\",\"seq\":%d}"), Sequence));
    return true;
}

bool UValoAimBridgeSubsystem::HandleFire(const FHttpServerRequest& Request, const FHttpServerResponse*& OutResponse)
{
    if (!ValidateAuth(Request))
    {
        OutResponse = JsonResponse(TEXT("{\"error\":\"unauthorized\"}"), 401);
        return true;
    }
    if (!ValidateSession(Request))
    {
        OutResponse = JsonResponse(TEXT("{\"error\":\"unknown session\"}"), 409);
        return true;
    }
    TSharedPtr<FJsonObject> Json;
    if (!ParseBody(Request, Json))
    {
        OutResponse = JsonResponse(TEXT("{\"error\":\"invalid JSON\"}"), 400);
        return true;
    }
    const int32 TargetId = Json->GetIntegerField(TEXT("target_id"));
    FString Reason;
    bool bFired = false;
    bool bRefused = true;
    RunOnGameThread([this, TargetId, &bFired, &Reason, &bRefused]()
    {
        bFired = ApplyFire(TargetId, Reason, bRefused);
    });
    if (bRefused)
    {
        OutResponse = JsonResponse(FString::Printf(TEXT("{\"error\":\"%s\"}"), *Reason), 403);
        return true;
    }
    OutResponse = JsonResponse(FString::Printf(
        TEXT("{\"fired\":%s,\"reason\":\"%s\",\"shots\":%d}"),
        bFired ? TEXT("true") : TEXT("false"), *Reason, FireCount));
    return true;
}
