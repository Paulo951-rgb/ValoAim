#include "ValoAimDebugComponent.h"

#include "DrawDebugHelpers.h"
#include "GameFramework/PlayerController.h"
#include "ValoAimTargetProvider.h"

UValoAimDebugComponent::UValoAimDebugComponent()
{
    PrimaryComponentTick.bCanEverTick = true;
}

void UValoAimDebugComponent::TickComponent(float DeltaTime, ELevelTick TickType,
                                           FActorComponentTickFunction* ThisTickFunction)
{
    Super::TickComponent(DeltaTime, TickType, ThisTickFunction);
    if (!bDrawTargets)
    {
        return;
    }
    APlayerController* Controller = Cast<APlayerController>(GetOwner());
    UWorld* World = GetWorld();
    if (!Controller || !World || !Controller->GetClass()->ImplementsInterface(UValoAimTargetProvider::StaticClass()))
    {
        return;
    }
    TArray<FValoAimTargetData> Targets;
    IValoAimTargetProvider::Execute_GetValoAimTargets(Controller, Targets);
    const FColor Color = FColor::Green;
    for (const FValoAimTargetData& Target : Targets)
    {
        if (!Target.bAlive)
        {
            continue;
        }
        const FColor TargetColor = Target.bIsEnemy ? FColor::Red : FColor::Blue;
        DrawDebugSphere(World, Target.WorldHead, 6.0f, 8, TargetColor, false, Lifetime);
        DrawDebugLine(World, Target.WorldFeet, Target.WorldHead, TargetColor, false, Lifetime, 0, 1.5f);
        DrawDebugString(World, Target.WorldHead + FVector(0, 0, 15), Target.CharacterName,
                        nullptr, TargetColor, Lifetime);
    }
}
