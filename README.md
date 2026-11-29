# ValoAim v3 — vision externe Windows

ValoAim observe uniquement des pixels. Il ne contacte aucun serveur de jeu,
n'ouvre aucun port, ne lit aucune mémoire, n'injecte rien et ne pilote ni la
souris ni le tir. La capture, la détection, le suivi et l'analyse du viseur
fonctionnent sans modifier le jeu, son moteur ou ses fichiers.

## Ce que fait le logiciel

1. Capture un **écran Windows** ou une **fenêtre Windows** choisie (Chrome,
   Spotify, un jeu, n'importe quelle application), avec Windows Graphics Capture
   en priorité, puis DXGI et GDI en repli.
2. Détecte les agents reconnus par le modèle YOLO11s fourni par l'utilisateur :
   `iso`, `jett`, `neon`, `phoenix`, `raze`, `reyna`, `waylay`, `yoru`.
   Tout le reste est `unknown`.
3. Suit les personnages entre les images (Kalman + Hongrois) et conserve leurs
   identifiants.
4. Estime une tête à partir de la boîte englobante. **Le modèle ne fournit pas
   de points anatomiques** : l'interface affiche donc clairement « estimation
   géométrique » et une fiabilité, jamais une fausse détection de visage.
5. Mesure la distance en pixels entre le viseur et chaque tête, la cible la plus
   proche, la variation de cette distance, la stabilité du suivi et la confiance
   de détection.
6. Affiche le tout dans trois pages : **Accueil**, **Analyse**, **Paramètres**.

## Installation Windows 11

Prérequis : Python 3.11 ou 3.12/3.13, Windows 10/11, et le modèle `best.pt` ou
`best.onnx` du projet `aleyaneez/Valorant-Characters-Detection`.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[gui,windows,onnx]"
```

Pour DirectML sur GPU AMD (RX 9060 XT) :

```powershell
python -m pip install -e ".[gui,windows-dml]"
```

DirectML n'est annoncé que si `onnxruntime-directml` est réellement installé.
Le CPU reste le repli.

Placez le modèle dans `models/` :

```powershell
python -m valoaim export-model models/best.pt --output models/best.onnx --input-size 640
python -m valoaim check
```

## Lancement

```powershell
python -m valoaim gui
```

Ou l'exécutable construit par PyInstaller :

```powershell
packaging\build_windows.ps1
dist\ValoAim\ValoAim.exe
```

## Sources vidéo

Dans **Paramètres → Source vidéo** :

- **Écran** : liste les écrans détectés, leurs dimensions et permet d'en choisir
  un. Plusieurs moniteurs sont pris en charge.
- **Fenêtre** : liste les fenêtres ouvertes avec leur titre, leur processus et
  leurs dimensions. Le bouton **Actualiser** relit la liste. Une fenêtre fermée
  est signalée et n'est pas remplacée par une entrée inventée. Les fenêtres
  minimisées sont marquées « réduite » et peuvent basculer sur le repli GDI.
- **Vidéo / images** : rejoue un fichier ou un dossier pour tester hors temps
  réel.
- **Scène synthétique** : démonstration explicitement synthétique, jamais
  présentée comme une capture réelle.

## Modèle réel et validation

Le modèle utilisé est `best.pt` (YOLO11s, 8 classes, entrée 960×960) du dépôt
`aleyaneez/Valorant-Characters-Detection`, exporté en ONNX 640. La sortie de
ValoAim a été comparée à Ultralytics sur une image réelle : même classe
(`neon`), même confiance (0,925) et même boîte. Les tests réels sont exécutés
quand `VALOAIM_TEST_MODEL` et `VALOAIM_TEST_DATASET` sont fournis.

```bash
VALOAIM_TEST_MODEL=/chemin/best.onnx \
VALOAIM_TEST_DATASET=/chemin/test/images \
python -m pytest tests/valoaim -q
```

## Ligne de commande

```bash
python -m valoaim check
python -m valoaim sources
python -m valoaim run --seconds 10 --source screen --monitor 1
python -m valoaim run --seconds 10 --source window --window "Chrome"
python -m valoaim analyze --input images/ --model models/best.onnx --out artifacts/analysis
python -m valoaim benchmark --input images/ --model models/best.onnx --input-size 640
python -m valoaim export-model models/best.pt --output models/best.onnx --input-size 640
python -m valoaim gui
```

## État honnête

| Domaine | État |
|---|---|
| Capture WGC / DXGI / GDI | code écrit, **non exécuté sur Windows dans cet environnement Linux** |
| Énumération écrans/fenêtres | code Win32 écrit, **non exécuté sur Windows ici** |
| Détection YOLO11s réelle | **validée sur images réelles** en CPU Linux |
| Tracking + tête + viseur | **testés** sur images réelles et scènes synthétiques |
| Interface 3 pages | **testée offscreen** avec Qt |
| DirectML | **non mesuré** (aucun GPU AMD dans cet environnement) |
| Validation dans un vrai jeu | **non réalisée** et non revendiquée |

Les limites détaillées sont dans [docs/known-limitations.md](docs/known-limitations.md).
Le rapport de validation réel est dans
[docs/v3-validation-report.md](docs/v3-validation-report.md).

## Tests

```bash
QT_QPA_PLATFORM=offscreen python -m pytest tests/valoaim -q
```

Sans modèle ni dataset externes, les tests réels sont explicitement ignorés.
Aucun résultat n'est simulé sans le dire.

## Avertissement

Ce logiciel est prévu pour l'observation de votre propre écran et de vos propres
applications. Ne l'utilisez pas contre des jeux commerciaux, des joueurs non
consentants ou des systèmes protégés. Le dépôt ne contient ni poids de modèle ni
dataset ; vérifiez les licences avant toute distribution
([THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)).
