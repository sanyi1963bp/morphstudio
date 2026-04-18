"""
MorphStudio - Képbetöltő Varázsló
Egyszerűsített, 1 lépéses folyamat:
  1. Forrás + cél kép kiválasztása
  → Szerkesztő megnyitása gombra megnyílik a főszerkesztő.

Az igazítás (horgánypontok) a főszerkesztőben végezhető, teljes
zoom-támogatással, az ⚓ eszköz + „Igazítás alkalmazása" gomb segítségével.
"""

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QWidget, QFrame, QSizePolicy
)
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont

from gui.styles import (
    MAIN_STYLE, NEON_CYAN, NEON_ORANGE, NEON_GREEN,
    BG_WIDGET, BORDER, TEXT_SECONDARY
)
from gui.wizard_steps.step1_load import Step1Load


class MorphWizard(QDialog):
    """
    Modális dialógus – képpár betöltése.
    Sikeres befejezés után images_ready szignált bocsát ki.
    """
    images_ready = Signal(str, str)   # (source_path, target_path)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("MorphStudio – Képek betöltése")
        self.setModal(True)
        self.setMinimumSize(720, 520)
        self.resize(820, 580)
        self.setStyleSheet(MAIN_STYLE)
        self.setObjectName("wizard_dialog")

        self.source_path = ""
        self.target_path = ""

        self._build_ui()

    # ─────────────────────────────────────────────────────────
    # UI FELÉPÍTÉS
    # ─────────────────────────────────────────────────────────
    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── Fejléc ──
        root.addWidget(self._make_header())

        # ── Képbetöltő lépés ──
        self.page_load = Step1Load()
        self.page_load.source_selected.connect(self._on_source_selected)
        self.page_load.target_selected.connect(self._on_target_selected)
        root.addWidget(self.page_load, stretch=1)

        # ── Lábléc (navigáció) ──
        root.addWidget(self._make_footer())

    def _make_header(self) -> QWidget:
        frame = QFrame()
        frame.setObjectName("wizard_header")
        frame.setFixedHeight(70)

        layout = QHBoxLayout(frame)
        layout.setContentsMargins(24, 0, 24, 0)

        icon_lbl = QLabel("✦")
        icon_lbl.setStyleSheet(f"color: {NEON_CYAN}; font-size: 26px;")
        icon_lbl.setToolTip("MorphStudio")

        title = QLabel("Képek betöltése")
        title.setObjectName("label_title")
        title.setStyleSheet(f"font-size: 20px; font-weight: bold; color: {NEON_CYAN};")
        title.setToolTip(
            "Töltsd be a forrás és cél képet.\n\n"
            "Ezután a szerkesztőben:\n"
            "  ⚓ Horgánypont eszközzel rakj le pontpárokat,\n"
            "  majd kattints az 'Igazítás alkalmazása' gombra."
        )

        hint = QLabel("⚓ igazítás a szerkesztőben")
        hint.setStyleSheet(f"color: {NEON_ORANGE}; font-size: 11px; font-weight: bold;")
        hint.setToolTip(
            "Az igazítás (horgánypontok) a szerkesztő ablakban végezhető,\n"
            "teljes zoom-támogatással."
        )

        layout.addWidget(icon_lbl)
        layout.addSpacing(10)
        layout.addWidget(title)
        layout.addStretch()
        layout.addWidget(hint)
        return frame

    def _make_footer(self) -> QWidget:
        frame = QFrame()
        frame.setObjectName("wizard_footer")
        frame.setFixedHeight(64)

        layout = QHBoxLayout(frame)
        layout.setContentsMargins(24, 0, 24, 0)
        layout.setSpacing(12)

        self.btn_cancel = QPushButton("✕  Mégse")
        self.btn_cancel.setObjectName("btn_danger")
        self.btn_cancel.setToolTip("Varázsló bezárása")
        self.btn_cancel.clicked.connect(self.reject)

        self.btn_finish = QPushButton("✔  Szerkesztő megnyitása")
        self.btn_finish.setObjectName("btn_primary")
        self.btn_finish.setToolTip(
            "Megnyitja a főszerkesztőt a betöltött képekkel.\n\n"
            "Ezután az ⚓ Horgánypont eszközzel rakj le\n"
            "minimum 2 párt, majd kattints az\n"
            "'Igazítás alkalmazása' gombra."
        )
        self.btn_finish.clicked.connect(self._finish)
        self.btn_finish.setEnabled(False)

        layout.addWidget(self.btn_cancel)
        layout.addStretch()
        layout.addWidget(self.btn_finish)

        return frame

    # ─────────────────────────────────────────────────────────
    # SZIGNÁL KEZELŐK
    # ─────────────────────────────────────────────────────────
    def _on_source_selected(self, path: str):
        self.source_path = path
        self._update_finish_button()

    def _on_target_selected(self, path: str):
        self.target_path = path
        self._update_finish_button()

    def _update_finish_button(self):
        ready = bool(self.source_path and self.target_path)
        self.btn_finish.setEnabled(ready)
        if ready:
            self.btn_finish.setToolTip(
                "Megnyitja a főszerkesztőt.\n\n"
                "Ezután az ⚓ Horgánypont eszközzel rakj le\n"
                "minimum 2 párt, majd kattints az\n"
                "'Igazítás alkalmazása' gombra."
            )
        else:
            self.btn_finish.setToolTip("Előbb töltsd be mindkét képet!")

    def _finish(self):
        if self.source_path and self.target_path:
            self.images_ready.emit(self.source_path, self.target_path)
            self.accept()
