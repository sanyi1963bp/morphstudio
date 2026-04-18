"""
MorphStudio - Varázsló 2. lépés: Horgánypontos igazítás
A felhasználó manuálisan jelöl ki megfelelő pontpárokat a két képen,
majd a rendszer hasonlósági transzformációval igazítja őket.
"""

from __future__ import annotations
import os
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QFrame, QCheckBox, QSizePolicy,
    QScrollArea
)
from PySide6.QtCore import Qt, Signal, QPointF, QRectF, QTimer
from PySide6.QtGui import (
    QPainter, QPen, QBrush, QColor, QPixmap,
    QFont, QMouseEvent, QPaintEvent
)

from gui.styles import (
    NEON_CYAN, NEON_GREEN, NEON_ORANGE, NEON_PINK,
    TEXT_SECONDARY, BG_WIDGET, BG_DARK, BG_CANVAS, BORDER
)

ANCHOR_COLOR = "#ff3333"
ANCHOR_DONE  = "#ff8800"

# ── Mini canvas horgánypontokhoz ─────────────────────────────

class AnchorMiniCanvas(QWidget):
    """
    Egyszerű képmegjelenítő kattintható horgánypontokkal.
    Jobb klikk törli a legközelebbi pontot.
    """
    point_added   = Signal(float, float)   # normalizált (x, y)
    point_removed = Signal(int)            # index

    def __init__(self, label: str, color: str, parent=None):
        super().__init__(parent)
        self._label  = label
        self._color  = color
        self._pixmap: QPixmap | None = None
        self._points: list[tuple[float, float]] = []   # normalizált

        self.setMinimumSize(300, 220)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setStyleSheet(f"background-color: {BG_CANVAS}; border-radius: 6px;")
        self.setMouseTracking(True)
        self.setCursor(Qt.CrossCursor)

        self.setToolTip(
            f"{label}\n\n"
            "Bal klikk: horgánypont lerakása\n"
            "Jobb klikk: legközelebbi pont törlése\n\n"
            "Kattints az összetartozó pontokra mindkét képen!"
        )

    def load_image(self, path: str):
        px = QPixmap(path)
        if not px.isNull():
            self._pixmap = px
            self.update()

    def set_points(self, pts: list[tuple[float, float]]):
        self._points = pts
        self.update()

    def clear_points(self):
        self._points.clear()
        self.update()

    def paintEvent(self, _: QPaintEvent):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)

        p.fillRect(self.rect(), QColor(BG_CANVAS))

        if self._pixmap:
            r = self._img_rect()
            p.drawPixmap(r.toRect(), self._pixmap,
                         self._pixmap.rect())
            p.setPen(QPen(QColor("#222"), 1))
            p.drawRect(r)

        # Fejléc cím
        p.setPen(QColor(self._color))
        p.setFont(QFont("Segoe UI", 9, QFont.Bold))
        p.drawText(6, 16, self._label)

        # Pontok
        for i, (nx, ny) in enumerate(self._points):
            wp = self._n2w(nx, ny)
            self._draw_anchor(p, wp, i + 1)

        p.end()

    def _draw_anchor(self, p: QPainter, wp: QPointF, num: int):
        r = 8
        # Piros X jelzés
        color = QColor(ANCHOR_COLOR)
        p.setPen(QPen(color, 2.5))
        p.setBrush(QBrush(QColor(50, 0, 0, 180)))
        p.drawEllipse(wp, r, r)
        p.drawLine(QPointF(wp.x()-r+2, wp.y()-r+2),
                   QPointF(wp.x()+r-2, wp.y()+r-2))
        p.drawLine(QPointF(wp.x()+r-2, wp.y()-r+2),
                   QPointF(wp.x()-r+2, wp.y()+r-2))
        # Sorszám
        p.setPen(QColor(ANCHOR_COLOR))
        p.setFont(QFont("Segoe UI", 8, QFont.Bold))
        p.drawText(QPointF(wp.x() + r + 2, wp.y() + 4), str(num))

    def mousePressEvent(self, ev: QMouseEvent):
        pos = ev.position()
        if ev.button() == Qt.LeftButton:
            if self._pixmap is None:
                return
            nx, ny = self._w2n(pos)
            if 0 <= nx <= 1 and 0 <= ny <= 1:
                self._points.append((nx, ny))
                self.point_added.emit(nx, ny)
                self.update()
        elif ev.button() == Qt.RightButton:
            self._remove_nearest(pos)

    def _remove_nearest(self, pos: QPointF):
        if not self._points:
            return
        import math
        best_i, best_d = 0, float('inf')
        for i, (nx, ny) in enumerate(self._points):
            wp = self._n2w(nx, ny)
            d  = math.hypot(pos.x() - wp.x(), pos.y() - wp.y())
            if d < best_d:
                best_d, best_i = d, i
        if best_d < 20:
            self._points.pop(best_i)
            self.point_removed.emit(best_i)
            self.update()

    # Koordináta konverziók
    def _img_rect(self) -> QRectF:
        if self._pixmap is None:
            return QRectF(self.rect())
        W, H = self.width(), self.height()
        iw, ih = self._pixmap.width(), self._pixmap.height()
        s = min(W / iw, H / ih) * 0.96
        pw, ph = iw * s, ih * s
        return QRectF((W - pw) / 2, (H - ph) / 2, pw, ph)

    def _w2n(self, wp: QPointF) -> tuple[float, float]:
        r = self._img_rect()
        return ((wp.x() - r.x()) / r.width(),
                (wp.y() - r.y()) / r.height())

    def _n2w(self, nx: float, ny: float) -> QPointF:
        r = self._img_rect()
        return QPointF(r.x() + nx * r.width(),
                       r.y() + ny * r.height())


# ── Fő wizard lépés widget ───────────────────────────────────

class Step2Anchor(QWidget):
    """
    2. varázsló lépés: horgánypontok kijelölése + igazítás alkalmazása.
    """
    alignment_done = Signal(str, str)   # (src_aligned_path, tgt_aligned_path)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._src_path = ""
        self._tgt_path = ""
        self._src_pts: list[tuple] = []   # normalizált (x,y) forrás oldalon
        self._tgt_pts: list[tuple] = []   # normalizált (x,y) cél oldalon
        self._aligned_src = ""
        self._aligned_tgt = ""
        self._build_ui()

    def set_images(self, src: str, tgt: str):
        self._src_path = src
        self._tgt_path = tgt
        self._src_pts.clear()
        self._tgt_pts.clear()
        self.src_canvas.load_image(src)
        self.tgt_canvas.load_image(tgt)
        self.src_canvas.clear_points()
        self.tgt_canvas.clear_points()
        self._update_ui()

    # ── UI ────────────────────────────────────────────────────

    def _build_ui(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 16, 24, 16)
        lay.setSpacing(14)

        # Leírás
        desc = QLabel(
            "Jelöld ki az összetartozó horgánypontokat mindkét képen.\n"
            "A program ezek alapján forgatással és zoommal igazítja a képeket egymáshoz."
        )
        desc.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 13px;")
        desc.setAlignment(Qt.AlignCenter)
        desc.setToolTip(
            "Horgánypontok célja:\n\n"
            "Azonos objektumrészeket jelölj meg mindkét képen\n"
            "(pl. bal szem sarka, orr hegye, száj széle).\n\n"
            "Minimum 2 pont szükséges.\n"
            "3-5 pont adja a legjobb eredményt.\n\n"
            "FONTOS: csak forgatás + zoom engedélyezett –\n"
            "az arányok nem változnak!"
        )
        lay.addWidget(desc)

        # Canvasok
        canvases = QHBoxLayout()
        canvases.setSpacing(16)

        self.src_canvas = AnchorMiniCanvas("FORRÁS KÉP", NEON_CYAN)
        self.src_canvas.point_added.connect(self._on_src_point)
        self.src_canvas.point_removed.connect(self._on_src_removed)

        arrow = QLabel("⟷")
        arrow.setAlignment(Qt.AlignCenter)
        arrow.setFixedWidth(32)
        arrow.setStyleSheet(f"color: {NEON_ORANGE}; font-size: 22px;")
        arrow.setToolTip("Igazítás iránya (mindkét irányban működik)")

        self.tgt_canvas = AnchorMiniCanvas("CÉL KÉP", NEON_GREEN)
        self.tgt_canvas.point_added.connect(self._on_tgt_point)
        self.tgt_canvas.point_removed.connect(self._on_tgt_removed)

        canvases.addWidget(self.src_canvas)
        canvases.addWidget(arrow)
        canvases.addWidget(self.tgt_canvas)
        lay.addLayout(canvases, stretch=1)

        # Beállítások és gombok
        ctrl = self._build_controls()
        lay.addWidget(ctrl)

        # Állapot
        self.status_lbl = QLabel("Töltsd be a képeket az 1. lépésben, majd jelöld ki a horgánypontokat.")
        self.status_lbl.setAlignment(Qt.AlignCenter)
        self.status_lbl.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12px;")
        self.status_lbl.setToolTip("Az igazítás aktuális állapota")
        lay.addWidget(self.status_lbl)

    def _build_controls(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("panel")
        lay   = QHBoxLayout(frame)
        lay.setContentsMargins(16, 10, 16, 10)
        lay.setSpacing(16)

        # Pont számláló
        self.count_lbl = QLabel("Horgánypontok: 0 forrás / 0 cél")
        self.count_lbl.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12px;")
        self.count_lbl.setToolTip(
            "Az igazításhoz mindkét oldalon ugyanannyi pont szükséges.\n"
            "Minimum 2 pár – optimális: 3-5 pár."
        )

        # Pontok törlése
        btn_clear = QPushButton("✕ Pontok törlése")
        btn_clear.setObjectName("btn_danger")
        btn_clear.setToolTip("Minden horgánypontot töröl mindkét oldalon")
        btn_clear.clicked.connect(self._clear_all)

        # Skip checkbox
        self.skip_cb = QCheckBox("Igazítás kihagyása")
        self.skip_cb.setChecked(False)
        self.skip_cb.setToolTip(
            "Ha bekapcsolt: a képek igazítás nélkül haladnak tovább.\n"
            "Csak akkor használd, ha a képek már eleve jól igazítottak."
        )
        self.skip_cb.toggled.connect(self._on_skip_toggled)

        # Igazítás gomb
        self.btn_align = QPushButton("⚙  Igazítás alkalmazása")
        self.btn_align.setObjectName("btn_primary")
        self.btn_align.setEnabled(False)
        self.btn_align.setToolTip(
            "Hasonlósági transzformáció kiszámítása és alkalmazása.\n\n"
            "Elvégzett műveletek:\n"
            "1. Legjobb forgatás + zoom + eltolás meghatározása\n"
            "2. Cél kép transzformálása\n"
            "3. Közös tartalom kivágása (axis-aligned)\n\n"
            "Az eredeti képek nem módosulnak."
        )
        self.btn_align.clicked.connect(self._apply_alignment)

        lay.addWidget(self.count_lbl)
        lay.addStretch()
        lay.addWidget(btn_clear)
        lay.addWidget(self.skip_cb)
        lay.addWidget(self.btn_align)
        return frame

    # ── Szignál kezelők ───────────────────────────────────────

    def _on_src_point(self, nx: float, ny: float):
        self._src_pts.append((nx, ny))
        self._update_ui()

    def _on_tgt_point(self, nx: float, ny: float):
        self._tgt_pts.append((nx, ny))
        self._update_ui()

    def _on_src_removed(self, idx: int):
        if 0 <= idx < len(self._src_pts):
            self._src_pts.pop(idx)
        self.src_canvas.set_points(self._src_pts)
        self._update_ui()

    def _on_tgt_removed(self, idx: int):
        if 0 <= idx < len(self._tgt_pts):
            self._tgt_pts.pop(idx)
        self.tgt_canvas.set_points(self._tgt_pts)
        self._update_ui()

    def _clear_all(self):
        self._src_pts.clear()
        self._tgt_pts.clear()
        self.src_canvas.clear_points()
        self.tgt_canvas.clear_points()
        self._update_ui()

    def _on_skip_toggled(self, skip: bool):
        if skip:
            # Skip: nincs igazítás, továbbít az eredeti képekkel
            self.btn_align.setEnabled(False)
            self.alignment_done.emit(self._src_path, self._tgt_path)
            self._set_status("⚠ Igazítás kihagyva – folytathatod a szerkesztővel.",
                             NEON_ORANGE)
        else:
            self._update_ui()

    # ── Igazítás logika ───────────────────────────────────────

    def _apply_alignment(self):
        if not self._src_path or not self._tgt_path:
            return

        ns = len(self._src_pts)
        nt = len(self._tgt_pts)

        if ns != nt or ns < 2:
            self._set_status(
                f"⚠ Mindkét oldalon ugyanannyi pont kell (min. 2)! "
                f"Forrás: {ns}, Cél: {nt}", NEON_ORANGE)
            return

        self._set_status("⏳ Igazítás számítás folyamatban…", NEON_CYAN)

        QTimer.singleShot(50, self._do_align)  # UI frissítés után indul

    def _do_align(self):
        try:
            import cv2
            import numpy as np
            from core.alignment import SimilarityAligner
            from core.image_processor import ImageProcessor

            src_img = ImageProcessor.load(self._src_path)
            tgt_img = ImageProcessor.load(self._tgt_path)

            sh, sw = src_img.shape[:2]
            th, tw = tgt_img.shape[:2]

            # Normalizált → pixel koordináták
            src_px = [(nx * sw, ny * sh) for nx, ny in self._src_pts]
            tgt_px = [(nx * tw, ny * th) for nx, ny in self._tgt_pts]

            aligner = SimilarityAligner()
            if not aligner.compute(src_px, tgt_px):
                self._set_status("✕ Nem sikerült transzformációt számítani. "
                                  "Próbálj több vagy jobb pontokat!", NEON_PINK)
                return

            src_c, tgt_c, info = aligner.align(src_img, tgt_img)

            # Ideiglenes fájlok mentése
            import tempfile
            tmp_dir = tempfile.gettempdir()
            src_out = os.path.join(tmp_dir, "morphstudio_src_aligned.png")
            tgt_out = os.path.join(tmp_dir, "morphstudio_tgt_aligned.png")

            ImageProcessor.save(src_c, src_out)
            ImageProcessor.save(tgt_c, tgt_out)

            self._aligned_src = src_out
            self._aligned_tgt = tgt_out

            # Eredmény info
            angle = info.get('angle_deg', 0)
            scale = info.get('scale', 1)
            crop  = info.get('output_size', ('?', '?'))
            msg   = (f"✔ Igazítás kész!  "
                     f"Forgatás: {angle:.1f}°  |  Zoom: {scale:.3f}×  |  "
                     f"Végső méret: {crop[0]}×{crop[1]} px")
            self._set_status(msg, NEON_GREEN)

            # Canvas frissítése az igazított képpel
            self.src_canvas.load_image(src_out)
            self.tgt_canvas.load_image(tgt_out)

            self.alignment_done.emit(src_out, tgt_out)

        except Exception as e:
            self._set_status(f"✕ Hiba: {e}", NEON_PINK)

    # ── UI frissítés ──────────────────────────────────────────

    def _update_ui(self):
        ns = len(self._src_pts)
        nt = len(self._tgt_pts)
        self.count_lbl.setText(
            f"Horgánypontok: {ns} forrás / {nt} cél"
        )
        ready = (ns >= 2 and nt >= 2 and ns == nt
                 and not self.skip_cb.isChecked())
        self.btn_align.setEnabled(ready)

        if ns != nt and ns > 0 and nt > 0:
            self._set_status(
                f"⚠ Mindkét oldalon azonos számú pont szükséges! ({ns} ≠ {nt})",
                NEON_ORANGE)
        elif ns < 2:
            self._set_status(
                "Jelöld ki az összetartozó pontokat mindkét képen "
                "(minimum 2 pár szükséges).",
                TEXT_SECONDARY)
        else:
            self._set_status(
                f"✓ {ns} pár pontpár kész – kattints az 'Igazítás alkalmazása' gombra!",
                NEON_CYAN)

    def _set_status(self, msg: str, color: str):
        self.status_lbl.setText(msg)
        self.status_lbl.setStyleSheet(f"color: {color}; font-size: 12px;")
