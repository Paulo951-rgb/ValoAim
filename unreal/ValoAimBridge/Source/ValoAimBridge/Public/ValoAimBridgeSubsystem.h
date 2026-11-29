#pragma once

#include "CoreMinimal.h"
#include "HttpRequestHandler.h"
#include "IHttpRouter.h"
#include "Subsystems/GameInstanceSubsystem.h"
#include "ValoAimBridgeSubsystem.generated.h"

struct FHttpServerRequest;
struct FHttpServerResponse;

/**
 * Local valoaim.game.v2 bridge. Listens on 127.0.0.1 only, requires a bearer
 * token, validates session and training authorization, and forwards camera/fire
 * requests to the game's own components.
 *
 * The Python application is the decision layer; this subsystem is the actuator
 * and remains the final authority. It never exposes remote access by default.
 */
UCLASS()
class VALOAIMBRIDGE_API UValoAimBridgeSubsystem : public UGameInstanceSubsystem
{
    GENERATED_BODY()

public:
    virtual void Initialize(FSubsystemCollectionBase& Collection) override;
    virtual void Deinitialize() override;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim")
    bool bAutoStart = true;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim")
    int32 Port = 7777;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim")
    bool bRequireToken = true;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim")
    FString Token;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim")
    float MaxDegreesPerTick = 5.0f;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim")
    int32 MaxAimRequestsPerSecond = 240;

    UFUNCTION(BlueprintCallable, Category = "ValoAim")
    void StartBridge();

    UFUNCTION(BlueprintCallable, Category = "ValoAim")
    void StopBridge();

    UFUNCTION(BlueprintPure, Category = "ValoAim")
    FString GetSessionId() const { return SessionId; }

    UFUNCTION(BlueprintPure, Category = "ValoAim")
    bool IsListening() const { return Router.IsValid(); }

private:
    bool HandleHello(const FHttpServerRequest& Request, const FHttpServerResponse*& OutResponse);
    bool HandleState(const FHttpServerRequest& Request, const FHttpServerResponse*& OutResponse);
    bool HandleAim(const FHttpServerRequest& Request, const FHttpServerResponse*& OutResponse);
    bool HandleFire(const FHttpServerRequest& Request, const FHttpServerResponse*& OutResponse);
    bool HandleHealth(const FHttpServerRequest& Request, const FHttpServerResponse*& OutResponse);

    bool ValidateAuth(const FHttpServerRequest& Request) const;
    bool ValidateSession(const FHttpServerRequest& Request) const;
    UObject* FindProviderObject() const;
    FString BuildHelloJson();
    FString BuildStateJson();
    bool FindTarget(int32 ActorId, bool& bOutAlive, bool& bOutEnemy, bool& bOutVisible) const;
    bool ApplyAim(int32 ActorId, float Yaw, float Pitch, FString& OutReason);
    bool ApplyFire(int32 ActorId, FString& OutReason, bool& bOutRefused);

    TSharedPtr<IHttpRouter> Router;
    FString SessionId;
    int32 Sequence = 0;
    int32 FireCount = 0;
    TArray<double> AimTimes;
};
