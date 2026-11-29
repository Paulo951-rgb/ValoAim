#include "ValoAimTrainingFireComponent.h"

#include "GameFramework/Pawn.h"
#include "GameFramework/PlayerController.h"
#include "ValoAimProviderLookup.h"
#include "ValoAimTargetProvider.h"

UValoAimTrainingFireComponent::UValoAimTrainingFireComponent()
{
    PrimaryComponentTick.bCanEverTick = true;
    PrimaryComponentTick.TickGroup = TG_PostPhysics;
}

bool UValoAimTrainingFireComponent::SelectTarget(const TArray<FValoAimTargetData>& Targets,
                                                 const FVector2D& Crosshair,
                                                 FValoAimTargetData& OutTarget) const
{
    bool bFound = false;
    float BestDistance = TNumericLimits<float>::Max();
    for (const FValoAimTargetData& Target : Targets)
    {
        if (!Target.IsUsableForAssist()
            || Target.HeadConfidence < MinHeadConfidence
            || Target.DistanceMeters > MaxDistanceMeters)
        {
            continue;
        }
        const float Distance = FVector2D::Distance(Target.HeadScreen, Crosshair);
        if (Distance > ActivationRadiusPx || Distance >= BestDistance)
        {
            continue;
        }
        BestDistance = Distance;
        OutTarget = Target;
        bFound = true;
    }
    return bFound;
}

void UValoAimTrainingFireComponent::TickComponent(float DeltaTime, ELevelTick TickType,
                                                  FActorComponentTickFunction* ThisTickFunction)
{
    Super::TickComponent(DeltaTime, TickType, ThisTickFunction);
    if (!bEnabled)
    {
        LastStatus = TEXT("disabled");
        return;
    }
    APlayerController* Controller = Cast<APlayerController>(GetOwner());
    if (!Controller || !Controller->IsLocalController())
    {
        LastStatus = TEXT("owner is not a local PlayerController");
        return;
    }
    UWorld* World = GetWorld();
    if (!World)
    {
        LastStatus = TEXT("no world");
        return;
    }

    UObject* Provider = FindValoAimProvider(World);
    if (bRequireTraining)
    {
        if (!Provider ||
            !IValoAimTargetProvider::Execute_IsTrainingRangeActive(Provider) ||
            !IValoAimTargetProvider::Execute_IsTrainingRangeAuthorized(Provider))
        {
            LastStatus = TEXT("training not active or not authorized");
            return;
        }
    }
    if (!Provider)
    {
        LastStatus = TEXT("no IValoAimTargetProvider");
        return;
    }
    const FValoAimPlayerState PlayerState =
        IValoAimTargetProvider::Execute_GetValoAimPlayerState(Provider);
    if (!PlayerState.bAlive)
    {
        LastStatus = TEXT("player is not alive");
        return;
    }

    APawn* Pawn = Controller->GetPawn();
    if (!Pawn || !Pawn->GetClass()->ImplementsInterface(UValoAimWeaponUser::StaticClass()))
    {
        LastStatus = TEXT("pawn has no IValoAimWeaponUser");
        return;
    }
    const FValoAimWeaponState Weapon = IValoAimWeaponUser::Execute_GetValoAimWeaponState(Pawn);
    if (!Weapon.bCanFire)
    {
        LastStatus = TEXT("weapon cannot fire");
        return;
    }
    if (Weapon.bReloading)
    {
        LastStatus = TEXT("reloading");
        return;
    }
    if (Weapon.Ammo <= 0)
    {
        LastStatus = TEXT("no ammo");
        return;
    }
    const float Now = World->GetTimeSeconds();
    const float Interval = FMath::Max(MinimumIntervalSeconds, Weapon.SecondsBetweenShots);
    if (Now - LastFireTime < Interval)
    {
        LastStatus = TEXT("cooldown");
        return;
    }

    TArray<FValoAimTargetData> Targets;
    IValoAimTargetProvider::Execute_GetValoAimTargets(Provider, Targets);

    int32 Width = 0;
    int32 Height = 0;
    Controller->GetViewportSize(Width, Height);
    if (Width <= 0 || Height <= 0)
    {
        LastStatus = TEXT("no viewport");
        return;
    }
    const FValoAimCameraData Camera = IValoAimTargetProvider::Execute_GetValoAimCamera(Provider);
    FVector2D Crosshair = Camera.Crosshair;
    if (Crosshair.IsNearlyZero() ||
        Crosshair.X < 0.0f || Crosshair.X >= Width ||
        Crosshair.Y < 0.0f || Crosshair.Y >= Height)
    {
        LastStatus = TEXT("provider returned no valid crosshair");
        return;
    }

    FValoAimTargetData Target;
    if (!SelectTarget(Targets, Crosshair, Target))
    {
        LastStatus = TEXT("no valid target");
        return;
    }
    if (IValoAimWeaponUser::Execute_TryValoAimFire(Pawn))
    {
        LastFireTime = Now;
        LastStatus = FString::Printf(TEXT("fired target=%d"), Target.ActorId);
    }
    else
    {
        LastStatus = TEXT("weapon refused the shot");
    }
}
