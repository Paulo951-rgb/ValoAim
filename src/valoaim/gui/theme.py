"""Dark, compact desktop theme for the three-page ValoAim interface."""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

BG = "#0B0F14"
PANEL = "#121821"
PANEL_ALT = "#18202B"
BORDER = "#223041"
TEXT = "#E6EDF3"
MUTED = "#8A9BAE"
ACCENT = "#22D3A6"
ACCENT_DIM = "#0E5C4B"
BLUE = "#4C8DFF"
DANGER = "#FF5C5C"
WARNING = "#FFB020"
SUCCESS = "#2DD4BF"

STYLESHEET = f"""
QWidget {{
    background-color: {BG};
    color: {TEXT};
    font-family: "Inter", "Segoe UI", "DejaVu Sans", sans-serif;
    font-size: 13px;
}}
QMainWindow, QDialog {{ background-color: {BG}; }}
QLabel {{ background: transparent; }}
QWidget#settingRow {{ background: transparent; }}
QFrame#card {{
    background-color: {PANEL};
    border: 1px solid {BORDER};
    border-radius: 12px;
}}
QFrame#sidebar {{
    background-color: #080C11;
    border-right: 1px solid {BORDER};
}}
QLabel#brand {{ font-size: 22px; font-weight: 800; color: {TEXT}; letter-spacing: 0.5px; }}
QLabel#title {{ font-size: 24px; font-weight: 750; }}
QLabel#subtitle {{ color: {MUTED}; font-size: 13px; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#tileTitle {{ color: {MUTED}; font-size: 11px; font-weight: 700; letter-spacing: 1.2px; }}
QLabel#tileValue {{ font-size: 28px; font-weight: 750; color: {TEXT}; }}
QLabel#tileSub {{ color: {MUTED}; font-size: 11px; }}
QLabel#bigState {{ font-size: 20px; font-weight: 800; }}
QLabel#success {{ color: {SUCCESS}; }}
QLabel#danger {{ color: {DANGER}; }}
QLabel#warning {{ color: {WARNING}; }}
QLabel#accent {{ color: {ACCENT}; }}
QPushButton {{
    background-color: {PANEL_ALT};
    border: 1px solid {BORDER};
    border-radius: 9px;
    padding: 8px 16px;
    color: {TEXT};
}}
QPushButton:hover {{ border-color: {ACCENT}; }}
QPushButton:pressed {{ background-color: #22303F; }}
QPushButton:disabled {{ color: #55657A; border-color: #1B2530; }}
QPushButton#primary {{
    background-color: {ACCENT};
    border-color: {ACCENT};
    color: #04231C;
    font-weight: 800;
    font-size: 16px;
    padding: 12px 28px;
    border-radius: 10px;
}}
QPushButton#primary:hover {{ background-color: #3BE8BF; }}
QPushButton#stop {{
    background-color: #3A1A1E;
    border-color: {DANGER};
    color: #FFB4B4;
    font-weight: 800;
    font-size: 16px;
    padding: 12px 28px;
    border-radius: 10px;
}}
QPushButton#navButton {{
    text-align: left;
    padding: 11px 16px;
    border: 0;
    border-radius: 9px;
    background: transparent;
    color: {MUTED};
    font-weight: 650;
    font-size: 14px;
}}
QPushButton#navButton:hover {{ background-color: {PANEL}; color: {TEXT}; }}
QPushButton#navButton:checked {{ background-color: {ACCENT_DIM}; color: white; }}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background-color: #0A1016;
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 7px 9px;
    selection-background-color: {ACCENT_DIM};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{ border-color: {ACCENT}; }}
QComboBox QAbstractItemView {{
    background-color: {PANEL};
    border: 1px solid {BORDER};
    selection-background-color: {ACCENT_DIM};
}}
QCheckBox {{ spacing: 9px; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 5px; border: 1px solid {BORDER}; background: #0A1016; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QSlider::groove:horizontal {{ height: 5px; background: #223041; border-radius: 3px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 3px; }}
QSlider::handle:horizontal {{ background: {TEXT}; width: 15px; height: 15px; margin: -5px 0; border-radius: 7px; }}
QGroupBox {{
    border: 1px solid {BORDER};
    border-radius: 10px;
    margin-top: 16px;
    padding: 14px 12px 8px 12px;
    font-weight: 700;
}}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 5px; color: {MUTED}; }}
QScrollArea {{ border: 0; background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: #2A3A4C; border-radius: 5px; min-height: 28px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QToolTip {{ background-color: #1B2530; color: {TEXT}; border: 1px solid {BORDER}; padding: 5px; }}
QStatusBar {{ color: {MUTED}; }}
"""


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    app.setFont(QFont("Inter", 10))
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(BG))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Base, QColor("#0A1016"))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(PANEL))
    palette.setColor(QPalette.ColorRole.Text, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Button, QColor(PANEL_ALT))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(ACCENT_DIM))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("white"))
    app.setPalette(palette)
    app.setStyleSheet(STYLESHEET)
