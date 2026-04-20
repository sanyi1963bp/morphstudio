"""
MorphStudio - Auto-illesztés dialógus
Paraméter-beállítás + módszer választás + eredmény megjelenítés + PPM-be töltés.
"""

from __future__ import annotations
from threading import Thread

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QSlider, QSpinBox, QFrame,
    QProgressBar, QCheckBox, QSizePolicy, QButtonGroup,
    QRadioButton, QGroupBox, QWidget
)
from PySide6.QtCore import Qt, Signal, QObject

from gui.styles import (
    MAIN_STYLE, NEON_CYAN, NEON_GREEN, NEON_ORANGE,
    NEON_PINK, TEXT_SECONDARY, BG_PANEL, BG_WIDGET, BORDER
)


# Módszerek leírása (tooltip szöveg)
_METHOD_TIPS = {
    "LoFTR":         "Transformer-alapú sűrű illesztés.\nNagy pontosság, lassabb.\nKell: pip install kornia torch",
    "DISK+LightGlue":"DISK jellemzők + LightGlue matcher.\nKiváló minőség, GPU-val gyors.\nKell: pip install lightglue torch",
    "SIFT":          "Klasszikus SIFT + BFMatcher + Lowe-teszt.\nMegbízható, közepes sebesség.\nKell: opencv-contrib-python",
    "ORB":           "ORB + BFMatcher. Mindig elérhető.\nGyors, de kevésbé precíz.",
}


class _Worker(QObject):
    """Háttérszál kommunikáció Qt szignálokkal."""
    finished     = Signal(list, str)   # (pairs, method_name)
    error        = Signal(str)
    progress     = Signal(str)
    method_done  = Signal(str, int)    # (method_name, n_found) – kombinált módban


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
        self._worker.method_done.connect(self._on_method_done)

        self.setWindowTitle("Auto-illesztés")
        self.setModal(True)
        self.setMinimumWidth(480)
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

        # ── Kontextuális segítség panel ───────────────────────
        lay.addWidget(self._make_help_box())
        lay.addWidget(self._make_separator())

        # ── Módszer választó ──────────────────────────────────
        method_box = QGroupBox("Módszer kiválasztása")
        method_box.setStyleSheet(
            f"QGroupBox {{ color: {TEXT_SECONDARY}; font-size: 12px; border: 1px solid {BORDER};"
            f" border-radius: 6px; margin-top: 6px; padding-top: 6px; }}"
            f"QGroupBox::title {{ subcontrol-origin: margin; left: 10px; }}"
        )
        mb_lay = QVBoxLayout(method_box)
        mb_lay.setSpacing(8)
        mb_lay.setContentsMargins(12, 10, 12, 10)

        # Módok: Egyszeres / Kombinált
        mode_row = QHBoxLayout()
        self.rb_single   = QRadioButton("Egy módszer")
        self.rb_combined = QRadioButton("Kombinált  (több egyszerre)")
        self.rb_single.setChecked(True)
        for rb in (self.rb_single, self.rb_combined):
            rb.setStyleSheet(f"color: {NEON_CYAN}; font-size: 12px;")
            mode_row.addWidget(rb)
        mode_row.addStretch()
        mb_lay.addLayout(mode_row)

        # Elérhető módszerek
        from core.auto_matcher import available_methods, ALL_MATCHERS
        all_names  = [cls.NAME for cls in ALL_MATCHERS]
        avail_set  = set(available_methods())

        self._method_cbs: dict[str, QCheckBox] = {}   # name → checkbox

        for name in all_names:
            avail = name in avail_set
            cb = QCheckBox(name)
            tip = _METHOD_TIPS.get(name, "")
            if not avail:
                tip = "⚠ Nincs telepítve.\n" + tip
            cb.setToolTip(tip)
            cb.setEnabled(avail)
            cb.setChecked(avail)   # alapból minden elérhető be van jelölve
            cb.setStyleSheet(
                f"color: {'#ffffff' if avail else '#666666'}; font-size: 12px;"
            )
            mb_lay.addWidget(cb)
            self._method_cbs[name] = cb

        # Egyszeres módban: rádiógombok helyett az első elérhető lesz aktív
        # → a checkboxokat kizáró módra kapcsoljuk single esetén
        self.rb_single.toggled.connect(self._on_mode_changed)
        self.rb_combined.toggled.connect(self._on_mode_changed)

        lay.addWidget(method_box)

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
        lbl_max.setToolTip("Hány párt adjon vissza maximum.\nTúl sok pont lelassítja a warp számítást.")
        self.spin_max = QSpinBox()
        self.spin_max.setRange(5, 200)
        self.spin_max.setValue(60)
        self.spin_max.setFixedWidth(72)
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
            "Ajánlott: 0.25–0.50"
        )
        self.conf_slider = QSlider(Qt.Horizontal)
        self.conf_slider.setRange(10, 90)
        self.conf_slider.setValue(25)
        self.conf_slider.setFixedWidth(150)
        self.conf_slider.valueChanged.connect(self._on_conf_changed)
        self.conf_val_lbl = QLabel("0.25")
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
        self.ratio_slider.valueChanged.connect(self._on_ratio_changed)
        self.ratio_val_lbl = QLabel("0.75")
        self.ratio_val_lbl.setFixedWidth(36)
        self.ratio_val_lbl.setStyleSheet(f"color: {NEON_CYAN}; font-size: 12px;")
        row_ratio.addWidget(lbl_ratio)
        row_ratio.addStretch()
        row_ratio.addWidget(self.ratio_slider)
        row_ratio.addWidget(self.ratio_val_lbl)
        s_lay.addLayout(row_ratio)

        lay.addWidget(settings)

        # ── Állapot ───────────────────────────────────────────
        self.status_lbl = QLabel("Kész az indításra.")
        self.status_lbl.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12px;")
        self.status_lbl.setAlignment(Qt.AlignCenter)
        self.status_lbl.setWordWrap(True)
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
        self.btn_run.clicked.connect(self._run)

        self.btn_accept = QPushButton("✔  Párok átvétele")
        self.btn_accept.setObjectName("btn_wizard")
        self.btn_accept.setEnabled(False)
        self.btn_accept.clicked.connect(self._accept_results)

        btn_row.addWidget(self.btn_cancel)
        btn_row.addStretch()
        btn_row.addWidget(self.btn_run)
        btn_row.addWidget(self.btn_accept)
        lay.addLayout(btn_row)

        # Kezdeti állapot beállítása
        self._on_mode_changed()

    # ── Mód kezelés ──────────────────────────────────────────

    def _on_mode_changed(self):
        """Egyszeres módban csak egy checkbox legyen aktív egyszerre."""
        is_single = self.rb_single.isChecked()
        from core.auto_matcher import available_methods
        avail = available_methods()
        avail_set = set(avail)

        if is_single:
            # Az első elérhető legyen bejelölve, a többi ki
            first_checked = False
            for name, cb in self._method_cbs.items():
                if name in avail_set:
                    if not first_checked:
                        cb.setChecked(True)
                        first_checked = True
                    else:
                        cb.setChecked(False)
                    # Kapcsoljuk össze: ha bejelölik, a többit töröljük
                    cb.clicked.connect(lambda checked, n=name: self._single_select(n))
        else:
            # Kombinált módban: minden elérhető alapból be
            for name, cb in self._method_cbs.items():
                if name in avail_set:
                    cb.setChecked(True)
                # Leválasztjuk az egyszeres logikát (ha volt)
                import warnings
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", RuntimeWarning)
                    try:
                        cb.clicked.disconnect()
                    except (RuntimeError, TypeError):
                        pass

    def _single_select(self, selected_name: str):
        """Egyszeres módban csak a kiválasztott marad bejelölve."""
        from core.auto_matcher import available_methods
        avail_set = set(available_methods())
        for name, cb in self._method_cbs.items():
            if name in avail_set:
                cb.setChecked(name == selected_name)

    def _get_selected_methods(self) -> list[str]:
        """Visszaadja a bejelölt és elérhető módszerek neveit."""
        from core.auto_matcher import available_methods
        avail_set = set(available_methods())
        return [name for name, cb in self._method_cbs.items()
                if cb.isChecked() and name in avail_set]

    # ── Szignál kezelők ───────────────────────────────────────

    def _on_conf_changed(self, v: int):
        self.conf_val_lbl.setText(f"{v/100:.2f}")

    def _on_ratio_changed(self, v: int):
        self.ratio_val_lbl.setText(f"{v/100:.2f}")

    def _on_progress(self, msg: str):
        self.status_lbl.setText(msg)
        self.status_lbl.setStyleSheet(f"color: {NEON_CYAN}; font-size: 12px;")

    def _on_method_done(self, method_name: str, n_found: int):
        """Kombinált módban minden egyes módszer befejezésekor frissít."""
        self.status_lbl.setText(
            f"⏳ {method_name} kész → {n_found} pár  |  folytatás…"
        )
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
                f"✔  {n} pár találva  |  {method}  |  "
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
        selected = self._get_selected_methods()
        if not selected:
            self._on_progress("⚠ Nincs kiválasztott módszer!")
            return

        self.btn_run.setEnabled(False)
        self.btn_accept.setEnabled(False)
        self.progress_bar.setVisible(True)

        is_combined = self.rb_combined.isChecked() and len(selected) > 1

        if is_combined:
            self._on_progress(f"⏳ Kombinált mód: {', '.join(selected)} …")
        else:
            self._on_progress(f"⏳ {selected[0]} futtatása …")

        ratio     = self.ratio_slider.value() / 100.0
        min_conf  = self.conf_slider.value() / 100.0
        max_pairs = self.spin_max.value()

        src    = self._src_img
        tgt    = self._tgt_img
        worker = self._worker

        def _thread():
            try:
                if is_combined:
                    from core.auto_matcher import find_matches_combined

                    def _progress_cb(method_name, n_found):
                        worker.method_done.emit(method_name, n_found)

                    pairs, method = find_matches_combined(
                        src, tgt,
                        methods=selected,
                        ratio=ratio,
                        min_confidence=min_conf,
                        max_pairs=max_pairs,
                        progress_cb=_progress_cb,
                    )
                else:
                    from core.auto_matcher import find_matches
                    pairs, method = find_matches(
                        src, tgt,
                        ratio=ratio,
                        min_confidence=min_conf,
                        max_pairs=max_pairs,
                        method=selected[0],
                    )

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
    def _make_help_box() -> QFrame:
        """Kontextuális súgódoboz – leírja, mit csinál a dialógus és mit kell tenni."""
        box = QFrame()
        box.setStyleSheet(
            f"QFrame {{ background-color: #0c1a10; border-left: 3px solid {NEON_GREEN};"
            f" border-radius: 4px; padding: 2px; }}"
        )
        blay = QHBoxLayout(box)
        blay.setContentsMargins(12, 10, 12, 10)
        blay.setSpacing(0)

        text = QLabel(
            "<b style='color:#00ff88'>Mit csinál ez a dialógus?</b><br>"
            "A program mesterséges intelligenciával automatikusan megkeresi az egyező pontokat "
            "a két képen, és pontpárokat generál. Ez meggyorsítja a munkát – nem kell minden pontot "
            "kézzel lerakni. <b>Kombinált módban</b> egyszerre több algoritmus fut, ami jobb lefedettséget ad.<br>"
            "<span style='color:#7aaa7a'>"
            "▶ Válaszd ki a módszert(eket), állítsd be a paramétereket, majd kattints az "
            "<b>▶ Egyeztetés indítása</b> gombra. Ha tetszik az eredmény, az "
            "<b>✔ Párok átvétele</b> gombbal adhatod a szerkesztőhöz."
            "</span>"
        )
        text.setWordWrap(True)
        text.setStyleSheet("font-size: 11px; background: transparent; border: none;")
        text.setTextFormat(Qt.RichText)
        blay.addWidget(text)
        return box

    @staticmethod
    def _make_separator() -> QFrame:
        f = QFrame()
        f.setFrameShape(QFrame.HLine)
        f.setStyleSheet(f"color: {BORDER}; margin: 2px 0;")
        return f
