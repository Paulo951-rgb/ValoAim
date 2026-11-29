#include "ValoAimAimAssistComponent.h"

#include "Camera/PlayerCameraManager.h"
#include "GameFramework/PlayerController.h"
#include "HAL/PlatformTime.h"
#include "ValoAimProviderLookup.h"
#include "ValoAimTargetProvider.h"

UValoAimAimAssistComponent::UValoAimAimAssistComponent()
{
    PrimaryComponentTick.bCanEverTick = true;
    PrimaryComponentTick.TickGroup = TG_PostPhysics;
}

void UValoAimAimAssistComponent::StopAssist()
{
    SmoothedYaw = 0.0f;
    SmoothedPitch = 0.0f;
    CurrentTargetId = INDEX_NONE;
    PendingYaw = 0.0f;
    PendingPitch = 0.0f;
    bHasPending = false;
    ExternalTargetId = INDEX_NONE;
    LastExternalCommandTime = -1000.0;
}

void UValoAimAimAssistComponent::ApplyExternalCorrection(int32 TargetId, float YawDegrees,
                                                         float PitchDegrees)
{
    if (!bEnabled || TargetId == INDEX_NONE ||
        !FMath::IsFinite(YawDegrees) || !FMath::IsFinite(PitchDegrees))
    {
        return;
    }
    if (TargetId != ExternalTargetId)
    {
        // Never carry a correction queued for a previous target into a new one.
        PendingYaw = 0.0f;
        PendingPitch = 0.0f;
        bHasPending = false;
    }
    ExternalTargetId = TargetId;
    PendingYaw += FMath::Clamp(YawDegrees, -MaxStepDegrees, MaxStepDegrees);
    PendingPitch += FMath::Clamp(PitchDegrees, -MaxStepDegrees, MaxStepDegrees);
    PendingYaw = FMath::Clamp(PendingYaw, -MaxStepDegrees, MaxStepDegrees);
    PendingPitch = FMath::Clamp(PendingPitch, -MaxStepDegrees, MaxStepDegrees);
    bHasPending = true;
    LastExternalCommandTime = FPlatformTime::Seconds();
}

bool UValoAimAimAssistComponent::SelectTarget(const TArray<FValoAimTargetData>& Targets,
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

void UValoAimAimAssistComponent::ApplyCameraDelta(APlayerController* Controller,
                                                  float YawDegrees, float PitchDegrees) const
{
    if (!Controller || !Controller->IsLocalController())
    {
        return;
    }
    FRotator Rotation = Controller->GetControlRotation();
    Rotation.Yaw += YawDegrees;
    Rotation.Pitch = FMath::Clamp(Rotation.Pitch + PitchDegrees, -89.0f, 89.0f);
    Rotation.Roll = 0.0f;
    Controller->SetControlRotation(Rotation);
}

void UValoAimAimAssistComponent::TickComponent(float DeltaTime, ELevelTick TickType,
                                               FActorComponentTickFunction* ThisTickFunction)
{
    Super::TickComponent(DeltaTime, TickType, ThisTickFunction);
    if (!bEnabled)
    {
        LastStatus = TEXT("disabled");
        StopAssist();
        return;
    }
    APlayerController* Controller = Cast<APlayerController>(GetOwner());
    if (!Controller || !Controller->IsLocalController())
    {
        LastStatus = TEXT("owner is not a local PlayerController");
        StopAssist();
        return;
    }

    UObject* Provider = FindValoAimProvider(GetWorld());
    if (bRequireTraining)
    {
        if (!Provider ||
            !IValoAimTargetProvider::Execute_IsTrainingRangeActive(Provider) ||
            !IValoAimTargetProvider::Execute_IsTrainingRangeAuthorized(Provider))
        {
            LastStatus = TEXT("training not active or not authorized");
            StopAssist();
            return;
        }
    }

    if (!Provider)
    {
        LastStatus = TEXT("no IValoAimTargetProvider");
        StopAssist();
        return;
    }

    if (bExternalControl)
    {
        if (!bHasPending)
        {
            LastStatus = TEXT("waiting for bridge");
            return;
        }
        if (FPlatformTime::Seconds() - LastExternalCommandTime > ExternalCommandTimeoutSeconds)
        {
            LastStatus = TEXT("external command expired");
            StopAssist();
            return;
        }
        TArray<FValoAimTargetData> ExternalTargets;
        IValoAimTargetProvider::Execute_GetValoAimTargets(Provider, ExternalTargets);
        bool bTargetValid = false;
        for (const FValoAimTargetData& Candidate : ExternalTargets)
        {
            if (Candidate.ActorId == ExternalTargetId && Candidate.IsUsableForAssist() &&
                Candidate.HeadConfidence >= MinHeadConfidence &&
                Candidate.DistanceMeters <= MaxDistanceMeters)
            {
                bTargetValid = true;
                break;
            }
        }
        if (!bTargetValid)
        {
            LastStatus = TEXT("external target invalid");
            StopAssist();
            return;
        }
        const float Dt = FMath::Clamp(DeltaTime, 0.001f, 0.25f);
        const float MaxSlew = MaxSpeedDegreesPerSecond * Dt;
        const float Yaw = FMath::Clamp(PendingYaw, -FMath::Min(MaxStepDegrees, MaxSlew),
                                        FMath::Min(MaxStepDegrees, MaxSlew));
        const float Pitch = FMath::Clamp(PendingPitch, -FMath::Min(MaxStepDegrees, MaxSlew),
                                          FMath::Min(MaxStepDegrees, MaxSlew));
        ApplyCameraDelta(Controller, Yaw, Pitch);
        PendingYaw -= Yaw;
        PendingPitch -= Pitch;
        if (FMath::Abs(PendingYaw) < 1e-4f && FMath::Abs(PendingPitch) < 1e-4f)
        {
            bHasPending = false;
        }
        LastStatus = FString::Printf(TEXT("external yaw=%.3f pitch=%.3f"), Yaw, Pitch);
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
        StopAssist();
        return;
    }
    FValoAimCameraData Camera = IValoAimTargetProvider::Execute_GetValoAimCamera(Provider);
    FVector2D Crosshair = Camera.Crosshair;
    if (Crosshair.IsNearlyZero() ||
        Crosshair.X < 0.0f || Crosshair.X >= Width ||
        Crosshair.Y < 0.0f || Crosshair.Y >= Height)
    {
        LastStatus = TEXT("provider returned no valid crosshair");
        StopAssist();
        return;
    }

    FValoAimTargetData Target;
    if (!SelectTarget(Targets, Crosshair, Target))
    {
        LastStatus = TEXT("no valid target");
        StopAssist();
        return;
    }
    if (Target.ActorId != CurrentTargetId)
    {
        StopAssist();
        CurrentTargetId = Target.ActorId;
    }

    float FovX = Camera.HorizontalFovDegrees;
    if (FovX <= 1.0f)
    {
        if (!Controller->PlayerCameraManager)
        {
            LastStatus = TEXT("no camera manager or horizontal FOV");
            StopAssist();
            return;
        }
        FovX = Controller->PlayerCameraManager->GetFOVAngle();
    }
    const float FovY = Camera.VerticalFovDegrees > 1.0f
        ? Camera.VerticalFovDegrees
        : FMath::RadiansToDegrees(2.0f * FMath::Atan(
            FMath::Tan(FMath::DegreesToRadians(FovX) * 0.5f) * Height / Width));
    const float Gain = 0.10f + 0.90f * FMath::Clamp(Sensitivity, 0.0f, 1.0f);
    const FVector2D Offset = Target.HeadScreen - Crosshair;
    const float DesiredYaw = Offset.X * (FovX / Width) * Gain;
    const float DesiredPitch = -Offset.Y * (FovY / Height) * Gain;

    const float Dt = FMath::Clamp(DeltaTime, 0.001f, 0.25f);
    const float Alpha = 1.0f - FMath::Exp(-Dt / FMath::Max(0.001f, SmoothingTauSeconds));
    SmoothedYaw += Alpha * (DesiredYaw - SmoothedYaw);
    SmoothedPitch += Alpha * (DesiredPitch - SmoothedPitch);

    const float MaxSlew = MaxSpeedDegreesPerSecond * Dt;
    const float Yaw = FMath::Clamp(SmoothedYaw, -FMath::Min(MaxStepDegrees, MaxSlew),
                                    FMath::Min(MaxStepDegrees, MaxSlew));
    const float Pitch = FMath::Clamp(SmoothedPitch, -FMath::Min(MaxStepDegrees, MaxSlew),
                                      FMath::Min(MaxStepDegrees, MaxSlew));
    if (FMath::Abs(Yaw) < 1e-4f && FMath::Abs(Pitch) < 1e-4f)
    {
        LastStatus = TEXT("converged");
        return;
    }
    ApplyCameraDelta(Controller, Yaw, Pitch);
    LastStatus = FString::Printf(TEXT("active target=%d yaw=%.3f pitch=%.3f"), Target.ActorId, Yaw, Pitch);
}
