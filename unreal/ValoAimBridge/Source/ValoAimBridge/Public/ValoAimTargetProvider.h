#pragma once

#include "CoreMinimal.h"
#include "UObject/Interface.h"
#include "ValoAimTypes.h"
#include "ValoAimTargetProvider.generated.h"

UINTERFACE(BlueprintType, Blueprintable)
class VALOAIMBRIDGE_API UValoAimTargetProvider : public UInterface
{
    GENERATED_BODY()
};

/**
 * Implement on the game mode, training manager or player controller.
 * ValoAim reads targets only through this interface; it never inspects memory.
 */
class VALOAIMBRIDGE_API IValoAimTargetProvider
{
    GENERATED_BODY()

public:
    UFUNCTION(BlueprintNativeEvent, BlueprintCallable, Category = "ValoAim")
    void GetValoAimTargets(TArray<FValoAimTargetData>& OutTargets);

    UFUNCTION(BlueprintNativeEvent, BlueprintCallable, Category = "ValoAim")
    bool IsTrainingRangeActive() const;

    UFUNCTION(BlueprintNativeEvent, BlueprintCallable, Category = "ValoAim")
    bool IsTrainingRangeAuthorized() const;

    UFUNCTION(BlueprintNativeEvent, BlueprintCallable, Category = "ValoAim")
    FValoAimCameraData GetValoAimCamera() const;

    /** Must return the authoritative player life state and team. Defaults are not guessed. */
    UFUNCTION(BlueprintNativeEvent, BlueprintCallable, Category = "ValoAim")
    FValoAimPlayerState GetValoAimPlayerState() const;
};

/** Implement on the weapon/character that owns the game's normal fire path. */
UINTERFACE(BlueprintType, Blueprintable)
class VALOAIMBRIDGE_API UValoAimWeaponUser : public UInterface
{
    GENERATED_BODY()
};

class VALOAIMBRIDGE_API IValoAimWeaponUser
{
    GENERATED_BODY()

public:
    /** Must call the game's own weapon fire function. Return true if a shot was fired. */
    UFUNCTION(BlueprintNativeEvent, BlueprintCallable, Category = "ValoAim")
    bool TryValoAimFire();

    UFUNCTION(BlueprintNativeEvent, BlueprintCallable, Category = "ValoAim")
    FValoAimWeaponState GetValoAimWeaponState() const;
};
