# Intégration Unreal Engine — protocole `aimlab.unreal.v1`

> Statut réel au 2026-11-29 : le **client Python**, le **détecteur natif**, le **sink de
> visée** et un **simulateur de protocole** sont implémentés et testés dans ce dépôt.
> Le **plugin Unreal côté jeu n'est pas fourni** et n'a pas été compilé ni exécuté ici :
> aucun projet Unreal, aucun binaire de jeu et aucun compilateur UE ne sont disponibles
> dans l'environnement de travail. Aucune affirmation de fonctionnement dans le jeu réel
> n'est donc faite.

## 1. Pourquoi ce protocole

Le cahier des charges interdit d'inventer une API d'entrée. La seule voie autorisée est
une interface exposée par les développeurs du jeu de test. Le contrat ci-dessous est
donc une **proposition d'intégration** : le jeu reste maître de l'application du
mouvement, de l'autorisation et du tir.

Principes :

1. **Le jeu est la source de vérité.** Il fournit l'identité, l'équipe, la projection
   écran et la position de tête de chaque acteur. AimLab ne devine pas ces valeurs.
2. **Le joueur garde le tir.** Aucun endpoint ne tire. Le jeu peut refuser toute
   commande hors mode entraînement.
3. **Loopback + jeton.** Le serveur écoute sur `127.0.0.1` et exige
   `Authorization: Bearer <token>` en production.
4. **Correction bornée.** La commande est un delta de caméra en degrés, plafonné par
   `unreal.max_deg_per_tick` côté client et par le jeu côté serveur.
5. **Aucune lecture mémoire, aucun pilote, aucun DMA.** Uniquement HTTP local.

## 2. Transport

| Élément | Valeur |
|---|---|
| Base URL | `http://127.0.0.1:7777` (configurable) |
| Encodage | JSON UTF-8 |
| Version | `protocol: "aimlab.unreal.v1"`, `protocol_version: 1` |
| Auth | `Authorization: Bearer <token>` (recommandé, obligatoire hors loopback) |
| Verbes | `GET /aimlab/v1/hello`, `GET /aimlab/v1/state`, `GET /aimlab/v1/health`, `POST /aimlab/v1/aim` |
| Codes | `200` succès, `400` payload invalide, `401` jeton absent/faux, `403` session non autorisée, `404` route inconnue, `409` état incohérent, `429` limite de débit |

Le client refuse une URL non-loopback sauf `unreal.allow_remote=true`. Il refuse
aussi de démarrer si `training_mode` est faux et `unreal.require_training_mode=true`.

## 3. `GET /aimlab/v1/hello`

```json
{
  "protocol": "aimlab.unreal.v1",
  "protocol_version": 1,
  "game_version": "0.4.2",
  "training_mode": true,
  "training_authorized": true,
  "server_name": "range-server",
  "capabilities": ["state", "aim", "health"]
}
```

`training_authorized=false` signifie que l'état est lisible mais que `/aim` doit être
refusé. Le client affiche « read-only » et n'envoie aucune correction.

## 4. `GET /aimlab/v1/state`

```json
{
  "seq": 18422,
  "game_time": 153.51,
  "camera": {
    "width": 1920,
    "height": 1080,
    "fov_h_deg": 103.0,
    "fov_v_deg": 70.5
  },
  "actors": [
    {
      "actor_id": 17,
      "class_name": "Bot_Enemy",
      "team": "red",
      "is_enemy": true,
      "is_bot": true,
      "alive": true,
      "visible": true,
      "screen_box": [842.0, 331.0, 96.0, 214.0],
      "head_screen": [890.0, 358.0],
      "head_confidence": 0.98,
      "distance_m": 14.2,
      "position_3d": [1240.0, -310.0, 96.0],
      "head_3d": [1240.0, -310.0, 168.0]
    }
  ],
  "training_mode": true,
  "training_authorized": true,
  "server_name": "range-server",
  "map_name": "training_range"
}
```

Contraintes :

- `screen_box` : `[x, y, w, h]` en pixels, origine **haut-gauche**, `w>0`, `h>0`.
- `head_screen` : point de tête projeté, dans les limites de l'image. Un acteur dont
  la tête est hors écran doit être marqué `visible=false` ou omis.
- `head_confidence` : `[0,1]` ; `0` signifie « pas de tête fiable ». AimLab ignore
  alors l'acteur pour la visée.
- `is_enemy` : obligatoire pour la sélection. `false` = allié, jamais sélectionné.
  `null`/absent = inconnu ; `target.require_enemy=true` l'exclut.
- `visible` : occlusion/visibilité calculée par le jeu. Un acteur invisible n'est pas
  détecté par le backend `unreal_native`.
- `alive` : un acteur mort n'est jamais une cible.
- `camera.fov_v_deg` : optionnel ; le client déduit le FOV vertical rectilinéaire si
  absent.
- `seq` doit croître ; `game_time` est informatif.

## 5. `POST /aimlab/v1/aim`

Requête :

```json
{
  "protocol": "aimlab.unreal.v1",
  "protocol_version": 1,
  "seq": 18423,
  "dx_deg": 1.42,
  "dy_deg": -0.37,
  "target_id": 17,
  "t_capture": 153.512
}
```

- `dx_deg` : lacet positif = regarder à droite.
- `dy_deg` : tangage positif = regarder en bas (convention écran, `y` vers le bas).
- `target_id` : identifiant du track sélectionné, pour que le jeu vérifie qu'il est
  toujours vivant et ennemi. `null` est accepté uniquement pour un delta sans cible.
- `t_capture` : horodatage monotone AimLab de la frame source. Il n'est **pas**
  directement comparable à l'horloge du jeu ; le serveur peut mesurer l'âge à
  l'arrivée ou ignorer ce champ. Une synchronisation explicite serait nécessaire
  pour un rejet strict côté jeu.

Réponse :

```json
{"applied": true, "note": "applied dx=1.4200 dy=-0.3700", "seq": 18423}
```

`applied=false` est une réponse valide (cible invalide, mode lecture seule, butée).
Le client la remonte sans la transformer en succès. Toute erreur HTTP/timeout lève
`UnrealError`/`ControlError` et est visible dans les logs et la GUI.

## 6. Ce que le plugin Unreal doit faire

Le plugin n'est pas livré compilé. Les développeurs du jeu doivent :

1. **Exposer un serveur HTTP loopback** (module UE `HttpServer`, ou un serveur
   équivalent) sur un port configurable. Ne jamais écouter sur `0.0.0.0` en production.
2. **Lire le jeton** dans la configuration du serveur de jeu et comparer
   l'en-tête `Authorization` en temps constant.
3. **Vérifier `training_mode` et `training_authorized`** à chaque requête `/aim`.
   Refuser `403` hors session d'entraînement.
4. **Énumérer les acteurs** avec une interface explicite (par exemple
   `IAimLabTargetProvider` ou `IGenericTeamAgentInterface`) : identifiant stable,
   équipe, ennemi, bot, vivant, visibilité.
5. **Projeter la tête et la boîte** avec `PlayerController->ProjectWorldLocationToScreen`
   sur le viewport courant. Utiliser un socket de tête ou la position de tête du
   squelette, pas le centre de la boîte.
6. **Calculer la visibilité** par line trace depuis la caméra vers la tête/le torse,
   en ignorant le propriétaire.
7. **Appliquer la correction** sur le `PlayerController` dans le thread de jeu :
   convertir les degrés en delta de rotation, clamper, puis `SetControlRotation` (ou
   l'API de visée autorisée du jeu). Ne jamais appeler `Fire` ni simuler un clic.
8. **Limiter le débit** (par exemple 240 requêtes/s) et journaliser les refus.
9. **Refuser les valeurs non finies**, les deltas hors bornes et les `target_id`
   inconnus/morts/alliés.

Un squelette C++ indicatif (non compilé ici) est fourni dans
`unreal/AimLabBridge/README.md` pour cadrer l'échange ; il ne remplace pas une
intégration validée dans le projet réel.

## 7. Côté AimLab

| Élément | Fichier |
|---|---|
| Contrat JSON | `src/aimlab/unreal/protocol.py` |
| Client HTTP + auth + clamp | `src/aimlab/unreal/client.py` |
| Source de frames native | `src/aimlab/unreal/source.py` |
| Détecteur `unreal_native` | `src/aimlab/detection/unreal_native.py` |
| Sink `unreal` | `src/aimlab/control/unreal.py` |
| Simulateur de protocole | `src/aimlab/harness/unreal_sim.py` |
| Page GUI | `src/aimlab/gui/pages/unreal.py` |

Le backend `unreal_native` ne fait **pas** de vision par pixels : il consomme
`Frame.native_state` fourni par le jeu. Le backend de capture `unreal` ne fabrique
pas de fausse image de jeu : il crée une frame noire de la taille du viewport pour
porter l'état natif et réutilise ce tampon (pas d'allocation de 6 Mo par frame).

## 8. Validation exécutée ici

```bash
# 1. Tests unitaires et boucle fermée contre le simulateur
QT_QPA_PLATFORM=offscreen python -m pytest -q tests/unit/test_unreal.py

# 2. Démonstration bout en bout (pipeline -> sink -> simulateur)
python -m aimlab.cli e2e-unreal --frames 60

# 3. Serveur de protocole seul (pour brancher la GUI)
python -m aimlab.cli serve-unreal-sim --port 7777 --token change-me
```

Résultat mesuré le 2026-11-29 (`e2e-unreal --frames 60`) :

```json
{"frames": 60, "commands": 58, "applied": 11,
 "initial_screen_error_px": 174.0, "final_screen_error_px": 0.12,
 "converged": true}
```

Ce résultat prouve : sérialisation, auth, détection native, tracking, sélection,
calcul en degrés, envoi HTTP, application par le simulateur et convergence de la
tête. Il **ne prouve pas** que le jeu réel applique le mouvement : le plugin Unreal
et la machine Windows restent à valider.

## 9. Limites connues

1. **Plugin non fourni/compilé** : le contrat est prêt, l'implémentation UE doit être
   faite et testée dans le projet du jeu.
2. **Pas de synchronisation d'horloge** entre AimLab et le jeu : `t_capture` est un
   temps monotone AimLab ; le serveur doit tolérer une petite dérive ou refuser.
3. **HTTP loopback** ajoute de la latence (souvent < 1 ms localement, mais à mesurer).
   Une intégration native par socket partagé pourrait être étudiée si le jeu l'expose.
4. **Pas de TLS** sur loopback ; le jeton protège contre un autre processus local, pas
   contre un administrateur compromis.
5. **Pas de télémétrie de tir** : l'activation reste `require_player_hold` ; le jeu
   peut aussi refuser les commandes hors input joueur.
6. **Pas de validation Windows/GPU** dans cet environnement Linux.
