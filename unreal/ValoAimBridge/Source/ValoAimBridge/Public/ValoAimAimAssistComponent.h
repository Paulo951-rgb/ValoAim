#pragma once

#include "CoreMinimal.h"
#include "Components/ActorComponent.h"
#include "ValoAimTypes.h"
#include "ValoAimAimAssistComponent.generated.h"

class APlayerController;

/**
 * Applies a bounded, progressive camera correction through the game's own
 * PlayerController. Attach to the player controller (or an actor that owns one).
 * The owner must implement IValoAimTargetProvider.
 *
 * No mouse injection, no memory writes, no random jitter. The component stops
 * immediately when the target, training authorization or visibility is lost.
 */
UCLASS(ClassGroup = (ValoAim), meta = (BlueprintSpawnableComponent))
class VALOAIMBRIDGE_API UValoAimAimAssistComponent : public UActorComponent
{
    GENERATED_BODY()

public:
    UValoAimAimAssistComponent();

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim")
    bool bEnabled = false;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim", meta = (ClampMin = "0.0", ClampMax = "1.0"))
    float Sensitivity = 0.5f;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim")
    float ActivationRadiusPx = 220.0f;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim")
    float MaxDistanceMeters = 40.0f;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim", meta = (ClampMin = "0.0", ClampMax = "1.0"))
    float MinHeadConfidence = 0.5f;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim")
    float MaxStepDegrees = 1.5f;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim")
    float MaxSpeedDegreesPerSecond = 120.0f;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim")
    float SmoothingTauSeconds = 0.05f;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim")
    bool bRequireTraining = true;

    /** When true, the bridge supplies corrections and the component does not pick targets itself. */
    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim")
    bool bExternalControl = false;

    /** A pending external correction is discarded after this delay without a new command. */
    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim", meta = (ClampMin = "0.01", ClampMax = "1.0"))
    float ExternalCommandTimeoutSeconds = 0.15f;

    UPROPERTY(BlueprintReadOnly, Category = "ValoAim")
    FString LastStatus = TEXT("idle");

    virtual void TickComponent(float DeltaTime, ELevelTick TickType,
                               FActorComponentTickFunction* ThisTickFunction) override;

    UFUNCTION(BlueprintCallable, Category = "ValoAim")
    void StopAssist();

    /** Called by the local bridge after validating a valoaim.game.v2 aim request. */
    UFUNCTION(BlueprintCallable, Category = "ValoAim")
    void ApplyExternalCorrection(int32 TargetId, float YawDegrees, float PitchDegrees);

private:
    float SmoothedYaw = 0.0f;
    float SmoothedPitch = 0.0f;
    int32 CurrentTargetId = INDEX_NONE;
    float PendingYaw = 0.0f;
    float PendingPitch = 0.0f;
    bool bHasPending = false;
    int32 ExternalTargetId = INDEX_NONE;
    double LastExternalCommandTime = -1000.0;
    bool SelectTarget(const TArray<FValoAimTargetData>& Targets, const FVector2D& Crosshair,
                      FValoAimTargetData& OutTarget) const;
    void ApplyCameraDelta(APlayerController* Controller, float YawDegrees, float PitchDegrees) const;
};
