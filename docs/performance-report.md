# Rapport de performances — ValoAim v2

Date des mesures : 2026-11-29
Environnement : conteneur Linux, 4 vCPU, 16 Go de RAM, **aucun GPU**, Python 3.13.
Modèle : `best.pt` / `best.onnx` fourni par `aleyaneez/Valorant-Characters-Detection`
(YOLO11s, 8 classes). Les chiffres ci-dessous sont des mesures réelles effectuées
dans cet environnement ; ils ne préjugent pas des performances sur la machine
Windows cible.

## 1. Inférence du modèle (images réelles du dataset)

Jeu de validation : 240 images du split `valid` du dataset fourni par le dépôt
externe (images de la carte Ascent, 8 classes). Une image à la fois, résolution
native, letterbox carré.

| Backend | Entrée | Images | FPS | Moyenne | P50 | P95 | P99 |
|---|---:|---:|---:|---:|---:|---:|---:|
| ONNX Runtime CPU | 640 | 20 | 7,47 | 127,5 ms | 122,2 ms | 142,2 ms | 182,3 ms |
| ONNX Runtime CPU | 960 | 12 | 3,33 | 292,6 ms | 284,7 ms | 324,0 ms | 325,7 ms |
| PyTorch CPU (`.pt`) | 640 | 10 | 4,39 | 209,2 ms | 110,1 ms | 657,3 ms | 1011,5 ms |

Le backend `.pt` inclut le premier appel (warm-up) : le P99 est dominé par ce
premier passage. ONNX Runtime est le chemin recommandé.

Fichiers : `benchmarks/real-onnx-640.json`, `benchmarks/real-onnx-960.json`,
`benchmarks/real-pt-640.json`.

## 2. Pipeline complet (capture → détection → tracking → métriques)

Commande :

```bash
python -m valoaim run --seconds 4 --source synthetic \
  --model models/best.onnx --conf 0.25 --export benchmarks/run-real-onnx-640.json
```

| Mesure | Valeur |
|---|---:|
| Durée | 4,31 s |
| Images traitées | 32 |
| FPS de traitement | 7,4 |
| Images écartées par la file (latest-wins) | 208 |
| Images traitées trop anciennes | 0 |
| Erreurs | 0 |

La capture synthetic tourne à 60 images/s ; l'inférence ONNX 640 prend ~122 ms.
La file `LatestSlot` ne conserve que l'image la plus récente : 208 images ont été
écartées, aucune image ancienne n'a été traitée. C'est le comportement voulu.

## 3. Pipeline synthetic sans modèle réel (contrôle)

Avec le backend `synthetic_demo` (OpenCV, pas un modèle de personnages) et une
scène 1280×720 :

| Mesure | Valeur |
|---|---:|
| FPS de traitement | ~60 (limité par la fréquence d'analyse) |
| Latence totale P50 | ~10 ms |
| Détections | 2–3 |
| Pistes | 2–3 |

Ces chiffres valident la boucle et le GUI, **pas** la vitesse du modèle réel.

## 4. Précision de détection sur le dataset

Voir `docs/detection-validation.md`. Résumé sur 240 images :

| Seuil | Précision | Rappel | F1 |
|---:|---:|---:|---:|
| 0,25 | 0,962 | 0,954 | 0,958 |
| 0,50 | 0,974 | 0,950 | 0,962 |

## 5. Ce qui n'a pas été mesuré

- GPU CUDA / DirectML / TensorRT : aucun GPU dans l'environnement. Aucun backend
  GPU n'est annoncé actif.
- Capture Windows (WGC/DXGI) : non exécutée ici.
- Jeu Unreal réel : plugin non compilé, non exécuté.
- Session prolongée (> 1 h) sur la cible Windows.
- Températures, throttling, consommation électrique.

## 6. Recommandations

1. Utiliser ONNX Runtime 640 pour un compromis vitesse/précision.
2. Passer à 960 uniquement si le GPU de la cible le permet ; mesurer avant.
3. Régler la fréquence d'analyse sur 30 ou 60 ; inutile de traiter 240 images/s
   si le modèle met 122 ms.
4. Garder la file bornée : une image ancienne est plus dangereuse qu'une image
   manquante pour l'assistance.
