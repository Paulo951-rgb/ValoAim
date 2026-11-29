# Protocole natif `valoaim.game.v2`

Protocole local entre ValoAim (client) et le jeu (serveur). Le jeu reste
**l'autorité finale** : il valide chaque commande et peut la refuser.

- Transport : HTTP/1.1, JSON UTF-8.
- Écoute : `127.0.0.1` uniquement par défaut. Un endpoint non local exige
  `allow_remote_game=true` dans ValoAim **et** une décision explicite côté jeu.
- Authentification : `Authorization: Bearer <jeton>` sur toutes les routes sauf
  `/health`.
- Session : `/hello` retourne `session_id` ; toutes les autres requêtes envoient
  `X-ValoAim-Session: <session_id>`.
- Version : `protocol = "valoaim.game.v2"`, `protocol_version = 2`.
- Aucune lecture mémoire, aucune injection, aucun pilote souris.

## 1. `GET /valoaim/v2/hello`

Réponse 200 :

```json
{
  "protocol": "valoaim.game.v2",
  "protocol_version": 2,
  "game_version": "1.4.2",
  "session_id": "8f3c1a2b4d5e6f70",
  "server_time": 12345.67,
  "training_mode": true,
  "training_authorized": true,
  "capabilities": ["state", "aim", "fire", "head_projection", "visibility"],
  "game_name": "My Training Range"
}
```

ValoAim refuse une version ou un protocole différent. `training_mode` doit être
vrai pour lancer l'analyse ; `training_authorized` doit être vrai pour que
l'assistance et le tir soient envoyés.

## 2. `GET /valoaim/v2/state`

Réponse 200 :

```json
{
  "session_id": "8f3c1a2b4d5e6f70",
  "seq": 4212,
  "timestamp": 12345.71,
  "camera": {
    "width": 1920,
    "height": 1080,
    "fov_h_deg": 103.0,
    "fov_v_deg": 70.0,
    "crosshair": [960.0, 540.0]
  },
  "player": {
    "alive": true,
    "team": "blue",
    "can_fire": true,
    "reloading": false,
    "ammo": 30
  },
  "training": {"active": true, "authorized": true},
  "actors": [
    {
      "actor_id": 101,
      "class_name": "yoru",
      "team": "red",
      "is_enemy": true,
      "is_bot": true,
      "alive": true,
      "visible": true,
      "screen_box": [1080.0, 380.0, 80.0, 190.0],
      "head_screen": [1120.0, 410.0],
      "head_confidence": 1.0,
      "distance_m": 14.2,
      "position_3d": [1200.0, 340.0, 0.0],
      "head_3d": [1200.0, 340.0, 170.0]
    }
  ],
  "map_name": "training_range",
  "game_name": "My Training Range"
}
```

Règles de validation côté ValoAim :

- `session_id` identique à celui de `/hello` ;
- `seq` entier positif, `timestamp` fini ;
- caméra : dimensions > 0, FOV dans `(1, 179)`, viseur dans le viewport ;
- acteur : `screen_box` de largeur/hauteur > 0, `head_confidence` dans `[0,1]`,
  `distance_m >= 0` ;
- un acteur sans tête fiable a `head_confidence = 0` ;
- un acteur inconnu du modèle doit être envoyé avec son vrai nom ; ValoAim
  l'affiche `unknown` s'il n'appartient pas aux 8 classes, sans inventer
  d'identité.

## 3. `POST /valoaim/v2/aim`

Requête :

```json
{
  "session_id": "8f3c1a2b4d5e6f70",
  "seq": 4212,
  "timestamp": 12345.72,
  "target_id": 101,
  "dx_deg": 0.42,
  "dy_deg": -0.11
}
```

Réponse 200 : `{"applied": true, "reason": "ok", "seq": 4212}`.

Le jeu vérifie : session, entraînement actif et autorisé, cible existante,
vivante, ennemie, visible, amplitude finie, cadence. Il applique ensuite une
interpolation progressive bornée via sa caméra. Toute condition fausse ⇒ refus.

Convention : `dx_deg > 0` tourne la caméra vers la droite ; `dy_deg > 0` la
tourne vers le haut.

## 4. `POST /valoaim/v2/fire`

Requête :

```json
{"session_id": "8f3c1a2b4d5e6f70", "timestamp": 12345.73, "target_id": 101}
```

Réponse 200 : `{"fired": true, "reason": "ok", "shots": 3}`.

Le jeu vérifie l'entraînement autorisé, la cible vivante/ennemie/visible, l'arme,
les munitions, le rechargement et la cadence, puis appelle **son système de tir
normal**. Un refus de cadence/munitions retourne `fired: false` avec une raison.

## 5. `GET /valoaim/v2/health`

Pas d'authentification. Réponse : `{"ok": true, "game": "...", "training": true}`.
Sert uniquement à vérifier que le pont local répond.

## 6. Codes d'erreur

| Code | Sens |
|---|---|
| 400 | JSON ou champ invalide |
| 401 | jeton absent/invalide |
| 403 | action refusée (hors entraînement, cible alliée/morte/invisible, arme) |
| 409 | session inconnue ou version incompatible |
| 429 | débit d'assistance dépassé |
| 503 | jeu non prêt |

## 7. Simulateur de protocole

Le simulateur est un **outil de développement**, pas le jeu :

```bash
python -m valoaim serve-sim --port 7777 --token dev-token
python -m valoaim check --endpoint http://127.0.0.1:7777 --token dev-token
```

Il implémente réellement les routes, la session, le jeton, les règles de cible,
la cadence de tir et le déplacement de caméra. Les tests automatisés l'utilisent
pour valider le client et la chaîne d'assistance/tir. Il ne prouve pas que le
plugin Unreal fonctionne dans le vrai jeu.

## 8. Implémentation Unreal

Voir `unreal/ValoAimBridge/README.md`. Le plugin est fourni en source, **non
compilé et non exécuté** dans cet environnement. Il expose exactement les routes
ci-dessus via `FHttpServerModule`, avec jeton, session, rate limiting et appel du
tir normal du jeu.
