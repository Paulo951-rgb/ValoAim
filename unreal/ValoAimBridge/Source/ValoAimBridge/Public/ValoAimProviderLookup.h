#pragma once

#include "CoreMinimal.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "GameFramework/GameModeBase.h"
#include "GameFramework/GameStateBase.h"
#include "GameFramework/Pawn.h"
#include "GameFramework/PlayerController.h"
#include "ValoAimTargetProvider.h"

/** Locate the object that implements IValoAimTargetProvider for the local player. */
inline UObject* FindValoAimProvider(UWorld* World)
{
    if (!World)
    {
        return nullptr;
    }
    if (APlayerController* Controller = World->GetFirstPlayerController())
    {
        if (Controller->GetClass()->ImplementsInterface(UValoAimTargetProvider::StaticClass()))
        {
            return Controller;
        }
        if (APawn* Pawn = Controller->GetPawn())
        {
            if (Pawn->GetClass()->ImplementsInterface(UValoAimTargetProvider::StaticClass()))
            {
                return Pawn;
            }
        }
    }
    if (AGameModeBase* GameMode = World->GetAuthGameMode())
    {
        if (GameMode->GetClass()->ImplementsInterface(UValoAimTargetProvider::StaticClass()))
        {
            return GameMode;
        }
    }
    if (AGameStateBase* GameState = World->GetGameState())
    {
        if (GameState->GetClass()->ImplementsInterface(UValoAimTargetProvider::StaticClass()))
        {
            return GameState;
        }
    }
    for (TActorIterator<AActor> It(World); It; ++It)
    {
        AActor* Actor = *It;
        if (Actor && Actor->GetClass()->ImplementsInterface(UValoAimTargetProvider::StaticClass()))
        {
            return Actor;
        }
    }
    return nullptr;
}
