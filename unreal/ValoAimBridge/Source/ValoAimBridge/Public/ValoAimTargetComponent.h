#pragma once

#include "CoreMinimal.h"
#include "Components/ActorComponent.h"
#include "ValoAimTypes.h"
#include "ValoAimTargetComponent.generated.h"

class APlayerController;

/**
 * Attach to every bot/character that ValoAim may see. The component projects the
 * head socket and actor bounds into the player viewport and traces visibility.
 * The game owns identity, team, life state and visibility; this component only
 * reads them.
 */
UCLASS(ClassGroup = (ValoAim), meta = (BlueprintSpawnableComponent))
class VALOAIMBRIDGE_API UValoAimTargetComponent : public UActorComponent
{
    GENERATED_BODY()

public:
    UValoAimTargetComponent();

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim")
    int32 ActorId = INDEX_NONE;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim")
    FString CharacterName;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim")
    FString Team;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim")
    bool bIsEnemy = false;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim")
    bool bIsBot = false;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim")
    bool bAlive = false;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim")
    FName HeadSocketName = NAME_None;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim")
    float HeadHeightOffset = 0.0f;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim")
    bool bTraceVisibility = true;

    /** Build a snapshot for one player's viewport. Returns false when off-screen or dead. */
    UFUNCTION(BlueprintCallable, Category = "ValoAim")
    bool BuildTargetData(APlayerController* Viewer, FValoAimTargetData& OutData) const;

    UFUNCTION(BlueprintCallable, Category = "ValoAim")
    void SetAlive(bool bNewAlive) { bAlive = bNewAlive; }

private:
    bool ResolveHeadLocation(FVector& OutHead) const;
    bool IsVisibleFrom(APlayerController* Viewer, const FVector& WorldHead) const;
};
