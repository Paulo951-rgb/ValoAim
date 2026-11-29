# ValoAim v2

ValoAim est une application de vision par ordinateur et d'assistance à la visée
destinée à **votre propre jeu** et à **son camp d'entraînement**. Elle analyse un
flux d'images, détecte les personnages avec un modèle YOLO11s fourni par
l'utilisateur, les suit entre les images, estime un point de tête, mesure la
distance au viseur, puis demande au jeu — via un protocole local versionné —
d'appliquer une correction de caméra et, uniquement en entraînement, un tir
contrôlé par le moteur du jeu.

Le jeu reste l'autorité finale. ValoAim ne lit pas la mémoire du jeu, n'injecte
rien, ne pilote pas la souris et ne contourne aucun anti-cheat.

## État réel (vérifié dans ce dépôt)

| Domaine | État | Preuve |
|---|---|---|
| Interface 3 pages | **implémentée, testée offscreen** | `tests/valoaim/test_gui.py` |
| Capture synthétique / vidéo / images | **implémentée, testée** | `tests/valoaim/test_capture.py` |
| Capture écran Windows | **implémentée, non exécutée ici** | échec explicite hors Windows |
| Détection YOLO11s réelle (8 classes) | **intégrée et mesurée** | `benchmarks/detection-validation-valid240.json` |
| Détection ONNX Runtime CPU | **mesurée** | 7,5 FPS à 640 sur 4 vCPU |
| Détection GPU CUDA/DirectML | **non mesurée** | aucun GPU ici |
| Tracking Kalman + Hongrois | **implémenté, testé** | `tests/valoaim/test_tracking.py` |
| Estimation de tête native / pose / anatomique | **implémentée, testée** | `tests/valoaim/test_head.py` |
| Sélection de cible | **implémentée, testée** | `tests/valoaim/test_targeting.py` |
| Assistance bornée | **implémentée, testée** | `tests/valoaim/test_assist.py` |
| Tir d'entraînement | **implémenté, testé contre simulateur** | `tests/valoaim/test_fire.py` |
| Protocole `valoaim.game.v2` | **implémenté, testé** (session, `command_seq`, TTL, bot/entraînement) | `tests/valoaim/test_game_protocol.py` |
| Simulateur de jeu | **fonctionnel** | `python -m valoaim serve-sim` |
| Plugin Unreal | **source fournie, non compilée ni testée** | `unreal/ValoAimBridge` |
| Statistiques / export | **implémentés, testés** | `tests/valoaim/test_metrics.py` |

## Démarrage rapide

```bash
python -m venv .venv
source .venv/bin/activate          # Windows : .venv\Scripts\activate
pip install -e ".[gui,onnx]"
```

Placez le modèle fourni dans `models/` :

```bash
mkdir -p models
cp /chemin/best.pt models/best.pt
python -m valoaim export-model models/best.pt --output models/best.onnx --input-size 640
```

Vérifiez l'installation :

```bash
python -m valoaim check
```

Puis lancez l'interface :

```bash
python -m valoaim gui
```

Sans écran (CI) :

```bash
QT_QPA_PLATFORM=offscreen python -m valoaim gui
```

## Utilisation

1. **Accueil** : l'application vérifie le modèle, les dépendances, la source de
   capture et le pont de jeu. Cliquez sur **DÉMARRER**.
2. **Analyse** : image, rectangles, classes, confiances, identifiants de suivi,
   têtes, viseur, distances, FPS, latence, détections, pistes. L'overlay de debug
   peut être masqué.
3. **Paramètres** : sept réglages utiles, plus une section avancée repliable.
   Tout est sauvegardé automatiquement ; aucun YAML à éditer.

## Simulateur de jeu (développement)

```bash
python -m valoaim serve-sim --port 7777 --token dev-token
```

Renseignez `http://127.0.0.1:7777` et `dev-token` dans les paramètres avancés.
Le simulateur applique réellement les corrections et les tirs ; il valide le
contrat, **pas** le plugin Unreal.

## Tests

```bash
QT_QPA_PLATFORM=offscreen python -m pytest tests/valoaim -q
```

200 tests v2 réels : détection (les tests de modèle réel s'exécutent quand
`models/best.onnx` est fourni, sinon ils sont explicitement ignorés), tracking,
tête, ciblage, assistance, tir, protocole (séquence/TTL), simulateur, application,
capture, métriques, GUI, packaging et vérifications statiques du plugin Unreal.

## Ligne de commande

```bash
python -m valoaim check
python -m valoaim run --seconds 10 --source synthetic
python -m valoaim run --seconds 10 --source video --video clip.mp4 --model models/best.onnx
python -m valoaim analyze --input images/ --model models/best.onnx --out artifacts/analysis
python -m valoaim benchmark --input images/ --model models/best.onnx --input-size 640
python -m valoaim export-model models/best.pt --output models/best.onnx --input-size 640
python -m valoaim serve-sim --port 7777 --token dev-token
python -m valoaim gui
```

## Documentation

- [Index de la documentation](docs/README.md)
- [Audit de refonte](docs/rebuild-audit.md)
- [Architecture v2](docs/architecture-v2.md)
- [Protocole `valoaim.game.v2`](docs/game-protocol-v2.md)
- [Installation](docs/installation.md)
- [Configuration](docs/configuration.md)
- [Validation du modèle](docs/detection-validation.md)
- [Rapport de performances](docs/performance-report.md)
- [Limites connues](docs/known-limitations.md)
- [Plugin Unreal](unreal/ValoAimBridge/README.md)
- [Third-party notices](THIRD_PARTY_NOTICES.md)

## Avertissement

Ce logiciel est destiné à **votre** jeu et à **votre** camp d'entraînement. Ne
l'utilisez pas contre des jeux commerciaux, des joueurs non consentants ou des
systèmes protégés. Le dépôt ne contient ni poids de modèle ni dataset ; vérifiez
les licences avant toute distribution.
