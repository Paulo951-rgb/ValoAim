#pragma once

#include "CoreMinimal.h"
#include "ValoAimTypes.generated.h"

/** One authoritative target as the game sees it. Coordinates are pixels in the viewport. */
USTRUCT(BlueprintType)
struct VALOAIMBRIDGE_API FValoAimTargetData
{
    GENERATED_BODY()

    UPROPERTY(BlueprintReadOnly, Category = "ValoAim") int32 ActorId = INDEX_NONE;
    UPROPERTY(BlueprintReadOnly, Category = "ValoAim") FString CharacterName;
    UPROPERTY(BlueprintReadOnly, Category = "ValoAim") FString Team;
    UPROPERTY(BlueprintReadOnly, Category = "ValoAim") bool bIsEnemy = false;
    UPROPERTY(BlueprintReadOnly, Category = "ValoAim") bool bIsBot = false;
    UPROPERTY(BlueprintReadOnly, Category = "ValoAim") bool bAlive = false;
    UPROPERTY(BlueprintReadOnly, Category = "ValoAim") bool bVisible = false;

    UPROPERTY(BlueprintReadOnly, Category = "ValoAim") FVector2D ScreenBoxOrigin = FVector2D::ZeroVector;
    UPROPERTY(BlueprintReadOnly, Category = "ValoAim") FVector2D ScreenBoxSize = FVector2D::ZeroVector;
    UPROPERTY(BlueprintReadOnly, Category = "ValoAim") FVector2D HeadScreen = FVector2D::ZeroVector;
    UPROPERTY(BlueprintReadOnly, Category = "ValoAim") float HeadConfidence = 0.0f;
    UPROPERTY(BlueprintReadOnly, Category = "ValoAim") bool bHeadAuthoritative = false;
    UPROPERTY(BlueprintReadOnly, Category = "ValoAim") float DistanceMeters = 0.0f;
    /** False when the game could not measure distance; the bridge sends JSON null. */
    UPROPERTY(BlueprintReadOnly, Category = "ValoAim") bool bHasDistance = false;

    UPROPERTY(BlueprintReadOnly, Category = "ValoAim") FVector WorldHead = FVector::ZeroVector;
    UPROPERTY(BlueprintReadOnly, Category = "ValoAim") FVector WorldFeet = FVector::ZeroVector;

    bool IsUsableForAssist() const
    {
        return bAlive && bIsEnemy && bIsBot && bVisible && bHasDistance &&
               HeadConfidence > 0.0f;
    }
};

/** Weapon state supplied by the game. ValoAim never invents ammo or cadence. */
USTRUCT(BlueprintType)
struct VALOAIMBRIDGE_API FValoAimWeaponState
{
    GENERATED_BODY()

    UPROPERTY(BlueprintReadOnly, Category = "ValoAim") bool bCanFire = false;
    UPROPERTY(BlueprintReadOnly, Category = "ValoAim") bool bReloading = false;
    UPROPERTY(BlueprintReadOnly, Category = "ValoAim") int32 Ammo = 0;
    UPROPERTY(BlueprintReadOnly, Category = "ValoAim") float SecondsBetweenShots = 0.1f;
    UPROPERTY(BlueprintReadOnly, Category = "ValoAim") float LastShotTime = -1000.0f;
};

/** Camera/viewport data used for degrees-per-pixel conversion. */
USTRUCT(BlueprintType)
struct VALOAIMBRIDGE_API FValoAimCameraData
{
    GENERATED_BODY()

    UPROPERTY(BlueprintReadOnly, Category = "ValoAim") int32 Width = 0;
    UPROPERTY(BlueprintReadOnly, Category = "ValoAim") int32 Height = 0;
    UPROPERTY(BlueprintReadOnly, Category = "ValoAim") float HorizontalFovDegrees = 0.0f;
    UPROPERTY(BlueprintReadOnly, Category = "ValoAim") float VerticalFovDegrees = 0.0f;
    UPROPERTY(BlueprintReadOnly, Category = "ValoAim") FVector2D Crosshair = FVector2D::ZeroVector;
};

/** Player state supplied by the game. ValoAim never guesses team or life state. */
USTRUCT(BlueprintType)
struct VALOAIMBRIDGE_API FValoAimPlayerState
{
    GENERATED_BODY()

    UPROPERTY(BlueprintReadOnly, Category = "ValoAim") bool bAlive = false;
    UPROPERTY(BlueprintReadOnly, Category = "ValoAim") FString Team;
};
