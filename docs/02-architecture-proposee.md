# PHASE 2 — Architecture proposée

> Ce document est une **proposition** à valider avant codage. Les choix techniques sont justifiés et comparés. Aucune fonctionnalité n'est annoncée comme « testée » : la colonne « validation possible ici » indique ce qui est réellement vérifiable dans l'environnement actuel (Linux CPU) vs sur la cible Windows.

---

## 1. Vue d'ensemble du pipeline (asynchrone, borné, horodaté)

```
[Capture] --frame(ts)--> [Pré-traitement] --img(ts)--> [Détection] --dets(ts)-->
   --(1)                                                       (2)
   [Tracking] --tracks(ts)--> [Estimation tête] --head(ts)--> [Sélection cible]
     (3)                          (4)                          (5)
       --> [Moteur mathématique] --correction(ts)--> [Contrôleur] --cmd(ts)-->
               (6)                                    (7)
                     --> [Interface autorisée du jeu]  (8)
```

Règles transverses (exigences §12) :
- **Chaque objet porte `t_capture` (horodatage de la frame).** Une correction dont `now - t_capture > stale_ms` est **rejetée** et comptée.
- **File bornée + « latest‑wins »** : on ne garde que la frame la plus récente ; les frames trop vieilles sont jetées (jamais de file infinie).
- **Pipeline asynchrone** (threads/queues bornées ou `asyncio`) : capture / inférence / tracking / contrôle séparés ; le GUI lit un état publié, il ne bloque jamais le pipeline.
- **Un seul « bus » d'état** (snapshot immuable) publié à fréquence fixe vers le GUI et le logger.

---

## 2. Décisions par module (A → L)

### A. Capture d'image — **Windows Graphics Capture (WGC)** en primaire, **DXGI Desktop Duplication** en secours

| Solution | Latence | FPS | Compatibilité | CPU | GPU | Stabilité |
|---|---|---|---|---|---|---|
| **WGC** (`Windows.Graphics.Capture`) | faible (GPU→GPU) | élevé | Win10 1803+/Win11, par fenêtre **et** par écran | faible | faible | très bonne, gère resize/focus |
| **DXGI Desktop Duplication** | très faible | élevé | par **écran uniquement** (pas une fenêtre) | faible | faible | bonne mais fragile (multi‑GPU hybride, plein écran exclusif, secure desktop) |
| **Direct3D (render target hook)** | min | max | **intrusif** (injection dans le jeu) | – | – | **refusé** (hors périmètre, non autorisé) |
| **API exposée par le jeu** | min | – | dépend du jeu | – | – | à privilégier **si elle existe** |

**Choix :** WGC par défaut (fenêtre‑aware, robuste aux changements de résolution/fréquence), bascule automatique sur DXGI si WGC échoue. Le jeu devra tourner en **fenêtré sans bordure** (le plein écran exclusif n'est pas capturable par WGC). Si le jeu expose une **source de capture officielle**, elle est prioritaire.
Gestion : multi‑résolutions, changement de fenêtre, pertes d'images, changement de fréquence, erreurs de capture (reconnexion + log).
*Validation possible ici : non (Windows‑only). Backend `Replay` testé ici.*

### B. Prétraitement — OpenCV (CPU) + CUDA/OpenCL si dispo
Redimensionnement letterbox, conversion couleur, normalisation, ROI. Coût minimisé (resize GPU si backend GPU).

### C. Détection des adversaires — **YOLO (v8/11, export ONNX)** en base, **RT‑DETR** en option « haute précision »

| Modèle | Précision | Vitesse | Entraînement | Remarque |
|---|---|---|---|---|
| **YOLOv8/v11** | bonne | **très rapide** | facile, écosystème mature | **choix par défaut** (ONNX Runtime) |
| **RT‑DETR** | meilleure (petits objets) | plus lent | plus lourd | option si GPU suffisant |
| Pose estimation (YOLO‑pose) | bonne + keypoints | rapide | facile | **utilisé pour la tête** (module D) |
| Détecteur de points anatomiques dédié | – | – | – | variante pour la tête |

Sortie normalisée par détection : `{x, y, w, h, conf, temp_id}`. Déduplication : NMS + IoU‑merge. Gestion occlusions/animations via le tracking (module F) et un seuil de confiance.

### D. Identification de la tête — **pose keypoints (nez/yeux/oreilles) → centre de tête**, sinon **repli anatomique** + **lissage temporel**
- On **n'utilise pas** le centre de la bbox comme tête par défaut.
- Source primaire : keypoints de pose (modèle dédié tête ou pose complète) → centre + rayon de tête.
- Repli : ratio anatomique calibré (hauteur tête ≈ k × hauteur corps) si pose indisponible.
- **Score de confiance** dédié (keypoints visibles, stabilité temporelle) → rejet des positions incertaines.
- Lissage : filtre (médiane/EMA) sur N frames pour la stabilité.

### E/F. Tracking — **ByteTrack** (Kalman + association basse confiance)

| Solution | Occlusions | Identité | Complexité | Choix |
|---|---|---|---|---|
| SORT (Kalman + IoU) | moyenne | moyenne | faible | base |
| **ByteTrack** | **bonne** | **bonne** | moyenne | **choix par défaut** |
| DeepSORT/ReID | très bonne | très bonne | lourde (embedding) | option si changements d'identité |
| Kalman seul | – | – | – | composant interne de ByteTrack |

Gère : déplacements rapides, changements de direction, occultations, disparitions/réapparitions (buffer de « lost tracks »), identités incorrectes (seuil de ré‑association). On **ne change pas de cible inutilement** (hystérésis + verrou temporaire).

### G/8. Sélection de cible — configurable
Critères combinés (score pondéré) : distance au centre du viseur, confiance, visibilité, stabilité du tracking, nombre d'adversaires. Modes : auto, plus proche, zone de sélection configurable, **verrouillage temporaire** (lock pendant N ms). La cible sélectionnée est mise en évidence (ID + boîte + tête).

### 9. Moteur mathématique — **module pur, sans dépendance jeu** (testable ici)
Calcule : position viseur (centre écran/ROI), position cible (tête), écarts dx/dy/distance, correction, trajectoire théorique. Contrôleurs interchangeables : **P**, **PID**, **interpolation**, **courbes (easing/Bézier)**. Métriques de convergence : précision, temps de convergence, dépassement (overshoot), stabilité, erreur finale.

**Conversion pixels → entrées souris :** nécessite **FOV, résolution, sensibilité in‑game, DPI**. Ce sont des **paramètres à mesurer/calibrer** (procédure de calibration prévue), pas des constantes inventées.

### 10. Activation par le joueur — machine à états
États : `INACTIVE` → `AVAILABLE` → `ACTIVE` ; plus `INVALID_TARGET`, `TARGET_LOST`. L'assistance n'est active que sur **action volontaire** du joueur (bouton maintenu / touche). **Jamais de tir automatique.** Entrées lues via l'interface autorisée du jeu.

### 11. Contrôleur de mouvement — **via l'interface autorisée uniquement**
Transforme `correction` → commande d'entrée (mouvement de visée). **Dépendance bloquante** : nature de l'API du jeu (HTTP/WebSocket, device virtuel, API interne, shared memory de télémétrie…). Pas d'API → pas de contrôleur « réel » ; on documente et on propose aux devs (cf. doc 03). Limiteur de vitesse (slew‑rate), zone morte, lissage « humain ».

### 12. Synchronisation — voir §1 (asynchrone, horodatage, rejet des frames périmées).

### 13. Performances — **mesures réelles uniquement**
FPS capture/détection, latences (capture, détection, tracking, calcul, totale) en **P50/P95/P99**, FPS moyen/min, CPU, GPU, RAM, VRAM (via `psutil` + NVML/DXGI selon backend). Le banc synthétique produit des mesures **réelles sur ce qui tourne ici** ; les mesures GPU/Windows seront produites **sur la cible**.

### 14. Interface — **backend FastAPI + WebSocket + frontend web** (recommandé)

| Option GUI | Cross‑plateforme | Démo ici (port 12000) | Overlay jeu | Complexité |
|---|---|---|---|---|
| **Web (FastAPI + WS + front)** | **oui** | **oui** | non (fenêtre séparée) | moyenne |
| PyQt6 / PySide6 | oui | difficile (pas d'affichage) | possible | moyenne |
| Electron | oui | lourde | possible | élevée |

**Choix :** interface web (même code sur Windows et dans ce conteneur → **démontrable réellement ici**). 10 onglets demandés. Un overlay sur le jeu (DXGI/WGC + fenêtre transparente) est une **option ultérieure**, pas une exigence du §14.

### 15. Configuration — YAML/JSON typé (Pydantic), **sauvegarde avant écrasement** (`config.backup.<ts>.yaml`), tous les champs documentés.

### 16/17. Tests & validation — stratégie à 3 niveaux
1. **Unitaires** (moteur math, contrôleurs, tracking, sélection) — exécutables ici.
2. **Synthétique / replay** (scénarios §16 : immobile, mouvement, multi, changements brusques, occlusion partielle, cibles proches, disparition, réapparition, changements de résolution, session longue) — exécutables ici, avec **métriques réelles**.
3. **Bout‑en‑bout Windows** (§17) — **uniquement sur la cible**, après livraison du jeu + API. Chaque étape (1→12) vérifiée et journalisée ; échec → cause identifiée.

---

## 3. Contrats de données (horodatés)

```python
Frame(t_capture: float, image: np.ndarray, w: int, h: int)
Detection(x, y, w, h, conf: float, temp_id: int, t_capture: float)
Track(track_id: int, bbox, head_xy, head_conf: float, state: str, t_capture: float)
TargetState(mode, track_id|None, head_xy, conf, status, t_capture)
AimCorrection(dx, dy, dist, controller, t_capture, stale: bool)
AimCommand(dx_mouse, dy_mouse, t_capture, applied: bool)
Metrics(fps, p50, p95, p99, cpu, gpu, ram, vram, t)
```

---

## 4. Arborescence cible du dépôt

```
project/
  src/aimlab/
    capture/      (base.py, wgc.py, dxgi.py, replay.py, synthetic.py)
    preprocess/
    detection/    (base.py, yolo.py, rtdetr.py, pose_head.py)
    tracking/     (bytetrack.py, kalman.py)
    target/       (selector.py)
    math/         (aim_engine.py, controllers.py)
    control/      (base.py, authorized_api.py)
    state/        (bus.py, models.py)
    metrics/      (collector.py)
    config/       (schema.py, loader.py)
    logging/
    ui/           (app.py [FastAPI], static/, templates/)
    cli.py
  tests/          (unit/, synthetic/, replay/)
  config/default.yaml
  docs/
  scripts/        (install_windows.ps1, run.ps1)
```

---

## 5. Détection matérielle & backends (exigence §2)

- **GPU** : `torch.cuda.is_available()`, `onnxruntime.get_available_providers()`.
- Ordre de sélection : `TensorRT` > `CUDA` > `DirectML` > `OpenVINO` > **`CPU`**.
- Aucune hypothèse de compatibilité : si le provider n'est pas listé par le runtime, il n'est **pas** utilisé.
- Backend **CPU par défaut** (seul validable ici).

---

## 6. Ce qui sera réellement testé, et où

| Module | Testable ici (Linux CPU) | Testable sur cible Windows |
|---|---|---|
| Math / contrôleurs | ✅ | ✅ |
| Tracking | ✅ (séquences synthétiques) | ✅ |
| Sélection cible | ✅ | ✅ |
| Capture WGC/DXGI | ❌ | ✅ |
| Détection GPU | ❌ (CPU seulement) | ✅ |
| Contrôleur via API jeu | ❌ | ✅ (si API fournie) |
| E2E §17 | ❌ | ✅ |

---

## 7. Décision demandée

Valider cette architecture **et** fournir les éléments du doc 03 avant de passer à la Phase 3 (capture réelle). Sans le jeu ni l'API d'entrée, les phases 3/7/9/10/12 ne peuvent pas être menées jusqu'au bout.
