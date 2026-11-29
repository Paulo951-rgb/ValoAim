#pragma once

#include "CoreMinimal.h"
#include "ValoAimTypes.generated.h"

/** One authoritative target as the game sees it. Coordinates are pixels in the viewport. */
USTRUCT(BlueprintType)
struct VALOAIMBRIDGE_API FValoAimTargetData
{
    GENERATED_BODY()

    UPROPERTY(BlueprintReadOnly) int32 ActorId = INDEX_NONE;
    UPROPERTY(BlueprintReadOnly) FString CharacterName;
    UPROPERTY(BlueprintReadOnly) FString Team;
    UPROPERTY(BlueprintReadOnly) bool bIsEnemy = false;
    UPROPERTY(BlueprintReadOnly) bool bIsBot = false;
    UPROPERTY(BlueprintReadOnly) bool bAlive = false;
    UPROPERTY(BlueprintReadOnly) bool bVisible = false;

    UPROPERTY(BlueprintReadOnly) FVector2D ScreenBoxOrigin = FVector2D::ZeroVector;
    UPROPERTY(BlueprintReadOnly) FVector2D ScreenBoxSize = FVector2D::ZeroVector;
    UPROPERTY(BlueprintReadOnly) FVector2D HeadScreen = FVector2D::ZeroVector;
    UPROPERTY(BlueprintReadOnly) float HeadConfidence = 0.0f;
    UPROPERTY(BlueprintReadOnly) float DistanceMeters = 0.0f;

    UPROPERTY(BlueprintReadOnly) FVector WorldHead = FVector::ZeroVector;
    UPROPERTY(BlueprintReadOnly) FVector WorldFeet = FVector::ZeroVector;

    bool IsUsableForAssist() const
    {
        return bAlive && bIsEnemy && bVisible && HeadConfidence > 0.0f;
    }
};

/** Weapon state supplied by the game. ValoAim never invents ammo or cadence. */
USTRUCT(BlueprintType)
struct VALOAIMBRIDGE_API FValoAimWeaponState
{
    GENERATED_BODY()

    UPROPERTY(BlueprintReadOnly) bool bCanFire = false;
    UPROPERTY(BlueprintReadOnly) bool bReloading = false;
    UPROPERTY(BlueprintReadOnly) int32 Ammo = 0;
    UPROPERTY(BlueprintReadOnly) float SecondsBetweenShots = 0.1f;
    UPROPERTY(BlueprintReadOnly) float LastShotTime = -1000.0f;
};

/** Camera/viewport data used for degrees-per-pixel conversion. */
USTRUCT(BlueprintType)
struct VALOAIMBRIDGE_API FValoAimCameraData
{
    GENERATED_BODY()

    UPROPERTY(BlueprintReadOnly) int32 Width = 1920;
    UPROPERTY(BlueprintReadOnly) int32 Height = 1080;
    UPROPERTY(BlueprintReadOnly) float HorizontalFovDegrees = 103.0f;
    UPROPERTY(BlueprintReadOnly) float VerticalFovDegrees = 70.0f;
    UPROPERTY(BlueprintReadOnly) FVector2D Crosshair = FVector2D(960.0, 540.0);
};
