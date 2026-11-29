#pragma once

#include "CoreMinimal.h"
#include "Components/ActorComponent.h"
#include "ValoAimDebugComponent.generated.h"

/** Draws head markers, feet-to-head lines and name labels. Debug only; no gameplay effect. */
UCLASS(ClassGroup = (ValoAim), meta = (BlueprintSpawnableComponent))
class VALOAIMBRIDGE_API UValoAimDebugComponent : public UActorComponent
{
    GENERATED_BODY()

public:
    UValoAimDebugComponent();

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim")
    bool bDrawTargets = false;

    UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "ValoAim")
    float Lifetime = 0.0f;

    virtual void TickComponent(float DeltaTime, ELevelTick TickType,
                               FActorComponentTickFunction* ThisTickFunction) override;
};
