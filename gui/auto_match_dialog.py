"""
MorphStudio - Auto-illesztés dialógus
Paraméter-beállítás + eredmény megjelenítés + PPM-be töltés.
"""

from __future__ import annotations
from threading import Thread

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QSlider, QSpinBox, QFrame,
    QProgressBar, QCheckBox, QSizePolicy
)
from PySide6.QtCore import Qt, Signal, QObject

from gui.styles import (
    MAIN_STYLE, NEON_CYAN, NEON_GREEN, NEON_ORANGE,
    NEON_PINK, TEXT_SECONDARY, BG_PANEL, BG_WIDGET, BORDER
)


class _Worker(QObject):
    """Háttérszál kommunikáció Qt szignálokkal."""
    finished = Signal(list, str)   # (pairs, method_name)
    error    = Signal(str)
    progress = Signal(str)


class AutoMatchDialog(QDialog):
    """
    Automatikus pontpárosítás dialógus.
    Eredmény: pairs_accepted szignál a (src_norm, tgt_norm) listával.
    """
    pairs_accepted = Signal(list)   # [(src_norm, tgt_norm), ...]

    def __init__(self, src_img, tgt_img, parent=None):
        super().__init__(parent)
        self._src_img  = src_img
        self._tgt_img  = tgt_img
        self._results: list = []
        self._worker = _Worker()
        self._worker.finished.connect(self._on_finished)
        self._worker.error.connect(self._on_error)
        self._worker.progress.connect(self._on_progress)

        self.setWindowTitle("Auto-illesztés")
        self.setModal(True)
        self.setMinimumWidth(440)
        self.setStyleSheet(MAIN_STYLE)
        self._build_ui()

    # ── UI ────────────────────────────────────────────────────

    def _build_ui(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(14)

        # Fejléc
        title = QLabel("🤖  Automatikus pontpárosítás")
        title.setStyleSheet(f"font-size: 16px; font-weight: bold; color: {NEON_CYAN};")
        lay.addWidget(title)

        desc = QLabel(
            "A program jellemzőket keres mindkét képen, majd\n"
            "párosítja az egyező területeket.\n\n"
            "Elérhető módszerek (prioritás sorrendben):\n"
            "  1. DISK + LightGlue  (ha telepítve van)\n"
            "  2. SIFT + BFMatcher\n"
            "  3. ORB  + BFMatcher"
        )
        desc.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12px;")
        lay.addWidget(desc)

        lay.addWidget(self._make_separator())

        # ── Beállítások ───────────────────────────────────────
        settings = QFrame()
        settings.setStyleSheet(f"background-color: {BG_WIDGET}; border-radius: 6px;")
        s_lay = QVBoxLayout(settings)
        s_lay.setContentsMargins(16, 12, 16, 12)
        s_lay.setSpacing(10)

        # Max párok
        row_max = QHBoxLayout()
        lbl_max = QLabel("Max. pontpárok száma:")
        lbl_max.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12px;")
        lbl_max.setToolTip(
            "Hány párt adjon vissza maximum.\n"
            "Túl sok pont lelassítja a warp számítást."
        )
        self.spin_max = QSpinBox()
        self.spin_max.setRange(5, 200)
        self.spin_max.setValue(50)
        self.spin_max.setFixedWidth(72)
        self.spin_max.setToolTip("Maximális visszaadott pontpárok")
        row_max.addWidget(lbl_max)
        row_max.addStretch()
        row_max.addWidget(self.spin_max)
        s_lay.addLayout(row_max)

        # Konfidencia küszöb
        row_conf = QHBoxLayout()
        lbl_conf = QLabel("Min. konfidencia:")
        lbl_conf.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12px;")
        lbl_conf.setToolTip(
            "Az egyeztetés megbízhatóságának minimuma.\n"
            "Magasabb → kevesebb, de pontosabb párosítás.\n"
            "Ajánlott: 0.30–0.60"
        )
        self.conf_slider = QSlider(Qt.Horizontal)
        self.conf_slider.setRange(10, 90)
        self.conf_slider.setValue(30)
        self.conf_slider.setFixedWidth(150)
        self.conf_slider.setToolTip("Minimális konfidencia: 0.10 – 0.90")
        self.conf_slider.valueChanged.connect(self._on_conf_changed)
        self.conf_val_lbl = QLabel("0.30")
        self.conf_val_lbl.setFixedWidth(36)
        self.conf_val_lbl.setStyleSheet(f"color: {NEON_CYAN}; font-size: 12px;")
        row_conf.addWidget(lbl_conf)
        row_conf.addStretch()
        row_conf.addWidget(self.conf_slider)
        row_conf.addWidget(self.conf_val_lbl)
        s_lay.addLayout(row_conf)

        # Lowe-arány
        row_ratio = QHBoxLayout()
        lbl_ratio = QLabel("Lowe-arány küszöb:")
        lbl_ratio.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12px;")
        lbl_ratio.setToolTip(
            "Lowe arány teszt – az egyezések szűrésére.\n"
            "Kisebb → szigorúbb szűrés, kevesebb, de pontosabb párosítás.\n"
            "Ajánlott: 0.70–0.80"
        )
        self.ratio_slider = QSlider(Qt.Horizontal)
        self.ratio_slider.setRange(50, 95)
        self.ratio_slider.setValue(75)
        self.ratio_slider.setFixedWidth(150)
        self.ratio_slider.setToolTip("Lowe-arány: 0.50 – 0.95")
        self.ratio_slider.valueChanged.connect(self._on_ratio_changed)
        self.ratio_val_lbl = QLabel("0.75")
        self.ratio_val_lbl.setFixedWidth(36)
        self.ratio_val_lbl.setStyleSheet(f"color: {NEON_CYAN}; font-size: 12px;")
        row_ratio.addWidget(lbl_ratio)
        row_ratio.addStretch()
        row_ratio.addWidget(self.ratio_slider)
        row_ratio.addWidget(self.ratio_val_lbl)
        s_lay.addLayout(row_ratio)

        # RANSAC szűrő
        self.ransac_cb = QCheckBox("RANSAC geometriai szűrő (ajánlott)")
        self.ransac_cb.setChecked(True)
        self.ransac_cb.setToolTip(
            "Homográfia RANSAC segítségével kiszűri a téves\n"
            "egyeztetéseket (outlier-eket)."
        )
        self.ransac_cb.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12px;")
        s_lay.addWidget(self.ransac_cb)

        lay.addWidget(settings)

        # ── Állapot ───────────────────────────────────────────
        self.status_lbl = QLabel("Kész az indításra.")
        self.status_lbl.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12px;")
        self.status_lbl.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.status_lbl)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)   # indeterminate
        self.progress_bar.setVisible(False)
        self.progress_bar.setFixedHeight(6)
        lay.addWidget(self.progress_bar)

        # ── Gombok ────────────────────────────────────────────
        btn_row = QHBoxLayout()
        btn_row.setSpacing(12)

        self.btn_cancel = QPushButton("Mégse")
        self.btn_cancel.setObjectName("btn_danger")
        self.btn_cancel.clicked.connect(self.reject)

        self.btn_run = QPushButton("▶  Egyeztetés indítása")
        self.btn_run.setObjectName("btn_primary")
        self.btn_run.setToolTip("Automatikus pontpárosítás futtatása")
        self.btn_run.clicked.connect(self._run)

        self.btn_accept = QPushButton("✔  Párok átvétele")
        self.btn_accept.setObjectName("btn_wizard")
        self.btn_accept.setToolTip(
            "Az egyeztetett pontpárokat hozzáadja a szerkesztőhöz."
        )
        self.btn_accept.setEnabled(False)
        self.btn_accept.clicked.connect(self._accept_results)

        btn_row.addWidget(self.btn_cancel)
        btn_row.addStretch()
        btn_row.addWidget(self.btn_run)
        btn_row.addWidget(self.btn_accept)
        lay.addLayout(btn_row)

    # ── Szignál kezelők ───────────────────────────────────────

    def _on_conf_changed(self, v: int):
        self.conf_val_lbl.setText(f"{v/100:.2f}")

    def _on_ratio_changed(self, v: int):
        self.ratio_val_lbl.setText(f"{v/100:.2f}")

    def _on_progress(self, msg: str):
        self.status_lbl.setText(msg)
        self.status_lbl.setStyleSheet(f"color: {NEON_CYAN}; font-size: 12px;")

    def _on_finished(self, pairs: list, method: str):
        self.progress_bar.setVisible(False)
        self.btn_run.setEnabled(True)
        self._results = pairs
        n = len(pairs)
        if n == 0:
            self.status_lbl.setText("⚠ Nem találtam egyezéseket. Próbálj más paraméterekkel.")
            self.status_lbl.setStyleSheet(f"color: {NEON_ORANGE}; font-size: 12px;")
            self.btn_accept.setEnabled(False)
        else:
            avg_conf = sum(c for _, _, c in pairs) / n
            self.status_lbl.setText(
                f"✔ {n} pár találva  |  módszer: {method}  |  "
                f"átl. konfidencia: {avg_conf:.2f}"
            )
            self.status_lbl.setStyleSheet(f"color: {NEON_GREEN}; font-size: 12px;")
            self.btn_accept.setEnabled(True)

    def _on_error(self, msg: str):
        self.progress_bar.setVisible(False)
        self.btn_run.setEnabled(True)
        self.status_lbl.setText(f"✕ Hiba: {msg}")
        self.status_lbl.setStyleSheet(f"color: {NEON_PINK}; font-size: 12px;")

    # ── Futtatás ──────────────────────────────────────────────

    def _run(self):
        self.btn_run.setEnabled(False)
        self.btn_accept.setEnabled(False)
        self.progress_bar.setVisible(True)
        self._on_progress("⏳ Jellemzők keresése és párosítása folyamatban…")

        ratio       = self.ratio_slider.value() / 100.0
        min_conf    = self.conf_slider.value() / 100.0
        max_pairs   = self.spin_max.value()
        use_ransac  = self.ransac_cb.isChecked()

        src = self._src_img
        tgt = self._tgt_img
        worker = self._worker

        def _thread():
            try:
                from core.auto_matcher import find_matches
                pairs, method = find_matches(
                    src, tgt,
                    ratio=ratio,
                    min_confidence=min_conf,
                    max_pairs=max_pairs,
                    prefer_lightglue=True,
                )
                # Ha nincs RANSAC kérés, a find_matches-ben már szűrtük;
                # itt csak jelzünk
                worker.finished.emit(pairs, method)
            except Exception as e:
                import traceback
                traceback.print_exc()
                worker.error.emit(str(e))

        Thread(target=_thread, daemon=True).start()

    def _accept_results(self):
        # Csak (src, tgt) párokat adunk vissza, confidence nélkül
        pairs_out = [(s, t) for s, t, _ in self._results]
        self.pairs_accepted.emit(pairs_out)
        self.accept()

    # ── Segéd ─────────────────────────────────────────────────

    @staticmethod
    def _make_separator() -> QFrame:
        f = QFrame()
        f.setFrameShape(QFrame.HLine)
        f.setStyleSheet(f"color: {BORDER}; margin: 2px 0;")
        return f
