"""
MorphStudio - Főablak (v3)
Fantamorph-ihlette 3 paneles elrendezés, pontpár-alapú szerkesztéssel.

Igazítás munkafolyamat (varázsló-mentes):
  1. 🧙 Varázsló → képek betöltése → szerkesztő megnyílik
  2. ⚓ Horgánypont eszköz → min. 2 pár lerakása zoomolva
  3. ⚙ Igazítás alkalmazása → hasonlósági transzformáció kiszámítása,
     képek frissítése, koordináták újraszámítása
"""

from __future__ import annotations

from dataclasses import dataclass, field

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


# ── Rögzített vonal objektum ─────────────────────────────────
@dataclass
class LineObject:
    """
    Dupla-klikkel / Enter-rel rögzített polyline.

    Csúcspontok (src_verts / tgt_verts): a vezérlőpontok – ezeket húzhatja a felhasználó.

    Gyermekpontok (child_group_id, child_t_params):
      Ha "Pontokká alakítás" hívódik, a szegmenseket ívhossz alapján pontokra osztjuk,
      és PPM párokat hozunk létre. A csoport id-je child_group_id-ben, a t-paraméterek
      (0..1 a teljes vonal mentén) child_t_params-ban vannak tárolva.
      Ha valamelyik csúcspontot mozgatják, _recompute_child_points() újraszámítja
      az összes gyermekpont helyzetét → követik a vonalat.
    """
    id:             int
    src_verts:      list = field(default_factory=list)   # [(nx,ny),...] forrás csúcsok
    tgt_verts:      list = field(default_factory=list)   # [(nx,ny),...] cél csúcsok
    child_group_id: int  = -1                            # PPM csoport (-1 = nincs)
    child_t_params: list = field(default_factory=list)   # t ∈ [0,1] a vonal mentén


class MainWindow(QMainWindow):

    # ── Kontextuális segítség szövegek ──────────────────────────
    _HELP_TEXTS: dict = {
        'startup': {
            'title': 'ℹ  Üdvözöl a MorphStudio!',
            'color': '#00ccff',
            'text': (
                "Először töltsd be a forrás és a cél képet a Varázsló segítségével "
                "(🧙 Varázsló gomb vagy Ctrl+W). "
                "A forrás kép az animáció kiindulópontja, a cél kép az animáció vége – "
                "a program ezek között generál sima átmenetet. "
                "Ha már van mentett projekted (.morphstudio fájl), "
                "a Fájl → Projekt megnyitása menüponton töltsd be.\n"
                "▶ Következő lépés: kattints a  🧙 Varázsló  gombra!"
            ),
        },
        'anchor': {
            'title': '⚓  Horgánypont eszköz – képek igazítása',
            'color': '#ffaa00',
            'text': (
                "Kattints a forrás képen egy jól felismerhető pontra (szemsarok, épületsarok, jel), "
                "majd a cél képen ugyanarra a helyre. "
                "Minimum 2 pár szükséges az igazításhoz; 3–4 pár ad legjobb eredményt. "
                "Az igazítás forgatást, nagyítást és eltolást végez, de NEM torzít. "
                "Ha elégedett vagy a horgánypontokkal, kattints az  ⚙ Igazítás alkalmazása  gombra!\n"
                "▶ Következő lépés: rakj le min. 2 párt, majd  ⚙ Igazítás alkalmazása  gomb."
            ),
        },
        'anchor_done': {
            'title': '✔  Igazítás kész – most jönnek a morfépontok',
            'color': '#00ff88',
            'text': (
                "Az igazítás sikeresen lefutott: a két kép most egymásra van illesztve. "
                "A morpháláshoz további pontpárokat kell leraknod, amelyek megmutatják, "
                "hogy a forrás kép melyik területe hová mozdul a cél képen. "
                "Kevés pár esetén a ● Pont eszköz, kontúrokhoz a ╱ Vonal vagy 〜 Görbe ajánlott. "
                "Ha gyorsan akarsz sok pontot, próbáld az 🤖 Auto egyeztetés funkciót!\n"
                "▶ Válassz eszközt:  ● Pont  |  ╱ Vonal  |  〜 Görbe  |  🤖 Auto"
            ),
        },
        'select': {
            'title': '↖  Kijelölés és mozgatás eszköz',
            'color': '#aaaaff',
            'text': (
                "Ezzel az eszközzel meglévő pontokat jelölhetsz ki, mozgathatsz és törölhetsz. "
                "Bal klikk egy ponton: kijelöli azt és a párját a másik képen is. "
                "Bal klikk + 200 ms tartás: a pont húzhatóvá válik (villogó keret jelzi). "
                "Téglalap-kijelöléshez kattints üres területre és húzz. "
                "A kijelölt pontokat a Delete gombbal törölheted; jobb klikk = egyenkénti törlés. "
                "Jobb klikk + húzás: a képet pásztázhatod (ha be van nagyítva)."
            ),
        },
        'point': {
            'title': '●  Egyedi morfálási pont lerakása',
            'color': '#00ccff',
            'text': (
                "Kattints a forrás vagy a cél képen – a megfelelő pár automatikusan megjelenik "
                "a másik oldalon is. "
                "Ha már 3 vagy több pár van, a TPS algoritmus intelligensen becsüli az ellenpont helyét. "
                "Kevés pár esetén az ellenpont a kattintás arányos tükörpontja. "
                "A pontok a morphálás vezérlői: minden pár megmutatja, melyik terület hová mozdul. "
                "Mozgatáshoz váltj ↖ Kijelölés eszközre (200 ms tartás + húzás); jobb klikk = törlés. "
                "Jobb klikk + húzás üres területen: képpásztázás nagyított nézetben."
            ),
        },
        'line': {
            'title': '╱  Töröttvonal (polyline) rajzolása',
            'color': '#4488ff',
            'text': (
                "Kattints az első pontra, majd minden kattintással újabb szakaszpontot raksz le. "
                "A két kattintás közötti vonal hosszától függően a program közbülső pontokat is lerak. "
                "Dupla klikkel zárod le a vonalat – az összes pontból egységes csoport lesz. "
                "A pontok mozgathatók: tartsd nyomva 200 ms-ig az egérgombot a ponton, "
                "villog, majd húzhatóvá válik. "
                "Ez az eszköz jól jön kontúrok, éles vonalak és körvonalak mentén. "
                "Jobb klikk + húzás: képpásztázás nagyított nézetben."
            ),
        },
        'curve': {
            'title': '〜  Szabad görbe rajzolása',
            'color': '#cc44ff',
            'text': (
                "Nyomva tartva az egérgombot rajzolod a görbét, felengedéskor automatikusan lezárul. "
                "A program az ívhossz alapján oszt fel pontokra: hosszabb görbe → több pont. "
                "Görbe szakaszán kattintva (200 ms tartás nélkül) további pontokat szúrhatsz be. "
                "Minden görbeponthoz párpont keletkezik a másik képen TPS-becslés alapján. "
                "Görbék jól jönnek hajlott vonalakhoz, arckörvonalhoz, organikus formákhoz. "
                "Jobb klikk + húzás: képpásztázás nagyított nézetben."
            ),
        },
        'auto_match': {
            'title': '🤖  Auto-egyeztetés aktív',
            'color': '#00ff88',
            'text': (
                "Az AI-alapú jellemzőkereső automatikusan megtalálja az egyező területeket. "
                "Az eredmény pontpárként adódik hozzá a szerkesztőhöz (auto típus). "
                "Ha az eredmény nem megfelelő, törölhető: Szerkesztés → Auto pontok törlése. "
                "Utána manuálisan korrigálhatsz a ↖ Kijelölés eszközzel. "
                "Kombinált módban több algoritmus fut egyszerre – ez a legjobb minőség. "
                "▶ Válassz módszert a dialógusban, majd kattints az  ▶ Egyeztetés indítása  gombra."
            ),
        },
    }

    def __init__(self):
        super().__init__()
        self.setWindowTitle("MorphStudio")
        self.setMinimumSize(1200, 720)
        self.resize(1600, 950)
        self.setStyleSheet(MAIN_STYLE)

        # Megosztott adatmodell
        self.ppm = PointPairManager()
        self.ppm.pairs_changed.connect(self._on_pairs_changed)

        # Képek és projekt útvonalai
        self._src_path     = ""
        self._tgt_path     = ""
        self._project_path = ""

        # Aktív csoport nyomon követése (polyline / görbe)
        self._src_group_id = -1
        self._tgt_group_id = -1

        # ── Horgánypont kétlépéses lerakás ──────────────────────
        self._anchor_pending_pos:  tuple | None = None   # első kattintás pozíciója
        self._anchor_pending_side: str   | None = None   # 'src' vagy 'tgt'

        # ── Rögzített vonal objektumok ───────────────────────
        self._line_objects:  list[LineObject] = []
        self._next_line_id:  int = 0

        # ── Morph motor ──────────────────────────────────────────
        from core.warp_engine import WarpEngine
        self._warp = WarpEngine()
        self._pending_t    = 0.5      # csúszka aktuális értéke
        self._pairs_dirty  = False    # pontpárok változtak-e az utolsó RBF fit óta

        # Egyetlen debounce timer: pontpár-változás (200ms) VAGY csúszka (60ms)
        self._morph_timer = QTimer(self)
        self._morph_timer.setSingleShot(True)
        self._morph_timer.timeout.connect(self._do_warp_refresh)

        self._build_menubar()
        self._build_toolbar()
        self._build_central()
        self._build_help_panel()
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
        self._act(m_tools, "Auto egyeztetés…", "Ctrl+L", self._auto_match,
                  "Automatikus pontpárosítás (SIFT / ORB / LightGlue / LoFTR)")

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
            f.setStyleSheet("color: #2a2a2a; max-width: 1px; margin: 3px 5px;")
            tb.addWidget(f)

        def phase_lbl(num: str, text: str):
            """Fázis felirat: szám + szöveg."""
            w = QWidget()
            hl = QHBoxLayout(w)
            hl.setContentsMargins(4, 0, 2, 0)
            hl.setSpacing(3)
            n = QLabel(num)
            n.setStyleSheet(
                "color: #ffffff; background: #2a3a50; border-radius: 3px;"
                "font-size: 9px; font-weight: bold; padding: 1px 4px;"
            )
            t = QLabel(text)
            t.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 9px;")
            hl.addWidget(n)
            hl.addWidget(t)
            tb.addWidget(w)

        def tbtn(text, tip, slot, checkable=False, style=None):
            b = QPushButton(text)
            b.setFixedHeight(32)
            b.setCheckable(checkable)
            b.setToolTip(tip)
            if slot:
                b.clicked.connect(slot)
            if style:
                b.setStyleSheet(style)
            tb.addWidget(b)
            return b

        # ── 1. BETÖLTÉS ──────────────────────────────────────
        phase_lbl("1", "BETÖLTÉS")
        tbtn("🧙 Varázsló",
             "Képek betöltése varázsló  [Ctrl+W]\n\n"
             "Forrás és cél kép kiválasztása.\n"
             "Ezután rakj horgánypontokat az igazításhoz.",
             self._launch_wizard)
        sep()

        # ── 2. IGAZÍTÁS ──────────────────────────────────────
        phase_lbl("2", "IGAZÍTÁS")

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

        self.btn_align = tbtn(
            "⚙ Igazítás",
            "Hasonlósági transzformáció kiszámítása és alkalmazása  [Ctrl+A]\n\n"
            "Feltétel: min. 2 horgánypont pár mindkét képen.\n\n"
            "Elvégzett műveletek:\n"
            "  1. Legjobb forgatás + zoom + eltolás meghatározása\n"
            "  2. Cél kép transzformálása\n"
            "  3. Közös tartalom kivágása (axis-aligned)\n"
            "  4. Összes pont koordinátájának újraszámítása\n\n"
            "Az eredeti képek nem módosulnak.",
            self._apply_alignment_from_anchors,
            style=(
                "QPushButton { color: #ffaa00; border: 1px solid #554400; }"
                "QPushButton:hover { color: #ffd000; border-color: #ffd000; }"
                "QPushButton:disabled { color: #443300; border-color: #332200; }"
            ))
        sep()

        # ── 3. MORFÁLÁSI PONTOK ──────────────────────────────
        phase_lbl("3", "PONTOK")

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
            "Dupla klikk → vonal lezárása",
            self._set_tool_line, checkable=True)
        self._tool_btns.append(self.btn_line)

        self.btn_curve = tbtn(
            "〜 Görbe",
            "Szabad kézi görbe rajzolása\n\n"
            "Klikk + húzás → görbe rajzolás\n"
            "Felengedés → görbe lezárva, automatikus mintavételezés",
            self._set_tool_curve, checkable=True)
        self._tool_btns.append(self.btn_curve)

        tbtn("🤖 Auto",
             "DISK + LightGlue automatikus pontpárosítás\n\n"
             "A program automatikusan megtalálja az egyező\n"
             "területeket a két képen és pontpárokat generál.\n\n"
             "GPU ajánlott, CPU-n is fut (lassabb).",
             self._auto_match)
        sep()

        # ── 4. SZERKESZTÉS ───────────────────────────────────
        phase_lbl("4", "SZERKESZTÉS")

        self.btn_select = tbtn(
            "↖ Kijelölés",
            "Kijelölés és mozgatás\n\n"
            "Bal klikk ponton: kijelöl\n"
            "Bal klikk + tartás 200ms: húzhatóvá válik\n"
            "Bal klikk + húzás üres területen: téglalap kijelölés\n"
            "Jobb klikk ponton: törli a pontot és párját\n"
            "Delete: kijelölt pontok törlése",
            self._set_tool_select, checkable=True)
        self._tool_btns.append(self.btn_select)

        tbtn("↩", "Utolsó művelet visszavonása  [Ctrl+Z]", self._undo)
        tbtn("↪", "Visszavont művelet újra elvégzése  [Ctrl+Y]", self._redo)

        tbtn("🔍+", "Nagyítás  [Ctrl++]",  self._zoom_in)
        tbtn("🔍-", "Kicsinyítés  [Ctrl+-]", self._zoom_out)
        tbtn("⊡",   "Képek az ablakhoz igazítva  [Ctrl+0]", self._zoom_fit)

        # Horgánypontok checkbox
        self.anchor_morph_cb = QCheckBox("Horgánypontok morfáláshoz")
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

        # ── 5. EXPORT ────────────────────────────────────────
        phase_lbl("5", "EXPORT")

        _export_style = (
            "QPushButton { color: #00ee88; border: 1px solid #005533;"
            " border-radius: 5px; padding: 6px 14px; font-weight: bold; }"
            "QPushButton:hover { background: #004422; border-color: #00ee88; color: #ffffff; }"
            "QPushButton:pressed { background: #003318; }"
        )
        tbtn("🎬 MP4 / WebM", "Videó exportálása (MP4 vagy WebM)\n\n"
             "H.264 / H.265 / VP9 codec\n"
             "Ping-pong vagy előre irány\n"
             "Felbontás, FPS, minőség beállítható",
             self._export_mp4, style=_export_style)
        tbtn("🎞 GIF", "Animált GIF exportálása\n\n"
             "Pillow-alapú, ffmpeg nélkül is működik\n"
             "Ping-pong támogatás, méretcsökkentés",
             self._export_gif, style=_export_style)

        # Alap eszköz
        self.btn_point.setChecked(True)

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
        # Batch pont lerakás (vonal/görbe menü végeredménye)
        _pid = panel_id
        canvas.stroke_placed.connect(
            lambda pts, mode, p=_pid: self._on_stroke_placed(pts, mode, p)
        )
        # Valós idejű ellenpár előnézet
        _side = 'src' if panel_id == 'source' else 'tgt'
        canvas.drawing_preview.connect(
            lambda pts, s=_side: self._on_drawing_preview(pts, s)
        )

        # ── Rögzített vonal szignálok ──────────────────────
        _pid2 = panel_id
        canvas.line_committed.connect(
            lambda verts, p=_pid2: self._on_line_committed(verts, p)
        )
        canvas.line_vertex_deleted.connect(self._on_line_vertex_deleted)
        canvas.line_vertex_inserted.connect(
            lambda lid, sidx, pos, p=_pid2: self._on_line_vertex_inserted(lid, sidx, pos, p)
        )
        canvas.line_vertex_selected.connect(
            lambda lid, vidx, p=_pid2: self._on_line_vertex_selected(lid, vidx, p)
        )
        canvas.line_changed.connect(self._on_line_changed)
        canvas.line_deleted.connect(self._on_line_deleted)
        canvas.line_convert.connect(self._on_line_convert)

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

        # ── Morphing mód checkboxek ──────────────────────────
        row2.addWidget(self._small_label("Mód:"))
        self.cb_tps = QCheckBox("TPS")
        self.cb_del = QCheckBox("Delaunay")
        self.cb_idw = QCheckBox("IDW")
        _cb_style = (
            f"QCheckBox{{color:{TEXT_SECONDARY};font-size:11px;spacing:4px;}}"
            f"QCheckBox:hover{{color:#ffffff;}}"
            f"QCheckBox::indicator{{width:13px;height:13px;border:1px solid #444;"
            f"border-radius:2px;background:#1a1a1a;}}"
            f"QCheckBox::indicator:checked{{background:{NEON_CYAN};"
            f"border:1px solid {NEON_CYAN};}}"
        )
        for cb, tip in [
            (self.cb_tps, "Thin-Plate Spline – globális sima deformáció (alapértelmezett)"),
            (self.cb_del, "Delaunay háromszögháló – helyi affin transzformáció, épületeknél ideális"),
            (self.cb_idw, "Inverse Distance Weighting – sima helyi deformáció"),
        ]:
            cb.setStyleSheet(_cb_style)
            cb.setToolTip(tip)
            row2.addWidget(cb)
        self.cb_tps.setChecked(True)
        self.cb_tps.stateChanged.connect(self._on_morph_mode_changed)
        self.cb_del.stateChanged.connect(self._on_morph_mode_changed)
        self.cb_idw.stateChanged.connect(self._on_morph_mode_changed)
        row2.addSpacing(10)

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
    # HELP PANEL  (alul, eszközváltáskor frissül)
    # ────────────────────────────────────────────────────────

    def _build_help_panel(self):
        """Kontextuális súgópanel a főablak aljára, az idővonal felett."""
        frame = QFrame()
        frame.setFixedHeight(82)
        frame.setStyleSheet(
            "background-color: #0c1520;"
            "border-top: 1px solid #1a2535;"
        )
        frame.setToolTip(
            "Kontextuális súgó – az aktív eszköz leírása.\n"
            "Eszközváltáskor automatikusan frissül."
        )
        outer = QHBoxLayout(frame)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Bal oldali accent csík (szín eszközönként változik)
        self._help_accent = QFrame()
        self._help_accent.setFixedWidth(4)
        self._help_accent.setStyleSheet("background-color: #00ccff;")
        outer.addWidget(self._help_accent)

        # Szöveges rész
        inner = QWidget()
        inner.setStyleSheet("background: transparent;")
        text_lay = QVBoxLayout(inner)
        text_lay.setContentsMargins(14, 8, 16, 8)
        text_lay.setSpacing(3)

        self._help_title = QLabel()
        self._help_title.setStyleSheet(
            "color: #00ccff; font-size: 11px; font-weight: bold; background: transparent;"
        )

        self._help_body = QLabel()
        self._help_body.setWordWrap(True)
        self._help_body.setStyleSheet(
            "color: #7a93aa; font-size: 11px; background: transparent;"
        )
        self._help_body.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._help_body.setAlignment(Qt.AlignTop)

        text_lay.addWidget(self._help_title)
        text_lay.addWidget(self._help_body, stretch=1)
        outer.addWidget(inner, stretch=1)

        self.centralWidget().layout().addWidget(frame)
        self._update_help('startup')

    def _update_help(self, key: str):
        """A help-panel tartalmát frissíti a megadott kulcs alapján."""
        entry = self._HELP_TEXTS.get(key, self._HELP_TEXTS['startup'])
        color = entry['color']
        self._help_accent.setStyleSheet(f"background-color: {color};")
        self._help_title.setStyleSheet(
            f"color: {color}; font-size: 11px; font-weight: bold; background: transparent;"
        )
        self._help_title.setText(entry['title'])
        self._help_body.setText(entry['text'])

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
            if self._anchor_pending_side is None:
                # ── 1. kattintás: tárolja el, zárja be ezt az oldalt ──────────
                self._anchor_pending_pos  = pos
                self._anchor_pending_side = side
                canvas = self.src_canvas if side == 'src' else self.tgt_canvas
                canvas.set_pending_anchor(pos)    # narancssárgán jelöli
                canvas.set_anchor_locked(True)    # ezen az oldalon blokkolja a lerakást
                other = self.tgt_canvas if side == 'src' else self.src_canvas
                other.set_anchor_locked(False)    # a másik oldalon engedélyezi
                other_name = "CÉL" if side == 'src' else "FORRÁS"
                n = sum(1 for p in self.ppm.pairs if p.is_anchor)
                self.statusBar().showMessage(
                    f"⚓  {n + 1}. pár – most kattints a {other_name} képre a párpontra"
                )
                return   # PPM még nem módosul
            elif self._anchor_pending_side != side:
                # ── 2. kattintás a MÁSIK oldalon: pár kész ───────────────────
                pending_pos  = self._anchor_pending_pos
                pending_side = self._anchor_pending_side
                if pending_side == 'src':
                    self.ppm.add_anchor(src=pending_pos, tgt=pos)
                else:
                    self.ppm.add_anchor(src=pos, tgt=pending_pos)
                # Töröl pending markert a korábbi oldalról
                prev_canvas = self.src_canvas if pending_side == 'src' else self.tgt_canvas
                prev_canvas.set_pending_anchor(None)
                # Állapot visszaáll: forrás aktív, cél zárolt → kész a következő párra
                self._anchor_pending_pos  = None
                self._anchor_pending_side = None
                self.src_canvas.set_anchor_locked(False)
                self.tgt_canvas.set_anchor_locked(True)
                n = sum(1 for p in self.ppm.pairs if p.is_anchor)
                self.statusBar().showMessage(
                    f"⚓ {n} horgánypont pár lerakva – "
                    "kattints a FORRÁS képre a következő párra  "
                    "| ⚙ Igazítás alkalmazása ha kész"
                )
            else:
                # Azonos oldalra kattintott (zár ellenére nem fordulhat elő, de fallback)
                return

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
        """Escape: egész görbe/vonal csoport törlése (ha volt már emittálva)."""
        if group_id >= 0:
            self.ppm.delete_group(group_id)
        self.src_canvas.set_preview([])
        self.tgt_canvas.set_preview([])
        self._update_status()

    def _on_stroke_placed(self, pts: list, mode: str, panel_id: str):
        """
        Vonal/görbe menü véglegesítésekor érkezik – batch pont hozzáadás.
        mode: 'line'      → csúcspontok felosztás nélkül
              'line_sub'  → szegmensek közbülső pontokkal
              'curve'     → görbe pontok (már mintavételezett)
              'curve_dense' → görbe sűrűbb mintavételezéssel
        """
        if not pts:
            return
        side = 'src' if panel_id == 'source' else 'tgt'

        # Csoport típus meghatározása
        pt_type = 'line' if mode.startswith('line') else 'curve'

        # Csoport indítása a PPM-ben
        gid = self.ppm.start_group(pt_type)
        if pt_type == 'line':
            self.src_canvas.set_line_group_id(gid)
            self.tgt_canvas.set_line_group_id(gid)
        else:
            self.src_canvas.set_curve_group_id(gid)
            self.tgt_canvas.set_curve_group_id(gid)

        # Minden pont hozzáadása párjával együtt
        for pos in pts:
            counterpart = self.ppm.suggest_counterpart(side, pos)
            if side == 'src':
                self.ppm.add_to_group(gid, src=pos, tgt=counterpart)
            else:
                self.ppm.add_to_group(gid, src=counterpart, tgt=pos)

        # Frissítések
        self.src_canvas.set_preview([])
        self.tgt_canvas.set_preview([])
        self._update_status()
        self._pairs_dirty = True
        self._morph_timer.start(200)

        n = len(pts)
        type_label = "vonal" if pt_type == 'line' else "görbe"
        subdiv_label = " (felosztva)" if mode.endswith('_sub') else ""
        self.statusBar().showMessage(
            f"✔ {n} {type_label}pont hozzáadva{subdiv_label}  |  "
            f"Csoport #{gid}  |  Mozgatáshoz: ↖ Kijelölés eszköz"
        )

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

        # Rajzoló canvas: narancssárga vonalat mutat a _paint_line_preview/_paint_curve_segment révén
        # Másik canvas: narancssárga előrejelzett ellenpár-pontok a _paint_preview_overlay révén
        # Mindkét oldal egyforma narancssárga → vizuálisan egységes
        if from_side == 'src':
            self.tgt_canvas.set_preview(counterparts)
            self.src_canvas.set_preview([])
        else:
            self.src_canvas.set_preview(counterparts)
            self.tgt_canvas.set_preview([])

    # ────────────────────────────────────────────────────────
    # RÖGZÍTETT VONAL OBJEKTUMOK
    # ────────────────────────────────────────────────────────

    def _line_by_id(self, line_id: int):
        return next((l for l in self._line_objects if l.id == line_id), None)

    def _on_line_committed(self, verts: list, panel_id: str):
        """Dupla klikkel / Enter-rel rögzített vonal fogadása."""
        if len(verts) < 2:
            return
        side = 'src' if panel_id == 'source' else 'tgt'

        if side == 'src':
            src_verts = list(verts)
            tgt_verts = [self.ppm.suggest_counterpart('src', v) for v in verts]
        else:
            src_verts = [self.ppm.suggest_counterpart('tgt', v) for v in verts]
            tgt_verts = list(verts)

        line = LineObject(id=self._next_line_id,
                          src_verts=src_verts, tgt_verts=tgt_verts)
        self._next_line_id += 1
        self._line_objects.append(line)
        self._update_canvas_lines()
        n = len(verts)
        self.statusBar().showMessage(
            f"✔ L{line.id + 1} vonal rögzítve  ({n} csúcspont)  |  "
            "Jobb klikk csúcson: Pont törlése / Pontokká alakítás / Vonal törlése"
        )

    def _on_line_vertex_deleted(self, line_id: int, vert_idx: int):
        """Csúcspont törlése – mindkét oldalon eltávolítja az adott indexű pontot."""
        line = self._line_by_id(line_id)
        if line is None:
            return
        if len(line.src_verts) <= 2:
            self._delete_line_with_children(line_id)
            self.statusBar().showMessage(f"✕ L{line_id + 1} vonal törölve (túl kevés csúcs).")
        else:
            line.src_verts.pop(vert_idx)
            line.tgt_verts.pop(vert_idx)
            self._recompute_child_points(line)
            self.statusBar().showMessage(
                f"✕ L{line_id + 1}: {vert_idx + 1}. csúcs törölve.")
        self._update_canvas_lines()

    def _on_line_vertex_inserted(self, line_id: int, seg_idx: int,
                                  pos: tuple, panel_id: str):
        """Dupla klikk szakaszon – új csúcs beszúrása, a másik oldalon becslés."""
        line = self._line_by_id(line_id)
        if line is None:
            return
        side = 'src' if panel_id == 'source' else 'tgt'
        if side == 'src':
            line.src_verts.insert(seg_idx + 1, pos)
            est = self.ppm.suggest_counterpart('src', pos)
            line.tgt_verts.insert(seg_idx + 1, est)
        else:
            line.tgt_verts.insert(seg_idx + 1, pos)
            est = self.ppm.suggest_counterpart('tgt', pos)
            line.src_verts.insert(seg_idx + 1, est)
        self._recompute_child_points(line)
        self._update_canvas_lines()
        self.statusBar().showMessage(
            f"✔ L{line_id + 1}: új csúcs a {seg_idx + 1}. szakaszon.")

    def _on_line_vertex_selected(self, line_id: int, vert_idx: int, from_panel_id: str):
        """Csúcspont kijelölése → a másik canvas is mutatja a párpontot kiemelve."""
        other = self.tgt_canvas if from_panel_id == 'source' else self.src_canvas
        other.set_partner_line_selection(line_id, vert_idx)

    def _on_line_changed(self, line_id: int):
        """Canvas módosította a LineObject csúcsait – gyermekpontok újraszámítása."""
        line = self._line_by_id(line_id)
        if line is not None:
            self._recompute_child_points(line)
        self.src_canvas.update()
        self.tgt_canvas.update()

    def _on_line_deleted(self, line_id: int):
        """Egész vonal törlése (gyermekpontokkal együtt)."""
        self._delete_line_with_children(line_id)
        self._update_canvas_lines()
        self.statusBar().showMessage(f"✕ L{line_id + 1} vonal törölve.")

    def _on_line_convert(self, line_id: int):
        """
        Vonalat pontokra oszt és PPM párokként rögzíti – a vonal objektum megmarad.

        Ha a vonalnak már vannak gyermekpontjai, először azokat törli,
        majd újra felosztja az aktuális csúcsgeometria alapján.
        Minden csúcspontmozgatás után _recompute_child_points() frissíti a pozíciókat.
        """
        line = self._line_by_id(line_id)
        if line is None:
            return

        # Régi gyermekpontok törlése ha vannak
        if line.child_group_id >= 0:
            for pair in list(self.ppm.get_pairs_in_group(line.child_group_id)):
                self.ppm.delete_pair(pair.id)
            line.child_group_id = -1
            line.child_t_params = []

        # t-paraméterek kiszámítása a forrás oldal geometriájából
        t_params = self._line_t_params(line.src_verts)
        if not t_params:
            return

        # PPM csoport létrehozása
        gid = self.ppm.start_group('line')
        self.src_canvas.set_line_group_id(gid)
        self.tgt_canvas.set_line_group_id(gid)

        n_added = 0
        for t in t_params:
            sp = self._interp_line(line.src_verts, t)
            tp = self._interp_line(line.tgt_verts, t)
            self.ppm.add_to_group(gid, src=sp, tgt=tp)
            n_added += 1

        line.child_group_id = gid
        line.child_t_params = list(t_params)

        self._update_canvas_lines()
        self._update_status()
        self._pairs_dirty = True
        self._morph_timer.start(200)
        self.statusBar().showMessage(
            f"✔ L{line_id + 1} → {n_added} PPM pontpár  (csoport #{gid})  "
            "| vonal objektum megmarad – csúcsmozgatás frissíti a pontokat"
        )

    # ── Vonal helper metódusok ───────────────────────────────

    def _delete_line_with_children(self, line_id: int):
        """Vonalat és gyermekpontjait törli (PPM + line_objects)."""
        line = self._line_by_id(line_id)
        if line is not None and line.child_group_id >= 0:
            for pair in list(self.ppm.get_pairs_in_group(line.child_group_id)):
                self.ppm.delete_pair(pair.id)
        self._line_objects = [l for l in self._line_objects if l.id != line_id]

    def _recompute_child_points(self, line: "LineObject"):
        """
        Ha a vonalnak vannak gyermekpontjai, újraszámítja a pozícióikat
        a tárolt t-paraméterek és az aktuális csúcsgeometria alapján.
        """
        if line.child_group_id < 0 or not line.child_t_params:
            return
        pairs = self.ppm.get_pairs_in_group(line.child_group_id)
        if not pairs:
            return
        t_list = line.child_t_params
        for pair, t in zip(pairs, t_list):
            pair.src = self._interp_line(line.src_verts, t)
            pair.tgt = self._interp_line(line.tgt_verts, t)
        self.ppm.pairs_changed.emit()
        self._pairs_dirty = True
        self._morph_timer.start(200)

    @staticmethod
    def _line_t_params(verts: list) -> list:
        """
        Vonalat ívhossz alapján felosztja és visszaadja a t-paramétereket [0..1].
        Minden eredeti csúcs és a szegmensek közbülső pontjai is belekerülnek.
        """
        import math
        from gui.point_pair_manager import PointPairManager
        if len(verts) < 2:
            return [0.0] * len(verts)

        seg_lens = [
            math.hypot(verts[i+1][0] - verts[i][0], verts[i+1][1] - verts[i][1])
            for i in range(len(verts) - 1)
        ]
        total = max(sum(seg_lens), 1e-10)

        # Kumulatív t a csúcsokhoz
        cum = [0.0]
        for sl in seg_lens:
            cum.append(cum[-1] + sl / total)

        t_params = [0.0]   # v0
        for seg_idx in range(len(verts) - 1):
            t0, t1 = cum[seg_idx], cum[seg_idx + 1]
            sl = seg_lens[seg_idx]
            n_seg = max(2, PointPairManager.arc_length_to_sample_count(sl))
            # Közbülső pontok (j=1..n_seg-2) + végpont (j=n_seg-1)
            for j in range(1, n_seg):
                u = j / (n_seg - 1)
                t_params.append(t0 + u * (t1 - t0))

        return t_params

    @staticmethod
    def _interp_line(verts: list, t: float) -> tuple:
        """
        Ívhossz-alapú lineáris interpoláció a vonalon t ∈ [0,1] paraméternél.
        """
        import math
        if len(verts) < 2:
            return verts[0] if verts else (0.5, 0.5)
        t = max(0.0, min(1.0, t))
        if t <= 0.0:
            return verts[0]
        if t >= 1.0:
            return verts[-1]

        seg_lens = [
            math.hypot(verts[i+1][0] - verts[i][0], verts[i+1][1] - verts[i][1])
            for i in range(len(verts) - 1)
        ]
        total = max(sum(seg_lens), 1e-10)
        target = t * total

        cum = 0.0
        for i, sl in enumerate(seg_lens):
            if cum + sl >= target - 1e-10 or i == len(seg_lens) - 1:
                local_t = (target - cum) / max(sl, 1e-10)
                local_t = max(0.0, min(1.0, local_t))
                v0, v1 = verts[i], verts[i + 1]
                return (v0[0] + local_t * (v1[0] - v0[0]),
                        v0[1] + local_t * (v1[1] - v0[1]))
            cum += sl
        return verts[-1]

    def _update_canvas_lines(self):
        """Mindkét canvasnak elküldi a frissített vonal-objektum listát."""
        self.src_canvas.set_persistent_lines(self._line_objects)
        self.tgt_canvas.set_persistent_lines(self._line_objects)

    def _on_pairs_changed(self):
        self._update_status()
        # Pontpárok változtak → RBF újraillesztés + preview frissítés (200ms debounce)
        self._pairs_dirty = True
        self._morph_timer.start(200)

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
        self._clear_anchor_pending()
        self._set_tool('select', 'Kijelölés', self.btn_select)
        self._update_help('select')

    def _set_tool_anchor(self):
        self._clear_anchor_pending()
        self._set_tool('anchor', 'Horgánypont', self.btn_anchor)
        self._update_help('anchor')
        # Kétlépéses lerakás: forrás aktív, cél zárolt
        self.src_canvas.set_anchor_locked(False)
        self.tgt_canvas.set_anchor_locked(True)
        self.statusBar().showMessage(
            "⚓ Horgánypont eszköz – kattints a FORRÁS képre az első horgánypontra"
        )

    def _set_tool_point(self):
        self._clear_anchor_pending()
        self._set_tool('point', 'Pont', self.btn_point)
        self._update_help('point')

    def _set_tool_line(self):
        self._clear_anchor_pending()
        self._set_tool('line', 'Vonal', self.btn_line)
        self._update_help('line')

    def _set_tool_curve(self):
        self._clear_anchor_pending()
        self._set_tool('curve', 'Görbe', self.btn_curve)
        self._update_help('curve')

    def _clear_anchor_pending(self):
        """Horgánypont kétlépéses lerakás állapotának törlése (eszközváltáskor)."""
        self._anchor_pending_pos  = None
        self._anchor_pending_side = None
        if hasattr(self, 'src_canvas'):
            self.src_canvas.set_anchor_locked(False)
            self.src_canvas.set_pending_anchor(None)
        if hasattr(self, 'tgt_canvas'):
            self.tgt_canvas.set_anchor_locked(False)
            self.tgt_canvas.set_pending_anchor(None)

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
        self._update_help('anchor_done')   # → "most jönnek a morfépontok" szöveg
        self._update_status()

    def _on_images_ready(self, src_path: str, tgt_path: str):
        self._src_path = src_path
        self._tgt_path = tgt_path
        self.src_canvas.load_image(src_path)
        self.tgt_canvas.load_image(tgt_path)
        # Warp engine frissítése
        self._warp_load_images()
        # Automatikusan anchor eszközre vált + help frissítése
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

        # Esetleg van függőben lévő horgánypont – töröljük
        self._clear_anchor_pending()
        self.statusBar().showMessage("⏳ Igazítás számítás folyamatban…")
        # Rövid késleltetés hogy az üzenet megjelenjen
        QTimer.singleShot(30, self._do_alignment)

    @staticmethod
    def _pre_resize_for_alignment(
            src_img, tgt_img, margin: float = 1.10,
            area_ratio_threshold: float = 2.0):
        """
        Ha az egyik kép >area_ratio_threshold-szor akkora területű mint a másik,
        a nagyobbat átméretezi ≈ kisebb × margin méretűre (arányos, aspect-ratio megmarad).

        Visszatér: (src_img, tgt_img, info_str | None)
          info_str: pl. "Forrás: 3840×2160 → 880×495" ha volt átméretezés, egyébként None
        """
        import cv2
        sh, sw = src_img.shape[:2]
        th, tw = tgt_img.shape[:2]
        src_area = sw * sh
        tgt_area = tw * th

        if src_area >= tgt_area:
            ratio = src_area / max(tgt_area, 1)
            if ratio <= area_ratio_threshold:
                return src_img, tgt_img, None
            # Forrás a nagyobb → azt méretezzük le
            scale = min(tw * margin / sw, th * margin / sh)
            new_sw = max(1, int(sw * scale))
            new_sh = max(1, int(sh * scale))
            src_r = cv2.resize(src_img, (new_sw, new_sh),
                               interpolation=cv2.INTER_CUBIC)
            info = f"Forrás {sw}×{sh} → {new_sw}×{new_sh}  (arány: {ratio:.1f}×)"
            return src_r, tgt_img, info
        else:
            ratio = tgt_area / max(src_area, 1)
            if ratio <= area_ratio_threshold:
                return src_img, tgt_img, None
            # Cél a nagyobb → azt méretezzük le
            scale = min(sw * margin / tw, sh * margin / th)
            new_tw = max(1, int(tw * scale))
            new_th = max(1, int(th * scale))
            tgt_r = cv2.resize(tgt_img, (new_tw, new_th),
                               interpolation=cv2.INTER_CUBIC)
            info = f"Cél {tw}×{th} → {new_tw}×{new_th}  (arány: {ratio:.1f}×)"
            return src_img, tgt_r, info

    def _do_alignment(self):
        try:
            import numpy as np
            import tempfile
            import os
            from core.alignment import SimilarityAligner
            from core.image_processor import ImageProcessor

            src_img = ImageProcessor.load(self._src_path)
            tgt_img = ImageProcessor.load(self._tgt_path)

            # ── Előméretezés: nagyon eltérő méretű képeknél ──────
            src_img, tgt_img, resize_info = self._pre_resize_for_alignment(
                src_img, tgt_img, margin=1.10, area_ratio_threshold=2.0
            )
            if resize_info:
                self.statusBar().showMessage(
                    f"⏳ Előméretezés: {resize_info} → igazítás számítás…"
                )

            sh, sw = src_img.shape[:2]
            th, tw = tgt_img.shape[:2]

            anchor_pairs = [p for p in self.ppm.pairs if p.is_anchor]

            # Normalizált → pixel koordináták (az esetlegesen átméretezett képre)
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
            # Igazított képek → warp engine frissítése
            self._warp_load_images()

            # ── Eredmény visszajelzés ─────────────────────────
            angle = info.get('angle_deg', 0.0)
            scale = info.get('scale', 1.0)
            n_pts = len(anchor_pairs)
            pre_info = f"  |  Előméretezés: {resize_info}" if resize_info else ""
            self.statusBar().showMessage(
                f"✔ Igazítás kész!  {n_pts} horgánypont alapján  |  "
                f"Forgatás: {angle:.2f}°  |  Zoom: {scale:.3f}×  |  "
                f"Végső méret: {cw_new}×{ch_new} px{pre_info}"
            )
            # Help panel frissítése: igazítás kész, morfépontok következnek
            self._update_help('anchor_done')
            # Eszköz átváltás: pont eszközre
            self._set_tool_point()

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
        self._pending_t = t
        # Csúszka: gyors frissítés (60ms), párokat nem illesztjük újra
        self._morph_timer.start(60)

    def _on_morph_mode_changed(self):
        """Morphing mód checkbox váltás → WarpEngine frissítés + előnézet."""
        modes = []
        if self.cb_tps.isChecked():
            modes.append('tps')
        if self.cb_del.isChecked():
            modes.append('delaunay')
        if self.cb_idw.isChecked():
            modes.append('idw')

        # Legalább egy mód legyen aktív
        if not modes:
            self.cb_tps.blockSignals(True)
            self.cb_tps.setChecked(True)
            self.cb_tps.blockSignals(False)
            modes = ['tps']

        self._warp.set_mode(modes)
        # Cache törölve a set_mode-ban; azonnali újraszámítás
        self._pending_t = self.morph_slider.value() / 100.0
        self._morph_timer.start(50)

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

    def _refresh_preview(self):
        """Kényszerített morph újraszámítás (F5)."""
        self._pairs_dirty = True
        self._morph_timer.start(0)

    # ────────────────────────────────────────────────────────
    # MORPH ELŐNÉZET – WARP ENGINE
    # ────────────────────────────────────────────────────────

    def _warp_load_images(self):
        """Képek betöltése a WarpEngine-be (képek betöltésekor / igazítás után)."""
        if not self._src_path or not self._tgt_path:
            return
        try:
            from core.image_processor import ImageProcessor
            src = ImageProcessor.load(self._src_path)
            tgt = ImageProcessor.load(self._tgt_path)
            # Azonos méret kell a cv2.remap-hez
            src_r, tgt_r = ImageProcessor.resize_to_match(src, tgt, strategy='smaller')
            self._warp.set_images(src_r, tgt_r)
            self._pairs_dirty = True
            self._morph_timer.start(300)
        except Exception as e:
            print(f"[Warp] Képek betöltése sikertelen: {e}")

    def _do_warp_refresh(self):
        """Debounced morph frissítés: RBF újraillesztés ha szükséges, majd preview."""
        # 1. RBF újraillesztés ha a párok változtak
        if self._pairs_dirty:
            self._pairs_dirty = False   # reset itt, hogy csúszka-mozgatásnál ne retry-oljon
            src_arr, tgt_arr = self.ppm.get_src_tgt_arrays()
            if src_arr is not None and len(src_arr) >= 3:
                ok = self._warp.set_point_pairs(src_arr, tgt_arr)
                if not ok:
                    self._show_dissolve_preview()
                    return
            else:
                self._show_dissolve_preview()
                return

        # 2. Preview kép generálása
        img = self._warp.morph_preview(self._pending_t)
        if img is None:
            return
        from core.image_processor import ImageProcessor
        px = ImageProcessor.numpy_to_pixmap(img)
        self.prev_canvas.set_pixmap_direct(px)

    def _show_dissolve_preview(self):
        """Nincs elég pontpár → egyszerű cross-dissolve."""
        if self._warp._src is None:
            return
        img = self._warp.morph_preview(self._pending_t)  # engine kezeli a fallbacket
        if img is None:
            return
        from core.image_processor import ImageProcessor
        px = ImageProcessor.numpy_to_pixmap(img)
        self.prev_canvas.set_pixmap_direct(px)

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
    # ────────────────────────────────────────────────────────
    # PROJEKT MENTÉS / BETÖLTÉS
    # ────────────────────────────────────────────────────────

    def _new_project(self):
        """Új üres projekt – megerősítés után mindent töröl."""
        if self.ppm.count > 0:
            from PySide6.QtWidgets import QMessageBox
            ret = QMessageBox.question(
                self, "Új projekt",
                "Az aktuális projekt elvész. Biztosan folytatod?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No
            )
            if ret != QMessageBox.Yes:
                return
        self.ppm.clear_all()
        self._src_path = ""
        self._tgt_path = ""
        self._project_path = ""
        self.src_canvas._pixmap = None
        self.tgt_canvas._pixmap = None
        self.prev_canvas._pixmap = None
        self.src_canvas.update()
        self.tgt_canvas.update()
        self.prev_canvas.update()
        self.info_src.setText("Nincs kép")
        self.info_tgt.setText("Nincs kép")
        self.setWindowTitle("MorphStudio")
        self.statusBar().showMessage("Új projekt – töltsd be a képeket a varázslóval.")

    def _open_project(self):
        """Projekt betöltése .morphstudio fájlból."""
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getOpenFileName(
            self, "Projekt megnyitása", "",
            "MorphStudio projekt (*.morphstudio);;Minden fájl (*)"
        )
        if not path:
            return
        self._load_project_file(path)

    def _save_project(self):
        """Projekt mentése – ha van már útvonal, oda; különben 'Mentés másként'."""
        if not hasattr(self, '_project_path') or not self._project_path:
            self._save_project_as()
        else:
            self._write_project_file(self._project_path)

    def _save_project_as(self):
        """Projekt mentése új fájlba."""
        from PySide6.QtWidgets import QFileDialog
        default = getattr(self, '_project_path', '') or "projekt.morphstudio"
        path, _ = QFileDialog.getSaveFileName(
            self, "Projekt mentése", default,
            "MorphStudio projekt (*.morphstudio);;Minden fájl (*)"
        )
        if not path:
            return
        if not path.endswith(".morphstudio"):
            path += ".morphstudio"
        self._project_path = path
        self._write_project_file(path)

    def _write_project_file(self, path: str):
        """JSON mentés a megadott útvonalra."""
        import json, os
        project_dir = os.path.dirname(os.path.abspath(path))

        def _rel(img_path: str) -> str:
            """Képútvonal relatívvá alakítása a projekt mappájához képest."""
            if not img_path:
                return ""
            try:
                return os.path.relpath(os.path.abspath(img_path), project_dir)
            except ValueError:
                return img_path  # más meghajtón: abszolút marad

        data = {
            "src_path": _rel(self._src_path),
            "tgt_path": _rel(self._tgt_path),
            **self.ppm.to_dict(),
        }
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            self.setWindowTitle(f"MorphStudio – {os.path.basename(path)}")
            self.statusBar().showMessage(
                f"✔ Projekt mentve: {os.path.basename(path)}  "
                f"({self.ppm.count} pontpár)"
            )
        except Exception as e:
            self.statusBar().showMessage(f"✕ Mentési hiba: {e}")

    def _load_project_file(self, path: str):
        """JSON projekt betöltése."""
        import json, os
        project_dir = os.path.dirname(os.path.abspath(path))

        def _abs(rel_path: str) -> str:
            """Relatív képútvonal → abszolút."""
            if not rel_path:
                return ""
            p = os.path.join(project_dir, rel_path)
            return p if os.path.exists(p) else rel_path

        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            self.statusBar().showMessage(f"✕ Betöltési hiba: {e}")
            return

        # Pontpárok visszaállítása
        self.ppm.from_dict(data)

        # Képek újratöltése
        src_path = _abs(data.get("src_path", ""))
        tgt_path = _abs(data.get("tgt_path", ""))

        if src_path and os.path.exists(src_path):
            self._src_path = src_path
            self.src_canvas.load_image(src_path)
        else:
            self.statusBar().showMessage(
                f"⚠ Forrás kép nem található: {src_path}"
            )

        if tgt_path and os.path.exists(tgt_path):
            self._tgt_path = tgt_path
            self.tgt_canvas.load_image(tgt_path)
        else:
            self.statusBar().showMessage(
                f"⚠ Cél kép nem található: {tgt_path}"
            )

        if src_path and tgt_path:
            self._warp_load_images()

        self._project_path = path
        self.setWindowTitle(f"MorphStudio – {os.path.basename(path)}")
        self.statusBar().showMessage(
            f"✔ Projekt betöltve: {os.path.basename(path)}  "
            f"({self.ppm.count} pontpár)"
        )
        self._update_status()

    def _load_source(self):
        """Csak a forrás képet cseréli le."""
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getOpenFileName(
            self, "Forrás kép betöltése", "",
            "Képek (*.jpg *.jpeg *.png *.bmp *.tiff *.webp);;Minden fájl (*)"
        )
        if path:
            self._src_path = path
            self.src_canvas.load_image(path)
            self._warp_load_images()

    def _load_target(self):
        """Csak a cél képet cseréli le."""
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getOpenFileName(
            self, "Cél kép betöltése", "",
            "Képek (*.jpg *.jpeg *.png *.bmp *.tiff *.webp);;Minden fájl (*)"
        )
        if path:
            self._tgt_path = path
            self.tgt_canvas.load_image(path)
            self._warp_load_images()

    def _export_mp4(self):
        """MP4 / WebM export dialógus megnyitása."""
        if not self._src_path or not self._tgt_path:
            self.statusBar().showMessage(
                "⚠ Exportáláshoz előbb töltsd be a képeket!")
            return

        if self._warp._src is None:
            self.statusBar().showMessage(
                "⚠ A Warp engine nem inicializált – töltsd be a képeket!")
            return

        from gui.export_dialog import ExportDialog
        src_shape = self._warp._src.shape   # (H, W, C)
        dlg = ExportDialog(self._warp, src_shape, parent=self)
        dlg.exec()

    def _export_gif(self):
        """Animált GIF export dialógus megnyitása."""
        if not self._src_path or not self._tgt_path:
            self.statusBar().showMessage(
                "⚠ Exportáláshoz előbb töltsd be a képeket!")
            return
        if self._warp._src is None:
            self.statusBar().showMessage(
                "⚠ A Warp engine nem inicializált – töltsd be a képeket!")
            return

        from gui.export_dialog import GifExportDialog
        src_shape = self._warp._src.shape
        dlg = GifExportDialog(self._warp, src_shape, parent=self)
        dlg.exec()

    def _export_frames(self):
        """PNG képkocka-sorozat exportálása."""
        if not self._src_path or not self._tgt_path or self._warp._src is None:
            self.statusBar().showMessage("⚠ Exportáláshoz töltsd be a képeket!")
            return

        import os, cv2
        from PySide6.QtWidgets import QInputDialog, QFileDialog

        out_dir = QFileDialog.getExistingDirectory(
            self, "Képkocka-sorozat mentési mappája", ""
        )
        if not out_dir:
            return

        n, ok = QInputDialog.getInt(
            self, "Képkockák száma", "Hány kocka (5–500):", 60, 5, 500)
        if not ok:
            return

        self.statusBar().showMessage(f"⏳ {n} képkocka renderelése…")
        from core.export_engine import ExportEngine, ExportSettings
        eng = ExportEngine(self._warp)
        settings = ExportSettings(n_frames=n, direction="forward")
        frames = eng._render_frames(settings, None)

        for i, frame in enumerate(frames):
            bgr = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
            path = os.path.join(out_dir, f"frame_{i:04d}.png")
            cv2.imwrite(path, bgr)

        self.statusBar().showMessage(
            f"✔ {len(frames)} PNG képkocka mentve ide: {out_dir}"
        )

    def _show_shortcuts(self):
        from PySide6.QtWidgets import QMessageBox
        msg = QMessageBox(self)
        msg.setWindowTitle("Gyorsbillentyűk")
        msg.setStyleSheet("QLabel { color: #ccd; } QMessageBox { background: #0d1117; }")
        msg.setText(
            "<b style='color:#00ccff'>MorphStudio – Gyorsbillentyűk</b><br><br>"
            "<table cellspacing='6'>"
            "<tr><td><b>Ctrl+W</b></td><td>Varázsló – képek betöltése</td></tr>"
            "<tr><td><b>Ctrl+A</b></td><td>Igazítás alkalmazása</td></tr>"
            "<tr><td><b>Ctrl+Z</b></td><td>Visszavonás</td></tr>"
            "<tr><td><b>Ctrl+Y</b></td><td>Újra</td></tr>"
            "<tr><td><b>Ctrl++</b></td><td>Zoom be</td></tr>"
            "<tr><td><b>Ctrl+-</b></td><td>Zoom ki</td></tr>"
            "<tr><td><b>Ctrl+0</b></td><td>Illesztés ablakba</td></tr>"
            "<tr><td><b>Enter</b></td><td>Vonal / görbe lezárása</td></tr>"
            "<tr><td><b>Escape</b></td><td>Rajzolás törlése</td></tr>"
            "<tr><td><b>Delete</b></td><td>Kijelölt pontok törlése</td></tr>"
            "<tr><td><b>Jobb klikk</b></td><td>Kontextus-menü (pont / rajzolás)</td></tr>"
            "<tr><td><b>Görgetés</b></td><td>Zoom (egér pozíciója körül)</td></tr>"
            "<tr><td><b>Középső gomb</b></td><td>Képpásztázás</td></tr>"
            "</table>"
        )
        msg.exec()

    def _show_about(self):
        from PySide6.QtWidgets import QMessageBox
        msg = QMessageBox(self)
        msg.setWindowTitle("MorphStudio – Névjegy")
        msg.setStyleSheet("QLabel { color: #ccd; } QMessageBox { background: #0d1117; }")
        msg.setText(
            "<b style='color:#00ccff; font-size:16px'>MorphStudio  v0.2</b><br><br>"
            "Pontpár-alapú képmorfoló és animáció-export eszköz.<br><br>"
            "<b>Motor:</b>  Thin-Plate Spline (TPS) RBF warping<br>"
            "<b>Igazítás:</b>  RANSAC Similarity Transform<br>"
            "<b>Auto-match:</b>  SIFT · ORB · LightGlue · LoFTR<br>"
            "<b>Export:</b>  MP4 (H.264/H.265) · WebM (VP9) · PNG sorozat<br><br>"
            "<span style='color:#557788; font-size:10px'>"
            "Fejlesztő: Sanyi  ·  2025-2026</span>"
        )
        msg.exec()
