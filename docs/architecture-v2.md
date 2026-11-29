# Architecture ValoAim v2 (Phase 2)

Ce document définit l'architecture cible, les interfaces entre modules, les
structures de données et le protocole natif du jeu. Il fait autorité pour le code
`src/valoaim`.

---

## 1. Principe directeur

Une seule boucle, des responsabilités séparées :

```
GUI (3 pages)
   │  commandes / abonnements
   ▼
ApplicationController
   ├── Settings (persistés)
   ├── FrameAcquisition  ──► LatestSlot (file bornée, la plus récente gagne)
   ├── DetectionEngine   ──► détections normalisées
   ├── TargetTracker     ──► pistes persistantes
   ├── HeadEstimator     ──► point de tête + méthode + confiance
   ├── TargetEvaluator   ──► cible valide + distance au viseur
   ├── GameClient        ──► état natif (acteurs, caméra, viseur, camp)
   ├── AssistController  ──► demande de correction (degrés)
   ├── TrainingFireController ──► demande de tir (camp d'entraînement)
   └── MetricsCollector  ──► latences, FPS, session, export
```

Règles :

- Le GUI ne calcule rien de lourd : il lit des instantanés publiés par
  `ApplicationController`.
- Aucune dépendance circulaire : `contracts` ne dépend de rien ; les moteurs
  dépendent de `contracts` ; `app` dépend des moteurs ; `gui` dépend de `app`.
- Le jeu est **l'autorité finale** : toute commande passe par `GameClient`, le jeu
  peut refuser, et une cible invalide arrête immédiatement l'assistance.
- Une fonctionnalité non mesurée est déclarée non validée.

---

## 2. Contrats de données (`valoaim.contracts`)

Module `coordinates.py` : transformations explicites viewport ↔ frame ↔ écran et
pixels → degrés. `merge_native` remet les boîtes natives à l'échelle de l'image
capturée ; une capture de zone (crop) est exclue du merge natif car son origine
viewport n'est pas connue.

Conventions (identiques à l'ancien dépôt, conservées) :

- Coordonnées image : origine **en haut à gauche**, x vers la droite, y vers le
  bas, pixels flottants. Boîte = `(x, y, w, h)`, `w > 0`, `h > 0`.
- Temps internes du pipeline : secondes **monotones** (`time.perf_counter()`).
  Le protocole `valoaim.game.v2` utilise en revanche des timestamps epoch
  (`time.time()` / `FDateTime::UtcNow`) pour la fraîcheur et le TTL des commandes.
- Confiance : `[0, 1]`.
- Angles : degrés.
- Correction : degrés de rotation caméra (`dx_deg`, `dy_deg`) ; le jeu convertit
  dans son unité interne.

### `Frame`

```python
@dataclass(frozen=True, slots=True)
class Frame:
    frame_id: int
    t_capture: float
    image: np.ndarray            # BGR ou gray
    source: str                  # "screen", "video", "synthetic", "native"
    dt: float | None = None
    # width, height et size sont des propriétés calculées depuis image.
```

### `Detection`

```python
@dataclass(frozen=True, slots=True)
class Detection:
    frame_id: int
    t_capture: float
    class_id: int
    class_name: str              # "unknown" si hors des classes du modèle
    confidence: float
    bbox: BBox                   # x, y, w, h
    keypoints: tuple[Keypoint, ...] = ()  # center est une propriété calculée
    native_actor_id: int | None = None
    is_enemy: bool | None = None
    is_bot: bool | None = None
    alive: bool | None = None
    visible: bool | None = None
    distance_m: float | None = None
```

### `Track`

```python
@dataclass(slots=True)
class Track:
    track_id: int
    class_id: int
    class_name: str
    confidence: float
    bbox: BBox
    velocity: Point              # px/s
    first_seen: float
    last_seen: float
    age: int
    hits: int
    missed: int
    confirmed: bool
    history: deque[BBox]         # courte, pour lissage
    head: HeadEstimate | None
    native_actor_id: int | None
    is_bot: bool | None
```

### `HeadEstimate`

```python
class HeadMethod(str, Enum):
    NATIVE = "native"
    POSE = "pose"
    ANATOMICAL = "anatomical"
    UNAVAILABLE = "unavailable"

@dataclass(frozen=True, slots=True)
class HeadEstimate:
    x: float
    y: float
    confidence: float
    method: HeadMethod
    authoritative: bool = False
```

### `TargetState`

```python
@dataclass(frozen=True, slots=True)
class TargetState:
    valid: bool
    t_capture: float
    track_id: int | None
    head: HeadEstimate | None
    distance_px: float | None
    distance_m: float | None
    reason: str
    class_name: str
    native_actor_id: int | None
    is_bot: bool | None
    visible: bool | None
```

### `AimRequest` / `FireRequest`

```python
@dataclass(frozen=True, slots=True)
class AimRequest:
    target_id: int
    dx_deg: float
    dy_deg: float
    t_capture: float
    confidence: float

@dataclass(frozen=True, slots=True)
class FireRequest:
    target_id: int
    t_capture: float
    confidence: float
```

### `MetricsSnapshot`

Latences (P50/P95/P99/moyenne), FPS capture/détection/tracking, ressources,
nombre de détections/pistes, cible, état de l'assistance, état du tir, état de la
connexion, backend réel, erreurs.

---

## 3. Interfaces entre modules

### 3.1 `FrameSource`

```python
class FrameSource(Protocol):
    def open(self) -> SourceInfo: ...
    def read(self) -> Frame | None: ...   # None = fin de flux
    def close(self) -> None: ...
    @property
    def info(self) -> SourceInfo: ...
```

Implémentations : `VideoSource` (fichier/vidéo/dossier), `SyntheticSource`,
`ScreenSource` (Windows uniquement).

Le thread de capture écrit dans `LatestSlot`. La politique est **la plus récente
gagne** : si le traitement est en retard, les images intermédiaires sont jetées et
comptées. L'âge de l'image est mesuré à la consommation ; une image plus vieille
que `stale_ms` est rejetée avant inférence.

### 3.2 `DetectionBackend`

```python
class DetectionBackend(Protocol):
    name: str
    def load(self) -> ModelInfo: ...
    def infer(self, image: np.ndarray) -> list[RawDetection]: ...
    def close(self) -> None: ...
    @property
    def class_names(self) -> tuple[str, ...]: ...
```

`DetectionEngine` ajoute : prétraitement, post-traitement, NMS, filtrage par
classe/confiance, conversion des coordonnées, mesure du temps, gestion des
changements de résolution, gestion des erreurs. Il expose :

```python
class DetectionEngine:
    def load(self) -> ModelInfo: ...
    def detect(self, frame: Frame) -> list[Detection]: ...
    def close(self) -> None: ...
    @property
    def model_info(self) -> ModelInfo: ...
```

Backends fournis :

| Backend | Usage | Dépendance |
|---|---|---|
| `ultralytics_pt` | `best.pt` fourni par l'utilisateur | `ultralytics`, `torch` |
| `onnxruntime` | `best.onnx` (recommandé) | `onnxruntime` |
| `synthetic` | tests et démonstration déterministes | aucune |

Le choix est automatique : GPU réellement disponible (CUDA si `torch.cuda`
disponible, DirectML si le provider ONNX Runtime est présent), sinon CPU. Le
backend et le provider **effectivement utilisés** sont affichés.

### 3.3 `TargetTracker`

```python
class TargetTracker:
    def step(self, detections, t_capture, frame_size) -> list[Track]: ...
    def reset(self) -> None: ...
```

- Filtre de Kalman vitesse constante par piste.
- Association hongroise sur l'IoU, puis sur la distance de centre (mouvement
  rapide), avec contrainte de classe.
- `min_hits` pour confirmer, `max_missed_ms` pour retirer.
- Ré-échelle sur changement de résolution.
- Aucune dépendance au GUI.

### 3.4 `HeadEstimator`

Priorité stricte :

1. `NATIVE` : projection fournie par le jeu (`head_screen`), autoritaire.
2. `POSE` : keypoints du modèle de pose si un tel modèle est chargé.
3. `ANATOMICAL` : `x = centre de la boîte`, `y = haut + ratio * hauteur`,
   **explicitement marqué approximatif**.

Le modèle 8 classes ne fournit pas de keypoints : en pratique, sans données
natives, la méthode est `ANATOMICAL` et la confiance est réduite. Une position
native basse confiance et autoritaire est rejetée (`UNAVAILABLE`), jamais
remplacée par une estimation géométrique.

### 3.5 `TargetEvaluator`

Filtre et choisit une cible unique :

- ennemi (`is_enemy is True`), bot si l'information native existe
  (`is_bot is False` rejeté), vivant, visible si l'information existe ;
- tête disponible et `head.confidence >= min_head_conf` ;
- distance au viseur `<= activation_radius_px` ;
- distance réelle `<= max_distance_m` ; une cible native sans distance est
  rejetée (`distance_unknown`) au lieu de supposer une distance nulle ;
- verrou temporaire pour éviter le battement ;
- état `valid`, raison (`no_target`, `target_lost`, `not_enemy`, `not_visible`,
  `out_of_radius`, `head_unreliable`, …).

### 3.6 `AssistController`

```python
class AssistController:
    def update(self, *, target, crosshair, camera, training, settings) -> AssistDecision: ...
    def reset(self) -> None: ...
```

Vérifications dans l'ordre :

1. assistance activée par l'utilisateur ;
2. jeu connecté ;
3. camp d'entraînement actif et autorisé ;
4. cible valide, ennemie, vivante, visible ;
5. tête fiable ;
6. viseur dans le rayon d'activation ;
7. distance réelle sous la limite.

Calcul :

```
offset_px = head - crosshair
deg_per_px = fov_h_deg / viewport_width
raw_dx = offset_px.x * deg_per_px
raw_dy = -offset_px.y * deg_per_px
```

puis gain de sensibilité, zone morte, amplitude maximale par tick, limitation de
vitesse indépendante du framerate, et interpolation progressive. Aucun jitter
aléatoire. Si la cible devient invalide : `reset()` immédiat, aucune commande.

Le jeu applique la correction et peut la refuser. Le contrôleur Python ne fait
jamais bouger la souris ni la mémoire du jeu.

### 3.7 `TrainingFireController`

```python
class TrainingFireController:
    def update(self, *, target, game, weapon, settings, now) -> FireDecision: ...
```

Conditions cumulatives : mode entraînement actif et autorisé, cible ennemie
vivante visible, tête fiable, arme autorisant le tir, pas de rechargement,
cadence respectée, munitions disponibles, tir automatique activé. Désactivé par
défaut. Le jeu revérifie toutes les conditions et utilise son système de tir
normal.

### 3.8 `GameClient`

```python
class GameClient:
    def connect(self) -> GameHello: ...
    def state(self) -> GameState: ...
    def send_aim(self, request: AimRequest) -> GameAck: ...
    def send_fire(self, request: FireRequest) -> FireAck: ...
    def health(self) -> float: ...
    def close(self) -> None: ...
    @property
    def connected(self) -> bool: ...
```

Boucle locale uniquement, jeton bearer, timeout court, validation stricte,
journalisation sans jeton, invalidation immédiate de l'état à la déconnexion.

### 3.9 `MetricsCollector`

- Fenêtres glissantes de latence (capture, inférence, tracking, bout en bout).
- FPS capture / détection / tracking.
- CPU, RAM, GPU/VRAM seulement si une source réelle existe.
- Statistiques de session : début, durée, images, détections, pistes, corrections
  demandées/appliquées, tirs.
- Export JSON et CSV.

---

## 4. Protocole `valoaim.game.v2`

JSON sur HTTP/1.1, **boucle locale par défaut** (`127.0.0.1`/`localhost`/`::1`).
Un déploiement non local exige `allow_remote=true` explicite.

### 4.1 Authentification et session

- Jeton partagé : en-tête `Authorization: Bearer <token>`.
- Jeton lu depuis les réglages ou `VALOAIM_GAME_TOKEN`.
- `hello` renvoie un `session_id` ; toutes les requêtes suivantes doivent le
  fournir. Un `session_id` inconnu ou expiré est refusé (`409`).
- Le jeton n'est jamais journalisé.
- Chaque commande porte `command_seq` (strictement croissant), `timestamp`
  (epoch) et `ttl_ms` (1–2 000 ms). Le jeu refuse doublons, ordre inversé et
  commandes expirées.
- `state.seq` est un compteur d'état distinct de `command_seq` ; le client refuse
  un état qui recule.

### 4.2 Endpoints

| Méthode | Chemin | Rôle |
|---|---|---|
| `GET` | `/valoaim/v2/hello` | version, capacités, session, camp d'entraînement |
| `GET` | `/valoaim/v2/state` | caméra, viseur, joueur, acteurs, camp |
| `POST` | `/valoaim/v2/aim` | correction caméra bornée |
| `POST` | `/valoaim/v2/fire` | demande de tir (camp d'entraînement) |
| `GET` | `/valoaim/v2/health` | vivacité |

### 4.3 `hello`

```json
{
  "protocol": "valoaim.game.v2",
  "protocol_version": 2,
  "game_version": "0.4.1",
  "session_id": "8f14e45fceea167a",
  "server_time": 1234.567,
  "training_mode": true,
  "training_authorized": true,
  "capabilities": ["state", "aim", "fire", "head_projection", "visibility"],
  "last_command_seq": 4211
}
```

Refus si `protocol` ou `protocol_version` ne correspond pas. `last_command_seq`
permet à un client qui se reconnecte à la même session de continuer la séquence
sans être rejeté comme doublon.

### 4.4 `state`

```json
{
  "session_id": "8f14e45fceea167a",
  "seq": 4211,
  "timestamp": 1234.612,
  "camera": {
    "width": 1920, "height": 1080,
    "fov_h_deg": 103.0, "fov_v_deg": 70.5,
    "crosshair": [960.0, 540.0]
  },
  "player": {"alive": true, "team": "blue", "can_fire": true, "reloading": false, "ammo": 25},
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
      "screen_box": [880.0, 300.0, 80.0, 200.0],
      "head_screen": [920.0, 330.0],
      "head_confidence": 1.0,
      "head_authoritative": true,
      "distance_m": 14.2,
      "position_3d": [1.2, 3.4, 0.0],
      "head_3d": [1.2, 3.4, 1.7]
    }
  ]
}
```

Validation : types stricts, nombres finis, `w > 0`, `h > 0`, confiance dans
`[0, 1]`, tête dans le viewport, `seq` croissant, `timestamp` frais.
`head_authoritative` est `true` seulement pour une tête fournie par le jeu ;
une projection anatomique est explicitement non autoritaire.

### 4.5 `aim`

Requête :

```json
{"session_id": "...", "command_seq": 4212, "timestamp": 1234.62,
 "ttl_ms": 250.0, "target_id": 101, "dx_deg": 0.42, "dy_deg": -0.11}
```

Réponse : `{"applied": true, "reason": "ok", "seq": 4212}`.

Le jeu vérifie session, enveloppe, version, camp actif **et** autorisé, cible
vivante/ennemie/bot/visible, tête fiable, distance, amplitude (≤ 45°), cadence,
puis applique une interpolation progressive. Refus explicite sinon. Le composant
revérifie la cible à chaque tick et s'arrête dès qu'elle devient invalide.

### 4.6 `fire`

Requête :
`{"session_id": "...", "command_seq": 4213, "timestamp": 1234.63,
 "ttl_ms": 250.0, "target_id": 101}`.
Réponse : `{"fired": true, "reason": "ok", "shots": 3, "seq": 4213}`.

Le jeu vérifie l'enveloppe, le mode entraînement actif et autorisé, la cible
vivante/ennemie/bot/visible, la tête fiable, la distance, le joueur vivant,
l'arme, les munitions, le rechargement, la cadence, puis appelle **son système de
tir normal**.

### 4.7 Codes d'erreur

| Code | Sens |
|---|---|
| `400` | JSON invalide / champ invalide |
| `401` | jeton absent ou invalide |
| `403` | action non autorisée (hors entraînement, cible alliée/morte/invisible) |
| `409` | session inconnue/expirée, version incompatible |
| `429` | débit dépassé |
| `503` | jeu non prêt |

---

## 5. Plugin Unreal (côté jeu)

Le plugin `unreal/ValoAimBridge` fournit (source non compilée, voir
`docs/known-limitations.md` et `docs/game-protocol-v2.md`) :

- `IValoAimTargetProvider` : interface de données de cible.
- `UValoAimTargetComponent` : identifiant, classe, équipe, bot, vivant, visibilité,
  socket de tête, boîte écran.
- `UValoAimAimAssistComponent` : conditions, correction progressive bornée,
  application au `PlayerController` du jeu.
- `UValoAimTrainingFireComponent` : vérifications et appel du tir normal du jeu.
- `UValoAimBridgeSubsystem` : serveur HTTP local, session, jeton, validation,
  enveloppe de commande, rate limiting, journalisation. Les handlers HTTP
  déplacent les lectures de monde sur le game thread. L'attente est bornée si
  le travail n'a pas démarré ; si le game thread exécute déjà la commande, le
  handler attend sa fin pour ne pas appliquer une commande en retard (voir
  `known-limitations.md`).
- `UValoAimDebugComponent` : visualisation des cibles et des décisions.

Le plugin **ne fait aucune lecture mémoire, n'injecte rien, ne remplace pas la
souris**. Il n'est pas compilé dans cet environnement ; voir
`docs/known-limitations.md`.

---

## 6. Threads et arrêt propre

| Thread | Rôle | Arrêt |
|---|---|---|
| capture | lit la source, publie dans `LatestSlot` | `stop_event` + `close()` source |
| processing | détection → tracking → tête → cible → assistance → tir → métriques | `stop_event`, jointure avec timeout |
| game poll | interroge `/state` à basse fréquence | `stop_event`, `GameClient.close()` |
| GUI | aucun calcul lourd ; `QTimer` lit les instantanés | `closeEvent` → `controller.stop()` |

`ApplicationController.stop()` est idempotent, joint les threads, ferme le modèle,
le client de jeu et le collecteur, puis publie l'état `stopped`.

---

## 7. Configuration utilisateur

Sept réglages visibles, persistés dans un JSON unique :

| Réglage | Défaut | Effet |
|---|---|---|
| Fréquence d'analyse | 60 FPS | cadence cible de la boucle |
| Seuil de confiance | 0.50 | détections sous ce seuil ignorées |
| Sensibilité de l'assistance | 0.50 | gain appliqué à la correction |
| Rayon d'activation | 220 px | distance viseur ↔ tête |
| Distance maximale | 40 m | limite de cible |
| Assistance activée | **non** | interrupteur général |
| Tir automatique | **non** | camp d'entraînement uniquement |

Section avancée repliable : endpoint du jeu, jeton, chemin du modèle, source de
capture, taille d'entrée, profil de performance, overlay de debug. Toute valeur
est accessible dans l'interface ; aucun fichier YAML à éditer.

---

## 8. Critères de sortie de la refonte

1. L'application démarre sans erreur (offscreen inclus).
2. Le modèle se charge automatiquement s'il est présent ; diagnostic clair sinon.
3. Le flux est analysé en continu avec une file bornée.
4. Les 8 classes sont détectées et les inconnues marquées `unknown`.
5. Les identifiants de tracking restent stables sur les scénarios testés.
6. Les têtes sont natives, pose ou anatomiques **avec méthode affichée**.
7. L'interface reste fluide (aucun calcul lourd dans le thread GUI).
8. Les statistiques proviennent de mesures réelles.
9. La connexion native est testée contre le simulateur, **pas** déclarée validée
   dans le vrai jeu.
10. L'assistance et le tir sont bornés par les conditions de sécurité.
11. Les tests automatisés passent.
12. Les limites restantes sont documentées.
