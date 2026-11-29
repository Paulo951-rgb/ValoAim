# Rapport de validation ValoAim v3

Date : 2026-11-29. Environnement : Linux headless, 4 vCPU, 16 Go RAM, CPU
uniquement, aucun écran, aucun GPU, aucun jeu. Les éléments Windows ne peuvent
donc pas être déclarés validés ici.

## 1. Tests automatisés réellement exécutés

Commande :

```bash
LD_LIBRARY_PATH=/tmp/qtlibs QT_QPA_PLATFORM=offscreen \
VALOAIM_TEST_MODEL=/tmp/vcd_model/best.onnx \
VALOAIM_TEST_DATASET=/tmp/vcd_data/dataset/valorant-char-detection.v3i.yolov11/test/images \
python -m pytest tests/valoaim -q
```

Résultat : **115 tests collectés, 115 réussis, 0 échec, 0 ignoré** avec le modèle
et le dataset réels présents. Sans ces deux variables, le test de modèle réel est
explicitement ignoré (`1 skipped`), jamais simulé.

Répartition :

| Fichier | Tests |
|---|---:|
| test_app.py | 8 |
| test_capture.py | 26 |
| test_detection.py | 16 |
| test_gui.py | 7 |
| test_head.py | 7 |
| test_metrics.py | 4 |
| test_packaging.py | 6 |
| test_settings.py | 20 |
| test_targeting.py | 11 |
| test_tracking.py | 10 |

## 2. Modèle réel

- Source : `aleyaneez/Valorant-Characters-Detection`, `best.pt` (YOLO11s).
- Export : ONNX, entrée 640, 8 classes.
- SHA-256 du `best.pt` observé : `8bd1c0af...` (tronqué dans ce rapport).
- Comparaison ValoAim / Ultralytics sur une image réelle : même classe `neon`,
  même confiance `0.925`, même boîte. Aucun écart observé.
- Le modèle ne fournit que des boîtes. Aucun point anatomique n'est revendiqué.

## 3. Détection sur images réelles

Commande :

```bash
python -m valoaim analyze \
  --input /tmp/vcd_data/dataset/valorant-char-detection.v3i.yolov11/test/images \
  --model /tmp/vcd_model/best.onnx --max-frames 10 --conf 0.35 \
  --out /tmp/analysis_out
```

Résultat observé : 10 images analysées, classes `neon` et `reyna` détectées avec
des confiances de 0,871 à 0,925, têtes estimées, distances viseur-tête de 15,9 à
35,3 px, stabilité de 0,91 à 0,98.

## 4. Tracking sur vidéo

Une vidéo de 30 images réelles (960×960, 15 fps) a été créée puis analysée :

```bash
python -m valoaim analyze --input /tmp/vcd_seq.mp4 \
  --model /tmp/vcd_model/best.onnx --max-frames 30 --conf 0.35 \
  --out /tmp/analysis_video
```

Résultat observé : 30 images, 15 identifiants de piste, classes `iso`, `jett`,
`neon`, `raze`, `reyna`, `waylay`, `yoru`. Des pistes conservent leur identifiant
sur plusieurs images (par exemple `#2` reyna, `#4` iso, `#12` yoru). Les
distances et stabilités sont calculées. Aucun déplacement de souris ni tir.

## 5. Performances CPU mesurées

Commande :

```bash
python -m valoaim benchmark \
  --input /tmp/vcd_data/dataset/valorant-char-detection.v3i.yolov11/test/images \
  --model /tmp/vcd_model/best.onnx --input-size 640 --max-frames 40 \
  --out /tmp/bench_cpu.json
```

Résultat réel sur 4 vCPU :

| Mesure | Valeur |
|---|---:|
| Images | 40 |
| Durée | 7,36 s |
| Débit | 5,43 images/s |
| Inférence moyenne | 181,2 ms |
| Inférence P50 | 225,3 ms |
| Inférence P95 | 234,2 ms |
| Inférence P99 | 247,6 ms |
| Détections / image | 1,025 |

Ces chiffres ne sont pas transposables au Ryzen 5 9600X. Ils prouvent seulement
que la chaîne ONNX CPU fonctionne.

## 6. DirectML

**Non mesuré.** Aucun GPU AMD n'est présent dans cet environnement.
`onnxruntime-directml` n'est pas installé ici. La sélection `auto` retombe donc
sur `CPUExecutionProvider`. Aucune accélération GPU n'est annoncée.

## 7. Interface

- 3 pages : Accueil, Analyse, Paramètres.
- Tests Qt offscreen : navigation, auto-vérifications, démarrage/arrêt,
  sauvegarde des paramètres, rendu de l'overlay.
- **Non testée visuellement sur Windows** (DPI, multi-écrans, rendu natif).

## 8. Capture Windows

Le code WGC / DXGI / GDI et l'énumération Win32 sont écrits et compilés, mais
**non exécutés sur Windows dans cet environnement**. Les tests automatisés
vérifient :

- l'échec explicite hors Windows ;
- les libellés écran/fenêtre et les dimensions ;
- la validation d'un écran absent ;
- la validation d'une fenêtre fermée ;
- l'état « réduite » ;
- le refus d'un backend inconnu ;
- le drapeau de fermeture WGC ;
- la conversion BGR et le recadrage.

La validation réelle WGC/DXGI/GDI, la sélection Chrome/Spotify/jeu et la fermeture
d'une vraie fenêtre restent à exécuter sur le PC Windows cible avec les commandes
de `docs/installation.md`.

## 9. Ce qui n'est pas validé

- Capture réelle Windows 11 (WGC, DXGI, GDI).
- DirectML sur Radeon RX 9060 XT.
- Fenêtres élevées (UAC) et certains jeux en plein écran exclusif.
- Précision de la tête : estimation géométrique, pas de keypoints.
- Tous les agents Valorant : seuls les 8 classes du modèle sont reconnues.
- Validation dans un vrai jeu : non réalisée et non revendiquée.
