"""
MorphStudio - Dark/Neon QSS téma
Fantamorph-ihlette elrendezés, modern dark/neon vizuális stílussal
"""

# ── Színpaletta ──────────────────────────────────────────
NEON_CYAN    = "#00d4ff"
NEON_ORANGE  = "#ff6b35"
NEON_GREEN   = "#00ff88"
NEON_PINK    = "#ff0080"
NEON_YELLOW  = "#ffe000"

BG_DARK      = "#0d0d0d"
BG_PANEL     = "#141414"
BG_WIDGET    = "#1e1e1e"
BG_HOVER     = "#252525"
BG_CANVAS    = "#080808"

BORDER       = "#2a2a2a"
BORDER_LIGHT = "#333333"

TEXT_PRIMARY   = "#e0e0e0"
TEXT_SECONDARY = "#888888"
TEXT_DISABLED  = "#3a3a3a"

# Nyíl színek (minden nyílpárnak egyedi szín)
ARROW_COLORS = [
    "#00d4ff",  # 1 - cyan
    "#ff6b35",  # 2 - narancs
    "#00ff88",  # 3 - zöld
    "#ff0080",  # 4 - pink
    "#ffe000",  # 5 - sárga
    "#bf5fff",  # 6 - lila
    "#ff4444",  # 7 - piros
    "#44ffee",  # 8 - türkiz
    "#ffaa00",  # 9 - arany
    "#88ff00",  # 10 - lime
    "#ff88cc",  # 11 - rózsaszín
    "#00aaff",  # 12 - kék
]


MAIN_STYLE = f"""
/* ═══════════════════════════════════════════════════
   ALAP
═══════════════════════════════════════════════════ */
QMainWindow {{
    background-color: {BG_DARK};
}}
QWidget {{
    background-color: {BG_DARK};
    color: {TEXT_PRIMARY};
    font-family: "Segoe UI", "Arial", sans-serif;
    font-size: 13px;
}}
QWidget:disabled {{
    color: {TEXT_DISABLED};
}}

/* ═══════════════════════════════════════════════════
   MENÜSÁV
═══════════════════════════════════════════════════ */
QMenuBar {{
    background-color: {BG_PANEL};
    color: {TEXT_PRIMARY};
    border-bottom: 1px solid {BORDER};
    padding: 2px 4px;
    spacing: 2px;
}}
QMenuBar::item {{
    padding: 5px 12px;
    border-radius: 3px;
    background: transparent;
}}
QMenuBar::item:selected {{
    background-color: {NEON_CYAN};
    color: {BG_DARK};
}}
QMenu {{
    background-color: {BG_PANEL};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER_LIGHT};
    border-radius: 4px;
    padding: 4px 0;
}}
QMenu::item {{
    padding: 7px 28px 7px 14px;
}}
QMenu::item:selected {{
    background-color: {NEON_CYAN};
    color: {BG_DARK};
}}
QMenu::separator {{
    height: 1px;
    background-color: {BORDER};
    margin: 4px 10px;
}}
QMenu::item:disabled {{
    color: {TEXT_DISABLED};
}}

/* ═══════════════════════════════════════════════════
   ESZKÖZSÁV
═══════════════════════════════════════════════════ */
QToolBar {{
    background-color: {BG_PANEL};
    border-bottom: 2px solid {BORDER};
    spacing: 3px;
    padding: 5px 10px;
}}
QToolBar::separator {{
    width: 1px;
    background-color: {BORDER_LIGHT};
    margin: 4px 6px;
}}
QToolButton {{
    background-color: transparent;
    color: {TEXT_PRIMARY};
    border: 1px solid transparent;
    border-radius: 5px;
    padding: 6px 10px;
    font-size: 13px;
    min-width: 32px;
}}
QToolButton:hover {{
    background-color: {BG_HOVER};
    border-color: {NEON_CYAN};
    color: {NEON_CYAN};
}}
QToolButton:checked {{
    background-color: {NEON_CYAN};
    color: {BG_DARK};
    border-color: {NEON_CYAN};
    font-weight: bold;
}}
QToolButton:pressed {{
    background-color: #007a94;
    color: white;
}}

/* ═══════════════════════════════════════════════════
   GOMBOK
═══════════════════════════════════════════════════ */
QPushButton {{
    background-color: {BG_WIDGET};
    color: {NEON_CYAN};
    border: 1px solid {NEON_CYAN};
    border-radius: 5px;
    padding: 7px 20px;
    font-weight: bold;
    font-size: 13px;
}}
QPushButton:hover {{
    background-color: {NEON_CYAN};
    color: {BG_DARK};
}}
QPushButton:pressed {{
    background-color: #007a94;
    color: white;
    border-color: #007a94;
}}
QPushButton:checked {{
    background-color: #0055aa;
    color: #ffffff;
    border: 2px solid #3399ff;
    border-radius: 5px;
}}
QPushButton:checked:hover {{
    background-color: #0066cc;
    border-color: #55bbff;
}}
QPushButton:disabled {{
    color: {TEXT_DISABLED};
    border-color: {TEXT_DISABLED};
    background-color: {BG_WIDGET};
}}

/* Elsődleges akció gomb */
QPushButton#btn_primary {{
    background-color: {NEON_CYAN};
    color: {BG_DARK};
    border-color: {NEON_CYAN};
    font-size: 14px;
    padding: 9px 28px;
}}
QPushButton#btn_primary:hover {{
    background-color: #00eeff;
    border-color: #00eeff;
}}

/* Veszélyes gomb (törlés stb.) */
QPushButton#btn_danger {{
    color: {NEON_PINK};
    border-color: {NEON_PINK};
}}
QPushButton#btn_danger:hover {{
    background-color: {NEON_PINK};
    color: white;
}}

/* Narancssárga gomb (varázsló előlépés) */
QPushButton#btn_wizard {{
    color: {NEON_ORANGE};
    border-color: {NEON_ORANGE};
    padding: 8px 24px;
    font-size: 13px;
}}
QPushButton#btn_wizard:hover {{
    background-color: {NEON_ORANGE};
    color: white;
}}

/* ═══════════════════════════════════════════════════
   CSÚSZKÁK
═══════════════════════════════════════════════════ */
QSlider::groove:horizontal {{
    height: 4px;
    background: {BORDER_LIGHT};
    border-radius: 2px;
    margin: 0 4px;
}}
QSlider::handle:horizontal {{
    background: {NEON_CYAN};
    border: 2px solid {NEON_CYAN};
    width: 16px;
    height: 16px;
    margin: -6px 0;
    border-radius: 8px;
}}
QSlider::handle:horizontal:hover {{
    background: white;
    border-color: {NEON_CYAN};
    width: 18px;
    height: 18px;
    margin: -7px 0;
    border-radius: 9px;
}}
QSlider::sub-page:horizontal {{
    background: {NEON_CYAN};
    border-radius: 2px;
}}
QSlider::groove:horizontal:disabled {{
    background: {BORDER};
}}
QSlider::handle:horizontal:disabled {{
    background: {TEXT_DISABLED};
    border-color: {TEXT_DISABLED};
}}

/* ═══════════════════════════════════════════════════
   FELIRATOK / SZÖVEGEK
═══════════════════════════════════════════════════ */
QLabel {{
    color: {TEXT_PRIMARY};
    background: transparent;
    border: none;
}}
QLabel#label_title {{
    font-size: 22px;
    font-weight: bold;
    color: {NEON_CYAN};
    letter-spacing: 1px;
}}
QLabel#label_subtitle {{
    font-size: 13px;
    color: {TEXT_SECONDARY};
}}
QLabel#label_step {{
    font-size: 11px;
    color: {NEON_ORANGE};
    font-weight: bold;
    letter-spacing: 2px;
    text-transform: uppercase;
}}
QLabel#label_panel_title {{
    font-size: 12px;
    font-weight: bold;
    color: {TEXT_SECONDARY};
    letter-spacing: 1px;
    padding: 4px 0;
}}
QLabel#label_neon {{
    color: {NEON_CYAN};
    font-weight: bold;
}}
QLabel#label_warning {{
    color: {NEON_YELLOW};
}}
QLabel#label_error {{
    color: {NEON_PINK};
}}

/* ═══════════════════════════════════════════════════
   FRAME-EK / PANELEK
═══════════════════════════════════════════════════ */
QFrame#panel {{
    background-color: {BG_PANEL};
    border: 1px solid {BORDER};
    border-radius: 6px;
}}
QFrame#canvas_frame {{
    background-color: {BG_CANVAS};
    border: 1px solid {BORDER_LIGHT};
    border-radius: 6px;
}}
QFrame#canvas_frame_source {{
    background-color: {BG_CANVAS};
    border: 2px solid #003344;
    border-radius: 6px;
}}
QFrame#canvas_frame_target {{
    background-color: {BG_CANVAS};
    border: 2px solid #002200;
    border-radius: 6px;
}}
QFrame#canvas_frame_preview {{
    background-color: {BG_CANVAS};
    border: 2px solid #1a1a00;
    border-radius: 6px;
}}
QFrame#separator_h {{
    background-color: {BORDER};
    max-height: 1px;
    border: none;
}}
QFrame#separator_v {{
    background-color: {BORDER};
    max-width: 1px;
    border: none;
}}

/* ═══════════════════════════════════════════════════
   WIZARD PANEL
═══════════════════════════════════════════════════ */
QDialog#wizard_dialog {{
    background-color: {BG_DARK};
    border: 2px solid {NEON_CYAN};
    border-radius: 10px;
}}
QFrame#wizard_header {{
    background-color: {BG_PANEL};
    border: none;
    border-bottom: 2px solid {BORDER};
    border-radius: 0;
}}
QFrame#wizard_step_indicator {{
    background-color: {BG_WIDGET};
    border: 1px solid {BORDER};
    border-radius: 4px;
    padding: 6px;
}}
QFrame#wizard_body {{
    background-color: {BG_DARK};
    border: none;
}}
QFrame#wizard_footer {{
    background-color: {BG_PANEL};
    border: none;
    border-top: 1px solid {BORDER};
}}
QFrame#drop_zone {{
    background-color: {BG_WIDGET};
    border: 2px dashed {BORDER_LIGHT};
    border-radius: 10px;
    min-height: 140px;
}}
QFrame#drop_zone:hover {{
    border-color: {NEON_CYAN};
    background-color: #0a1a20;
}}

/* ═══════════════════════════════════════════════════
   GÖRGŐSÁVOK
═══════════════════════════════════════════════════ */
QScrollBar:vertical {{
    background: {BG_PANEL};
    width: 8px;
    border-radius: 4px;
    margin: 0;
}}
QScrollBar::handle:vertical {{
    background: {BORDER_LIGHT};
    border-radius: 4px;
    min-height: 30px;
}}
QScrollBar::handle:vertical:hover {{
    background: {NEON_CYAN};
}}
QScrollBar::add-line:vertical,
QScrollBar::sub-line:vertical {{
    height: 0;
    background: none;
}}
QScrollBar:horizontal {{
    background: {BG_PANEL};
    height: 8px;
    border-radius: 4px;
    margin: 0;
}}
QScrollBar::handle:horizontal {{
    background: {BORDER_LIGHT};
    border-radius: 4px;
    min-width: 30px;
}}
QScrollBar::handle:horizontal:hover {{
    background: {NEON_CYAN};
}}
QScrollBar::add-line:horizontal,
QScrollBar::sub-line:horizontal {{
    width: 0;
    background: none;
}}

/* ═══════════════════════════════════════════════════
   SPINBOX / DOUBLESPINBOX
═══════════════════════════════════════════════════ */
QSpinBox, QDoubleSpinBox {{
    background-color: {BG_WIDGET};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER_LIGHT};
    border-radius: 4px;
    padding: 4px 8px;
    selection-background-color: {NEON_CYAN};
    selection-color: {BG_DARK};
}}
QSpinBox:focus, QDoubleSpinBox:focus {{
    border-color: {NEON_CYAN};
}}
QSpinBox::up-button, QDoubleSpinBox::up-button,
QSpinBox::down-button, QDoubleSpinBox::down-button {{
    background: {BG_HOVER};
    border: none;
    width: 18px;
}}
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {{
    background: {NEON_CYAN};
}}

/* ═══════════════════════════════════════════════════
   COMBOBOX
═══════════════════════════════════════════════════ */
QComboBox {{
    background-color: {BG_WIDGET};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER_LIGHT};
    border-radius: 4px;
    padding: 4px 10px;
    min-width: 80px;
}}
QComboBox:hover {{
    border-color: {NEON_CYAN};
}}
QComboBox:focus {{
    border-color: {NEON_CYAN};
}}
QComboBox::drop-down {{
    border: none;
    padding-right: 6px;
    width: 20px;
}}
QComboBox QAbstractItemView {{
    background-color: {BG_PANEL};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER_LIGHT};
    selection-background-color: {NEON_CYAN};
    selection-color: {BG_DARK};
    outline: none;
}}

/* ═══════════════════════════════════════════════════
   ÁLLAPOTSÁV
═══════════════════════════════════════════════════ */
QStatusBar {{
    background-color: {BG_PANEL};
    color: {TEXT_SECONDARY};
    border-top: 1px solid {BORDER};
    font-size: 11px;
    padding: 2px 8px;
}}
QStatusBar::item {{
    border: none;
}}

/* ═══════════════════════════════════════════════════
   TOOLTIP
═══════════════════════════════════════════════════ */
QToolTip {{
    background-color: #111827;
    color: {NEON_CYAN};
    border: 1px solid {NEON_CYAN};
    border-radius: 5px;
    padding: 7px 12px;
    font-size: 12px;
    opacity: 220;
}}

/* ═══════════════════════════════════════════════════
   SPLITTER
═══════════════════════════════════════════════════ */
QSplitter::handle {{
    background-color: {BORDER};
}}
QSplitter::handle:horizontal {{
    width: 3px;
}}
QSplitter::handle:vertical {{
    height: 3px;
}}
QSplitter::handle:hover {{
    background-color: {NEON_CYAN};
}}

/* ═══════════════════════════════════════════════════
   PROGRESS BAR
═══════════════════════════════════════════════════ */
QProgressBar {{
    background-color: {BG_WIDGET};
    color: {BG_DARK};
    border: 1px solid {BORDER_LIGHT};
    border-radius: 4px;
    text-align: center;
    font-weight: bold;
    height: 18px;
}}
QProgressBar::chunk {{
    background-color: {NEON_CYAN};
    border-radius: 3px;
}}

/* ═══════════════════════════════════════════════════
   CHECKBOX / RADIOBUTTON
═══════════════════════════════════════════════════ */
QCheckBox {{
    color: {TEXT_PRIMARY};
    spacing: 8px;
}}
QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border: 1px solid {BORDER_LIGHT};
    border-radius: 3px;
    background: {BG_WIDGET};
}}
QCheckBox::indicator:checked {{
    background: {NEON_CYAN};
    border-color: {NEON_CYAN};
}}
QCheckBox::indicator:hover {{
    border-color: {NEON_CYAN};
}}

QRadioButton {{
    color: {TEXT_PRIMARY};
    spacing: 8px;
}}
QRadioButton::indicator {{
    width: 16px;
    height: 16px;
    border: 1px solid {BORDER_LIGHT};
    border-radius: 8px;
    background: {BG_WIDGET};
}}
QRadioButton::indicator:checked {{
    background: {NEON_CYAN};
    border-color: {NEON_CYAN};
}}

/* ═══════════════════════════════════════════════════
   GROUP BOX
═══════════════════════════════════════════════════ */
QGroupBox {{
    border: 1px solid {BORDER_LIGHT};
    border-radius: 6px;
    margin-top: 14px;
    padding-top: 10px;
    color: {TEXT_SECONDARY};
    font-size: 11px;
    letter-spacing: 1px;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 10px;
    padding: 0 6px;
    color: {NEON_CYAN};
    font-weight: bold;
}}

/* ═══════════════════════════════════════════════════
   TAB WIDGET
═══════════════════════════════════════════════════ */
QTabWidget::pane {{
    border: 1px solid {BORDER};
    background: {BG_PANEL};
    border-radius: 0 4px 4px 4px;
}}
QTabBar::tab {{
    background: {BG_WIDGET};
    color: {TEXT_SECONDARY};
    padding: 7px 18px;
    border: 1px solid {BORDER};
    border-bottom: none;
    margin-right: 2px;
    border-radius: 4px 4px 0 0;
}}
QTabBar::tab:selected {{
    background: {BG_PANEL};
    color: {NEON_CYAN};
    border-bottom: 2px solid {NEON_CYAN};
}}
QTabBar::tab:hover:!selected {{
    color: {TEXT_PRIMARY};
    background: {BG_HOVER};
}}

/* ═══════════════════════════════════════════════════
   LINE EDIT
═══════════════════════════════════════════════════ */
QLineEdit {{
    background-color: {BG_WIDGET};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER_LIGHT};
    border-radius: 4px;
    padding: 5px 10px;
    selection-background-color: {NEON_CYAN};
    selection-color: {BG_DARK};
}}
QLineEdit:focus {{
    border-color: {NEON_CYAN};
}}
"""


def get_step_indicator_style(step_index: int, current_step: int, total_steps: int) -> str:
    """Lépésjelző stílus - aktív/kész/várakozó állapotok."""
    if step_index < current_step:
        # Kész
        return f"""
            background-color: {NEON_GREEN};
            color: {BG_DARK};
            border-radius: 14px;
            font-weight: bold;
            font-size: 12px;
        """
    elif step_index == current_step:
        # Aktív
        return f"""
            background-color: {NEON_CYAN};
            color: {BG_DARK};
            border-radius: 14px;
            font-weight: bold;
            font-size: 12px;
        """
    else:
        # Várakozó
        return f"""
            background-color: {BG_WIDGET};
            color: {TEXT_DISABLED};
            border: 1px solid {BORDER_LIGHT};
            border-radius: 14px;
            font-size: 12px;
        """
