"""
A single dark stylesheet, kept in one place so no widget hard-codes its own colours.

Backgrounds are painted only by the window and by explicit surfaces. Giving a background to
plain `QWidget` would make every label and checkbox paint an opaque rectangle of the window
colour over whatever card it sits on, which is why text-bearing widgets stay transparent.
"""

from __future__ import annotations

BACKGROUND = "#15171c"
SURFACE = "#1d2027"
SURFACE_RAISED = "#252932"
SURFACE_INPUT = "#191c22"
BORDER = "#2f3542"
BORDER_STRONG = "#3c4354"
TEXT = "#e8eaf0"
TEXT_MUTED = "#8f97a8"
TEXT_FAINT = "#6b7385"
ACCENT = "#4c8dff"
ACCENT_HOVER = "#639bff"
SUCCESS = "#4ec98a"
WARNING = "#e0a33c"
DANGER = "#e0605f"

STYLESHEET = f"""
/* Colour and type only - no background, so nothing paints over its parent surface. */
QWidget {{
    color: {TEXT};
    font-family: "Segoe UI", sans-serif;
    font-size: 13px;
}}

/* The only widgets that own a background. */
QMainWindow, QWidget#Root {{ background-color: {BACKGROUND}; }}

QLabel, QCheckBox {{ background: transparent; }}

QLabel[role="title"] {{ font-size: 15px; font-weight: 600; }}
QLabel[role="section"] {{
    font-size: 11px;
    font-weight: 700;
    color: {TEXT_FAINT};
    letter-spacing: 1px;
}}
QLabel[role="caption"] {{
    font-size: 11px;
    font-weight: 600;
    color: {TEXT_MUTED};
    letter-spacing: 0.5px;
}}
QLabel[role="muted"] {{ color: {TEXT_MUTED}; }}
QLabel[role="hint"] {{ color: {TEXT_FAINT}; font-size: 12px; }}
QLabel[role="warning"] {{ color: {WARNING}; }}
QLabel[role="danger"] {{ color: {DANGER}; }}
QLabel[role="path"] {{ color: {TEXT}; }}

QFrame[role="card"] {{
    background-color: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 10px;
}}
QFrame[role="dropzone"] {{
    background-color: {SURFACE};
    border: 1px dashed {BORDER_STRONG};
    border-radius: 10px;
}}
QFrame[role="dropzone"][state="filled"] {{ border: 1px solid {BORDER}; }}
QFrame[role="dropzone"][state="active"] {{
    border: 1px dashed {ACCENT};
    background-color: {SURFACE_RAISED};
}}
QFrame[role="divider"] {{ background-color: {BORDER}; border: none; max-height: 1px; }}

QPushButton {{
    background-color: {SURFACE_RAISED};
    border: 1px solid {BORDER_STRONG};
    border-radius: 6px;
    padding: 7px 16px;
    color: {TEXT};
}}
QPushButton:hover {{ border-color: {ACCENT}; }}
QPushButton:pressed {{ background-color: {SURFACE_INPUT}; }}
QPushButton:disabled {{ color: {TEXT_FAINT}; border-color: {BORDER}; background-color: {SURFACE}; }}
QPushButton[role="primary"] {{
    background-color: {ACCENT};
    border-color: {ACCENT};
    color: #ffffff;
    font-weight: 600;
}}
QPushButton[role="primary"]:hover {{
    background-color: {ACCENT_HOVER};
    border-color: {ACCENT_HOVER};
}}
QPushButton[role="primary"]:disabled {{
    background-color: {SURFACE};
    border-color: {BORDER};
    color: {TEXT_FAINT};
}}
QPushButton[role="link"] {{
    background: transparent;
    border: none;
    padding: 4px 2px;
    color: {TEXT_MUTED};
    text-align: left;
}}
QPushButton[role="link"]:hover {{ color: {ACCENT}; }}

QComboBox, QDoubleSpinBox, QLineEdit {{
    background-color: {SURFACE_INPUT};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 6px 10px;
    selection-background-color: {ACCENT};
}}
QComboBox:focus, QDoubleSpinBox:focus, QLineEdit:focus {{ border-color: {ACCENT}; }}
QComboBox:disabled, QDoubleSpinBox:disabled {{ color: {TEXT_FAINT}; }}
/* Drop-down and spin buttons are left unstyled on purpose: touching those sub-controls
   makes Qt stop drawing its native arrows, and a stylesheet cannot replace them without
   shipping image assets. */
QComboBox QAbstractItemView {{
    background-color: {SURFACE_RAISED};
    border: 1px solid {BORDER_STRONG};
    selection-background-color: {ACCENT};
    outline: none;
    padding: 4px;
}}
QTableWidget {{
    background-color: {SURFACE};
    alternate-background-color: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 10px;
    gridline-color: transparent;
    outline: none;
}}
QTableWidget::item {{ padding: 5px 8px; border: none; }}
QTableWidget::item:selected {{ background-color: {ACCENT}; color: #ffffff; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{
    background-color: {SURFACE};
    color: {TEXT_MUTED};
    border: none;
    border-bottom: 1px solid {BORDER};
    padding: 8px;
    font-size: 11px;
    font-weight: 700;
}}
QTableCornerButton::section {{ background-color: {SURFACE}; border: none; }}

QProgressBar {{
    background-color: {SURFACE_INPUT};
    border: 1px solid {BORDER};
    border-radius: 6px;
    height: 8px;
    text-align: center;
    color: transparent;
}}
QProgressBar::chunk {{ background-color: {ACCENT}; border-radius: 5px; }}

QPlainTextEdit {{
    background-color: #101216;
    border: 1px solid {BORDER};
    border-radius: 8px;
    font-family: Consolas, monospace;
    font-size: 12px;
    color: {TEXT_MUTED};
    padding: 6px;
}}

QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{
    width: 15px;
    height: 15px;
    border: 1px solid {BORDER_STRONG};
    border-radius: 4px;
    background-color: {SURFACE_INPUT};
}}
QCheckBox::indicator:checked {{ background-color: {ACCENT}; border-color: {ACCENT}; }}
QCheckBox::indicator:disabled {{ border-color: {BORDER}; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {BORDER_STRONG}; border-radius: 5px; min-height: 24px; }}
QScrollBar::handle:vertical:hover {{ background: {TEXT_FAINT}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{
    background: {BORDER_STRONG};
    border-radius: 5px;
    min-width: 24px;
}}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0px; height: 0px; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QToolTip {{
    background-color: {SURFACE_RAISED};
    color: {TEXT};
    border: 1px solid {BORDER_STRONG};
    padding: 4px 6px;
}}
"""
