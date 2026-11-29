# Audit de correction — état après les changements du 2026-11-29

Ce document remplace les affirmations périmées de `docs/01` et `docs/03` pour les
points corrigés ci-dessous. Il ne prétend pas que le jeu réel fonctionne : il
distingue ce qui est **testé ici**, ce qui est **implémenté mais non validé sur
cible**, et ce qui reste **bloqué**.

## 1. Corrections réelles

| Défaut | Correction | Preuve |
|---|---|---|
| `monitor_index=0` était accepté par la config alors que `windows-capture` exige un index 1-based | Schéma `int | None` (`null` = principal, `>=1`), migration legacy `0 → null`, validation dans la source WGC | `tests/unit/test_windows_capture.py`, `test_config_loader.py` |
| Aucune liste de moniteurs dans la GUI | `list_monitors()` + combo « Primary / Monitor N » ; la sélection est persistée | `tests/unit/test_windows_capture.py` (hors Windows : liste vide) |
| WGC/DXGI refusaient un démarrage sans titre de fenêtre, même avec un moniteur ou une région | Le titre n'est plus obligatoire ; WGC utilise `monitor_index`, DXGI peut utiliser une région explicite sans lookup de fenêtre | `capture/windows.py`, `gui/pages/capture.py` |
| Les erreurs de callback WGC pouvaient être avalées | La conversion est entourée de `try/except`, l'erreur est stockée et `read()` lève `CaptureError` | `test_wgc_callback_error_is_surfaced_not_swallowed` |
| La GUI ne reflétait pas la config capture sauvegardée | `CapturePage` recharge source, FPS, replay, région, moniteur, boucle à l'affichage | `tests/gui` |
| Les champs optionnels `int` du schéma n'étaient pas éditables dans Settings | `QLineEdit` avec placeholder « empty = null » ; validation Pydantic au save | `tests/gui/test_desktop_app.py` |
| Aucun contrat natif pour un jeu Unreal | `Frame.native_state`, `Detection.is_enemy/native_head_*`, `Track.native_head_*`, `AimResult.step_deg` | tests contrats + `test_unreal.py` |
| Le backend de contrôle ne pouvait recevoir que des counts | `AimCommand.dx_deg/dy_deg`, pipeline alimenté par `AimResult.step_deg` | `test_aim_engine.py`, `test_unreal.py` |
| Aucun client/sink Unreal vérifiable | Protocole versionné, client HTTP loopback + jeton + clamp, sink `unreal`, source `unreal`, détecteur `unreal_native` | `tests/unit/test_unreal.py` (6 tests, boucle fermée) |
| Aucun moyen de tester le protocole sans le jeu | Simulateur `harness/unreal_sim.py`, CLI `serve-unreal-sim` et `e2e-unreal` | `e2e-unreal --frames 60` : erreur tête 174 → 0,12 px |
| La page Performance ne proposait aucun preset mesurable | Profils explicites `balanced/performance/eco` (FPS, input size, threads, stale), sans promesse de gain | `tests/unit/test_optimization.py` |
| Aucun outil dataset reproductible | Validation d'annotations, splits déterministes, export YOLO + labels de tête + manifeste | `tests/unit/test_dataset.py` |
| `closeEvent` ne libérait que le panneau Logs | `Page.on_close()` sur toutes les pages (analyse, benchmark, probe Unreal) + arrêt du pipeline | `tests/gui` |
| Le diagnostic pouvait exposer le jeton Unreal | `unreal.auth_token` et `control.auth_token` redactés | `test_diagnostics.py` |

## 2. Preuves exécutées

```bash
# suite complète (Linux CPU, hors Windows/GPU)
QT_QPA_PLATFORM=offscreen LD_LIBRARY_PATH=/tmp/qtlibs/usr/lib/x86_64-linux-gnu \
  python -m pytest -o addopts="" -q

# validation automatique
python -m aimlab.cli validate

# protocole Unreal contre le simulateur
python -m aimlab.cli e2e-unreal --frames 60

# profils
python -m aimlab.cli profile eco --config config/default.yaml
```

Dernier résultat connu : **265 tests passés, 5 ignorés** ; validation **34/34**.
Le chiffre exact est à relire dans la sortie de la commande, pas dans ce document.

## 3. Ce qui reste non validé sur cible

| Élément | Statut |
|---|---|
| Capture WGC/DXGI sur Windows 11 | Implémentée, non exécutée ici |
| Plugin Unreal côté jeu | **Non fourni** ; contrat + squelette de référence seulement |
| Mouvement réel dans le jeu | **Non observé** ; simulateur uniquement |
| GPU CUDA/DirectML/TensorRT | Non disponible ici |
| GUI sur écran Windows/DPI | Non inspectée visuellement |
| Dataset réel du jeu | Non fourni ; outil d'export seulement |

## 4. Règles conservées

- Aucun tir n'est déclenché par le logiciel.
- Aucune lecture mémoire, aucun pilote, aucun DMA.
- Un backend indisponible lève une erreur explicite ; il ne fabrique pas de frames.
- Une correction non calibrée (`counts_per_degree=0`) n'est jamais appliquée au
  chemin souris ; le chemin Unreal utilise des degrés bornés.
- Toute valeur GPU/VRAM absente reste `null`, jamais estimée.
