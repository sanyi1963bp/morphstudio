"""
Varázsló 1. lépés – Képek betöltése
Forrás és cél kép kiválasztása drag-and-drop vagy fájlböngészőn keresztül.
"""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QFrame, QFileDialog, QSizePolicy
)
from PySide6.QtCore import Qt, Signal, QMimeData
from PySide6.QtGui import QPixmap, QDragEnterEvent, QDropEvent, QFont

from gui.styles import (
    NEON_CYAN, NEON_ORANGE, NEON_GREEN, NEON_PINK,
    BG_WIDGET, BG_DARK, BORDER, TEXT_SECONDARY, BG_PANEL
)

SUPPORTED_FORMATS = "Képfájlok (*.jpg *.jpeg *.png *.bmp *.tiff *.tif *.webp)"


class ImageDropZone(QFrame):
    """
    Húzd-és-ejtsd képbetöltő widget.
    Fájlbetöltés egérkattintással vagy drag-and-drop-pal.
    """
    image_selected = Signal(str)  # fájlútvonal

    def __init__(self, label: str, color: str, tooltip: str):
        super().__init__()
        self.setObjectName("drop_zone")
        self.setAcceptDrops(True)
        self.setMinimumSize(320, 200)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._color = color
        self._path = ""

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignCenter)
        layout.setSpacing(12)

        # Ikon
        self.icon_lbl = QLabel("🖼")
        self.icon_lbl.setAlignment(Qt.AlignCenter)
        self.icon_lbl.setStyleSheet("font-size: 40px; background: transparent;")

        # Cím
        self.title_lbl = QLabel(label)
        self.title_lbl.setAlignment(Qt.AlignCenter)
        self.title_lbl.setStyleSheet(f"color: {color}; font-size: 15px; font-weight: bold; background: transparent;")

        # Utasítás
        self.hint_lbl = QLabel("Húzd ide a képet,\nvagy kattints a betöltéshez")
        self.hint_lbl.setAlignment(Qt.AlignCenter)
        self.hint_lbl.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12px; background: transparent;")

        # Betöltés gomb
        self.btn_load = QPushButton("📂  Fájl kiválasztása…")
        self.btn_load.setFixedWidth(200)
        self.btn_load.setToolTip(tooltip)
        self.btn_load.clicked.connect(self._open_dialog)

        # Fájlnév megjelenítő
        self.file_lbl = QLabel("")
        self.file_lbl.setAlignment(Qt.AlignCenter)
        self.file_lbl.setStyleSheet(f"color: {NEON_GREEN}; font-size: 11px; background: transparent;")
        self.file_lbl.setWordWrap(True)
        self.file_lbl.setToolTip("A betöltött kép fájlneve")

        layout.addWidget(self.icon_lbl)
        layout.addWidget(self.title_lbl)
        layout.addWidget(self.hint_lbl)
        layout.addWidget(self.btn_load, alignment=Qt.AlignCenter)
        layout.addWidget(self.file_lbl)

        # Egérkattintás a teljes területre
        self.mousePressEvent = lambda e: self._open_dialog()

        # Tooltip
        self.setToolTip(tooltip)

    def _open_dialog(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Kép megnyitása", "", SUPPORTED_FORMATS
        )
        if path:
            self._set_image(path)

    def _set_image(self, path: str):
        self._path = path
        # Előnézet ikonként
        px = QPixmap(path)
        if not px.isNull():
            self.icon_lbl.setPixmap(
                px.scaled(120, 90, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            )
            self.hint_lbl.setText("✔ Kép betöltve")
            self.hint_lbl.setStyleSheet(f"color: {NEON_GREEN}; font-size: 12px; background: transparent;")

        import os
        self.file_lbl.setText(os.path.basename(path))
        self.setStyleSheet(
            f"QFrame#drop_zone {{ background-color: #0a1f0a; border: 2px solid {NEON_GREEN}; border-radius: 10px; }}"
        )
        self.image_selected.emit(path)

    # Drag-and-drop support
    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self.setStyleSheet(
                f"QFrame#drop_zone {{ background-color: #0a1a20; border: 2px solid {self._color}; border-radius: 10px; }}"
            )

    def dragLeaveEvent(self, event):
        if not self._path:
            self.setStyleSheet("")  # visszaáll az objectName stílusra

    def dropEvent(self, event: QDropEvent):
        urls = event.mimeData().urls()
        if urls:
            path = urls[0].toLocalFile()
            self._set_image(path)


class Step1Load(QWidget):
    """1. lépés UI – két ImageDropZone egymás mellett."""
    source_selected = Signal(str)
    target_selected = Signal(str)

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 24, 32, 24)
        layout.setSpacing(20)

        # ── Segítség panel ────────────────────────────────────
        help_box = QFrame()
        help_box.setStyleSheet(
            f"QFrame {{ background-color: #0c1520; border-left: 3px solid {NEON_CYAN};"
            f" border-radius: 4px; }}"
        )
        hb_lay = QHBoxLayout(help_box)
        hb_lay.setContentsMargins(14, 10, 14, 10)
        help_lbl = QLabel(
            f"<b style='color:{NEON_CYAN}'>ℹ  Első lépés: képek betöltése</b><br>"
            "<span style='color:#8899aa'>"
            "A <b>forrás kép</b> az animáció kiindulópontja, a <b>cél kép</b> az animáció végpontja – "
            "a MorphStudio a kettő között generál sima átmenetet. "
            "Húzd a képeket a megfelelő mezőre, vagy kattints a  📂 Fájl kiválasztása  gombra. "
            "A két kép lehetőleg hasonló képarányú legyen (pl. mindkettő álló vagy mindkettő fekvő). "
            "Betöltés után: <b>⚓ Horgánypontok → ⚙ Igazítás → ● Morfépontok → 💾 Export.</b>"
            "</span>"
        )
        help_lbl.setWordWrap(True)
        help_lbl.setTextFormat(Qt.RichText)
        help_lbl.setStyleSheet("background: transparent; font-size: 11px; border: none;")
        help_lbl.setToolTip(
            "Forrás kép: az animáció kezdőképe\n"
            "Cél kép: az animáció végképe\n\n"
            "A program a kettő között sima átmenetet generál\n"
            "a te pontjaid / görbéid alapján."
        )
        hb_lay.addWidget(help_lbl)
        layout.addWidget(help_box)

        # Két drop zone egymás mellett
        zones_layout = QHBoxLayout()
        zones_layout.setSpacing(24)

        self.source_zone = ImageDropZone(
            label="FORRÁS KÉP",
            color=NEON_CYAN,
            tooltip=(
                "Forrás kép – az animáció kezdőképe\n\n"
                "Húzd ide a fájlt, vagy kattints a böngészéshez.\n"
                "Támogatott formátumok: JPG, PNG, BMP, TIFF, WEBP\n\n"
                "Javasolt: a két kép lehetőleg hasonló méretű legyen."
            )
        )
        self.source_zone.image_selected.connect(self.source_selected)

        self.target_zone = ImageDropZone(
            label="CÉL KÉP",
            color=NEON_GREEN,
            tooltip=(
                "Cél kép – az animáció végképe\n\n"
                "Húzd ide a fájlt, vagy kattints a böngészéshez.\n"
                "Támogatott formátumok: JPG, PNG, BMP, TIFF, WEBP\n\n"
                "A morfálás a forrás képből ebbe a képbe fog átmenni."
            )
        )
        self.target_zone.image_selected.connect(self.target_selected)

        zones_layout.addWidget(self.source_zone)

        # Nyíl a kettő között
        arrow_lbl = QLabel("→")
        arrow_lbl.setAlignment(Qt.AlignCenter)
        arrow_lbl.setFixedWidth(40)
        arrow_lbl.setStyleSheet(f"color: {NEON_ORANGE}; font-size: 28px;")
        arrow_lbl.setToolTip("A morfálás iránya: forrásból a cél felé")
        zones_layout.addWidget(arrow_lbl)

        zones_layout.addWidget(self.target_zone)
        layout.addLayout(zones_layout, stretch=1)

        # Formátum info
        info = QLabel("Támogatott formátumok: JPG · PNG · BMP · TIFF · WEBP  |  Méret: 300px – 4K")
        info.setAlignment(Qt.AlignCenter)
        info.setStyleSheet(f"color: #444; font-size: 11px;")
        info.setToolTip(
            "A program bármilyen méretű képet kezel.\n"
            "Kis képek (300px): gyors szerkesztés\n"
            "Nagy képek (4K): full-res export, de lassabb előnézet\n\n"
            "A vágás lépésben a képek azonos méretre lesznek hozva."
        )
        layout.addWidget(info)
