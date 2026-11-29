# Validation du modèle de détection

## Source inspectée

Dépôt : `aleyaneez/Valorant-Characters-Detection`.

Éléments vérifiés avant intégration :

- `best.pt` : YOLO11s, 8 classes.
- Classes réelles : `iso`, `jett`, `neon`, `phoenix`, `raze`, `reyna`, `waylay`,
  `yoru`.
- Entrée d'origine : 960×960.
- Prétraitement : letterbox, BGR → RGB, normalisation `[0,1]`.
- Post-traitement : sortie YOLO à 8 classes + 4 coordonnées, NMS par classe.
- Licence du dépôt : aucune déclaration. Poids dérivés d'Ultralytics (AGPL-3.0).
- Dataset : export Roboflow `valorant-char-detection.v3i.yolov11`, `data.yaml`
  déclare CC BY 4.0.

Aucune classe supplémentaire n'a été inventée. `class_name_for` renvoie
`unknown` hors des 8 classes.

## Export ONNX

```bash
python -m valoaim export-model models/best.pt --output models/best.onnx --input-size 640
```

Le backend lit les noms de classes depuis les métadonnées ONNX. Si les noms sont
absents, il affiche `class_0..class_n` au lieu de supposer des agents.

## Comparaison avec Ultralytics

Sur une image réelle du dataset, la sortie ValoAim et la sortie Ultralytics ont
été comparées :

- même classe : `neon` ;
- même confiance : `0.925` ;
- même boîte englobante.

Cette comparaison est un test ponctuel, pas une évaluation mAP complète.

## Tests réels

```bash
VALOAIM_TEST_MODEL=/chemin/best.onnx \
VALOAIM_TEST_DATASET=/chemin/test/images \
python -m pytest tests/valoaim/test_detection.py -q
```

Sans ces variables, le test réel est ignoré et le signale.
