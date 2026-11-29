# Local detection models

ValoAim does not download models at runtime. The repository does not redistribute
any weights. Put the model here, or set `VALOAIM_MODELS_DIR`.

## Supported model

- `best.pt` — YOLO11s trained by `aleyaneez/Valorant-Characters-Detection`.
- `best.onnx` — exported from `best.pt`, recommended for runtime.
- SHA-256 of `best.pt`:
  `8bd1c0afcba721f5d190aef9849cc0db8c7561963f179e2a8cf21d2ed9b472fe`

Classes (exact order in the checkpoint):

```
iso, jett, neon, phoenix, raze, reyna, waylay, yoru
```

This is **not** a model for all agents. Any other character must be treated as
`unknown`.

## Export once

```bash
python -m valoaim export-model models/best.pt --output models/best.onnx --input-size 640
```

The export runs in a temporary directory, so it never overwrites a separate
`best.onnx` beside the checkpoint.

## Discovery order

1. explicit `model_path` in settings;
2. `$VALOAIM_MODELS_DIR`;
3. `./models/`;
4. the repository `models/` directory.

`.onnx` is preferred, then `.pt`. Class names come from a sidecar, ONNX metadata
or the Ultralytics checkpoint. If none is available, the classes are reported as
`class_0`, `class_1`, …; ValoAim never guesses the eight Valorant names.

## Licence

The external repository declares no license; the checkpoint derives from
Ultralytics YOLO11s (AGPL-3.0); the dataset declares CC BY 4.0. Do not
redistribute the weights or dataset without checking the terms. See
`THIRD_PARTY_NOTICES.md`.

`models/*.onnx` and `models/*.pt` are ignored by Git.
