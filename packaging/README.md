# Packaging Windows

Deux artefacts sont prévus :

1. **Distribution portable** : `build_windows.ps1` produit
   `dist/ValoAim/ValoAim.exe` avec PyInstaller (onedir), puis un ZIP.
2. **MSI** : `build_msi.ps1` transforme la sortie PyInstaller en MSI avec WiX
   Toolset 3.11.

## Construction portable

```powershell
packaging\build_windows.ps1
```

Le script installe `.[gui,windows,dev]`, exécute `pytest`, construit la
distribution et vérifie `ValoAim.exe --help`. Aucun test de jeu n'est exécuté :
ValoAim v3 n'a aucune intégration de jeu.

## Construction MSI

```powershell
packaging\build_windows.ps1
packaging\build_msi.ps1 -Version 3.0.0
```

WiX (`heat.exe`, `candle.exe`, `light.exe`) doit être dans le `PATH`.

## Vérifications sur Windows

- L'exécutable démarre sans console.
- `ValoAim.exe --help` retourne 0.
- L'interface liste les écrans et les fenêtres réels.
- La capture WGC démarre et le backend affiché est correct.
- Une fenêtre fermée produit une erreur visible, sans crash.
- Le modèle est chargé et les agents reconnus sont détectés.
