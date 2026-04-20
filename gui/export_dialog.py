"""
MorphStudio – ExportDialog
Részletes MP4 / WebM export beállítások és progress dialógus.
"""

from __future__ import annotations

import os
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QGridLayout,
    QLabel, QPushButton, QLineEdit, QComboBox,
    QSpinBox, QSlider, QProgressBar, QFrame,
    QFileDialog, QGroupBox, QRadioButton, QButtonGroup,
    QSizePolicy
)
from PySide6.QtCore import Qt, Signal, QThread, QObject
from PySide6.QtGui import QFont

from core.export_engine import ExportEngine, ExportSettings
from gui.styles import NEON_CYAN, NEON_GREEN, NEON_ORANGE, BG_PANEL, TEXT_SECONDARY


# ── Háttérszál a rendereléshez ────────────────────────────────

class _ExportWorker(QObject):
    progress  = Signal(int, int, str)   # current, total, phase
    finished  = Signal(bool, str)       # ok, message

    def __init__(self, engine: ExportEngine, settings: ExportSettings):
        super().__init__()
        self._engine   = engine
        self._settings = settings
        self._cancelled = False

    def run(self):
        def cb(cur, tot, phase):
            if self._cancelled:
                raise InterruptedError("Felhasználó megszakította")
            self.progress.emit(cur, tot, phase)

        ok, msg = self._engine.export(self._settings, progress_cb=cb)
        self.finished.emit(ok, msg)

    def cancel(self):
        self._cancelled = True


class _ExportThread(QThread):
    def __init__(self, worker: _ExportWorker):
        super().__init__()
        self._worker = worker

    def run(self):
        try:
            self._worker.run()
        except InterruptedError:
            self._worker.finished.emit(False, "Exportálás megszakítva.")
        except Exception as e:
            self._worker.finished.emit(False, f"Váratlan hiba: {e}")


# ── Fő dialógus ───────────────────────────────────────────────

class ExportDialog(QDialog):
    """Részletes MP4/WebM export dialógus haladásjelzővel."""

    STYLE = """
        QDialog { background: #0d1117; color: #ccd; }
        QGroupBox {
            color: #557788; font-size: 10px; font-weight: bold;
            border: 1px solid #1e2a38; border-radius: 5px;
            margin-top: 8px; padding-top: 4px;
        }
        QGroupBox::title { subcontrol-origin: margin; left: 8px; }
        QLabel { color: #aabbcc; font-size: 11px; }
        QLineEdit, QComboBox, QSpinBox {
            background: #131c27; border: 1px solid #2a3a50;
            border-radius: 3px; color: #ccd; padding: 3px 6px;
            font-size: 11px; min-height: 24px;
        }
        QLineEdit:focus, QComboBox:focus, QSpinBox:focus {
            border-color: #00aacc;
        }
        QComboBox::drop-down { border: none; width: 20px; }
        QRadioButton { color: #aabbcc; font-size: 11px; }
        QRadioButton::indicator { width: 14px; height: 14px; }
        QSlider::groove:horizontal {
            background: #1e2a38; border-radius: 3px; height: 6px;
        }
        QSlider::handle:horizontal {
            background: #00aacc; border-radius: 5px;
            width: 14px; height: 14px; margin: -4px 0;
        }
        QSlider::sub-page:horizontal { background: #00667f; border-radius: 3px; }
        QProgressBar {
            background: #131c27; border: 1px solid #2a3a50;
            border-radius: 4px; text-align: center;
            color: #fff; font-size: 11px; min-height: 22px;
        }
        QProgressBar::chunk { background: #00aacc; border-radius: 3px; }
        QPushButton {
            background: #1a2535; border: 1px solid #2a3a50;
            border-radius: 4px; color: #aabbcc; font-size: 11px;
            padding: 5px 16px; min-height: 28px;
        }
        QPushButton:hover { border-color: #00aacc; color: #fff; }
        QPushButton:disabled { color: #445; border-color: #1e2535; }
    """

    def __init__(self, warp_engine, src_shape: tuple, parent=None):
        super().__init__(parent)
        self._engine    = ExportEngine(warp_engine)
        self._src_shape = src_shape       # (H, W) – az eredeti kép mérete
        self._worker:  _ExportWorker | None = None
        self._thread:  _ExportThread | None = None

        self.setWindowTitle("MorphStudio – Videó exportálása")
        self.setMinimumWidth(520)
        self.setModal(True)
        self.setStyleSheet(self.STYLE)

        self._build_ui()
        self._update_info()

    # ── UI építés ─────────────────────────────────────────────

    def _build_ui(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(12)

        # ── Fejléc ───────────────────────────────────────────
        hdr = QLabel("🎬  Videó exportálása")
        hdr.setStyleSheet(
            f"color: {NEON_CYAN}; font-size: 14px; font-weight: bold;"
        )
        lay.addWidget(hdr)

        ffmpeg_ok = self._engine.ffmpeg_available()
        status_color = "#00cc66" if ffmpeg_ok else "#ff6633"
        status_text  = (
            f"✔ ffmpeg elérhető ({self._engine.ffmpeg_version()[:60]})"
            if ffmpeg_ok else
            "⚠ ffmpeg nem található – csak MP4 (OpenCV fallback) érhető el"
        )
        status_lbl = QLabel(status_text)
        status_lbl.setStyleSheet(
            f"color: {status_color}; font-size: 10px; "
            "background: #0a1520; border-radius: 3px; padding: 4px 8px;"
        )
        status_lbl.setWordWrap(True)
        lay.addWidget(status_lbl)

        # ── Kimeneti fájl ─────────────────────────────────────
        grp_file = QGroupBox("Kimeneti fájl")
        g1 = QHBoxLayout(grp_file)
        g1.setContentsMargins(8, 12, 8, 8)

        self.path_edit = QLineEdit()
        self.path_edit.setPlaceholderText("Fájl elérési útja…")
        self.path_edit.textChanged.connect(self._update_info)
        g1.addWidget(self.path_edit)

        btn_browse = QPushButton("📂 Tallózás…")
        btn_browse.setFixedWidth(110)
        btn_browse.clicked.connect(self._browse)
        g1.addWidget(btn_browse)

        lay.addWidget(grp_file)

        # ── Formátum és codec ─────────────────────────────────
        grp_fmt = QGroupBox("Formátum és codec")
        gf = QGridLayout(grp_fmt)
        gf.setContentsMargins(8, 12, 8, 8)
        gf.setSpacing(8)

        gf.addWidget(QLabel("Formátum / codec:"), 0, 0)
        self.codec_combo = QComboBox()
        self.codec_combo.addItems([
            "MP4 – H.264 (libx264)  ·  legjobb kompatibilitás",
            "MP4 – H.265 / HEVC (libx265)  ·  kisebb méret",
            "WebM – VP9 (libvpx-vp9)  ·  web-barát",
        ])
        self.codec_combo.setEnabled(ffmpeg_ok)
        self.codec_combo.currentIndexChanged.connect(self._on_codec_changed)
        gf.addWidget(self.codec_combo, 0, 1)

        gf.addWidget(QLabel("Felbontás:"), 1, 0)
        self.res_combo = QComboBox()
        self.res_combo.addItems([
            "Eredeti méret",
            "1280 × 720  (HD)",
            "1920 × 1080  (Full HD)",
            "3840 × 2160  (4K)",
            "Egyéni…",
        ])
        self.res_combo.currentIndexChanged.connect(self._on_res_changed)
        gf.addWidget(self.res_combo, 1, 1)

        # Egyéni felbontás sorok
        self.custom_w = QSpinBox()
        self.custom_w.setRange(64, 7680)
        self.custom_w.setValue(1280)
        self.custom_w.setSuffix(" px")
        self.custom_h = QSpinBox()
        self.custom_h.setRange(64, 4320)
        self.custom_h.setValue(720)
        self.custom_h.setSuffix(" px")
        custom_row = QHBoxLayout()
        custom_row.addWidget(QLabel("Szélesség:"))
        custom_row.addWidget(self.custom_w)
        custom_row.addSpacing(12)
        custom_row.addWidget(QLabel("Magasság:"))
        custom_row.addWidget(self.custom_h)
        custom_row.addStretch()
        gf.addLayout(custom_row, 2, 1)
        self.custom_w.hide()
        self.custom_h.hide()
        self.custom_w.valueChanged.connect(self._update_info)
        self.custom_h.valueChanged.connect(self._update_info)

        lay.addWidget(grp_fmt)

        # ── Animáció ─────────────────────────────────────────
        grp_anim = QGroupBox("Animáció")
        ga = QGridLayout(grp_anim)
        ga.setContentsMargins(8, 12, 8, 8)
        ga.setSpacing(8)

        ga.addWidget(QLabel("Irány:"), 0, 0)
        dir_row = QHBoxLayout()
        self.dir_forward  = QRadioButton("Előre  (Forrás → Cél)")
        self.dir_pingpong = QRadioButton("Ping-pong  (Forrás → Cél → Forrás)")
        self.dir_pingpong.setChecked(True)
        self._dir_grp = QButtonGroup(self)
        self._dir_grp.addButton(self.dir_forward,  0)
        self._dir_grp.addButton(self.dir_pingpong, 1)
        dir_row.addWidget(self.dir_forward)
        dir_row.addWidget(self.dir_pingpong)
        dir_row.addStretch()
        ga.addLayout(dir_row, 0, 1)
        self.dir_forward.toggled.connect(self._update_info)

        ga.addWidget(QLabel("Képkockák száma:"), 1, 0)
        self.frames_spin = QSpinBox()
        self.frames_spin.setRange(5, 500)
        self.frames_spin.setValue(60)
        self.frames_spin.setSuffix("  kocka")
        self.frames_spin.setToolTip(
            "Morph képkockák száma (0→1 irány)\n"
            "Ping-pong módban: kétszer annyi kocka (oda + vissza)"
        )
        self.frames_spin.valueChanged.connect(self._update_info)
        ga.addWidget(self.frames_spin, 1, 1)

        ga.addWidget(QLabel("FPS:"), 2, 0)
        self.fps_spin = QSpinBox()
        self.fps_spin.setRange(5, 60)
        self.fps_spin.setValue(24)
        self.fps_spin.setSuffix("  fps")
        self.fps_spin.valueChanged.connect(self._update_info)
        ga.addWidget(self.fps_spin, 2, 1)

        lay.addWidget(grp_anim)

        # ── Minőség ───────────────────────────────────────────
        grp_q = QGroupBox("Minőség  (CRF – kisebb érték = jobb minőség, nagyobb fájl)")
        gq = QHBoxLayout(grp_q)
        gq.setContentsMargins(8, 12, 8, 8)

        self.crf_lbl = QLabel("23")
        self.crf_lbl.setFixedWidth(28)
        self.crf_lbl.setStyleSheet(
            f"color: {NEON_CYAN}; font-weight: bold; font-size: 13px;"
        )
        self.crf_slider = QSlider(Qt.Horizontal)
        self.crf_slider.setRange(12, 40)
        self.crf_slider.setValue(23)
        self.crf_slider.setTickInterval(4)
        self.crf_slider.setTickPosition(QSlider.TicksBelow)
        self.crf_slider.valueChanged.connect(self._on_crf_changed)

        lbl_best = QLabel("Legjobb")
        lbl_best.setStyleSheet(f"color: {NEON_GREEN}; font-size: 10px;")
        lbl_small = QLabel("Legkisebb fájl")
        lbl_small.setStyleSheet(f"color: #888; font-size: 10px;")

        gq.addWidget(lbl_best)
        gq.addWidget(self.crf_slider, stretch=1)
        gq.addWidget(lbl_small)
        gq.addSpacing(12)
        gq.addWidget(QLabel("CRF:"))
        gq.addWidget(self.crf_lbl)

        lay.addWidget(grp_q)

        # ── Infó sáv ─────────────────────────────────────────
        self.info_lbl = QLabel()
        self.info_lbl.setStyleSheet(
            "background: #0a1520; border-radius: 4px; padding: 6px 10px;"
            f"color: {NEON_CYAN}; font-size: 11px;"
        )
        self.info_lbl.setWordWrap(True)
        lay.addWidget(self.info_lbl)

        # ── Progress ──────────────────────────────────────────
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("Várakozás…")
        self.progress_bar.hide()
        lay.addWidget(self.progress_bar)

        self.status_lbl = QLabel()
        self.status_lbl.setStyleSheet("font-size: 11px; color: #88aacc;")
        self.status_lbl.hide()
        lay.addWidget(self.status_lbl)

        # ── Gombok ───────────────────────────────────────────
        btn_row = QHBoxLayout()
        btn_row.addStretch()

        self.btn_cancel = QPushButton("Mégse")
        self.btn_cancel.clicked.connect(self._on_cancel)
        btn_row.addWidget(self.btn_cancel)

        self.btn_export = QPushButton("🎬  Exportálás indítása")
        self.btn_export.setStyleSheet(
            f"QPushButton {{ color: {NEON_CYAN}; border-color: #006688; font-weight: bold; }}"
            f"QPushButton:hover {{ border-color: {NEON_CYAN}; color: #fff; }}"
        )
        self.btn_export.clicked.connect(self._start_export)
        btn_row.addWidget(self.btn_export)

        lay.addLayout(btn_row)

    # ── Slot-ok ───────────────────────────────────────────────

    def _browse(self):
        codec_idx = self.codec_combo.currentIndex()
        if codec_idx == 2:
            filt = "WebM videó (*.webm)"
            ext  = ".webm"
        else:
            filt = "MP4 videó (*.mp4)"
            ext  = ".mp4"

        path, _ = QFileDialog.getSaveFileName(
            self, "Videó mentése", f"morph{ext}", filt
        )
        if path:
            if not path.lower().endswith(ext):
                path += ext
            self.path_edit.setText(path)

    def _on_codec_changed(self, idx: int):
        # CRF tartomány igazítása codec-hez
        if idx == 2:   # VP9
            self.crf_slider.setRange(15, 50)
            self.crf_slider.setValue(33)
        elif idx == 1:  # H.265
            self.crf_slider.setRange(12, 40)
            self.crf_slider.setValue(28)
        else:           # H.264
            self.crf_slider.setRange(12, 40)
            self.crf_slider.setValue(23)
        self._update_info()

    def _on_res_changed(self, idx: int):
        is_custom = (idx == 4)
        self.custom_w.setVisible(is_custom)
        self.custom_h.setVisible(is_custom)
        self._update_info()

    def _on_crf_changed(self, val: int):
        self.crf_lbl.setText(str(val))
        # Szín: CRF alapján (zöld=jó, sárga=közepes, piros=gyenge)
        if val <= 20:
            color = NEON_GREEN
        elif val <= 28:
            color = NEON_ORANGE
        else:
            color = "#ff5555"
        self.crf_lbl.setStyleSheet(
            f"color: {color}; font-weight: bold; font-size: 13px;"
        )
        self._update_info()

    def _update_info(self):
        s = self._build_settings()
        H, W = self._src_shape[:2]
        rw, rh = self._effective_res(s, W, H)

        total_f = s.total_frames
        dur     = s.duration_sec
        size_mb = ExportEngine.estimate_size_mb(s, rw, rh)

        direction_txt = "ping-pong" if s.direction == "pingpong" else "előre"
        codec_names   = {"h264": "H.264", "h265": "H.265", "vp9": "VP9"}

        self.info_lbl.setText(
            f"<b>Összefoglaló:</b>  "
            f"{rw}×{rh} px  ·  "
            f"{total_f} kocka  ·  "
            f"{dur:.1f} mp  ({s.fps} fps)  ·  "
            f"{direction_txt}  ·  "
            f"{codec_names.get(s.codec, s.codec)} CRF={s.crf}  ·  "
            f"~{size_mb:.1f} MB becsült méret"
        )

    def _effective_res(self, s: ExportSettings, W: int, H: int) -> tuple[int, int]:
        """Tényleges kimeneti felbontás."""
        res_map = {0: (W, H), 1: (1280, 720), 2: (1920, 1080), 3: (3840, 2160)}
        idx = self.res_combo.currentIndex()
        if idx == 4:
            return self.custom_w.value(), self.custom_h.value()
        return res_map.get(idx, (W, H))

    def _build_settings(self) -> ExportSettings:
        codec_keys = ["h264", "h265", "vp9"]
        codec_idx  = min(self.codec_combo.currentIndex(), 2)
        H, W = self._src_shape[:2]
        rw, rh = self._effective_res(ExportSettings(), W, H)

        return ExportSettings(
            output_path = self.path_edit.text().strip(),
            fps         = self.fps_spin.value(),
            n_frames    = self.frames_spin.value(),
            direction   = "pingpong" if self.dir_pingpong.isChecked() else "forward",
            codec       = codec_keys[codec_idx],
            crf         = self.crf_slider.value(),
            width       = rw if self.res_combo.currentIndex() != 0 else 0,
            height      = rh if self.res_combo.currentIndex() != 0 else 0,
        )

    # ── Export indítás ────────────────────────────────────────

    def _start_export(self):
        s = self._build_settings()

        import os
        if not s.output_path:
            self.status_lbl.setText("⚠ Adj meg egy kimeneti fájlnevet! (Használd a 📂 Tallózás gombot)")
            self.status_lbl.setStyleSheet("color: #ff6633; font-size: 11px;")
            self.status_lbl.show()
            return

        out_dir = os.path.dirname(s.output_path) or "."
        if not os.path.isdir(out_dir):
            self.status_lbl.setText(f"⚠ A mappa nem létezik: {out_dir}")
            self.status_lbl.setStyleSheet("color: #ff6633; font-size: 11px;")
            self.status_lbl.show()
            return

        # UI zárolása exportálás közben
        self.btn_export.setEnabled(False)
        self.btn_cancel.setText("⏹  Leállítás")
        self.progress_bar.show()
        self.status_lbl.show()
        self.status_lbl.setStyleSheet("color: #88aacc; font-size: 11px;")

        total = s.total_frames
        self.progress_bar.setMaximum(total)
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("Renderelés… %v / %m kocka")

        self._worker = _ExportWorker(self._engine, s)
        self._thread = _ExportThread(self._worker)

        self._worker.progress.connect(self._on_progress)
        self._worker.finished.connect(self._on_finished)
        self._thread.start()

    def _on_progress(self, cur: int, tot: int, phase: str):
        self.progress_bar.setMaximum(tot)
        self.progress_bar.setValue(cur)
        pct = int(cur / max(tot, 1) * 100)
        if phase == 'render':
            self.progress_bar.setFormat(f"Renderelés… {cur}/{tot}  ({pct}%)")
            self.status_lbl.setText(
                f"🖼  {cur}. kocka renderelése…  {pct}% kész"
            )
        elif phase == 'encode':
            self.progress_bar.setFormat(f"Kódolás… {cur}/{tot}  ({pct}%)")
            self.status_lbl.setText(
                f"🎞  {cur}. kocka kódolása (ffmpeg)…  {pct}% kész"
            )

    def _on_finished(self, ok: bool, msg: str):
        self._thread = None
        self._worker = None

        self.btn_export.setEnabled(True)
        self.btn_cancel.setText("Bezárás")

        if ok:
            self.progress_bar.setValue(self.progress_bar.maximum())
            self.progress_bar.setFormat("✔  Exportálás kész!")
            self.progress_bar.setStyleSheet(
                "QProgressBar::chunk { background: #00cc66; border-radius: 3px; }"
            )
            self.status_lbl.setStyleSheet("color: #00cc66; font-size: 11px;")
        else:
            self.progress_bar.setStyleSheet(
                "QProgressBar::chunk { background: #cc3300; border-radius: 3px; }"
            )
            self.progress_bar.setFormat("✕  Hiba!")
            self.status_lbl.setStyleSheet("color: #ff6633; font-size: 11px;")

        self.status_lbl.setText(msg)

    def _on_cancel(self):
        if self._worker and self._thread and self._thread.isRunning():
            self._worker.cancel()
            self.status_lbl.setText("⏹  Leállítás folyamatban…")
        else:
            self.reject()


# ════════════════════════════════════════════════════════════
#  GIF EXPORT DIALÓGUS
# ════════════════════════════════════════════════════════════

class _GifWorker(QObject):
    progress = Signal(int, int, str)
    finished = Signal(bool, str)

    def __init__(self, engine: ExportEngine, settings: ExportSettings):
        super().__init__()
        self._engine    = engine
        self._settings  = settings
        self._cancelled = False

    def run(self):
        def cb(cur, tot, phase):
            if self._cancelled:
                raise InterruptedError("Megszakítva")
            self.progress.emit(cur, tot, phase)
        ok, msg = self._engine.export_gif(self._settings, progress_cb=cb)
        self.finished.emit(ok, msg)

    def cancel(self):
        self._cancelled = True


class _GifThread(QThread):
    def __init__(self, worker: _GifWorker):
        super().__init__()
        self._worker = worker

    def run(self):
        try:
            self._worker.run()
        except InterruptedError:
            self._worker.finished.emit(False, "GIF exportálás megszakítva.")
        except Exception as e:
            self._worker.finished.emit(False, f"Váratlan hiba: {e}")


class GifExportDialog(QDialog):
    """Animált GIF export dialógus."""

    STYLE = ExportDialog.STYLE   # azonos dark stílus

    def __init__(self, warp_engine, src_shape: tuple, parent=None):
        super().__init__(parent)
        self._engine    = ExportEngine(warp_engine)
        self._src_shape = src_shape
        self._worker: _GifWorker | None = None
        self._thread: _GifThread | None = None

        self.setWindowTitle("MorphStudio – GIF exportálása")
        self.setMinimumWidth(460)
        self.setModal(True)
        self.setStyleSheet(self.STYLE)
        self._build_ui()
        self._update_info()

    def _build_ui(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(12)

        # ── Fejléc ───────────────────────────────────────────
        hdr = QLabel("🎞  Animált GIF exportálása")
        hdr.setStyleSheet(
            f"color: {NEON_CYAN}; font-size: 14px; font-weight: bold;"
        )
        lay.addWidget(hdr)

        try:
            from PIL import Image
            pillow_ok = True
            pillow_ver = Image.__version__
        except ImportError:
            pillow_ok = False
            pillow_ver = ""

        status_color = "#00cc66" if pillow_ok else "#ff6633"
        status_text  = (
            f"✔ Pillow {pillow_ver} elérhető – GIF generálás kész"
            if pillow_ok else
            "⚠ Pillow nem található!  Telepítés: pip install Pillow"
        )
        lbl_pil = QLabel(status_text)
        lbl_pil.setStyleSheet(
            f"color: {status_color}; font-size: 10px; "
            "background: #0a1520; border-radius: 3px; padding: 4px 8px;"
        )
        lay.addWidget(lbl_pil)

        # ── Kimeneti fájl ─────────────────────────────────────
        grp_f = QGroupBox("Kimeneti fájl")
        gf = QHBoxLayout(grp_f)
        gf.setContentsMargins(8, 12, 8, 8)
        self.path_edit = QLineEdit()
        self.path_edit.setPlaceholderText("morph.gif")
        gf.addWidget(self.path_edit)
        btn_browse = QPushButton("📂 Tallózás…")
        btn_browse.setFixedWidth(110)
        btn_browse.clicked.connect(self._browse)
        gf.addWidget(btn_browse)
        lay.addWidget(grp_f)

        # ── Animáció ─────────────────────────────────────────
        grp_a = QGroupBox("Animáció")
        ga = QGridLayout(grp_a)
        ga.setContentsMargins(8, 12, 8, 8)
        ga.setSpacing(8)

        ga.addWidget(QLabel("Irány:"), 0, 0)
        dir_row = QHBoxLayout()
        self.dir_forward  = QRadioButton("Előre  (Forrás → Cél)")
        self.dir_pingpong = QRadioButton("Ping-pong  (oda-vissza, folyamatos)")
        self.dir_pingpong.setChecked(True)
        self._dir_grp = QButtonGroup(self)
        self._dir_grp.addButton(self.dir_forward,  0)
        self._dir_grp.addButton(self.dir_pingpong, 1)
        dir_row.addWidget(self.dir_forward)
        dir_row.addWidget(self.dir_pingpong)
        dir_row.addStretch()
        ga.addLayout(dir_row, 0, 1)
        self.dir_forward.toggled.connect(self._update_info)

        ga.addWidget(QLabel("Képkockák (0→1):"), 1, 0)
        self.frames_spin = QSpinBox()
        self.frames_spin.setRange(5, 200)
        self.frames_spin.setValue(30)
        self.frames_spin.setSuffix("  kocka")
        self.frames_spin.valueChanged.connect(self._update_info)
        ga.addWidget(self.frames_spin, 1, 1)

        ga.addWidget(QLabel("Sebesség (FPS):"), 2, 0)
        self.fps_spin = QSpinBox()
        self.fps_spin.setRange(5, 50)
        self.fps_spin.setValue(15)
        self.fps_spin.setSuffix("  fps")
        self.fps_spin.setToolTip(
            "GIF-nél 15–20 fps ajánlott.\n"
            "Túl magas érték nagy fájlméretet eredményez."
        )
        self.fps_spin.valueChanged.connect(self._update_info)
        ga.addWidget(self.fps_spin, 2, 1)

        ga.addWidget(QLabel("Méretcsökkentés:"), 3, 0)
        self.scale_combo = QComboBox()
        self.scale_combo.addItems([
            "Teljes méret (lassabb, nagyobb fájl)",
            "75%  (ajánlott)",
            "50%  (gyors, kis fájl)",
            "25%  (miniatűr)",
        ])
        self.scale_combo.setCurrentIndex(1)
        self.scale_combo.currentIndexChanged.connect(self._update_info)
        ga.addWidget(self.scale_combo, 3, 1)

        lay.addWidget(grp_a)

        # ── Infó ─────────────────────────────────────────────
        self.info_lbl = QLabel()
        self.info_lbl.setStyleSheet(
            "background: #0a1520; border-radius: 4px; padding: 6px 10px;"
            f"color: {NEON_CYAN}; font-size: 11px;"
        )
        self.info_lbl.setWordWrap(True)
        lay.addWidget(self.info_lbl)

        # GIF figyelmeztetés
        warn = QLabel(
            "⚠ A GIF formátum csak 256 színt támogat.\n"
            "Fotórealisztikus képeknél az MP4 jobb minőséget ad."
        )
        warn.setStyleSheet("color: #887744; font-size: 10px;")
        warn.setWordWrap(True)
        lay.addWidget(warn)

        # ── Progress ──────────────────────────────────────────
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("Várakozás…")
        self.progress_bar.hide()
        lay.addWidget(self.progress_bar)

        self.status_lbl = QLabel()
        self.status_lbl.setStyleSheet("font-size: 11px; color: #88aacc;")
        self.status_lbl.setWordWrap(True)
        self.status_lbl.hide()
        lay.addWidget(self.status_lbl)

        # ── Gombok ───────────────────────────────────────────
        btn_row = QHBoxLayout()
        btn_row.addStretch()

        self.btn_cancel = QPushButton("Mégse")
        self.btn_cancel.clicked.connect(self._on_cancel)
        btn_row.addWidget(self.btn_cancel)

        self.btn_export = QPushButton("🎞  GIF generálása")
        self.btn_export.setStyleSheet(
            f"QPushButton {{ color: {NEON_CYAN}; border-color: #006688; font-weight: bold; }}"
            f"QPushButton:hover {{ border-color: {NEON_CYAN}; color: #fff; }}"
        )
        self.btn_export.setEnabled(pillow_ok)
        self.btn_export.clicked.connect(self._start_export)
        btn_row.addWidget(self.btn_export)

        lay.addLayout(btn_row)

    def _browse(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "GIF mentése", "morph.gif", "Animált GIF (*.gif)"
        )
        if path:
            if not path.lower().endswith(".gif"):
                path += ".gif"
            self.path_edit.setText(path)

    def _scale_factor(self) -> float:
        return [1.0, 0.75, 0.5, 0.25][self.scale_combo.currentIndex()]

    def _update_info(self):
        H, W = self._src_shape[:2]
        scale = self._scale_factor()
        rw = max(1, int(W * scale))
        rh = max(1, int(H * scale))
        n  = self.frames_spin.value()
        pingpong = self.dir_pingpong.isChecked()
        total_f  = n * 2 - 2 if pingpong else n
        dur      = total_f / max(self.fps_spin.value(), 1)
        size_mb  = ExportEngine.estimate_gif_size_mb(total_f, rw, rh)
        dir_txt  = "ping-pong" if pingpong else "előre"
        self.info_lbl.setText(
            f"<b>Összefoglaló:</b>  "
            f"{rw}×{rh} px  ·  "
            f"{total_f} kocka  ·  "
            f"{dur:.1f} mp  ({self.fps_spin.value()} fps)  ·  "
            f"{dir_txt}  ·  "
            f"~{size_mb:.1f} MB becsült méret"
        )

    def _build_settings(self) -> ExportSettings:
        H, W = self._src_shape[:2]
        scale = self._scale_factor()
        rw = max(1, int(W * scale))
        rh = max(1, int(H * scale))
        return ExportSettings(
            output_path = self.path_edit.text().strip(),
            fps         = self.fps_spin.value(),
            n_frames    = self.frames_spin.value(),
            direction   = "pingpong" if self.dir_pingpong.isChecked() else "forward",
            width       = rw if scale < 1.0 else 0,
            height      = rh if scale < 1.0 else 0,
        )

    def _start_export(self):
        s = self._build_settings()
        if not s.output_path:
            self.status_lbl.setText("⚠ Adj meg egy kimeneti fájlnevet!")
            self.status_lbl.setStyleSheet("color: #ff6633; font-size: 11px;")
            self.status_lbl.show()
            return

        self.btn_export.setEnabled(False)
        self.btn_cancel.setText("⏹  Leállítás")
        self.progress_bar.show()
        self.status_lbl.show()
        self.status_lbl.setStyleSheet("color: #88aacc; font-size: 11px;")

        total = s.total_frames
        self.progress_bar.setMaximum(total)
        self.progress_bar.setValue(0)
        self.progress_bar.setFormat("Renderelés… %v / %m kocka")

        self._worker = _GifWorker(self._engine, s)
        self._thread = _GifThread(self._worker)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished.connect(self._on_finished)
        self._thread.start()

    def _on_progress(self, cur: int, tot: int, phase: str):
        self.progress_bar.setMaximum(tot)
        self.progress_bar.setValue(cur)
        pct = int(cur / max(tot, 1) * 100)
        if phase == 'render':
            self.progress_bar.setFormat(f"Renderelés… {cur}/{tot}  ({pct}%)")
            self.status_lbl.setText(f"🖼  {cur}. kocka renderelése…  {pct}%")
        elif phase == 'done':
            self.progress_bar.setFormat("✔  Kész!")

    def _on_finished(self, ok: bool, msg: str):
        self._thread = None
        self._worker = None
        self.btn_export.setEnabled(True)
        self.btn_cancel.setText("Bezárás")
        if ok:
            self.progress_bar.setValue(self.progress_bar.maximum())
            self.progress_bar.setFormat("✔  GIF exportálva!")
            self.progress_bar.setStyleSheet(
                "QProgressBar::chunk { background: #00cc66; border-radius: 3px; }"
            )
            self.status_lbl.setStyleSheet("color: #00cc66; font-size: 11px;")
        else:
            self.progress_bar.setFormat("✕  Hiba!")
            self.progress_bar.setStyleSheet(
                "QProgressBar::chunk { background: #cc3300; border-radius: 3px; }"
            )
            self.status_lbl.setStyleSheet("color: #ff6633; font-size: 11px;")
        self.status_lbl.setText(msg)

    def _on_cancel(self):
        if self._worker and self._thread and self._thread.isRunning():
            self._worker.cancel()
            self.status_lbl.setText("⏹  Leállítás folyamatban…")
        else:
            self.reject()
