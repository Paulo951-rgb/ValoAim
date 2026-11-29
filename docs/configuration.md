# Configuration

Les paramètres sont enregistrés en JSON dans
`%APPDATA%\ValoAim\settings.json` sous Windows, ou
`$XDG_CONFIG_HOME/valoaim/settings.json` sous Linux. `VALOAIM_CONFIG_DIR`
permet de choisir un autre dossier. Le fichier est écrit atomiquement et en mode
0600 sur POSIX. Aucun YAML n'est utilisé par l'application.

## Source vidéo

| Champ | Valeurs | Rôle |
|---|---|---|
| `capture_source` | `auto`, `screen`, `window`, `video`, `synthetic` | source analysée |
| `monitor_index` | 1..N | écran choisi, index fourni par Windows |
| `window_handle` | handle Win32 | fenêtre choisie |
| `window_title` | texte | titre utilisé si le handle est absent |
| `video_path` | chemin | vidéo, image ou dossier d'images |
| `scenario` | `demo`, `static`, `crossing`, `occlusion`, `disappear`, `false_positive` | scène synthétique |
| `capture_backend` | `auto`, `wgc`, `dxgi`, `gdi` | backend de capture |

`auto` essaie WGC, puis DXGI pour un écran, puis GDI. DXGI ne capture que les
écrans. Le backend réellement utilisé est affiché dans l'interface. WGC reçoit
l'index d'écran dans l'ordre d'énumération Windows ; le repli DXGI utilise
l'ordre des sorties DXGI, qui peut différer sur une configuration multi-GPU.
Dans ce cas, choisir WGC ou GDI.

## Modèle et inférence

| Champ | Valeurs | Rôle |
|---|---|---|
| `model_path` | chemin `.onnx` ou `.pt` | modèle explicite |
| `input_size` | 320, 416, 512, 640, 768, 960, 1280 | taille d'entrée |
| `confidence_threshold` | 0.05..0.95 | seuil de détection |
| `onnx_provider` | `auto`, `cpu`, `dml` | fournisseur ONNX |
| `analysis_fps` | 15, 30, 60, 90, 120 | cadence de capture |
| `stale_ms` | 10..2000 | âge maximal d'une image avant rejet |
| `crosshair_offset_x` | pixels | décalage du viseur depuis le centre |
| `crosshair_offset_y` | pixels | décalage vertical |
| `allow_anatomical_head` | booléen | afficher l'estimation géométrique de tête |
| `show_debug_overlay` | booléen | détails dans l'aperçu |

## DirectML

`onnx_provider="dml"` échoue explicitement si `onnxruntime-directml` n'est pas
installé. `auto` choisit DirectML seulement s'il est présent, sinon CPU. Aucun
gain GPU n'est affiché sans mesure réelle.

## Viseur

Le viseur est le centre de l'image, décalé de `crosshair_offset_x` et
`crosshair_offset_y`, puis borné à l'image. La distance affichée est une distance
en pixels entre ce point et la tête estimée. Aucune correction de souris n'est
envoyée.
