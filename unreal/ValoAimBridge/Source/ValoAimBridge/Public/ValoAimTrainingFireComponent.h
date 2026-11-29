#pragma once

#include "CoreMinimal.h"
#include "Components/ActorComponent.h"
#include "ValoAimTypes.h"
#include "ValoAimTrainingFireComponent.generated.h"

/**
 * Training-range auto fire. It only *requests* a shot: the game's normal weapon
 * system performs the shot after re-checking ammo, reload, cadence and damage.
 * Disabled by default. The owner must implement IValoAimTargetProvider; the
 * controlled pawn must implement IValoAimWeaponUser.
 */
UCLASS(ClassGroup = (ValoAim), meta = (BlueprintSpawnableComponent))
class VALOAIMBRIDGE_API UValoAimTrainingFireComponent : public UActorComponent
{
    GENERATED_BODY()

public:
    UValoAimTrainingFireComponent();

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim")
    bool bEnabled = false;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim")
    float ActivationRadiusPx = 120.0f;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim")
    float MaxDistanceMeters = 40.0f;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim")
    float MinHeadConfidence = 0.5f;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim")
    float MinimumIntervalSeconds = 0.12f;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim")
    bool bRequireTraining = true;

    UPROPERTY(BlueprintReadOnly, Category = "ValoAim")
    FString LastStatus = TEXT("idle");

    virtual void TickComponent(float DeltaTime, ELevelTick TickType,
                               FActorComponentTickFunction* ThisTickFunction) override;

    UFUNCTION(BlueprintCallable, Category = "ValoAim")
    void ResetFireTimer() { LastFireTime = -1000.0f; }

private:
    float LastFireTime = -1000.0f;
    bool SelectTarget(const TArray<FValoAimTargetData>& Targets, const FVector2D& Crosshair,
                      FValoAimTargetData& OutTarget) const;
};
