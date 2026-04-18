"""
MorphStudio - Főablak (v3)
Fantamorph-ihlette 3 paneles elrendezés, pontpár-alapú szerkesztéssel.

Igazítás munkafolyamat (varázsló-mentes):
  1. 🧙 Varázsló → képek betöltése → szerkesztő megnyílik
  2. ⚓ Horgánypont eszköz → min. 2 pár lerakása zoomolva
  3. ⚙ Igazítás alkalmazása → hasonlósági transzformáció kiszámítása,
     képek frissítése, koordináták újraszámítása
"""

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout,
    QSplitter, QLabel, QToolBar, QStatusBar,
    QPushButton, QSlider, QSpinBox, QFrame,
    QMenuBar, QMenu, QCheckBox, QSizePolicy,
    QMessageBox
)
from PySide6.QtCore import Qt, QSize, QTimer
from PySide6.QtGui import QAction, QFont, QKeySequence

from gui.styles import MAIN_STYLE, NEON_CYAN, NEON_ORANGE, NEON_GREEN, TEXT_SECONDARY, BG_PANEL
from gui.canvas_widget import CanvasWidget
from gui.point_pair_manager import PointPairManager


class MainWindow(QMainWindow):

    def __init__(self):
        super().__init__()
        self.setWindowTitle("MorphStudio")
        self.setMinimumSize(1200, 720)
        self.resize(1600, 950)
        self.setStyleSheet(MAIN_STYLE)

        # Megosztott adatmodell
        self.ppm = PointPairManager()
        self.ppm.pairs_changed.connect(self._on_pairs_changed)

        # Képek útvonalai
        self._src_path = ""
        self._tgt_path = ""

        # Aktív csoport nyomon követése (polyline / görbe)
        self._src_group_id = -1
        self._tgt_group_id = -1

        self._build_menubar()
        self._build_toolbar()
        self._build_central()
        self._build_timeline()
        self._build_statusbar()

        QTimer.singleShot(200, self._launch_wizard)

    # ────────────────────────────────────────────────────────
    # MENÜSÁV
    # ────────────────────────────────────────────────────────

    def _build_menubar(self):
        mb = self.menuBar()

        m_file = mb.addMenu("&Fájl")
        self._act(m_file, "Új projekt",              "Ctrl+N",       self._new_project,
                  "Új üres projektet nyit meg")
        self._act(m_file, "Projekt megnyitása…",     "Ctrl+O",       self._open_project,
                  "Korábban mentett projektet tölt be (képek + pontpárok)")
        self._act(m_file, "Projekt mentése",          "Ctrl+S",       self._save_project,
                  "Az aktuális projektet menti")
        self._act(m_file, "Projekt mentése másként…","Ctrl+Shift+S", self._save_project_as,
                  "Projektet új fájlba ment")
        m_file.addSeparator()
        self._act(m_file, "Forrás kép betöltése…",   "",             self._load_source,
                  "A bal oldali (forrás) képet cseréli le")
        self._act(m_file, "Cél kép betöltése…",      "",             self._load_target,
                  "A jobb oldali (cél) képet cseréli le")
        m_file.addSeparator()
        self._act(m_file, "Kilépés",                  "Alt+F4",       self.close,
                  "Bezárja az alkalmazást")

        m_edit = mb.addMenu("&Szerkesztés")
        self._act(m_edit, "Visszavonás",              "Ctrl+Z",  self._undo,
                  "Utolsó művelet visszavonása")
        self._act(m_edit, "Újra",                     "Ctrl+Y",  self._redo,
                  "Visszavont művelet újra elvégzése")
        m_edit.addSeparator()
        self._act(m_edit, "Összes pont törlése",      "",        self.ppm.clear_all,
                  "Minden pontpárt töröl")
        self._act(m_edit, "Auto pontok törlése",      "",        lambda: self.ppm.clear_by_type('auto'),
                  "Csak a DISK+LightGlue által generált pontokat törli")
        self._act(m_edit, "Horgonypontok törlése",    "",        lambda: self.ppm.clear_by_type('anchor'),
                  "Csak a horgánypontokat törli")

        m_view = mb.addMenu("&Nézet")
        self._act(m_view, "Zoom +",    "Ctrl++", self._zoom_in,  "Nagyítás")
        self._act(m_view, "Zoom -",    "Ctrl+-", self._zoom_out, "Kicsinyítés")
        self._act(m_view, "Illesztés", "Ctrl+0", self._zoom_fit, "Képek az ablakhoz igazítva")
        m_view.addSeparator()
        self._act(m_view, "Előnézet frissítése", "F5", self._refresh_preview,
                  "Kényszerített morph újraszámítás")

        m_tools = mb.addMenu("&Eszközök")
        self._act(m_tools, "Varázsló indítása",           "Ctrl+W", self._launch_wizard,
                  "Képek betöltése varázsló")
        self._act(m_tools, "Igazítás alkalmazása",        "Ctrl+A", self._apply_alignment_from_anchors,
                  "Horgánypontok alapján hasonlósági transzformáció kiszámítása")
        self._act(m_tools, "Auto egyeztetés (LightGlue)", "Ctrl+L", self._auto_match,
                  "DISK+LightGlue automatikus pontpárosítás futtatása")

        m_export = mb.addMenu("Ex&port")
        self._act(m_export, "GIF exportálás…",   "", self._export_gif,
                  "Animált GIF fájl generálása")
        self._act(m_export, "MP4 exportálás…",   "", self._export_mp4,
                  "MP4 video exportálása")
        self._act(m_export, "Képkocka sorozat…", "", self._export_frames,
                  "Minden képkockát külön PNG-ként ment")

        m_help = mb.addMenu("&Súgó")
        self._act(m_help, "Gyorsbillentyűk", "F1", self._show_shortcuts,
                  "Billentyűparancsok listája")
        self._act(m_help, "Névjegy",          "",  self._show_about,
                  "Verzióinformációk")

    def _act(self, menu, text, shortcut, slot, tip=""):
        a = QAction(text, self)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
        if tip:
            a.setStatusTip(tip)
            a.setToolTip(tip)
        a.triggered.connect(slot)
        menu.addAction(a)
        return a

    # ────────────────────────────────────────────────────────
    # ESZKÖZSÁV
    # ────────────────────────────────────────────────────────

    def _build_toolbar(self):
        tb = QToolBar("Eszközök", self)
        tb.setMovable(False)
        tb.setIconSize(QSize(22, 22))
        self.addToolBar(tb)

        self._tool_btns: list[QPushButton] = []

        def sep():
            f = QFrame()
            f.setFrameShape(QFrame.VLine)
            f.setStyleSheet("color: #333; max-width: 1px; margin: 4px 6px;")
            tb.addWidget(f)

        def lbl(t):
            l = QLabel(t)
            l.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 10px; padding: 0 4px;")
            tb.addWidget(l)

        def tbtn(text, tip, slot, checkable=False):
            b = QPushButton(text)
            b.setFixedHeight(32)
            b.setCheckable(checkable)
            b.setToolTip(tip)
            if slot:
                b.clicked.connect(slot)
            tb.addWidget(b)
            return b

        # Varázsló
        tbtn("🧙 Varázsló",
             "Képek betöltése varázsló  [Ctrl+W]\n\n"
             "Forrás és cél kép kiválasztása.\n"
             "Ezután az ⚓ Horgánypont eszközzel igazítsd a képeket.",
             self._launch_wizard)
        sep()

        # Eszközök
        lbl("ESZKÖZ:")

        self.btn_select = tbtn(
            "↖ Kijelölés",
            "Kijelölés és mozgatás\n\n"
            "Bal klikk ponton: kijelöl\n"
            "Bal klikk + tartás 200ms: húzhatóvá válik (villogó keret)\n"
            "Bal klikk + húzás üres területen: téglalap kijelölés\n"
            "Jobb klikk ponton: törli a pontot és párját\n"
            "Delete: kijelölt pontok törlése",
            self._set_tool_select, checkable=True)
        self._tool_btns.append(self.btn_select)

        self.btn_anchor = tbtn(
            "⚓ Horgánypont",
            "Horgánypont lerakása  [képigazításhoz]\n\n"
            "Klikk a képen → piros ⊕ pont lerakódik\n"
            "Automatikusan párja is lerakódik a másik képen\n\n"
            "Munkafolyamat:\n"
            "  1. Rakj le min. 2 párt (3–5 optimális)\n"
            "  2. Kattints az '⚙ Igazítás alkalmazása' gombra\n\n"
            "Csak forgatás + zoom (aránytartó) engedélyezett!",
            self._set_tool_anchor, checkable=True)
        self._tool_btns.append(self.btn_anchor)

        # ── Igazítás gomb (horgánypontok után) ──
        self.btn_align = tbtn(
            "⚙ Igazítás alkalmazása",
            "Hasonlósági transzformáció kiszámítása és alkalmazása  [Ctrl+A]\n\n"
            "Feltétel: min. 2 horgánypont pár mindkét képen.\n\n"
            "Elvégzett műveletek:\n"
            "  1. Legjobb forgatás + zoom + eltolás meghatározása\n"
            "  2. Cél kép transzformálása\n"
            "  3. Közös tartalom kivágása (axis-aligned)\n"
            "  4. Összes pont koordinátájának újraszámítása\n\n"
            "Az eredeti képek nem módosulnak.",
            self._apply_alignment_from_anchors)
        self.btn_align.setStyleSheet(
            "QPushButton { color: #ffaa00; border: 1px solid #554400; }"
            "QPushButton:hover { color: #ffd000; border-color: #ffd000; }"
            "QPushButton:disabled { color: #443300; border-color: #332200; }"
        )
        sep()

        self.btn_point = tbtn(
            "● Pont",
            "Egyedi morfálási pont lerakása\n\n"
            "Klikk a képen → színes pont lerakódik\n"
            "Párja automatikusan megjelenik a másik képen\n"
            "(arányosan ha < 3 pár, TPS-alapú ha ≥ 3 pár)",
            self._set_tool_point, checkable=True)
        self._tool_btns.append(self.btn_point)

        self.btn_line = tbtn(
            "╱ Vonal",
            "Polyline (töröttvonal) rajzolása\n\n"
            "Klikk → pont lerak + pár a másik oldalon\n"
            "Újabb klikk → következő pont + összekötő vonal\n"
            "Dupla klikk → vonal lezárása\n\n"
            "Vonal szín: kék  |  Pontok szín: zöld",
            self._set_tool_line, checkable=True)
        self._tool_btns.append(self.btn_line)

        self.btn_curve = tbtn(
            "〜 Görbe",
            "Szabad kézi görbe rajzolása\n\n"
            "Klikk + húzás → görbe rajzolás\n"
            "Felengedés → görbe lezárva, automatikus mintavételezés\n"
            "A program a görbe hosszától függően oszt fel pontokra\n"
            "Minden pontnak párja keletkezik a másik képen\n\n"
            "Görbe szín: lila",
            self._set_tool_curve, checkable=True)
        self._tool_btns.append(self.btn_curve)

        # Alap eszköz
        self.btn_point.setChecked(True)
        sep()

        # Auto egyeztetés
        tbtn("🤖 Auto (LightGlue)",
             "DISK + LightGlue automatikus pontpárosítás\n\n"
             "A program automatikusan megtalálja az egyező\n"
             "területeket a két képen és pontpárokat generál.\n\n"
             "GPU ajánlott, CPU-n is fut (lassabb).",
             self._auto_match)
        sep()

        # Undo / Redo
        tbtn("↩ Vissza", "Utolsó művelet visszavonása  [Ctrl+Z]",
             self._undo)
        tbtn("↪ Újra",   "Visszavont művelet újra elvégzése  [Ctrl+Y]",
             self._redo)
        sep()

        # Zoom
        lbl("ZOOM:")
        tbtn("🔍+", "Nagyítás  [Ctrl++]",         self._zoom_in)
        tbtn("🔍-", "Kicsinyítés  [Ctrl+-]",       self._zoom_out)
        tbtn("⊡",   "Képek az ablakhoz igazítva  [Ctrl+0]", self._zoom_fit)
        sep()

        # Horgánypontok checkbox
        self.anchor_morph_cb = QCheckBox("Horgánypontok morfáláshoz is")
        self.anchor_morph_cb.setChecked(True)
        self.anchor_morph_cb.setToolTip(
            "Ha bekapcsolt: a horgánypontok az igazításon\n"
            "túl a morfálási számításba is beleszámítanak.\n\n"
            "Ha kikapcsolt: csak az igazítást vezérlik,\n"
            "a morfálást nem befolyásolják."
        )
        self.anchor_morph_cb.toggled.connect(self.ppm.set_anchor_morph)
        tb.addWidget(self.anchor_morph_cb)
        sep()

        # Export
        tbtn("💾 GIF", "Animált GIF exportálása", self._export_gif)
        tbtn("🎬 MP4", "MP4 video exportálása",   self._export_mp4)

    # ────────────────────────────────────────────────────────
    # KÖZPONTI TERÜLET
    # ────────────────────────────────────────────────────────

    def _build_central(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(8, 8, 8, 0)
        layout.setSpacing(0)

        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.setHandleWidth(4)

        # Forrás panel
        src_panel = self._make_image_panel("FORRÁS KÉP", NEON_CYAN, "source")
        self.splitter.addWidget(src_panel)

        # Előnézet panel
        prev_panel = self._make_preview_panel()
        self.splitter.addWidget(prev_panel)

        # Cél panel
        tgt_panel = self._make_image_panel("CÉL KÉP", "#00ff88", "target")
        self.splitter.addWidget(tgt_panel)

        self.splitter.setSizes([420, 180, 420])
        layout.addWidget(self.splitter, stretch=1)

    def _make_image_panel(self, title: str, color: str, panel_id: str) -> QWidget:
        cont = QWidget()
        lay  = QVBoxLayout(cont)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)

        # Fejléc
        hdr = QWidget()
        hdr.setFixedHeight(28)
        hl  = QHBoxLayout(hdr)
        hl.setContentsMargins(8, 0, 8, 0)

        t = QLabel(title)
        t.setStyleSheet(f"color: {color}; font-size: 11px; font-weight: bold; "
                        f"letter-spacing: 2px;")
        t.setToolTip(f"{'Forrás' if panel_id=='source' else 'Cél'} kép szerkesztő terület")

        info_lbl = QLabel("Nincs kép")
        info_lbl.setStyleSheet("color: #555; font-size: 11px;")
        info_lbl.setToolTip("Betöltött kép neve és felbontása")

        if panel_id == 'source':
            self.info_src = info_lbl
        else:
            self.info_tgt = info_lbl

        hl.addWidget(t)
        hl.addStretch()
        hl.addWidget(info_lbl)
        lay.addWidget(hdr)

        # Canvas
        canvas = CanvasWidget(panel_id=panel_id, ppm=self.ppm)
        canvas.setToolTip(
            f"{'Forrás' if panel_id=='source' else 'Cél'} kép szerkesztő\n\n"
            "Görgetés: zoom  |  Középső gomb: pásztázás\n"
            "Jobb klikk ponton: törlés\n"
            "Delete: kijelöltek törlése"
        )
        canvas.point_placed.connect(
            lambda nx, ny, tool, gid:
                self._on_point_placed(nx, ny, tool, gid, panel_id)
        )
        canvas.pair_deleted.connect(self._on_pair_deleted)
        canvas.curve_cancelled.connect(self._on_curve_cancelled)
        canvas.cursor_moved.connect(self._on_cursor_moved)
        canvas.image_loaded.connect(
            lambda w, h: self._on_image_loaded(w, h, panel_id)
        )
        # Valós idejű ellenpár előnézet
        _side = 'src' if panel_id == 'source' else 'tgt'
        canvas.drawing_preview.connect(
            lambda pts, s=_side: self._on_drawing_preview(pts, s)
        )

        if panel_id == 'source':
            self.src_canvas = canvas
        else:
            self.tgt_canvas = canvas

        lay.addWidget(canvas, stretch=1)
        return cont

    def _make_preview_panel(self) -> QWidget:
        cont = QWidget()
        lay  = QVBoxLayout(cont)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)

        hdr = QWidget()
        hdr.setFixedHeight(28)
        hl  = QHBoxLayout(hdr)
        hl.setContentsMargins(8, 0, 8, 0)

        t = QLabel("ELŐNÉZET")
        t.setStyleSheet("color: #ffe000; font-size: 11px; font-weight: bold; "
                        "letter-spacing: 2px;")
        t.setToolTip("Valós idejű morph előnézet")

        self.t_label = QLabel("t = 0.50")
        self.t_label.setStyleSheet("color: #ffe000; font-size: 11px;")
        self.t_label.setToolTip("Morph pozíció: 0.0 = forrás, 1.0 = cél")

        hl.addWidget(t)
        hl.addStretch()
        hl.addWidget(self.t_label)
        lay.addWidget(hdr)

        self.prev_canvas = CanvasWidget(panel_id='preview', ppm=self.ppm)
        self.prev_canvas.setReadOnly(True)
        self.prev_canvas.setToolTip(
            "Morph előnézet\n\n"
            "A két kép közötti átmeneti állapot.\n"
            "Pontpárok megadása után automatikusan frissül."
        )
        lay.addWidget(self.prev_canvas, stretch=1)
        return cont

    # ────────────────────────────────────────────────────────
    # IDŐVONAL
    # ────────────────────────────────────────────────────────

    def _build_timeline(self):
        w = QWidget()
        w.setFixedHeight(78)
        w.setStyleSheet(f"background-color: {BG_PANEL}; border-top: 1px solid #2a2a2a;")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(16, 8, 16, 8)
        lay.setSpacing(6)

        # t csúszka
        row1 = QHBoxLayout()
        l0 = QLabel("Forrás (0%)")
        l0.setStyleSheet(f"color: {NEON_CYAN}; font-size: 11px;")
        l0.setToolTip("Bal szélen: 100% forrás, 0% cél")

        self.morph_slider = QSlider(Qt.Horizontal)
        self.morph_slider.setRange(0, 100)
        self.morph_slider.setValue(50)
        self.morph_slider.setToolTip(
            "Morph csúszka\n\n"
            "0%   = tisztán a forrás kép\n"
            "50%  = közbülső átmenet\n"
            "100% = tisztán a cél kép\n\n"
            "Húzás közben valós időben frissül az előnézet."
        )
        self.morph_slider.valueChanged.connect(self._on_slider)

        l1 = QLabel("Cél (100%)")
        l1.setStyleSheet("color: #00ff88; font-size: 11px;")
        l1.setToolTip("Jobb szélen: 0% forrás, 100% cél")

        row1.addWidget(l0)
        row1.addWidget(self.morph_slider, stretch=1)
        row1.addWidget(l1)
        lay.addLayout(row1)

        # Lejátszó gombok
        row2 = QHBoxLayout()
        row2.setSpacing(8)

        def pb(text, tip, slot=None):
            b = QPushButton(text)
            b.setFixedSize(34, 26)
            b.setStyleSheet(
                "QPushButton{color:#aaa;border:1px solid #333;border-radius:4px;"
                f"background:#1a1a1a;font-size:13px;padding:0;}}"
                f"QPushButton:hover{{color:{NEON_CYAN};border-color:{NEON_CYAN};}}"
            )
            b.setToolTip(tip)
            if slot:
                b.clicked.connect(slot)
            return b

        row2.addWidget(pb("⏮", "Visszatekerés (t=0)", self._rewind))
        row2.addWidget(pb("▶",  "Animáció lejátszása t=0→1", self._play))
        row2.addWidget(pb("■",  "Lejátszás megállítása",      self._stop))
        row2.addSpacing(12)

        row2.addWidget(self._small_label("FPS:"))
        self.fps_spin = QSpinBox()
        self.fps_spin.setRange(5, 60)
        self.fps_spin.setValue(24)
        self.fps_spin.setFixedWidth(58)
        self.fps_spin.setToolTip("Képkockák száma másodpercenként")
        row2.addWidget(self.fps_spin)
        row2.addSpacing(8)

        row2.addWidget(self._small_label("Képkockák:"))
        self.frames_spin = QSpinBox()
        self.frames_spin.setRange(5, 500)
        self.frames_spin.setValue(30)
        self.frames_spin.setFixedWidth(68)
        self.frames_spin.setToolTip(
            "Az animáció teljes képkockaszáma\n"
            "30 kocka / 24 FPS = 1.25 másodperc"
        )
        row2.addWidget(self.frames_spin)
        row2.addStretch()

        self.pairs_label = QLabel("Pontpárok: 0")
        self.pairs_label.setStyleSheet(f"color: {NEON_CYAN}; font-size: 11px;")
        self.pairs_label.setToolTip("Aktív pontpárok száma")
        row2.addWidget(self.pairs_label)

        lay.addLayout(row2)
        self.centralWidget().layout().addWidget(w)

    def _small_label(self, text):
        l = QLabel(text)
        l.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 11px;")
        return l

    # ────────────────────────────────────────────────────────
    # ÁLLAPOTSÁV
    # ────────────────────────────────────────────────────────

    def _build_statusbar(self):
        sb = self.statusBar()
        sb.showMessage(
            "Kész – indítsd a varázslót a képek betöltéséhez  [Ctrl+W]"
        )

        self.st_res  = QLabel("—")
        self.st_res.setToolTip("Betöltött képek felbontása")
        self.st_zoom = QLabel("Zoom: 100%")
        self.st_zoom.setToolTip("Aktuális nagyítás")
        self.st_tool = QLabel("Eszköz: Pont")
        self.st_tool.setToolTip("Aktív szerkesztő eszköz")
        self.st_cur  = QLabel("x: —  y: —")
        self.st_cur.setToolTip("Egér pozíciója normalizált képkoordinátában")

        for w in (self.st_res, self.st_zoom, self.st_tool, self.st_cur):
            sb.addPermanentWidget(w)

    # ────────────────────────────────────────────────────────
    # CANVAS KOORDINÁCIÓ – PONT LERAKÁS
    # ────────────────────────────────────────────────────────

    def _on_point_placed(self, nx: float, ny: float,
                          tool: str, group_id: int, panel_id: str):
        side       = 'src' if panel_id == 'source' else 'tgt'

        pos      = (nx, ny)
        pair_pos = self.ppm.suggest_counterpart(side, pos)

        if tool == 'anchor':
            if side == 'src':
                self.ppm.add_anchor(src=pos, tgt=pair_pos)
            else:
                self.ppm.add_anchor(src=pair_pos, tgt=pos)

        elif tool == 'point':
            if side == 'src':
                self.ppm.add_manual(src=pos, tgt=pair_pos)
            else:
                self.ppm.add_manual(src=pair_pos, tgt=pos)

        elif tool == 'line_start':
            gid = self.ppm.start_group('line')
            self._src_group_id = gid if side == 'src' else -1
            self._tgt_group_id = gid if side == 'tgt' else -1
            self.src_canvas.set_line_group_id(gid)
            self.tgt_canvas.set_line_group_id(gid)
            if side == 'src':
                self.ppm.add_to_group(gid, src=pos, tgt=pair_pos)
            else:
                self.ppm.add_to_group(gid, src=pair_pos, tgt=pos)

        elif tool == 'line':
            gid = self._src_group_id if side == 'src' else self._tgt_group_id
            if gid < 0:
                gid = self.ppm.start_group('line')
                self.src_canvas.set_line_group_id(gid)
                self.tgt_canvas.set_line_group_id(gid)
                self._src_group_id = gid
                self._tgt_group_id = gid
            if side == 'src':
                self.ppm.add_to_group(gid, src=pos, tgt=pair_pos)
            else:
                self.ppm.add_to_group(gid, src=pair_pos, tgt=pos)

        elif tool == 'curve_start':
            gid = self.ppm.start_group('curve')
            self._src_group_id = gid if side == 'src' else -1
            self._tgt_group_id = gid if side == 'tgt' else -1
            self.src_canvas.set_curve_group_id(gid)
            self.tgt_canvas.set_curve_group_id(gid)
            if side == 'src':
                self.ppm.add_to_group(gid, src=pos, tgt=pair_pos)
            else:
                self.ppm.add_to_group(gid, src=pair_pos, tgt=pos)

        elif tool == 'curve':
            gid = self._src_group_id if side == 'src' else self._tgt_group_id
            if gid < 0:
                return
            if side == 'src':
                self.ppm.add_to_group(gid, src=pos, tgt=pair_pos)
            else:
                self.ppm.add_to_group(gid, src=pair_pos, tgt=pos)

        self._update_status()

    def _on_pair_deleted(self, pair_id: int):
        self.ppm.delete_pair(pair_id)
        self._update_status()

    def _on_curve_cancelled(self, group_id: int):
        """Jobb klikk vagy Escape: egész görbe/vonal csoport törlése."""
        if group_id >= 0:
            self.ppm.delete_group(group_id)
        # Preview törlése mindkét oldalon
        self.src_canvas.set_preview([])
        self.tgt_canvas.set_preview([])
        self._update_status()

    def _on_drawing_preview(self, pts: list, from_side: str):
        """
        Rajzolás közbeni valós idejű ellenpár előnézet.
        Minden jelenlegi rajzolási pont ellenpárját TPS/arányos javaslat alapján
        kiszámítja és megmutatja a másik canvas-on szaggatott vonalként.
        """
        if not pts:
            self.src_canvas.set_preview([])
            self.tgt_canvas.set_preview([])
            return

        counterparts = [self.ppm.suggest_counterpart(from_side, pt) for pt in pts]

        if from_side == 'src':
            self.tgt_canvas.set_preview(counterparts)
            self.src_canvas.set_preview([])
        else:
            self.src_canvas.set_preview(counterparts)
            self.tgt_canvas.set_preview([])

    def _on_pairs_changed(self):
        self._update_status()

    def _on_cursor_moved(self, nx: float, ny: float):
        self.st_cur.setText(f"x: {nx:.3f}  y: {ny:.3f}")

    def _on_image_loaded(self, w: int, h: int, panel_id: str):
        if panel_id == 'source':
            self.info_src.setText(f"{w}×{h}")
            self.st_res.setText(f"Forrás: {w}×{h}")
        elif panel_id == 'target':
            self.info_tgt.setText(f"{w}×{h}")
            self.st_res.setText(f"Cél: {w}×{h}")

    def _update_status(self):
        n = self.ppm.count
        self.pairs_label.setText(f"Pontpárok: {n}")
        if n < 3:
            self.pairs_label.setStyleSheet("color: #ff6b35; font-size: 11px;")
        else:
            self.pairs_label.setStyleSheet(f"color: {NEON_CYAN}; font-size: 11px;")

        # Horgánypontok száma → igazítás gomb állapota
        n_anchors = sum(1 for p in self.ppm.pairs if p.is_anchor)
        self.btn_align.setEnabled(n_anchors >= 2 and bool(self._src_path and self._tgt_path))

    # ────────────────────────────────────────────────────────
    # ESZKÖZ VÁLASZTÁS
    # ────────────────────────────────────────────────────────

    def _set_tool(self, name: str, label: str, btn: QPushButton):
        for b in self._tool_btns:
            b.setChecked(False)
        btn.setChecked(True)
        self.src_canvas.set_tool(name)
        self.tgt_canvas.set_tool(name)
        self.st_tool.setText(f"Eszköz: {label}")

    def _set_tool_select(self):
        self._set_tool('select', 'Kijelölés', self.btn_select)
    def _set_tool_anchor(self):
        self._set_tool('anchor', 'Horgánypont', self.btn_anchor)
        self.statusBar().showMessage(
            "⚓ Horgánypont eszköz aktív – rakj le min. 2 párt, "
            "majd kattints az '⚙ Igazítás alkalmazása' gombra"
        )
    def _set_tool_point(self):
        self._set_tool('point', 'Pont', self.btn_point)
    def _set_tool_line(self):
        self._set_tool('line', 'Vonal', self.btn_line)
    def _set_tool_curve(self):
        self._set_tool('curve', 'Görbe', self.btn_curve)

    # ────────────────────────────────────────────────────────
    # VARÁZSLÓ
    # ────────────────────────────────────────────────────────

    def _launch_wizard(self):
        from gui.wizard import MorphWizard
        wiz = MorphWizard(self)
        wiz.images_ready.connect(self._on_images_ready)
        wiz.exec()

    def _on_auto_pairs_accepted(self, pairs: list):
        """AutoMatchDialog eredményeit hozzáadja a PPM-hez 'auto' típusként."""
        if not pairs:
            return
        self.ppm.add_auto_pairs(pairs)
        n = len(pairs)
        self.statusBar().showMessage(
            f"✔ {n} automatikus pontpár hozzáadva  "
            f"(törléshez: Szerkesztés → Auto pontok törlése)"
        )
        self._update_status()

    def _on_images_ready(self, src_path: str, tgt_path: str):
        self._src_path = src_path
        self._tgt_path = tgt_path
        self.src_canvas.load_image(src_path)
        self.tgt_canvas.load_image(tgt_path)
        # Automatikusan anchor eszközre vált
        self._set_tool_anchor()
        self.btn_anchor.setChecked(True)
        self.statusBar().showMessage(
            "Képek betöltve – ⚓ Horgánypont eszköz aktív. "
            "Rakj le min. 2 párt, majd kattints az '⚙ Igazítás alkalmazása' gombra."
        )

    # ────────────────────────────────────────────────────────
    # IGAZÍTÁS – FŐLOGIKA
    # ────────────────────────────────────────────────────────

    def _apply_alignment_from_anchors(self):
        """
        Horgánypontok alapján hasonlósági transzformáció kiszámítása és alkalmazása.

        Lépések:
          1. Anchor párok kiszedése a PPM-ből
          2. SimilarityAligner.compute() → M mátrix
          3. SimilarityAligner.align()   → igazított + vágott képpár
          4. Összes pontpár koordinátájának újraszámítása az új képre
          5. Canvas-ok újratöltése
        """
        # ── Ellenőrzések ──────────────────────────────────────
        anchor_pairs = [p for p in self.ppm.pairs if p.is_anchor]
        if len(anchor_pairs) < 2:
            self.statusBar().showMessage(
                "⚠ Minimum 2 horgánypont pár szükséges az igazításhoz! "
                f"(Jelenlegi: {len(anchor_pairs)})"
            )
            return

        if not self._src_path or not self._tgt_path:
            self.statusBar().showMessage("⚠ Nincs betöltött kép!")
            return

        self.statusBar().showMessage("⏳ Igazítás számítás folyamatban…")
        # Rövid késleltetés hogy az üzenet megjelenjen
        QTimer.singleShot(30, self._do_alignment)

    def _do_alignment(self):
        try:
            import numpy as np
            import tempfile
            import os
            from core.alignment import SimilarityAligner
            from core.image_processor import ImageProcessor

            src_img = ImageProcessor.load(self._src_path)
            tgt_img = ImageProcessor.load(self._tgt_path)

            sh, sw = src_img.shape[:2]
            th, tw = tgt_img.shape[:2]

            anchor_pairs = [p for p in self.ppm.pairs if p.is_anchor]

            # Normalizált → pixel koordináták
            src_px = [(p.src[0] * sw, p.src[1] * sh) for p in anchor_pairs]
            tgt_px = [(p.tgt[0] * tw, p.tgt[1] * th) for p in anchor_pairs]

            aligner = SimilarityAligner()
            if not aligner.compute(src_px, tgt_px):
                self.statusBar().showMessage(
                    "✕ Nem sikerült transzformációt számítani! "
                    "Próbálj több vagy jobban elhelyezett horgánypontokat."
                )
                return

            src_c, tgt_c, info = aligner.align(src_img, tgt_img)
            ch_new, cw_new = src_c.shape[:2]

            # Vágási eltolás
            crop = info.get('crop')
            if crop:
                cx, cy, _cw, _ch = crop
            else:
                cx, cy = 0, 0

            M = aligner.matrix   # 2×3, M @ [tx, ty, 1]^T → src koordináta

            # ── Összes pontpár koordinátájának újraszámítása ──
            # Közvetlenül módosítjuk a pair objektumokat (batch, 1 emit a végén)
            all_pairs = list(self.ppm.pairs)

            for pair in all_pairs:
                # Forrás oldal: nincs geometriai transzformáció, csak vágás
                old_sx = pair.src[0] * sw
                old_sy = pair.src[1] * sh
                new_sx = (old_sx - cx) / cw_new
                new_sy = (old_sy - cy) / ch_new
                pair.src = (
                    float(max(0.0, min(1.0, new_sx))),
                    float(max(0.0, min(1.0, new_sy)))
                )

                # Cél oldal: M transzformáció (tgt → src tér) + vágás eltolás
                old_tx = pair.tgt[0] * tw
                old_ty = pair.tgt[1] * th
                new_tx_px = (M[0, 0] * old_tx + M[0, 1] * old_ty + M[0, 2]) - cx
                new_ty_px = (M[1, 0] * old_tx + M[1, 1] * old_ty + M[1, 2]) - cy
                pair.tgt = (
                    float(max(0.0, min(1.0, new_tx_px / cw_new))),
                    float(max(0.0, min(1.0, new_ty_px / ch_new)))
                )

            # Egy szignál kibocsátása az összes változásra
            self.ppm.pairs_changed.emit()

            # ── Képek mentése és betöltése ────────────────────
            tmp_dir = tempfile.gettempdir()
            src_out = os.path.join(tmp_dir, "morphstudio_src_aligned.png")
            tgt_out = os.path.join(tmp_dir, "morphstudio_tgt_aligned.png")
            ImageProcessor.save(src_c, src_out)
            ImageProcessor.save(tgt_c, tgt_out)

            self._src_path = src_out
            self._tgt_path = tgt_out
            self.src_canvas.load_image(src_out)
            self.tgt_canvas.load_image(tgt_out)

            # ── Eredmény visszajelzés ─────────────────────────
            angle = info.get('angle_deg', 0.0)
            scale = info.get('scale', 1.0)
            n_pts = len(anchor_pairs)
            self.statusBar().showMessage(
                f"✔ Igazítás kész!  {n_pts} horgánypont alapján  |  "
                f"Forgatás: {angle:.2f}°  |  Zoom: {scale:.3f}×  |  "
                f"Végső méret: {cw_new}×{ch_new} px"
            )

        except Exception as e:
            import traceback
            traceback.print_exc()
            self.statusBar().showMessage(f"✕ Hiba az igazítás során: {e}")

    # ────────────────────────────────────────────────────────
    # EGYÉB MŰVELETEK
    # ────────────────────────────────────────────────────────

    def _on_slider(self, val: int):
        t = val / 100.0
        self.t_label.setText(f"t = {t:.2f}")
        # TODO: morph előnézet frissítése

    def _zoom_in(self):
        self.src_canvas.zoom(1.2)
        self.tgt_canvas.zoom(1.2)
    def _zoom_out(self):
        self.src_canvas.zoom(0.8)
        self.tgt_canvas.zoom(0.8)
    def _zoom_fit(self):
        self.src_canvas.zoom_fit()
        self.tgt_canvas.zoom_fit()

    def _undo(self):
        self.ppm.undo()
    def _redo(self):
        self.ppm.redo()

    def _play(self):    pass  # TODO
    def _stop(self):    pass  # TODO
    def _rewind(self):  self.morph_slider.setValue(0)

    def _refresh_preview(self):   pass  # TODO

    def _auto_match(self):
        """DISK+LightGlue / SIFT / ORB automatikus pontpárosítás indítása."""
        if not self._src_path or not self._tgt_path:
            self.statusBar().showMessage(
                "⚠ Előbb töltsd be a képeket a varázslóval!"
            )
            return

        try:
            from core.image_processor import ImageProcessor
            src_img = ImageProcessor.load(self._src_path)
            tgt_img = ImageProcessor.load(self._tgt_path)
        except Exception as e:
            self.statusBar().showMessage(f"✕ Képek betöltése sikertelen: {e}")
            return

        from gui.auto_match_dialog import AutoMatchDialog
        dlg = AutoMatchDialog(src_img, tgt_img, self)
        dlg.pairs_accepted.connect(self._on_auto_pairs_accepted)
        dlg.exec()
    def _new_project(self):       pass  # TODO
    def _open_project(self):      pass  # TODO
    def _save_project(self):      pass  # TODO
    def _save_project_as(self):   pass  # TODO
    def _load_source(self):       pass  # TODO
    def _load_target(self):       pass  # TODO
    def _export_gif(self):        pass  # TODO
    def _export_mp4(self):        pass  # TODO
    def _export_frames(self):     pass  # TODO
    def _show_shortcuts(self):    pass  # TODO
    def _show_about(self):        pass  # TODO
