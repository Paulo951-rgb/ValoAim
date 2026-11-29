# Validation du modèle de détection

## Source

- Dépôt : `aleyaneez/Valorant-Characters-Detection`
- Poids : `best.pt` (YOLO11s, 19,3 Mo)
- SHA-256 de `best.pt` : `8bd1c0afcba721f5d190aef9849cc0db8c7561963f179e2a8cf21d2ed9b472fe`
- Classes : `iso, jett, neon, phoenix, raze, reyna, waylay, yoru`
- Taille d'entrée d'origine : 960×960
- Dataset : export Roboflow `valorant-char-detection.v2i.yolov11`, 240 images
  `valid`, 1 677 images `train`, licence déclarée **CC BY 4.0** dans `data.yaml`.

## Méthode

- Inférence ONNX Runtime CPU, entrée 640, letterbox, NMS IoU 0,5.
- Une prédiction est un vrai positif si IoU ≥ 0,5 **et** même classe qu'une
  annotation non encore appariée.
- Les images sans annotation sont comptées ; les faux positifs aussi.
- Aucune augmentation, aucun post-traitement spécifique au dataset.

## Résultats — 240 images `valid`

| Seuil | GT | TP | FP | FN | Précision | Rappel | F1 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 0,25 | 241 | 230 | 9 | 11 | 0,962 | 0,954 | 0,958 |
| 0,50 | 241 | 229 | 6 | 12 | 0,974 | 0,950 | 0,962 |

Détail des vrais positifs à 0,25 (toutes les classes sont représentées) :

| Classe | GT | TP |
|---|---:|---:|
| iso | 23 | 23 |
| jett | 31 | 30 |
| neon | 34 | 31 |
| phoenix | 26 | 24 |
| raze | 34 | 34 |
| reyna | 27 | 24 |
| waylay | 35 | 33 |
| yoru | 31 | 31 |

Fichier brut : `benchmarks/detection-validation-valid240.json`.

## Interprétation

- Le mAP50 annoncé par les auteurs (0,94) n'est pas reproduit ici : nous mesurons
  précision/rappel à IoU 0,5, pas le mAP COCO complet.
- Les résultats sont bons **sur ce split**, majoritairement Ascent, avec des
  personnages proches et bien visibles.
- Aucune validation multi-cartes, multi-distances, multi-résolutions, ni sur des
  personnages partiellement masqués.
- Le modèle ne fournit pas de point de tête. Toute tête `anatomical` est une
  approximation explicitement étiquetée.
- Les poids et le dataset ne sont pas redistribués par ce dépôt. Vérifier les
  droits avant toute distribution (voir `THIRD_PARTY_NOTICES.md`).
