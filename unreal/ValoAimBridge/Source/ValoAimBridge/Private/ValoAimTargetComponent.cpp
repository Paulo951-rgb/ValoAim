#include "ValoAimTargetComponent.h"

#include "Camera/PlayerCameraManager.h"
#include "Components/SkeletalMeshComponent.h"
#include "Engine/World.h"
#include "GameFramework/PlayerController.h"
#include "Kismet/GameplayStatics.h"

UValoAimTargetComponent::UValoAimTargetComponent()
{
    PrimaryComponentTick.bCanEverTick = false;
}

bool UValoAimTargetComponent::ResolveHeadLocation(FVector& OutHead) const
{
    const AActor* Owner = GetOwner();
    if (!Owner)
    {
        return false;
    }
    if (!HeadSocketName.IsNone())
    {
        if (const USkeletalMeshComponent* Mesh = Owner->FindComponentByClass<USkeletalMeshComponent>())
        {
            if (Mesh->DoesSocketExist(HeadSocketName))
            {
                OutHead = Mesh->GetSocketLocation(HeadSocketName);
                return true;
            }
        }
    }
    FVector Origin;
    FVector Extent;
    Owner->GetActorBounds(false, Origin, Extent);
    OutHead = FVector(Origin.X, Origin.Y, Origin.Z + Extent.Z + HeadHeightOffset);
    return false;
}

bool UValoAimTargetComponent::IsVisibleFrom(APlayerController* Viewer, const FVector& WorldHead) const
{
    if (!bTraceVisibility || !Viewer || !GetWorld())
    {
        return true;
    }
    const APlayerCameraManager* Camera = Viewer->PlayerCameraManager;
    if (!Camera)
    {
        return false;
    }
    FHitResult Hit;
    FCollisionQueryParams Params(SCENE_QUERY_STAT(ValoAimVisibility), false, GetOwner());
    const bool bBlocked = GetWorld()->LineTraceSingleByChannel(
        Hit, Camera->GetCameraLocation(), WorldHead, ECC_Visibility, Params);
    return !bBlocked || Hit.GetActor() == GetOwner();
}

bool UValoAimTargetComponent::BuildTargetData(APlayerController* Viewer, FValoAimTargetData& OutData) const
{
    const AActor* Owner = GetOwner();
    if (!Owner || !Viewer || !bAlive || ActorId == INDEX_NONE)
    {
        return false;
    }
    FVector Origin;
    FVector Extent;
    Owner->GetActorBounds(false, Origin, Extent);
    FVector HeadWorld;
    const bool bHeadFromSocket = ResolveHeadLocation(HeadWorld);
    FVector2D HeadScreen;
    if (!UGameplayStatics::ProjectWorldToScreen(Viewer, HeadWorld, HeadScreen, true))
    {
        return false;
    }
    int32 ViewportWidth = 0;
    int32 ViewportHeight = 0;
    Viewer->GetViewportSize(ViewportWidth, ViewportHeight);
    if (ViewportWidth <= 0 || ViewportHeight <= 0 ||
        HeadScreen.X < 0.0 || HeadScreen.Y < 0.0 ||
        HeadScreen.X >= static_cast<float>(ViewportWidth) ||
        HeadScreen.Y >= static_cast<float>(ViewportHeight))
    {
        return false;
    }
    // Project the eight bounds corners and keep the on-screen extents.
    FVector2D Min(FLT_MAX, FLT_MAX);
    FVector2D Max(-FLT_MAX, -FLT_MAX);
    int32 Projected = 0;
    for (int32 X = -1; X <= 1; X += 2)
    {
        for (int32 Y = -1; Y <= 1; Y += 2)
        {
            for (int32 Z = -1; Z <= 1; Z += 2)
            {
                FVector2D Corner;
                if (UGameplayStatics::ProjectWorldToScreen(Viewer, Origin + FVector(X, Y, Z) * Extent, Corner, true))
                {
                    Min = FVector2D(FMath::Min(Min.X, Corner.X), FMath::Min(Min.Y, Corner.Y));
                    Max = FVector2D(FMath::Max(Max.X, Corner.X), FMath::Max(Max.Y, Corner.Y));
                    ++Projected;
                }
            }
        }
    }
    if (Projected < 2 || Max.X <= Min.X || Max.Y <= Min.Y)
    {
        return false;
    }

    OutData.ActorId = ActorId;
    OutData.CharacterName = CharacterName;
    OutData.Team = Team;
    OutData.bIsEnemy = bIsEnemy;
    OutData.bIsBot = bIsBot;
    OutData.bAlive = bAlive;
    OutData.bVisible = IsVisibleFrom(Viewer, HeadWorld);
    OutData.ScreenBoxOrigin = Min;
    OutData.ScreenBoxSize = Max - Min;
    OutData.HeadScreen = HeadScreen;
    OutData.HeadConfidence = OutData.bVisible ? (bHeadFromSocket ? 1.0f : 0.5f) : 0.0f;
    OutData.bHeadAuthoritative = bHeadFromSocket;
    OutData.WorldHead = HeadWorld;
    OutData.WorldFeet = FVector(Origin.X, Origin.Y, Origin.Z - Extent.Z);
    OutData.bHasDistance = false;
    if (const APlayerCameraManager* Camera = Viewer->PlayerCameraManager)
    {
        OutData.DistanceMeters = FVector::Dist(Camera->GetCameraLocation(), HeadWorld) / 100.0f;
        OutData.bHasDistance = true;
    }
    return true;
}
