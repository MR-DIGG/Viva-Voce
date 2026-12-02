"""Visual theme: one quiet dark palette, one accent, generous spacing."""

from __future__ import annotations

C = {
    "bg": "#141416",
    "panel": "#1b1b1f",
    "raised": "#232328",
    "hover": "#2b2b31",
    "border": "#2e2e35",
    "text": "#ebe8e3",
    "muted": "#8f8c86",
    "faint": "#5d5b57",
    "accent": "#d1603d",        # shu-iro vermilion
    "accent_hi": "#e0714e",
    "accent_dim": "#5a2c1f",
    "ok": "#7fa37a",
    "warn": "#d1a23d",
}

FONT = '"Segoe UI Variable Text", "Segoe UI", "Inter", "Helvetica Neue", sans-serif'

QSS = f"""
* {{ font-family: {FONT}; font-size: 10pt; color: {C['text']}; }}
QMainWindow, QWidget#Page, QStackedWidget {{ background: {C['bg']}; }}
QWidget#Sidebar {{ background: {C['panel']}; border-right: 1px solid {C['border']}; }}
QWidget#Card, QFrame#Card {{ background: {C['panel']}; border: 1px solid {C['border']}; border-radius: 10px; }}
QWidget#Transport {{ background: {C['panel']}; border-top: 1px solid {C['border']}; }}

QLabel#H1 {{ font-size: 17pt; font-weight: 600; }}
QLabel#H2 {{ font-size: 12pt; font-weight: 600; }}
QLabel#Muted, QLabel#Caption {{ color: {C['muted']}; }}
QLabel#Caption {{ font-size: 8.5pt; letter-spacing: 1px; text-transform: uppercase; }}
QLabel#Brand {{ font-size: 13pt; font-weight: 600; padding: 4px 0 0 0; }}
QLabel#StepOn {{ color: {C['text']}; font-weight: 600; }}
QLabel#StepOff {{ color: {C['faint']}; }}

QPushButton {{
    background: {C['raised']}; border: 1px solid {C['border']}; border-radius: 7px;
    padding: 7px 14px;
}}
QPushButton:hover {{ background: {C['hover']}; }}
QPushButton:pressed {{ background: {C['border']}; }}
QPushButton:disabled {{ color: {C['faint']}; background: {C['panel']}; }}
QPushButton#Primary {{ background: {C['accent']}; border-color: {C['accent']}; color: white; font-weight: 600; }}
QPushButton#Primary:hover {{ background: {C['accent_hi']}; }}
QPushButton#Primary:disabled {{ background: {C['accent_dim']}; border-color: {C['accent_dim']}; color: {C['muted']}; }}
QPushButton#Ghost, QToolButton {{ background: transparent; border: none; border-radius: 7px; padding: 6px; }}
QPushButton#Ghost:hover, QToolButton:hover {{ background: {C['hover']}; }}
QToolButton#Play {{ background: {C['accent']}; border-radius: 24px; }}
QToolButton#Play:hover {{ background: {C['accent_hi']}; }}

QPushButton#Nav {{
    text-align: left; background: transparent; border: none; border-radius: 7px;
    padding: 9px 12px; color: {C['muted']};
}}
QPushButton#Nav:hover {{ background: {C['raised']}; color: {C['text']}; }}
QPushButton#Nav:checked {{ background: {C['raised']}; color: {C['text']}; font-weight: 600;
    border-left: 3px solid {C['accent']}; }}

QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background: {C['bg']}; border: 1px solid {C['border']}; border-radius: 7px; padding: 6px 8px;
    selection-background-color: {C['accent_dim']};
}}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus {{ border-color: {C['accent']}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {C['raised']}; border: 1px solid {C['border']};
    selection-background-color: {C['hover']}; outline: 0; }}

QPlainTextEdit#Reader {{
    background: {C['bg']}; border: none; font-family: "Georgia", "Iowan Old Style", serif;
    font-size: 13pt; padding: 18px 40px; selection-background-color: {C['accent_dim']};
}}

QListWidget, QTreeWidget, QTableWidget {{
    background: transparent; border: none; outline: 0;
}}
QListWidget::item, QTreeWidget::item {{ padding: 7px 8px; border-radius: 6px; }}
QListWidget::item:hover, QTreeWidget::item:hover {{ background: {C['raised']}; }}
QListWidget::item:selected, QTreeWidget::item:selected {{ background: {C['hover']}; color: {C['text']}; }}
QTableWidget {{ gridline-color: {C['border']}; }}
QTableWidget::item {{ padding: 4px 6px; }}
QTableWidget::item:selected {{ background: {C['hover']}; color: {C['text']}; }}
QHeaderView::section {{ background: {C['panel']}; color: {C['muted']}; border: none;
    border-bottom: 1px solid {C['border']}; padding: 6px; font-size: 8.5pt; }}

QSlider::groove:horizontal {{ height: 4px; background: {C['border']}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {C['accent']}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {C['text']}; width: 12px; height: 12px; margin: -4px 0; border-radius: 6px; }}

QProgressBar {{ background: {C['raised']}; border: none; border-radius: 3px; height: 6px; text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: {C['accent']}; border-radius: 3px; }}

QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 1px solid {C['faint']}; background: {C['bg']}; }}
QTableWidget::indicator {{ width: 15px; height: 15px; border-radius: 4px; border: 1px solid {C['faint']}; background: {C['bg']}; }}
QTableWidget::indicator:checked {{ background: {C['accent']}; border-color: {C['accent']}; }}
QRadioButton::indicator {{ width: 14px; height: 14px; border-radius: 8px; border: 1px solid {C['faint']}; background: {C['bg']}; }}
QRadioButton::indicator:checked {{ background: {C['accent']}; border: 3px solid {C['bg']}; outline: 1px solid {C['accent']}; }}
QCheckBox::indicator:checked {{ background: {C['accent']}; border-color: {C['accent']}; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {C['border']}; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {C['faint']}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {C['border']}; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QStatusBar {{ background: {C['panel']}; border-top: 1px solid {C['border']}; color: {C['muted']}; }}
QToolTip {{ background: {C['raised']}; color: {C['text']}; border: 1px solid {C['border']}; padding: 5px; }}
QMenu {{ background: {C['raised']}; border: 1px solid {C['border']}; padding: 4px; }}
QMenu::item {{ padding: 6px 18px; border-radius: 5px; }}
QMenu::item:selected {{ background: {C['hover']}; }}
QSplitter::handle {{ background: {C['border']}; }}
QDialog {{ background: {C['panel']}; }}
QGroupBox {{ border: 1px solid {C['border']}; border-radius: 10px; margin-top: 14px; padding: 14px 12px 10px 12px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 4px; color: {C['muted']}; }}
"""
