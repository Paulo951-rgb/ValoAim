"""Configuration page: every schema field is editable and documented by tooltip."""

from __future__ import annotations

import types
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Union, get_args, get_origin

from pydantic import BaseModel
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QWidget,
)

from aimlab.config.loader import (
    delete_profile,
    list_profiles,
    load_profile,
    save_config,
    save_profile,
)
from aimlab.config.schema import AppConfig
from aimlab.gui.controller import AimLabController
from aimlab.gui.pages.base import Page
from aimlab.paths import profiles_dir


@dataclass
class _Editor:
    path: tuple[str, ...]
    kind: str
    widget: QWidget
    optional: bool = False
    element: type = str


class ConfigPage(Page):
    def __init__(self, controller: AimLabController, parent: QWidget | None = None) -> None:
        super().__init__("Settings", "Typed configuration with per-field documentation. Saving is atomic and always creates a backup of the previous file.", controller, parent)
        self.editors: list[_Editor] = []
        self._initial = controller.cfg.model_copy(deep=True)
        self._loading = False

        top = QHBoxLayout()
        self.profile_combo = QComboBox()
        self.refresh_button = QPushButton("Refresh profiles")
        self.refresh_button.clicked.connect(self._refresh_profiles)
        self.load_button = QPushButton("Load")
        self.load_button.clicked.connect(self._load_profile)
        self.save_profile_button = QPushButton("Save as profile")
        self.save_profile_button.clicked.connect(self._save_profile)
        self.delete_button = QPushButton("Delete profile")
        self.delete_button.setObjectName("danger")
        self.delete_button.clicked.connect(self._delete_profile)
        top.addWidget(QLabel("Profile"))
        top.addWidget(self.profile_combo, 1)
        top.addWidget(self.refresh_button)
        top.addWidget(self.load_button)
        top.addWidget(self.save_profile_button)
        top.addWidget(self.delete_button)
        self.body.addLayout(top)

        self.tabs = QTabWidget()
        self._build_tabs(self._initial)
        self.body.addWidget(self.tabs, 1)

        actions = QHBoxLayout()
        self.save_button = QPushButton("Save configuration")
        self.save_button.setObjectName("primary")
        self.save_button.clicked.connect(self._save)
        self.reset_button = QPushButton("Reset to defaults")
        self.reset_button.clicked.connect(self._reset)
        self.import_button = QPushButton("Import…")
        self.import_button.clicked.connect(self._import)
        self.export_button = QPushButton("Export…")
        self.export_button.clicked.connect(self._export)
        self.status = QLabel("")
        self.status.setObjectName("muted")
        for button in (self.save_button, self.reset_button, self.import_button, self.export_button):
            actions.addWidget(button)
        actions.addWidget(self.status, 1)
        self.body.addLayout(actions)
        self._refresh_profiles()

    def _build_tabs(self, cfg: AppConfig) -> None:
        self.tabs.clear()
        self.editors.clear()
        for section_name, field in AppConfig.model_fields.items():
            if section_name == "version":
                continue
            section = getattr(cfg, section_name)
            if not isinstance(section, BaseModel):
                continue
            page = QWidget()
            form = QFormLayout(page)
            for field_name, subfield in type(section).model_fields.items():
                editor = self._make_editor((section_name, field_name), subfield.annotation,
                                           getattr(section, field_name), subfield.description or "")
                self.editors.append(editor)
                form.addRow(field_name.replace("_", " ").title(), editor.widget)
            self.tabs.addTab(page, section_name.replace("_", " ").title())

    def _make_editor(self, path: tuple[str, ...], annotation: Any, value: Any, description: str) -> _Editor:
        origin = get_origin(annotation)
        args = get_args(annotation)
        optional = False
        base = annotation
        if origin in (Union, types.UnionType) and type(None) in args:
            optional = True
            base = next(a for a in args if a is not type(None))
            origin = get_origin(base)
            args = get_args(base)
        if origin is Literal:
            widget = QComboBox()
            for option in args:
                widget.addItem(str(option), option)
            widget.setCurrentIndex(max(0, widget.findData(value)))
            widget.setToolTip(description)
            return _Editor(path, "literal", widget)
        if origin is list:
            element = args[0] if args else str
            widget = QLineEdit(", ".join(str(v) for v in value))
            widget.setToolTip(description + " Comma-separated.")
            return _Editor(path, "list", widget, optional, element)
        if base is bool:
            widget = QCheckBox()
            widget.setChecked(bool(value))
            widget.setToolTip(description)
            return _Editor(path, "bool", widget)
        if base is int and optional:
            widget = QLineEdit("" if value is None else str(value))
            widget.setPlaceholderText("empty = null")
            widget.setToolTip(description + " Empty means null.")
            return _Editor(path, "optional_int", widget, True)
        if base is int:
            widget = QSpinBox()
            widget.setRange(-1_000_000, 1_000_000)
            widget.setValue(int(value) if value is not None else 0)
            widget.setToolTip(description)
            return _Editor(path, "int", widget, optional)
        if base is float and optional:
            widget = QLineEdit("" if value is None else str(value))
            widget.setPlaceholderText("empty = null")
            widget.setToolTip(description + " Empty means null.")
            return _Editor(path, "optional_float", widget, True)
        if base is float:
            widget = QDoubleSpinBox()
            widget.setRange(-1_000_000.0, 1_000_000.0)
            widget.setDecimals(6)
            widget.setValue(float(value) if value is not None else 0.0)
            widget.setToolTip(description)
            return _Editor(path, "float", widget, optional)
        widget = QLineEdit("" if value is None else str(value))
        widget.setToolTip(description)
        return _Editor(path, "str", widget, optional)

    def _refresh_profiles(self) -> None:
        current = self.profile_combo.currentText()
        self.profile_combo.clear()
        self.profile_combo.addItems(list_profiles(profiles_dir()))
        if current:
            idx = self.profile_combo.findText(current)
            if idx >= 0:
                self.profile_combo.setCurrentIndex(idx)

    def _set_widget(self, editor: _Editor, value: Any) -> None:
        if editor.kind == "literal":
            editor.widget.setCurrentIndex(max(0, editor.widget.findData(value)))  # type: ignore[attr-defined]
        elif editor.kind == "list":
            editor.widget.setText(", ".join(str(v) for v in value))  # type: ignore[attr-defined]
        elif editor.kind == "bool":
            editor.widget.setChecked(bool(value))  # type: ignore[attr-defined]
        elif editor.kind == "int":
            editor.widget.setValue(int(value) if value is not None else 0)  # type: ignore[attr-defined]
        elif editor.kind == "float":
            editor.widget.setValue(float(value) if value is not None else 0.0)  # type: ignore[attr-defined]
        elif editor.kind in ("optional_float", "optional_int"):
            editor.widget.setText("" if value is None else str(value))  # type: ignore[attr-defined]
        else:
            editor.widget.setText("" if value is None else str(value))  # type: ignore[attr-defined]

    def set_config(self, cfg: AppConfig) -> None:
        self._loading = True
        try:
            for editor in self.editors:
                section, name = editor.path
                self._set_widget(editor, getattr(getattr(cfg, section), name))
            self._initial = cfg.model_copy(deep=True)
        finally:
            self._loading = False

    def _collect(self) -> AppConfig:
        data = self._initial.model_dump(mode="json")
        for editor in self.editors:
            section, name = editor.path
            widget = editor.widget
            if editor.kind == "literal":
                value = widget.currentData()  # type: ignore[attr-defined]
            elif editor.kind == "list":
                text = widget.text().strip()  # type: ignore[attr-defined]
                parts = [p.strip() for p in text.split(",") if p.strip()]
                value = [editor.element(p) for p in parts]  # type: ignore[misc]
            elif editor.kind == "bool":
                value = widget.isChecked()  # type: ignore[attr-defined]
            elif editor.kind == "int":
                value = int(widget.value())  # type: ignore[attr-defined]
            elif editor.kind == "float":
                value = float(widget.value())  # type: ignore[attr-defined]
            elif editor.kind == "optional_float":
                text = widget.text().strip()  # type: ignore[attr-defined]
                value = None if text == "" else float(text)
            elif editor.kind == "optional_int":
                text = widget.text().strip()  # type: ignore[attr-defined]
                value = None if text == "" else int(text)
            else:
                text = widget.text().strip()  # type: ignore[attr-defined]
                if editor.optional and text == "":
                    value = None
                else:
                    value = text
            data[section][name] = value
        return AppConfig.model_validate(data)

    def _save(self) -> None:
        try:
            cfg = self._collect()
            backup = self.controller.set_config(cfg, save=True)
            self._initial = cfg.model_copy(deep=True)
            self.status.setText("Saved" + (f"; backup {backup.name}" if backup else ""))
            self.status.setObjectName("success")
            if self.controller.running:
                QMessageBox.information(self, "Restart required",
                                        "Configuration saved. Restart the run to apply pipeline changes.")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Invalid configuration", str(exc))
            self.status.setText("Not saved: invalid configuration")
            self.status.setObjectName("danger")

    def _reset(self) -> None:
        if QMessageBox.question(self, "Reset", "Load schema defaults into the form (not saved yet)?") != QMessageBox.StandardButton.Yes:
            return
        self.set_config(AppConfig())
        self.status.setText("Defaults loaded; press Save to persist.")

    def _load_profile(self) -> None:
        name = self.profile_combo.currentText()
        if not name:
            return
        try:
            cfg = load_profile(profiles_dir(), name)
            self.set_config(cfg)
            self.controller.set_config(cfg, save=True)
            self.status.setText(f"Profile {name!r} loaded and saved")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Cannot load profile", str(exc))

    def _save_profile(self) -> None:
        name, ok = QInputDialog.getText(self, "Save profile", "Profile name (letters, digits, ._-):")
        if not ok or not name.strip():
            return
        try:
            cfg = self._collect()
            save_profile(cfg, profiles_dir(), name.strip())
            self._refresh_profiles()
            self.profile_combo.setCurrentText(name.strip())
            self.status.setText(f"Profile {name.strip()!r} saved")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Cannot save profile", str(exc))

    def _delete_profile(self) -> None:
        name = self.profile_combo.currentText()
        if not name:
            return
        if QMessageBox.question(self, "Delete profile", f"Delete profile {name!r}?") != QMessageBox.StandardButton.Yes:
            return
        try:
            delete_profile(profiles_dir(), name)
            self._refresh_profiles()
            self.status.setText(f"Profile {name!r} deleted")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Cannot delete profile", str(exc))

    def _import(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import configuration", "", "YAML (*.yaml *.yml)")
        if not path:
            return
        try:
            from aimlab.config.loader import load_config
            cfg = load_config(path)
            self.set_config(cfg)
            self.status.setText(f"Imported {Path(path).name}; press Save to persist")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Cannot import", str(exc))

    def _export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export configuration", "aimlab.yaml", "YAML (*.yaml *.yml)")
        if not path:
            return
        try:
            save_config(self._collect(), path, backup=False)
            self.status.setText(f"Exported {Path(path).name}")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Cannot export", str(exc))
