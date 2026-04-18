"""
Varázsló 2. lépés – Vágás és igazítás
A két képet azonos arányúra és felbontásra hozza.
"""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QFrame, QSlider, QSpinBox, QCheckBox,
    QProgressBar, QComboBox, QSizePolicy
)
from PySide6.QtCore import Qt, Signal, QThread, QObject
from PySide6.QtGui import QPixmap

from gui.styles import (
    NEON_CYAN, NEON_ORANGE, NEON_GREEN, NEON_YELLOW,
    BG_WIDGET, TEXT_SECONDARY, BORDER
)


class Step2Crop(QWidget):
    """
    2. lépés: Vágás, igazítás, felbontás egységesítése.
    Jelenleg: egyszerűsített nézet – teljes implementáció következő fázisban.
    """
    crop_done = Signal(str, str)   # (source_cropped_path, target_cropped_path)

    def __init__(self):
        super().__init__()
        self._source_path = ""
        self._target_path = ""
        self._build_ui()

    def set_images(self, source: str, target: str):
        self._source_path = source
        self._target_path = target
        self._load_previews()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 20, 32, 20)
        layout.setSpacing(16)

        # Leírás
        desc = QLabel(
            "A morfáláshoz a két képnek azonos arányúnak és felbontásúnak kell lennie.\n"
            "A program automatikusan javasol egy vágást – te módosíthatod."
        )
        desc.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 13px;")
        desc.setAlignment(Qt.AlignCenter)
        desc.setToolTip(
            "Miért kell vágás?\n\n"
            "Ha a két kép különböző méretű vagy arányú,\n"
            "a morph torzítja a képeket még a nyilak előtt.\n\n"
            "A vágás biztosítja, hogy pixelek 1:1-ben feleljenek meg."
        )
        layout.addWidget(desc)

        # Előnézet területek
        preview_layout = QHBoxLayout()
        preview_layout.setSpacing(20)

        self.src_preview = self._make_preview_frame("FORRÁS", NEON_CYAN)
        self.tgt_preview = self._make_preview_frame("CÉL", NEON_GREEN)

        preview_layout.addWidget(self.src_preview)
        preview_layout.addWidget(self.tgt_preview)
        layout.addLayout(preview_layout, stretch=1)

        # Beállítások
        settings = self._make_settings()
        layout.addWidget(settings)

        # Státusz
        self.status_lbl = QLabel("Töltsd be a képeket az 1. lépésben a vágáshoz.")
        self.status_lbl.setAlignment(Qt.AlignCenter)
        self.status_lbl.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12px;")
        self.status_lbl.setToolTip("A vágás aktuális állapota")
        layout.addWidget(self.status_lbl)

    def _make_preview_frame(self, title: str, color: str) -> QFrame:
        frame = QFrame()
        frame.setObjectName("panel")
        frame.setMinimumHeight(200)
        inner = QVBoxLayout(frame)
        inner.setContentsMargins(8, 8, 8, 8)

        lbl_title = QLabel(title)
        lbl_title.setStyleSheet(f"color: {color}; font-size: 11px; font-weight: bold; letter-spacing: 2px;")
        lbl_title.setAlignment(Qt.AlignCenter)
        inner.addWidget(lbl_title)

        img_lbl = QLabel("Nincs kép")
        img_lbl.setAlignment(Qt.AlignCenter)
        img_lbl.setStyleSheet(f"color: #444; font-size: 13px;")
        img_lbl.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        img_lbl.setToolTip(f"{'Forrás' if title == 'FORRÁS' else 'Cél'} kép előnézete vágás után")
        inner.addWidget(img_lbl, stretch=1)

        info_lbl = QLabel("—")
        info_lbl.setAlignment(Qt.AlignCenter)
        info_lbl.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 11px;")
        inner.addWidget(info_lbl)

        # Tároljuk el a referenciát
        if title == "FORRÁS":
            self.src_img_lbl  = img_lbl
            self.src_info_lbl = info_lbl
        else:
            self.tgt_img_lbl  = img_lbl
            self.tgt_info_lbl = info_lbl

        return frame

    def _make_settings(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("panel")
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(24)

        # Célméret
        lbl_size = QLabel("Célméret:")
        lbl_size.setStyleSheet(f"color: {TEXT_SECONDARY};")
        lbl_size.setToolTip(
            "Mindkét kép erre a felbontásra lesz hozva vágás után.\n\n"
            "Eredeti: a kisebb kép felbontása (nem upscale-el)\n"
            "HD: 1280×720\n"
            "FullHD: 1920×1080\n"
            "Egyedi: te adod meg"
        )

        self.size_combo = QComboBox()
        self.size_combo.addItems(["Eredeti (kisebb kép mérete)", "HD  1280×720", "FullHD  1920×1080", "Egyedi…"])
        self.size_combo.setToolTip(
            "Célméret kiválasztása\n\n"
            "Eredeti: nem upscale-el, a kisebb képet veszi alapul\n"
            "HD / FullHD: rögzített méret\n"
            "Egyedi: manuálisan megadható"
        )
        self.size_combo.currentIndexChanged.connect(self._on_size_changed)

        # Auto vágás checkbox
        self.auto_crop_cb = QCheckBox("Automatikus vágás (LightGlue alapú)")
        self.auto_crop_cb.setChecked(True)
        self.auto_crop_cb.setToolTip(
            "Ha bekapcsolt:\n"
            "A DISK+LightGlue algoritmus megtalálja a két képen\n"
            "az egyező területeket, és automatikusan javasol egy\n"
            "vágási régiót mindkét képre.\n\n"
            "Ha kikapcsolt:\n"
            "Manuálisan rajzolhatsz vágási téglalapot."
        )

        # Vágás gomb
        self.btn_crop = QPushButton("✂  Vágás alkalmazása")
        self.btn_crop.setObjectName("btn_wizard")
        self.btn_crop.setToolTip(
            "A vágást végrehajtja és elmenti az ideiglenes fájlokat.\n"
            "Az eredeti képek nem módosulnak."
        )
        self.btn_crop.clicked.connect(self._apply_crop)

        layout.addWidget(lbl_size)
        layout.addWidget(self.size_combo)
        layout.addSpacing(12)
        layout.addWidget(self.auto_crop_cb)
        layout.addStretch()
        layout.addWidget(self.btn_crop)

        return frame

    def _load_previews(self):
        """Betöltött képek előnézete."""
        import os

        if self._source_path:
            px = QPixmap(self._source_path)
            if not px.isNull():
                self.src_img_lbl.setPixmap(
                    px.scaled(self.src_img_lbl.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
                )
                self.src_info_lbl.setText(
                    f"{px.width()} × {px.height()} px  |  {os.path.basename(self._source_path)}"
                )

        if self._target_path:
            px = QPixmap(self._target_path)
            if not px.isNull():
                self.tgt_img_lbl.setPixmap(
                    px.scaled(self.tgt_img_lbl.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
                )
                self.tgt_info_lbl.setText(
                    f"{px.width()} × {px.height()} px  |  {os.path.basename(self._target_path)}"
                )

        self.status_lbl.setText("Képek betöltve. Kattints a 'Vágás alkalmazása' gombra, vagy lépj tovább vágás nélkül.")
        self.status_lbl.setStyleSheet(f"color: {NEON_GREEN}; font-size: 12px;")

    def _on_size_changed(self, index: int):
        # TODO: Egyedi méret esetén input mezők megjelenítése
        pass

    def _apply_crop(self):
        """
        Vágás végrehajtása.
        Jelenleg: az eredeti képútvonalakat adja vissza (vágás nélkül).
        Teljes implementáció: következő fejlesztési fázisban.
        """
        # TODO: valódi vágás OpenCV-vel
        self.crop_done.emit(self._source_path, self._target_path)
        self.status_lbl.setText("✔ Vágás kész – folytathatod a szerkesztőben.")
        self.status_lbl.setStyleSheet(f"color: {NEON_GREEN}; font-size: 12px;")
