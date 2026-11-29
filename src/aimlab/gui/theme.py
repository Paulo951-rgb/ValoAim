"""Dark, high-contrast desktop theme shared by every page."""

from __future__ import annotations

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

BG = "#0f1419"
PANEL = "#171d24"
PANEL_ALT = "#1d2630"
BORDER = "#2a3540"
TEXT = "#e6edf3"
MUTED = "#8b98a5"
ACCENT = "#00c2a8"
ACCENT_DIM = "#0b6b61"
BLUE = "#3b82f6"
DANGER = "#ef4444"
WARNING = "#f59e0b"
SUCCESS = "#22c55e"

STYLESHEET = f"""
QWidget {{
    background-color: {BG};
    color: {TEXT};
    font-family: "Segoe UI", "Inter", "DejaVu Sans", sans-serif;
    font-size: 13px;
}}
QMainWindow, QDialog {{ background-color: {BG}; }}
QFrame#card {{
    background-color: {PANEL};
    border: 1px solid {BORDER};
    border-radius: 10px;
}}
QFrame#sidebar {{
    background-color: #0b1015;
    border-right: 1px solid {BORDER};
}}
QLabel#title {{ font-size: 22px; font-weight: 700; }}
QLabel#subtitle {{ color: {MUTED}; }}
QLabel#cardTitle {{ color: {MUTED}; font-size: 11px; font-weight: 600; letter-spacing: 1px; }}
QLabel#cardValue {{ font-size: 22px; font-weight: 700; color: {TEXT}; }}
QLabel#cardSub {{ color: {MUTED}; font-size: 11px; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#danger {{ color: {DANGER}; }}
QLabel#success {{ color: {SUCCESS}; }}
QLabel#warning {{ color: {WARNING}; }}
QPushButton {{
    background-color: {PANEL_ALT};
    border: 1px solid {BORDER};
    border-radius: 7px;
    padding: 7px 14px;
    color: {TEXT};
}}
QPushButton:hover {{ border-color: {ACCENT}; }}
QPushButton:pressed {{ background-color: #25313d; }}
QPushButton:disabled {{ color: #56616c; border-color: #222b33; }}
QPushButton#primary {{
    background-color: {ACCENT};
    border-color: {ACCENT};
    color: #04201c;
    font-weight: 700;
}}
QPushButton#primary:hover {{ background-color: #25d6bd; }}
QPushButton#danger {{ border-color: {DANGER}; color: #ffb4b4; }}
QPushButton#navButton {{
    text-align: left;
    padding: 10px 14px;
    border: 0;
    border-radius: 7px;
    background: transparent;
    color: {MUTED};
    font-weight: 600;
}}
QPushButton#navButton:hover {{ background-color: {PANEL}; color: {TEXT}; }}
QPushButton#navButton:checked {{ background-color: {ACCENT_DIM}; color: white; }}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QTextEdit, QPlainTextEdit {{
    background-color: #0d1318;
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 6px 8px;
    selection-background-color: {ACCENT_DIM};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus,
QTextEdit:focus, QPlainTextEdit:focus {{ border-color: {ACCENT}; }}
QComboBox QAbstractItemView {{
    background-color: {PANEL};
    border: 1px solid {BORDER};
    selection-background-color: {ACCENT_DIM};
}}
QGroupBox {{
    border: 1px solid {BORDER};
    border-radius: 8px;
    margin-top: 14px;
    padding-top: 8px;
    font-weight: 700;
}}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 4px; color: {MUTED}; }}
QTabWidget::pane {{ border: 1px solid {BORDER}; border-radius: 8px; top: -1px; }}
QTabBar::tab {{
    background: {PANEL};
    color: {MUTED};
    padding: 8px 14px;
    border: 1px solid {BORDER};
    border-bottom: 0;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
}}
QTabBar::tab:selected {{ color: {TEXT}; background: {PANEL_ALT}; }}
QTableWidget, QTableView {{
    background-color: #0d1318;
    alternate-background-color: #111920;
    gridline-color: {BORDER};
    border: 1px solid {BORDER};
    border-radius: 6px;
    selection-background-color: {ACCENT_DIM};
}}
QHeaderView::section {{
    background-color: {PANEL_ALT};
    color: {MUTED};
    border: 0;
    border-bottom: 1px solid {BORDER};
    padding: 6px;
    font-weight: 700;
}}
QScrollBar:vertical {{ background: {BG}; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: #34414d; border-radius: 5px; min-height: 24px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QCheckBox {{ spacing: 8px; }}
QToolTip {{
    background-color: #202a34;
    color: {TEXT};
    border: 1px solid {BORDER};
    padding: 4px;
}}
QSplitter::handle {{ background: {BORDER}; }}
"""


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(BG))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Base, QColor("#0d1318"))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(PANEL))
    palette.setColor(QPalette.ColorRole.Text, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Button, QColor(PANEL_ALT))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(ACCENT_DIM))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("white"))
    app.setPalette(palette)
    app.setStyleSheet(STYLESHEET)
