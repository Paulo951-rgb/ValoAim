"""Detection page: backend, thresholds, model inspection and live counts."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTextEdit,
    QWidget,
)

from aimlab.gui.controller import AimLabController
from aimlab.gui.pages.base import Page
from aimlab.gui.widgets import Card, PathEdit, StatusBadge, VideoPreview
from aimlab.models import discover_models, inspect_onnx_model


def _ints(text: str) -> list[int]:
    return [int(x) for x in text.replace(";", ",").split(",") if x.strip()]


def _strs(text: str) -> list[str]:
    return [x.strip() for x in text.split(",") if x.strip()]


class DetectionPage(Page):
    def __init__(self, controller: AimLabController, parent: QWidget | None = None) -> None:
        super().__init__("Detection", "Real computer vision on real frames. The colour-blob detector is validated for the synthetic scene; the ONNX adapter is exercised with a fixture, not with a downloaded model.", controller, parent)
        cfg = controller.cfg.detection

        form_box = QGroupBox("Detector")
        form = QFormLayout(form_box)
        self.backend_combo = QComboBox()
        self.backend_combo.addItem("Colour blob (synthetic scene)", "color_blob")
        self.backend_combo.addItem("YOLO ONNX (user-supplied model)", "yolo_onnx")
        self.backend_combo.addItem("YOLO pose ONNX (keypoints)", "yolo_pose_onnx")
        self.backend_combo.addItem("Unreal native actors (exact bridge data)", "unreal_native")
        self.backend_combo.setCurrentIndex(max(0, self.backend_combo.findData(cfg.backend)))
        form.addRow("Backend", self.backend_combo)
        self.model_combo = QComboBox()
        self.model_combo.addItem("Manual path", "")
        form.addRow("Models folder", self.model_combo)
        self.refresh_models_button = QPushButton("Refresh models")
        self.refresh_models_button.clicked.connect(self._refresh_models)
        form.addRow("", self.refresh_models_button)
        self.model_edit = PathEdit("file", "ONNX model (*.onnx);;All files (*)")
        self.model_edit.set_path(cfg.model_path)
        form.addRow("ONNX model", self.model_edit)
        self.family_combo = QComboBox()
        for label, value in (
            ("Auto (output shape)", "auto"),
            ("YOLOv8 / YOLO11", "yolov8"),
            ("YOLOv5", "yolov5"),
            ("YOLOv2 grid", "yolov2"),
        ):
            self.family_combo.addItem(label, value)
        self.family_combo.setCurrentIndex(max(0, self.family_combo.findData(cfg.model_family)))
        form.addRow("Model family", self.family_combo)
        self.class_names_file_edit = PathEdit("file", "Class names (*.names *.txt *.json);;All files (*)")
        self.class_names_file_edit.set_path(cfg.class_names_file)
        form.addRow("Class names file", self.class_names_file_edit)
        model_actions = QHBoxLayout()
        self.inspect_button = QPushButton("Inspect model")
        self.inspect_button.clicked.connect(self._inspect)
        self.load_names_button = QPushButton("Load names")
        self.load_names_button.clicked.connect(self._load_names)
        model_actions.addWidget(self.inspect_button)
        model_actions.addWidget(self.load_names_button)
        model_actions.addStretch(1)
        form.addRow("", model_actions)
        self.conf_spin = QDoubleSpinBox()
        self.conf_spin.setRange(0.0, 1.0)
        self.conf_spin.setSingleStep(0.05)
        self.conf_spin.setValue(cfg.conf_threshold)
        form.addRow("Confidence threshold", self.conf_spin)
        self.nms_spin = QDoubleSpinBox()
        self.nms_spin.setRange(0.0, 1.0)
        self.nms_spin.setSingleStep(0.05)
        self.nms_spin.setValue(cfg.nms_iou)
        form.addRow("NMS IoU", self.nms_spin)
        self.input_spin = QSpinBox()
        self.input_spin.setRange(64, 4096)
        self.input_spin.setValue(cfg.input_size)
        form.addRow("Model input size", self.input_spin)
        self.class_names_edit = QLineEdit(", ".join(cfg.class_names))
        self.class_names_edit.setPlaceholderText("Empty = sidecar / ONNX metadata / COCO-80")
        form.addRow("Class names", self.class_names_edit)
        self.class_ids_edit = QLineEdit(", ".join(str(i) for i in cfg.class_ids))
        self.class_ids_edit.setPlaceholderText("Empty = keep all classes")
        form.addRow("Class ids kept", self.class_ids_edit)
        self.min_area_spin = QSpinBox()
        self.min_area_spin.setRange(1, 1_000_000)
        self.min_area_spin.setValue(cfg.blob_min_area)
        form.addRow("Blob minimum area", self.min_area_spin)
        self.hsv_low_edit = QLineEdit(", ".join(str(i) for i in cfg.blob_hsv_low))
        form.addRow("Blob HSV low", self.hsv_low_edit)
        self.hsv_high_edit = QLineEdit(", ".join(str(i) for i in cfg.blob_hsv_high))
        form.addRow("Blob HSV high", self.hsv_high_edit)
        self.body.addWidget(form_box)

        actions = QHBoxLayout()
        self.apply_button = QPushButton("Apply and save")
        self.apply_button.setObjectName("primary")
        self.apply_button.clicked.connect(self._apply)
        self.status_badge = StatusBadge(cfg.backend, "info")
        actions.addWidget(self.apply_button)
        actions.addWidget(self.status_badge)
        actions.addStretch(1)
        self.body.addLayout(actions)

        metrics = QHBoxLayout()
        self.infer_card = Card("Inference P50", "—")
        self.count_card = Card("Detections", "—")
        self.backend_card = Card("Active backend", cfg.backend)
        metrics.addWidget(self.infer_card)
        metrics.addWidget(self.count_card)
        metrics.addWidget(self.backend_card)
        self.body.addLayout(metrics)

        self.model_info = QTextEdit()
        self.model_info.setReadOnly(True)
        self.model_info.setMaximumHeight(150)
        self.model_info.setPlaceholderText("Inspect an ONNX model to see inputs, outputs, opset and providers.")
        self.body.addWidget(self.model_info)
        self.preview = VideoPreview()
        self.body.addWidget(self.preview, 1)

        self.backend_combo.currentIndexChanged.connect(self._update_enabled)
        self.model_combo.currentIndexChanged.connect(self._select_registry_model)
        self._refresh_models()
        self._update_enabled()
        controller.preview.connect(self.preview.set_frame)
        controller.stats.connect(self._on_stats)
        controller.source_info.connect(lambda _info: None)
        self.controller = controller

    def _refresh_models(self) -> None:
        current = self.model_edit.path() if hasattr(self, "model_edit") else ""
        self.model_combo.blockSignals(True)
        self.model_combo.clear()
        self.model_combo.addItem("Manual path", "")
        for path in discover_models(Path("models")):
            self.model_combo.addItem(path.name, str(path))
        if current:
            index = self.model_combo.findData(current)
            if index >= 0:
                self.model_combo.setCurrentIndex(index)
        self.model_combo.blockSignals(False)

    def _select_registry_model(self, _index: int) -> None:
        path = str(self.model_combo.currentData() or "")
        if path:
            self.model_edit.set_path(path)

    def _update_enabled(self) -> None:
        yolo = self.backend_combo.currentData() in ("yolo_onnx", "yolo_pose_onnx")
        self.model_edit.setEnabled(yolo)
        self.model_combo.setEnabled(yolo)
        self.refresh_models_button.setEnabled(yolo)
        self.inspect_button.setEnabled(yolo)
        self.input_spin.setEnabled(yolo)
        self.family_combo.setEnabled(yolo)
        self.class_names_edit.setEnabled(yolo)
        self.class_names_file_edit.setEnabled(yolo)
        self.class_ids_edit.setEnabled(yolo)
        self.load_names_button.setEnabled(yolo)

    def _inspect(self) -> None:
        path = self.model_edit.path()
        if not path:
            QMessageBox.warning(self, "No model", "Choose an ONNX file first.")
            return
        info = inspect_onnx_model(path)
        lines = [
            f"valid: {info.valid}",
            f"size: {info.size_bytes} bytes",
            f"opset: {info.opset}",
            f"inputs: {info.input_names} {info.input_shapes}",
            f"outputs: {info.output_names} {info.output_shapes}",
            f"providers: {info.providers}",
            f"family: {info.family}",
            f"classes: {len(info.class_names)}",
        ]
        if info.error:
            lines.append(f"error: {info.error}")
        for warning in info.warnings:
            lines.append(f"warning: {warning}")
        if info.class_names:
            lines.append("class names: " + ", ".join(info.class_names[:12]))
            if len(info.class_names) > 12:
                lines.append(f"... {len(info.class_names) - 12} more")
        self.model_info.setPlainText("\n".join(lines))
        self.status_badge.set_state("model valid" if info.valid else "model invalid",
                                    "success" if info.valid else "danger")

    def _load_names(self) -> None:
        path = self.model_edit.path()
        if not path:
            QMessageBox.warning(self, "No model", "Choose an ONNX file first.")
            return
        info = inspect_onnx_model(path)
        if not info.valid:
            QMessageBox.critical(self, "Invalid model", info.error or "model is invalid")
            return
        if not info.class_names:
            QMessageBox.warning(self, "No names", "No sidecar, ONNX metadata or COCO-80 names were found.")
            return
        self.class_names_edit.setText(", ".join(info.class_names))
        self.status_badge.set_state(f"{len(info.class_names)} class names loaded", "success")

    def _apply(self) -> None:
        try:
            cfg = self.controller.cfg.model_copy(deep=True)
            cfg.detection.backend = str(self.backend_combo.currentData())
            cfg.detection.model_path = self.model_edit.path()
            cfg.detection.model_family = str(self.family_combo.currentData())
            cfg.detection.class_names_file = self.class_names_file_edit.path()
            cfg.detection.conf_threshold = float(self.conf_spin.value())
            cfg.detection.nms_iou = float(self.nms_spin.value())
            cfg.detection.input_size = int(self.input_spin.value())
            cfg.detection.class_names = _strs(self.class_names_edit.text())
            cfg.detection.class_ids = _ints(self.class_ids_edit.text())
            cfg.detection.blob_min_area = int(self.min_area_spin.value())
            cfg.detection.blob_hsv_low = _ints(self.hsv_low_edit.text())
            cfg.detection.blob_hsv_high = _ints(self.hsv_high_edit.text())
            if cfg.detection.backend in ("yolo_onnx", "yolo_pose_onnx"):
                if not cfg.detection.model_path:
                    raise ValueError("YOLO backend needs a model path")
                info = inspect_onnx_model(cfg.detection.model_path)
                if not info.valid:
                    raise ValueError(info.error or "invalid model")
            self.controller.set_config(cfg, save=True)
            self.status_badge.set_state("saved", "success")
            self.backend_card.set_value(cfg.detection.backend)
            if self.controller.running:
                QMessageBox.information(self, "Restart required",
                                        "Detection changes are saved. Stop and start the run to apply them.")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Invalid detection configuration", str(exc))

    def _on_stats(self, snap, _result) -> None:
        self.infer_card.set_value("—" if snap.latency_detect_ms is None else f"{snap.latency_detect_ms.p50:.2f} ms")
        self.count_card.set_value(str(snap.n_detections))
        self.backend_card.set_value(snap.extra.get("detector", self.backend_combo.currentData()))
