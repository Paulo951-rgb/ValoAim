# Local ONNX models

AimLab does not download models at runtime. Put `.onnx` files here to make them
appear in the Detection page's **Models folder** picker.

For reproducible tests and a working default, download the optional YOLO11 models:

```bash
python scripts/fetch_test_assets.py --out models
```

Expected files:

- `models/yolo11n.onnx` — COCO-80 object detection (11 MB)
- `models/yolo11n-pose.onnx` — COCO-17 pose keypoints (12 MB)

Check the Ultralytics licence before redistributing a model. The downloaded files
are intentionally ignored by git; the packaged executable can bundle whatever is
present in this directory at build time.

Class names are resolved in this order:

1. explicit `detection.class_names` in the config;
2. `models/<name>.names`, `.txt` or `.json`;
3. ONNX metadata `names` / `class_names`;
4. COCO-80 for a 84-channel YOLO output; VOC-20 for a 125-channel YOLOv2 output.
