#pragma once

#include "CoreMinimal.h"
#include "HttpRequestHandler.h"
#include "HttpResultCallback.h"
#include "HttpRouteHandle.h"
#include "HttpServerConstants.h"
#include "IHttpRouter.h"
#include "Subsystems/GameInstanceSubsystem.h"
#include "ValoAimTypes.h"
#include "ValoAimBridgeSubsystem.generated.h"

struct FHttpServerRequest;

/**
 * Local valoaim.game.v2 bridge. It requires a bearer token, validates session,
 * command ordering/expiry and training authorization, and forwards camera/fire
 * requests to the game's own components. The project must bind the engine
 * HTTPServer listener to 127.0.0.1; see README.md.
 *
 * The Python application is the decision layer; this subsystem is the actuator
 * and remains the final authority. It never exposes remote access by default.
 *
 * Target engine: Unreal Engine 5.3+ (HTTP handler API verified against the
 * engine's HttpRequestHandler.h / HttpServerResponse.h contracts).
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

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim", meta = (ClampMin = "1", ClampMax = "65535"))
    int32 Port = 7777;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim")
    bool bRequireToken = true;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim")
    FString Token;

    /** Hard per-command correction bound, in degrees. */
    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim", meta = (ClampMin = "0.1", ClampMax = "45.0"))
    float MaxCommandDegrees = 45.0f;

    /** Hard per-tick application bound inside the aim-assist component. */
    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim", meta = (ClampMin = "0.01", ClampMax = "45.0"))
    float MaxDegreesPerTick = 5.0f;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim", meta = (ClampMin = "1", ClampMax = "1000"))
    int32 MaxAimRequestsPerSecond = 240;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim", meta = (ClampMin = "0.01", ClampMax = "2.0"))
    float GameThreadTimeoutSeconds = 0.25f;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim", meta = (ClampMin = "0.0", ClampMax = "1.0"))
    float MinHeadConfidence = 0.5f;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim", meta = (ClampMin = "0.0"))
    float MaxAimDistanceMeters = 40.0f;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim", meta = (ClampMin = "0.0"))
    float MaxFireDistanceMeters = 40.0f;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim", meta = (ClampMin = "0.01"))
    float MinFireIntervalSeconds = 0.12f;

    UFUNCTION(BlueprintCallable, Category = "ValoAim")
    void StartBridge();

    UFUNCTION(BlueprintCallable, Category = "ValoAim")
    void StopBridge();

    UFUNCTION(BlueprintPure, Category = "ValoAim")
    FString GetSessionId() const { return SessionId; }

    UFUNCTION(BlueprintPure, Category = "ValoAim")
    bool IsListening() const { return Router.IsValid(); }

private:
    bool HandleHello(const FHttpServerRequest& Request, const FHttpResultCallback& OnComplete);
    bool HandleState(const FHttpServerRequest& Request, const FHttpResultCallback& OnComplete);
    bool HandleAim(const FHttpServerRequest& Request, const FHttpResultCallback& OnComplete);
    bool HandleFire(const FHttpServerRequest& Request, const FHttpResultCallback& OnComplete);
    bool HandleHealth(const FHttpServerRequest& Request, const FHttpResultCallback& OnComplete);

    bool ValidateAuth(const FHttpServerRequest& Request) const;
    bool ValidateSession(const FHttpServerRequest& Request) const;
    UObject* FindProviderObject() const;
    bool BuildHelloJson(FString& OutBody, FString& OutReason);
    bool BuildStateJson(FString& OutBody, FString& OutReason);
    bool FindTarget(int32 ActorId, FValoAimTargetData& OutTarget) const;
    bool ValidateCommand(int32 CommandSeq, double Timestamp, double TtlMs, FString& OutReason);
    bool ApplyAim(int32 ActorId, int32 CommandSeq, double Timestamp, double TtlMs,
                  float Yaw, float Pitch, FString& OutReason);
    bool ApplyFire(int32 ActorId, int32 CommandSeq, double Timestamp, double TtlMs,
                   FString& OutReason, bool& bOutRefused);
    void ResetSessionState();

    TSharedPtr<IHttpRouter> Router;
    TArray<FHttpRouteHandle> RouteHandles;
    FString SessionId;
    int32 Sequence = 0;
    int32 LastCommandSeq = 0;
    int32 FireCount = 0;
    double LastFireTime = -1000.0;
    TArray<double> AimTimes;
};
