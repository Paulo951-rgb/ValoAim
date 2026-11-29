# Installation Windows 11

## Prérequis

- Windows 10/11 x64.
- Python 3.11, 3.12 ou 3.13.
- Le modèle `best.pt` ou `best.onnx` de
  `aleyaneez/Valorant-Characters-Detection` (non inclus dans le dépôt).
- Pour DirectML : un GPU compatible et `onnxruntime-directml`.

## Installation propre

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[gui,windows,onnx]"
```

Avec DirectML :

```powershell
python -m pip install -e ".[gui,windows-dml]"
```

Vérification :

```powershell
python -m valoaim check
```

La commande affiche le matériel, les fournisseurs ONNX réellement disponibles,
les modèles trouvés et les auto-vérifications Capture / Model / Provider /
Interface. Aucune vérification de jeu n'est demandée.

## Modèle

```powershell
mkdir models -Force
copy C:\chemin\best.pt models\best.pt
python -m valoaim export-model models/best.pt --output models/best.onnx --input-size 640
```

Le modèle exporté est à 8 classes : iso, jett, neon, phoenix, raze, reyna,
waylay, yoru.

## Lancement

```powershell
python -m valoaim gui
```

ou, après construction PyInstaller :

```powershell
packaging\build_windows.ps1
dist\ValoAim\ValoAim.exe
```

## Vérifications Windows à faire sur la machine cible

1. `python -m valoaim sources` doit lister tous les écrans et les fenêtres.
2. Sélectionner un écran dans **Paramètres → Source vidéo → Écran**.
3. Sélectionner une fenêtre Chrome, puis Spotify, puis une fenêtre de jeu.
4. Démarrer et vérifier que le backend affiché est `wgc`, `dxgi` ou `gdi`.
5. Fermer la fenêtre observée : l'application doit signaler l'erreur sans
   planter et rester utilisable.
6. Réduire la fenêtre : l'état doit indiquer « réduite » et le repli GDI peut
   être utilisé.
7. Comparer les performances CPU et DirectML avec
   `python -m valoaim benchmark`.

Ces vérifications ne peuvent pas être exécutées dans l'environnement Linux de
développement ; elles restent à faire sur le PC Windows.
