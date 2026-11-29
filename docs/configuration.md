# Configuration

ValoAim n'exige **aucun fichier YAML ou JSON édité à la main**. Les réglages
courants sont dans l'interface et sont sauvegardés automatiquement.

## Réglages visibles (page Paramètres)

| Réglage | Défaut | Plage | Effet |
|---|---:|---:|---|
| Fréquence d'analyse | 60 FPS | 30 / 60 / 90 / 120 (interface) | cadence cible de la boucle ; indépendante du rendu du jeu |
| Seuil de confiance | 0,50 | 0,05–0,95 (interface) | détections sous ce seuil ignorées |
| Sensibilité de l'assistance | 0,50 | 0–1 | gain de correction (0,10 à 1,00) |
| Rayon d'activation | 220 px | 20–1000 (interface) | distance viseur ↔ tête autorisée |
| Distance maximale | 40 m | 1–200 (interface) | limite de cible native |
| Assistance | désactivée | — | interrupteur général |
| Tir automatique | désactivé | — | **camp d'entraînement uniquement** |

`RESTAURER LES PARAMÈTRES PAR DÉFAUT` réapplique les valeurs ci-dessus et les
sauvegarde.

## Section Avancé (repliable)

| Réglage | Défaut | Rôle |
|---|---|---|
| Endpoint du jeu | `http://127.0.0.1:7777` | pont local `valoaim.game.v2` |
| Jeton local | vide | bearer token ; requis par le jeu |
| Autoriser un endpoint distant | faux | sécurité ; à laisser faux |
| Chemin du modèle | vide | vide = découverte automatique dans `models/` |
| Taille d'entrée | 640 | 320…1280, carré |
| Source de capture | auto | auto / écran / vidéo / synthétique |
| Chemin vidéo | vide | fichier, dossier d'images ou flux |
| Titre de fenêtre | vide | capture d'une fenêtre précise sous Windows |
| Zone de capture | vide | `left,top,right,bottom` ; désactive le merge natif (coordonnées non alignables) |
| Âge maximal d'image | 100 ms | au-delà, l'image est ignorée |
| Correction max par tick | 1,5° | borne dure de l'assistance |
| Intervalle de tir | 120 ms | borne minimale ; le jeu peut imposer plus |
| Overlay de debug | activé | rectangles, têtes, viseur, distances |
| Tête anatomique autorisée | activée | approximation si aucune tête native |

## Où sont stockés les réglages

| Système | Chemin |
|---|---|
| Windows | `%APPDATA%\ValoAim\settings.json` |
| macOS | `~/Library/Application Support/ValoAim/settings.json` |
| Linux | `$XDG_CONFIG_HOME/valoaim/settings.json` ou `~/.config/valoaim/settings.json` |

Surcharge : `VALOAIM_CONFIG_DIR=/chemin` place le fichier dans
`/chemin/settings.json`.

Le fichier est écrit atomiquement, avec des permissions `0600` sur POSIX. Un
fichier illisible est sauvegardé en `.broken.json` puis les valeurs par défaut
sont utilisées. Le jeton n'est jamais journalisé.

## Découverte du modèle

Ordre :

1. `model_path` explicite ;
2. `$VALOAIM_MODELS_DIR` ;
3. `./models/` ;
4. `models/` à la racine du dépôt.

Extensions : `.onnx` prioritaire, puis `.pt`. Les noms de classes sont lus dans
les métadonnées ONNX ou le checkpoint Ultralytics. Si le modèle n'expose pas ses
noms, ValoAim affiche `class_0`, `class_1`, etc. ; il ne suppose jamais que huit
classes sont les huit duellistes et n'invente aucune identité.

## Profil de performance

`python -m valoaim check` affiche :

- CPU, RAM, plateforme ;
- providers ONNX disponibles et sélectionnés ;
- présence de PyTorch, Ultralytics, ONNX Runtime, Qt ;
- modèle trouvé et backend réellement chargé.

Aucun GPU n'est annoncé actif sans provider correspondant.
