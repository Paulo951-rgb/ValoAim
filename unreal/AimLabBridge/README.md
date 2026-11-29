# AimLabBridge (référence d'intégration Unreal — non compilée)

Ce dossier ne contient **pas** un plugin prêt à l'emploi. Il documente le point
d'entrée attendu côté jeu pour le protocole `aimlab.unreal.v1`
(`docs/13-unreal-integration.md`). Aucun fichier de ce dossier n'a été compilé ni
exécuté contre un projet Unreal dans cet environnement.

## Responsabilités du plugin

- serveur HTTP loopback (module `HttpServer`) ;
- vérification du jeton et du mode entraînement ;
- énumération d'acteurs via une interface explicite ;
- projection écran de la tête et de la boîte ;
- application d'un delta de rotation borné sur le `PlayerController` ;
- refus de tout tir.

## Contrat minimal

```
GET  /aimlab/v1/hello
GET  /aimlab/v1/state
GET  /aimlab/v1/health
POST /aimlab/v1/aim   {"dx_deg": float, "dy_deg": float, "target_id": int|null, "t_capture": float}
```

## Interface de cible suggérée

```cpp
UINTERFACE(BlueprintType)
class UAimLabTargetProvider : public UInterface { GENERATED_BODY() };

class IAimLabTargetProvider
{
    GENERATED_BODY()
public:
    virtual int64 GetAimLabActorId() const = 0;
    virtual FString GetAimLabTeam() const = 0;
    virtual bool IsAimLabEnemy() const = 0;
    virtual bool IsAimLabBot() const = 0;
    virtual bool IsAimLabVisibleFrom(const FVector& ViewLocation) const = 0;
    virtual FVector GetAimLabHeadLocation() const = 0;
};
```

## Application de la correction

Le jeu doit convertir les degrés en unités de son contrôleur de caméra, clamper, puis
appliquer dans le thread de jeu. Exemple de principe (à adapter à l'API réelle du
projet) :

```cpp
const float MaxDeg = 5.0f;
const float Dx = FMath::Clamp(DeltaYawDeg, -MaxDeg, MaxDeg);
const float Dy = FMath::Clamp(DeltaPitchDeg, -MaxDeg, MaxDeg);
FRotator Rot = PC->GetControlRotation();
Rot.Yaw += Dx;
Rot.Pitch = FMath::Clamp(Rot.Pitch + Dy, -89.0f, 89.0f);
PC->SetControlRotation(Rot);
// Ne jamais appeler Fire / StartFire ici.
```

`SetControlRotation` est un exemple : si le jeu possède une API de visée autorisée
plus précise (composant de caméra, input action), elle doit être utilisée à la place.

## Sécurité

- loopback uniquement ;
- jeton obligatoire en production ;
- `training_authorized` vérifié à chaque commande ;
- débit limité ;
- aucune lecture mémoire, aucun pilote, aucun DMA ;
- build d'entraînement uniquement, jamais un client multijoueur commercial.
