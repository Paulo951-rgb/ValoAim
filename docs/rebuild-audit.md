# Audit de refonte ValoAim (Phase 1)

Date : 2026-11-29
Branche de travail : `rebuild/v2`
Référence auditée : commit `a5651d1` (`feat: harden capture, add native Unreal bridge and audit fixes`)

Cet audit décrit **ce qui existe réellement**, ce qui est mesuré, ce qui est
incomplet et ce qui doit être remplacé. Il ne reprend pas les affirmations du
README sans vérification.

---

## 1. Périmètre inspecté

| Élément | Volume / état |
|---|---|
| Paquet Python existant `src/aimlab` | 108 fichiers, ~9 850 lignes |
| Tests existants | 270 tests legacy + 200 tests v2 collectés, tous verts dans le conteneur Linux |
| Interface graphique | 12 pages PySide6, testée en mode `offscreen` |
| Plugin Unreal | source C++ v2 présente (`ValoAimBridgeSubsystem`, composants cible/assistance/tir/debug), **non compilée ici** |
| Modèles embarqués | aucun dans Git ; le dossier local `models/` peut contenir des poids non versionnés |
| Configuration | YAML unique `config/default.yaml` + schéma Pydantic très technique |
| CI | `.github/workflows/ci.yml` |

Commande de vérification exécutée :

```bash
QT_QPA_PLATFORM=offscreen python -m pytest -q      # 470 tests collectés, 6 ignorés dans ce conteneur
```

---

## 2. Inventaire fonctionnel du dépôt existant

### 2.1 Ce qui fonctionne réellement (vérifié)

| Domaine | Constat | Preuve |
|---|---|---|
| Contrats de données | `contracts.py` est cohérent, typé, validé | `tests/unit/test_contracts.py` |
| Capture image / vidéo / dossier | réelle, horodatée, testée | `tests/replay`, `tests/unit/test_capture.py` |
| Capture synthétique | scène déterministe, testée | `tests/synthetic` |
| Détection ONNX YOLOv8/YOLO11 | décodeur + NMS réels, testés sur YOLO11n réel | `tests/unit/test_yolo_decoders.py`, `tests/integration/test_real_model.py` |
| Détection pose ONNX | keypoints COCO-17, testée | idem |
| Tracking ByteTrack + Kalman | association IoU/hongroise, perte temporelle, testé | `tests/unit/test_bytetrack.py`, `tests/unit/test_kalman.py` |
| Estimation de tête | anatomique + pose + lissage, testée | `tests/unit/test_head.py` |
| Sélection de cible | score, zone, verrou, testée | `tests/unit/test_target.py` |
| Moteur d'assistance | P / PID / interpolation / courbe, testé | `tests/unit/test_aim_engine.py`, `test_controllers.py` |
| Métriques | latences P50/P95/P99, CPU/RAM, NVML optionnel | `tests/unit/test_metrics.py` |
| Protocole `aimlab.unreal.v1` | client + simulateur réels, testés en boucle locale | `tests/unit/test_unreal.py`, `tests/unit/test_harness.py` |
| GUI | 12 pages, démarrage/arrêt testés en offscreen | `tests/gui/test_desktop_app.py` |
| Fermeture des workers | testée | `tests/gui`, `tests/synthetic/test_threaded_runner.py` |

Ces briques sont **réutilisables conceptuellement** : contrats de coordonnées,
filtre de Kalman, association hongroise, décodeur YOLO, collecte de latences,
gestion de l'arrêt des threads. Elles seront reprises dans la nouvelle
architecture, avec une API simplifiée.

### 2.2 Ce qui est incomplet ou non prouvé

| Élément | Problème |
|---|---|
| Plugin Unreal | Le code C++ v2 existe, mais n'a pas été compilé ni exécuté dans un vrai projet Unreal. Les signatures HTTP ont été vérifiées contre les en-têtes du moteur ; la validation en jeu reste ouverte. |
| Capture WGC / DXGI | Adaptateurs réels autour de bibliothèques optionnelles, **jamais exécutés sous Windows 11** dans cet environnement. |
| Tir automatique | **Inexistant**. Le code interdit même explicitement tout tir. |
| Protocole de jeu v2 | Inexistant. Le protocole v1 n'a ni identifiant de session, ni version de jeu négociée, ni endpoint de tir, ni état du camp d'entraînement détaillé. |
| Modèle 8 personnages | **Non intégré**. Aucun `.pt`/`.onnx` dans `models/`, aucun backend Ultralytics `.pt`. |
| Interface | 12 pages, dont 9 pages techniques (Capture, Detection, Tracking, Target, Aim Controller, Performance, Statistics, Logs, Benchmark, Unreal). Contraire à la demande de 3 pages. |
| Configuration | Un YAML de 100+ clés, non persisté depuis l'interface, non adapté à un utilisateur non technique. |
| Auto-configuration | Partielle : détection des providers ONNX oui, mais pas de découverte de modèle, pas de test de connexion au jeu au démarrage, pas de profil automatique. |
| Latence de bout en bout | Mesurée, mais pas de politique de file bornée avec rejet des images anciennes dans le GUI (le `LatestSlot` existe côté runner). |
| Statistiques de session | Pas de session persistée/exportée avec tirs, corrections demandées/appliquées. |

### 2.3 Ce qui est inutile ou à supprimer de l'interface

- Pages `Capture`, `Detection`, `Tracking`, `Target`, `Aim Controller`,
  `Performance`, `Statistics`, `Logs`, `Benchmark`, `Unreal` : trop techniques,
  redondantes avec les réglages utiles.
- Paramètres YAML internes (HSV du blob, seuils ByteTrack, gains PID, fenêtres de
  lissage, poids de score, etc.) : à masquer ou supprimer de l'interface.
- Scénarios de benchmark synthétiques exposés comme fonctionnalité principale.
- Onboarding multi-étapes.
- Sinks HTTP/JSON de référence et `game_api` non implémenté : à retirer du
  parcours utilisateur (le seul chemin natif est le protocole de jeu).

### 2.4 Ce qui doit être remplacé

| Ancien | Nouveau |
|---|---|
| `config/default.yaml` + schéma complet | `Settings` simple, persisté en JSON, 7 réglages visibles |
| 12 pages GUI | 3 pages : Accueil, Analyse, Paramètres |
| `aimlab.unreal.v1` | `valoaim.game.v2` avec session, auth, timestamp, validation, tir |
| Plugin Unreal « référence » | Plugin C++ v2 (non compilé ici, voir limites) |
| Backend ONNX génériques uniquement | `DetectionEngine` avec backend `.pt` Ultralytics + `.onnx` ONNX Runtime + backend synthétique de test |
| Sélection de cible dispersée | `TargetEvaluator` unique, indépendant du GUI |
| Pas de tir | `TrainingFireController` Python + composant C++ côté jeu |

---

## 3. Audit du dépôt de détection `aleyaneez/Valorant-Characters-Detection`

### 3.1 Contenu réel

```
best.pt                                        # 19,3 Mo, YOLO11s
test.py                                        # script d'inférence minimal
requirements.txt                               # ultralytics 8.3.223, torch 2.9, opencv 4.12
ProyectoCV-RocíoRivas-AlejandroYáñez.ipynb      # notebook d'entraînement/validation
README.md
```

Aucun dataset n'est présent dans le dépôt : le notebook le télécharge depuis
Google Drive et l'exporte depuis Roboflow. Aucun fichier `LICENSE`.

### 3.2 Classes réellement enregistrées dans `best.pt`

Vérifié en chargeant le modèle avec Ultralytics :

```python
{0: 'iso', 1: 'jett', 2: 'neon', 3: 'phoenix',
 4: 'raze', 5: 'reyna', 6: 'waylay', 7: 'yoru'}
```

Ce sont **8 duellistes uniquement**. Le modèle ne reconnaît ni les autres agents,
ni les objets, ni les coéquipiers par équipe. Toute sortie hors de ces 8 classes
doit être traitée comme `unknown`, jamais comme un agent inventé.

Taille d'entrée d'origine : **960 × 960**, stride 32, tâche `detect`.
SHA-256 de `best.pt` auditée :
`8bd1c0afcba721f5d190aef9849cc0db8c7561963f179e2a8cf21d2ed9b472fe`.

### 3.3 Performances annoncées vs mesurées

Le README annonce un mAP50 de 0,94. Nous ne reproduisons pas le mAP COCO complet,
mais nous avons téléchargé le dataset officiel (export Roboflow v2, 240 images
`valid`) et mesuré précision/rappel à IoU 0,5 avec le modèle ONNX 640 :

| Seuil | Précision | Rappel | F1 |
|---:|---:|---:|---:|
| 0,25 | 0,962 | 0,954 | 0,958 |
| 0,50 | 0,974 | 0,950 | 0,962 |

Les 8 classes sont représentées. Détail et méthodologie :
`docs/detection-validation.md`, brut :
`benchmarks/detection-validation-valid240.json`.

Mesures d'inférence réelles (CPU Linux, 4 vCPU, sans GPU) :

| Backend | Entrée | Temps moyen | P95 | FPS |
|---|---:|---:|---:|---:|
| ONNX Runtime CPU | 640 | 127,5 ms | 142,2 ms | 7,5 |
| ONNX Runtime CPU | 960 | 292,6 ms | 324,0 ms | 3,3 |
| PyTorch CPU (`.pt`) | 640 | 209,2 ms | 657,3 ms | 4,4 |

Ces chiffres sont Linux/CPU. Aucun chiffre GPU n'est mesuré ni annoncé.

### 3.4 Licence et redistribution

| Ressource | Licence | Conséquence |
|---|---|---|
| Code du dépôt externe | **aucune licence déclarée** | pas de droit de redistribution explicite |
| Dataset Roboflow | **CC BY 4.0** (déclaré dans `data.yaml`) | attribution obligatoire ; images de jeu à droits limités |
| `best.pt` | dérivé d'Ultralytics YOLO11s, **AGPL-3.0** | redistribution soumise à l'AGPL-3.0 et aux droits du dataset |

**Décision d'architecture** : le dépôt ne contient **aucun poids ni image**. Le
modèle est fourni par l'utilisateur (`models/best.pt` ou `best.onnx`, ignorés par
Git). Voir `THIRD_PARTY_NOTICES.md`.

### 3.5 Limites connues du modèle

- Entraîné sur **Ascent uniquement**, 1 250 images, 1 654 annotations.
- 8 duellistes seulement ; les autres agents sont ignorés ou mal classés.
- Pas d'annotations de tête : le modèle ne fournit **que des boîtes**.
- Confiance recommandée par les auteurs : 0,8 ; à 0,8 certaines détections
  lointaines disparaissent. Nous exposerons un seuil réglable (défaut 0,5).
- Risque de faux positifs sur des éléments décoratifs proches des couleurs des
  agents ; le tracking et la sélection de cible doivent filtrer.
- Aucune validation multi-cartes, multi-distances, multi-résolutions.

---

## 4. Risques techniques identifiés

| Risque | Impact | Mitigation prévue |
|---|---|---|
| Modèle absent / illisible | application inutilisable | diagnostic clair, chargement paresseux, message dans l'UI |
| Backend GPU annoncé mais inactif | tromperie | afficher le provider réellement utilisé, test de chargement |
| Plugin Unreal non compilé | intégration non prouvée | documenter explicitement, fournir un simulateur pour les tests |
| Capture Windows non testée ici | inconnue | échec explicite hors Windows, validation cible listée comme ouverte |
| Latence CPU élevée | FPS faibles | profil automatique, taille d'entrée réglable, file bornée |
| Changement de résolution | pistes/tracks incohérents | remise à l'échelle + reset explicite |
| Perte de connexion jeu | commandes fantômes | timeout court, invalidation immédiate de la cible, arrêt de l'assistance |
| Licence AGPL du modèle | distribution illégale | aucun poids dans le dépôt, avertissement utilisateur |
| Deux paquets (`aimlab` legacy, `valoaim` v2) | confusion | `valoaim` est le produit ; `aimlab` reste en lecture seule pour retour arrière et sera supprimé après validation cible |

---

## 5. Décision de refonte

1. **Nouveau paquet** `src/valoaim` : architecture en couches, contrats propres,
   aucune dépendance vers `aimlab`.
2. **`src/aimlab` conservé tel quel** sur la branche pour retour arrière ; il n'est
   plus référencé par les points d'entrée. Sa suppression est planifiée après
   validation Windows/jeu (voir `docs/known-limitations.md`).
3. **Interface refaite** : 3 pages, thème sombre, réglages persistés.
4. **Détection** : `DetectionEngine` avec backend `.pt` (Ultralytics), `.onnx`
   (ONNX Runtime) et backend synthétique déterministe pour les tests.
5. **Tracking / tête / ciblage** : modules indépendants, réutilisant les
   algorithmes éprouvés (Kalman, hongrois, lissage) avec une API neuve.
6. **Intégration native** : protocole `valoaim.game.v2` réel, client, simulateur,
   plugin Unreal C++.
7. **Sécurité** : boucle locale, jeton, session, version, validation, timeout,
   aucune lecture mémoire, aucun pilote souris, aucun tir hors camp d'entraînement.
8. **Preuves** : tests automatisés par couche + mesures réelles CPU. Aucune
   fonctionnalité native ne sera déclarée validée dans le vrai jeu.

---

## 6. Éléments manquants à fournir par le propriétaire du jeu

Pour finaliser l'intégration réelle, il faudra :

1. Le nom exact du module Unreal et la version du moteur (5.3, 5.4, 5.5…).
2. La classe du personnage joueur et le composant de caméra utilisé.
3. L'API de tir normale du jeu (fonction Blueprint/C++ à appeler).
4. La convention d'équipe (`TeamID`, `GenericTeamAgentInterface`, etc.).
5. La méthode de test de visibilité (trace caméra → tête).
6. Un build de test du jeu pour compiler et exécuter le plugin.
7. L'autorisation écrite d'utiliser le modèle et le dataset si l'application doit
   être distribuée.

---

## 7. Mise à jour après implémentation (v2)

Cette section remplace les estimations de la phase 1 par l'état livré.

| Élément | État livré |
|---|---|
| Interface | 3 pages, testée offscreen |
| Détection réelle | ONNX 640/960 + `.pt`, 8 classes, validée sur 240 images |
| Tracking | Kalman + association hongroise, tests croisement/occlusion/disparition |
| Tête | native > pose > anatomique, méthode affichée, native invalide non remplacée |
| Protocole | `valoaim.game.v2` + client + simulateur + tests |
| Assistance | bornée, progressive, arrêt immédiat, tests |
| Tir | entraînement uniquement, cadence/munitions, tests simulateur |
| Plugin Unreal | source complète fournie, **non compilée ni testée** |
| Tests | 200 tests v2 (470 avec le legacy), tous verts dans le conteneur |
| Mesures | voir `docs/performance-report.md` |
| Limites | voir `docs/known-limitations.md` |

Le paquet `src/aimlab` reste présent pour retour arrière, mais les points d'entrée
v2 (`valoaim`) ne l'importent pas.


---

## 8. Audit de durcissement du pont natif (passe du 2026-11-29)

Cette passe a corrigé des défauts concrets dans le protocole et le plugin. Elle
ne remplace pas une validation dans le vrai jeu.

### 8.1 Défauts trouvés et corrigés

| Défaut | Preuve / correction |
|---|---|
| Les handlers C++ utilisaient une signature `const FHttpServerResponse*&` incompatible avec `FHttpResultCallback` de l'API HTTPServer | Réécriture en `const FHttpResultCallback&`, réponse `TUniquePtr<FHttpServerResponse>`, code HTTP affecté après `Create`. |
| Les réponses HTTP étaient allouées hors du game thread alors que les handlers Unreal s'exécutent sur un thread de travail | `RunOnGameThread` avec `TPromise`/`TFuture` ; l'état est possédé par la promesse, pas par la pile HTTP. L'attente est bornée si le travail n'a pas démarré ; si le game thread exécute déjà la commande, le handler attend la fin pour ne pas appliquer une commande en retard. |
| Les routes n'étaient pas conservées, donc impossibles à délier | `TArray<FHttpRouteHandle>` + `UnbindRoute` dans `StopBridge`. |
| `AimPayload`/`FirePayload` n'avaient ni séquence ni TTL ; un doublon ou une commande ancienne pouvait être appliqué | `command_seq`, `timestamp`, `ttl_ms` validés dans `protocol.py`, `client.py`, `simulator.py` et le plugin. |
| Le plugin ne vérifiait que le mode entraînement, pas l'autorisation | `IsTrainingRangeActive` **et** `IsTrainingRangeAuthorized` dans `ApplyAim`, `ApplyFire`, le composant d'assistance et le composant de tir. |
| Le filtre « bot » n'était pas appliqué dans `IsUsableForAssist` | `bIsBot` ajouté à la condition ; une cible non-bot est refusée. |
| Le plugin ne vérifiait pas l'état vivant du joueur avant le tir | `GetValoAimPlayerState` ajouté à l'interface ; `bAlive` obligatoire. |
| La confiance de tête était fixée à `1.0` même pour une projection anatomique | `ResolveHeadLocation` retourne si la tête vient d'une socket ; sinon `head_confidence=0.5` et `head_authoritative=false`. |
| Le composant d'assistance pouvait appliquer une correction externe sans revérifier la cible | `ExternalTargetId` + validation de la cible à chaque tick, timeout de commande externe, arrêt immédiat. |
| La configuration caméra par défaut inventait `1920×1080`, FOV `103°` et viseur central | Valeurs par défaut à zéro ; le provider doit fournir le viewport réel, sinon `/state` échoue explicitement. |
| Le packaging et la CI pointaient encore vers `aimlab` | `packaging/valoaim.spec`, entry point v2, scripts PowerShell et workflow CI mis à jour. |
| Un modèle à 8 classes sans métadonnées était étiqueté comme les huit duellistes | Suppression du repli sur `VALORANT_CLASSES` par simple comptage ; noms `class_0..class_7` et aucune identité inventée. |
| Le plugin envoyait `distance_m=0.0` quand la caméra ne permettait pas de mesurer la distance | `bHasDistance` + JSON `null` ; le client et le `TargetEvaluator` refusent alors l'assistance/le tir. |
| Le plugin pouvait sérialiser une tête, une boîte ou une distance non finie et faire échouer tout `/state` | Validation par acteur dans `BuildStateJson` ; un acteur malformé est ignoré, le reste de l'état reste valide. |
| Une trame démarrée avant une déconnexion pouvait encore utiliser l'ancien état natif | `_process_frame` remet `game_state=None` si le client n'est plus connecté. |
| Une erreur de construction du client de jeu laissait le contrôleur bloqué en `STARTING` | Construction entourée de `try/except`, état `ERROR`, ressources fermées. |
| Un chemin de modèle explicite absent pouvait retomber silencieusement sur le backend synthétique | Le repli synthétique n'est autorisé que si aucun modèle explicite n'est demandé ; un modèle sélectionné absent/invalide échoue explicitement. |
| Un acteur natif visible que le modèle CV ne détectait pas était perdu | `merge_native` ajoute désormais les acteurs natifs visibles non appariés ; le jeu reste autoritaire. |
| Une tête projetée par le jeu mais non autoritaire était remplacée par une estimation CV | `HeadEstimator` préfère la projection du jeu et conserve son étiquette approximative ; une tête native autoritaire invalide ne retombe jamais sur une estimation. |
| Le compteur d'erreurs était incrémenté deux fois par frame en échec | Suppression de l'incrément dupliqué dans `_process_loop`. |
| L'état du jeu n'était pas vérifié frais et le simulateur utilisait `perf_counter` comme timestamp | Horodatage epoch cohérent (simulateur, plugin) ; le client refuse un état de plus de 5 s et n'envoie aucune commande si son dernier état a plus de 2 s. |
| Le client de jeu du diagnostic n'était pas fermé si `/hello` échouait | Fermeture dans `finally`. |
| Le statut bot natif n'était pas propagé au pipeline Python | `Detection.is_bot` → `Track.is_bot` → `TargetState.is_bot` ; le `TargetEvaluator`, l'assistance et le tir refusent `is_bot=False`, même si le plugin reste l'autorité finale. |
| Le viseur natif n'était pas remis à l'échelle de la frame capturée | `ViewportTransform.viewport_to_frame` pour le viseur et `frame_size` pour le calcul degrés/pixel ; un test couvre le cas 1920×1080 → 960×540. |
| Une frame stale laissait la cible et les actions précédentes dans le snapshot | `_process_frame` remet `_target`, `_last_assist` et `_last_fire` à `None` quand la frame est rejetée. |
| Une erreur d'ouverture de capture n'était pas remontée | `_capture_loop` capture l'exception, enregistre l'erreur et ferme le slot. |
| Les corrections externes en attente pouvaient survivre à un changement de cible | `ApplyExternalCorrection` remet `PendingYaw`/`PendingPitch` à zéro si `TargetId` change. |
| La date de session exportée était un compteur `perf_counter` | `SessionStats.started_at_utc` (ISO 8601 UTC) ajouté aux exports JSON/CSV. |
| L'exécutable PyInstaller `ValoAim.exe --help` ouvrait la GUI et ne rendait jamais la main | `packaging/valoaim_entry.py` route les arguments vers le CLI et n'ouvre la GUI que sans argument ; test de fumée ajouté. |
| Une fenêtre WGC fermée faisait tourner la boucle de capture indéfiniment sur des `None` | `ScreenSource.read` lève `CaptureError("capture window closed")` ; test ajouté. |
| Les compteurs et fenêtres de latence étaient lus par la GUI pendant que le worker les modifiait | Verrou `RLock` dans `MetricsCollector` pour `record_frame`, `reset`, `snapshot`, `session_stats` et les exports. |
| `valoaim run --frames N` attendait la durée `--seconds` même après N images | La boucle CLI sort dès que `frames_processed >= frames`. |
| Le plugin pouvait sérialiser un viseur à `(0,0)` comme valide | `BuildStateJson` refuse un viseur quasi nul, comme le composant d'assistance. |

### 8.2 Preuves exécutées dans ce conteneur

```bash
python -m pytest -q                       # suite complète legacy + v2
python -m valoaim check                   # diagnostic, jeu absent attendu
python -m valoaim run --source synthetic --frames 30 --seconds 20
python -m valoaim.gui --help
```

Les tests ajoutés couvrent : doublons/hors-séquence/TTL des commandes, refus
hors entraînement, refus d'une cible non-bot, séquence croissante du client,
état `seq` rétrograde, champs d'enveloppe invalides, signatures HTTP du plugin,
stockage des routes, usage de `TPromise`, gardes bot/entraînement, et absence de
confiance de tête fabriquée.

### 8.3 Ce qui reste non validé

- Compilation du plugin dans Unreal Engine 5.3+ et exécution dans le jeu.
- Capture WGC/DXGI et GUI sur Windows 11 réel.
- Backend GPU : aucun GPU dans ce conteneur ; aucun chiffre GPU n'est annoncé.
- Comportement du serveur HTTP Unreal avec `HTTPServer.Listeners` : le plugin
  documente que l'adresse d'écoute est configurée par le projet, pas par le
  module. La validation doit vérifier que le listener est bien `127.0.0.1`.
- Modèle `best.pt`/`best.onnx` : présent localement mais non versionné ; la CI
  saute le benchmark d'inférence s'il est absent et ne fabrique aucun résultat.
