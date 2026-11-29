# Installation et démarrage

## Prérequis

- Python 3.11 ou plus récent (testé avec 3.13).
- Windows 10/11 pour la capture d'écran réelle.
- Linux/macOS : capture vidéo, images ou scène synthétique (pas d'écran).
- Un GPU n'est **pas** requis ; l'application fonctionne sur CPU.

## 1. Environnement Python

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# Linux/macOS
source .venv/bin/activate

pip install -e ".[gui,onnx]"
```

Extras :

- `gui` : PySide6.
- `onnx` : ONNX Runtime et l’outil d’export ONNX (recommandé).
- `ultralytics` n'est pas installé par défaut ; il faut `pip install ultralytics torch`
  pour charger directement un `.pt`.
- `windows` : capture WGC/DXGI + PySide6 + ONNX Runtime.
- `windows-dml` : variante DirectML.

## 2. Modèle de détection

Le dépôt ne redistribue aucun poids. Récupérez `best.pt` depuis
`aleyaneez/Valorant-Characters-Detection`, puis :

```bash
mkdir -p models
cp /chemin/best.pt models/best.pt
python -m valoaim export-model models/best.pt --output models/best.onnx --input-size 640
```

L'application découvre automatiquement `models/best.onnx` ou `models/best.pt`.
Vérifiez :

```bash
python -m valoaim check
```

La ligne `Model` doit afficher `best.onnx · onnxruntime · CPU · 8 classes`.
Sans modèle, l'application le signale ; la scène synthétique peut servir de
démonstration mais **ne reconnaît pas les personnages**.

## 3. Lancer l'interface

```bash
python -m valoaim gui
# ou
valoaim gui
```

Sur Linux sans écran :

```bash
QT_QPA_PLATFORM=offscreen python -m valoaim gui
```

Trois pages : **Accueil**, **Analyse**, **Paramètres**.

## 4. Simulateur de jeu (développement)

```bash
python -m valoaim serve-sim --port 7777 --token dev-token
```

Dans Paramètres → Avancé : endpoint `http://127.0.0.1:7777`, jeton `dev-token`.
L'interface doit afficher « jeu : connecté » et « camp d'entraînement : autorisé ».
Le simulateur applique réellement les corrections et les tirs, mais ce n'est pas
le jeu.

## 5. Jeu Unreal

1. Copiez `unreal/ValoAimBridge` dans `Plugins/` de votre projet.
2. Activez le plugin et compilez.
3. Implémentez `IValoAimTargetProvider` et `IValoAimWeaponUser` (voir le README
   du plugin).
4. Configurez le port et le jeton du sous-système.
5. Renseignez le même endpoint/jeton dans ValoAim.

Le plugin n'a pas été compilé ni testé dans un vrai jeu dans cette livraison.

## 6. Ligne de commande

```bash
python -m valoaim check
python -m valoaim run --seconds 10 --source synthetic
python -m valoaim run --seconds 10 --source video --video chemin/video.mp4 --model models/best.onnx
python -m valoaim analyze --input chemin/images --model models/best.onnx --out artifacts/analysis
python -m valoaim benchmark --input chemin/images --model models/best.onnx --input-size 640
python -m valoaim serve-sim --port 7777 --token dev-token
```

## 7. Tests

```bash
QT_QPA_PLATFORM=offscreen python -m pytest tests/valoaim -q
```

Les tests d'intégration réels sont ignorés si `models/best.onnx` ou le dataset
externe sont absents.
