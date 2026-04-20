"""
MorphStudio - CanvasWidget (v4)
Interaktív képszerkesztő felület pontpár-alapú megközelítéssel.

Eszközök és interakció:
  anchor  – horgánypont (piros ⊕): klikk = lerak, meglévőn klikk = azonnali drag
  point   – pont: klikk = lerak, meglévőn 200ms hold → drag
  line    – töröttvonal (ÚJ logika):
              1. klikk = csúcspont lerakás (LOKÁLIS, nem kerül PPM-be)
              2. egér mozgás = szaggatott gumivonal az utolsó csúcsig
              3. jobb klikk = helyi menü:
                   • Utolsó pont törlése
                   • Vonal kész  (csúcspontok mozgathatók, nincs felosztás)
                   • Teljesen kész  (szegmensek pontokra osztva + párosítva)
  curve   – görbe (ÚJ logika):
              1. klikk = görbe indítása (CURVE_ACTIVE)
              2. press+húzás = szegmens rajzolás; elengedés = szegmens rögzül lokálisan
              3. jobb klikk = helyi menü (mint a vonalon)
              4. Escape = rajzolás törlése (PPM nem változik)
  select  – kijelölés: klikk/rubber band; 200ms hold → drag

Valós idejű ellenpár előnézet:
  Rajzolás közben a canvas drawing_preview szignált bocsát ki a
  jelenlegi pontlistával. A főablak kiszámolja az ellenpárokat és
  set_preview() hívással adja vissza a másik canvasnak → szaggatott vonal.
"""

from __future__ import annotations
import math

from PySide6.QtWidgets import QWidget, QSizePolicy, QMenu
from PySide6.QtCore import (Qt, QPointF, QRectF, QTimer, Signal)
from PySide6.QtGui import (
    QPainter, QPen, QBrush, QColor, QPixmap,
    QFont, QFontMetrics, QPainterPath,
    QWheelEvent, QMouseEvent, QPaintEvent, QKeyEvent
)

from gui.point_pair_manager import (
    PointPairManager, PointPair, DrawingGroup,
    ANCHOR_COLOR, LINE_COLOR, LINE_PT_COLOR,
    CURVE_COLOR, AUTO_COLOR,
    ANCHOR_RADIUS, POINT_RADIUS
)
from gui.styles import BG_CANVAS, NEON_CYAN

# ── Rajzolási konstansok ─────────────────────────────────────
HOLD_MS       = 200    # ms – hold-to-drag küszöb (pont eszköz)
BLINK_MS      = 380    # ms – villogás periódus
HIT_PX        = 12     # px – kattintás érzékenység
RB_THRESHOLD  = 5      # px – rubber band indítási küszöb
DRAG_THRESH   = 5      # px – görbe: ennyi mozgás felett "drag", alatta "waypoint"
LINE_WIDTH    = 1.5    # px – összekötő vonal vastagsága (lerakott pontok)
PREVIEW_DASH  = [8, 5] # szaggatott vonal a következő pontig

# ── Rajzolás közbeni (preview) szín és vastagság ─────────────
# Mindkét canvas egyforma narancssárga – a rajzoló és az ellenpár-előnézet is
DRAW_LINE_COLOR  = "#ffaa33"   # narancssárga – vonal eszköz (rajzoló canvas)
DRAW_LINE_GLOW   = "#994400"   # glow réteg alja
DRAW_CURVE_COLOR = "#ffaa33"   # narancssárga – görbe eszköz (rajzoló canvas)
DRAW_CURVE_GLOW  = "#994400"   # glow réteg alja
DRAW_PEN_W       = 2.8         # px – preview vonal vastagsága
DRAW_GLOW_W      = 8.0         # px – glow réteg vastagsága (félátlátszó)
DRAW_RUBBER_W    = 2.0         # px – gumivonal az egérig


# ── Állapotok ───────────────────────────────────────────────
class St:
    IDLE           = "idle"
    HOLD           = "hold"           # 200ms timer fut (pont eszköz)
    DRAGGING       = "dragging"       # pont húzása
    RUBBER_BAND    = "rubber_band"    # kijelölő téglalap
    LINE_DRAWING   = "line"           # polyline rajzolás folyamatban
    LINE_VERT_DRAG = "line_vdrag"     # rögzített vonal csúcspontjának húzása
    LINE_BODY_DRAG = "line_bdrag"     # rögzített vonal testének húzása
    CURVE_ACTIVE   = "curve_active"   # görbe aktív: ≥1 pont, vár a következőre
    CURVE          = "curve"          # görbe: aktív press+drag szegmens


class CanvasWidget(QWidget):
    """
    Egy képpanel (forrás, cél vagy előnézet).
    A főablak koordinálja a két canvas közötti pontpár-logikát.
    """

    # ── Szignálok ───────────────────────────────────────────
    point_placed         = Signal(float, float, str, int) # nx, ny, tool, group_id
    pair_deleted         = Signal(int)                    # pair_id
    curve_cancelled      = Signal(int)                    # group_id (Escape törlésnél)
    stroke_placed        = Signal(list, str)              # [(nx,ny),...], mode

    # ── Vonal (polyline) szignálok ───────────────────────
    line_committed       = Signal(list)         # [(nx,ny),...] csúcsok (rajzolás vége)
    line_vertex_deleted  = Signal(int, int)     # line_id, vert_idx
    line_vertex_inserted = Signal(int, int, object)  # line_id, seg_idx, pos (tuple)
    line_vertex_selected = Signal(int, int)     # line_id, vert_idx  (-1,-1 = deselect)
    line_changed         = Signal(int)          # line_id – drag/mozgatás végén
    line_deleted         = Signal(int)          # line_id – egész vonal törlése
    line_convert         = Signal(int)          # line_id → PPM pontokká alakítás

    cursor_moved         = Signal(float, float) # norm x, y
    image_loaded         = Signal(int, int)     # w, h
    drawing_preview      = Signal(list)         # [(nx,ny),...] rajzolás preview

    def __init__(self, panel_id: str, ppm: PointPairManager, parent=None):
        super().__init__(parent)
        self.panel_id = panel_id
        self.ppm      = ppm
        self._side    = 'src' if panel_id == 'source' else 'tgt'
        self._ro      = (panel_id == 'preview')

        # Kép
        self._pixmap: QPixmap | None = None
        self._image_path: str = ""

        # Nézet
        self._zoom   = 1.0
        self._offset = QPointF(0, 0)
        self._pan_start: QPointF | None = None

        # Aktív eszköz
        self._tool = 'point'

        # Állapotgép
        self._state = St.IDLE

        # Hold-to-drag (pont eszköz)
        self._hold_timer  = QTimer(self)
        self._hold_timer.setSingleShot(True)
        self._hold_timer.timeout.connect(self._on_hold_fired)
        self._hold_pair_id = -1
        self._press_pos    = QPointF()

        # Villogó keret
        self._blink_timer = QTimer(self)
        self._blink_timer.timeout.connect(self._on_blink)
        self._blink_on    = False

        # Rubber band
        self._rb_start = QPointF()
        self._rb_end   = QPointF()

        # Jobb gombos pan
        self._rpan_start:   QPointF | None = None  # press pozíció
        self._rpan_active:  bool = False            # valódi húzás indult-e

        # ── Vonal (polyline) – rajzolás közbeni lokális puffer ──
        self._line_group_id    = -1
        self._line_vertices:   list[tuple] = []   # klikkel lerakott csúcspontok
        self._line_last_norm:  tuple | None = None
        self._line_mouse_norm: tuple | None = None

        # ── Rögzített vonal – szerkesztési állapot ─────────────
        self._sel_line_id:     int   = -1    # kijelölt vonal id (-1 = nincs)
        self._sel_vert_idx:    int   = -1    # kijelölt csúcspont index
        self._psel_line_id:    int   = -1    # partner canvas kijelölt vonala
        self._psel_vert_idx:   int   = -1    # partner canvas kijelölt csúcsa
        self._body_drag_line:  object = None # LINE_BODY_DRAG: húzott vonal
        self._body_drag_start: tuple | None = None  # húzás kezdőpozíciója (norm)
        self._body_drag_snap:  list  = []    # csúcspontok pillanatkép a húzás előtt

        # ── Görbe – LOKÁLIS puffer ────────────────────────────
        self._curve_group_id   = -1               # csak visszafelé-compat. (nem használt)
        self._curve_committed: list[tuple] = []   # rögzített pontok (minden szegmens)
        self._curve_segments:  list[list] = []    # szegmensenként külön (utolsó törléshez)
        self._curve_seg_w:     list[QPointF] = [] # jelenlegi drag szegmens (widget)
        self._curve_seg_n:     list[tuple] = []   # jelenlegi drag szegmens (norm)
        self._curve_preview_counter = 0            # throttle

        # ── Ellenpár előnézet (főablak állítja) ──────────────
        self._preview_norm: list[tuple] = []

        # ── Tartós vonal objektumok (főablak állítja) ────────
        self._persistent_lines: list = []   # LineObject-ek listája

        # ── Horgánypont – kétlépéses lerakás ─────────────────
        self._anchor_locked:       bool        = False  # ha True: kattintás tiltva
        self._pending_anchor_norm: tuple | None = None  # lerakott, de még nem párba vitt pont

        # Widget beállítások
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(200, 150)
        self.setStyleSheet(f"background-color: {BG_CANVAS}; border-radius: 6px;")

        self.ppm.pairs_changed.connect(self.update)
        self.ppm.selection_changed.connect(self.update)

    # ────────────────────────────────────────────────────────
    # PUBLIKUS API
    # ────────────────────────────────────────────────────────

    def load_image(self, path: str):
        px = QPixmap(path)
        if px.isNull():
            return
        self._pixmap = px
        self._image_path = path
        self.zoom_fit()
        self.image_loaded.emit(px.width(), px.height())
        self.update()

    def set_tool(self, tool: str):
        self._cancel_current_drawing()
        self._tool = tool
        self._anchor_locked       = False
        self._pending_anchor_norm = None
        cursors = {
            'anchor': Qt.CrossCursor,
            'point':  Qt.CrossCursor,
            'line':   Qt.CrossCursor,
            'curve':  Qt.CrossCursor,
            'select': Qt.ArrowCursor,
        }
        self.setCursor(cursors.get(tool, Qt.CrossCursor))

    def setReadOnly(self, ro: bool):
        self._ro = ro

    def set_pixmap_direct(self, pixmap):
        """QPixmap közvetlen beállítása fájl I/O nélkül – morph preview frissítéshez."""
        if pixmap is None or pixmap.isNull():
            return
        first_load = self._pixmap is None
        self._pixmap = pixmap
        if first_load:
            self.zoom_fit()
        self.update()

    def set_preview(self, pts: list):
        """Ellenpár előnézeti pontok beállítása – a főablak hívja."""
        self._preview_norm = pts
        self.update()

    def zoom(self, factor: float):
        self._zoom = max(0.05, min(self._zoom * factor, 20.0))
        self.update()

    def zoom_fit(self):
        if self._pixmap is None:
            return
        w, h = self.width(), self.height()
        if w <= 0 or h <= 0:
            return
        self._zoom = min(w / self._pixmap.width(),
                         h / self._pixmap.height()) * 0.95
        self._offset = QPointF(
            (w - self._pixmap.width()  * self._zoom) / 2,
            (h - self._pixmap.height() * self._zoom) / 2
        )
        self.update()

    def set_line_group_id(self, gid: int):
        self._line_group_id = gid

    def set_curve_group_id(self, gid: int):
        self._curve_group_id = gid

    def set_persistent_lines(self, lines: list):
        """Tartós vonal objektumok beállítása (főablak hívja minden változáskor)."""
        self._persistent_lines = lines
        self.update()

    def set_line_selection(self, line_id: int, vert_idx: int):
        """Kijelölt csúcspont beállítása ezen a canvason (főablak hívja)."""
        self._sel_line_id  = line_id
        self._sel_vert_idx = vert_idx
        self.update()

    def set_partner_line_selection(self, line_id: int, vert_idx: int):
        """A másik canvas kijelölt csúcspontjának jelzése (párpont kiemeléshez)."""
        self._psel_line_id  = line_id
        self._psel_vert_idx = vert_idx
        self.update()

    # ── Vonal hit-teszt segédek (belső) ─────────────────────

    def _get_persistent_line(self, line_id: int):
        """Vonal objektum keresése id alapján."""
        for line in self._persistent_lines:
            if line.id == line_id:
                return line
        return None

    def _hit_line_vertex(self, nx: float, ny: float) -> tuple:
        """Legközelebbi vonal-csúcspont keresése a kattintás közelében.
        Visszatér: (line_object, vertex_index) vagy (None, -1)."""
        r = self._hit_r_norm() * 1.8
        for line in self._persistent_lines:
            verts = line.src_verts if self._side == 'src' else line.tgt_verts
            for i, (vx, vy) in enumerate(verts):
                if abs(nx - vx) < r and abs(ny - vy) < r:
                    return line, i
        return None, -1

    def _hit_line_segment(self, nx: float, ny: float) -> tuple:
        """Vonal szakaszán való kattintás keresése (csúcsokon kívül).
        Visszatér: (line_object, seg_idx) vagy (None, -1)."""
        if not self._persistent_lines or self._pixmap is None:
            return None, -1
        threshold_px = HIT_PX * 2.5
        wp = self._n2w(nx, ny)
        for line in self._persistent_lines:
            verts = line.src_verts if self._side == 'src' else line.tgt_verts
            for i in range(len(verts) - 1):
                w1 = self._n2w(*verts[i])
                w2 = self._n2w(*verts[i + 1])
                dist = self._pt_seg_dist(wp, w1, w2)
                if dist < threshold_px:
                    # Csúcsok előnyt élveznek – ne találja el a végpontot
                    if (wp - w1).manhattanLength() > HIT_PX and \
                       (wp - w2).manhattanLength() > HIT_PX:
                        return line, i
        return None, -1

    @staticmethod
    def _pt_seg_dist(p: QPointF, a: QPointF, b: QPointF) -> float:
        """Pont–szakasz távolság pixel koordinátában."""
        dx, dy = b.x() - a.x(), b.y() - a.y()
        if dx == 0 and dy == 0:
            return math.hypot(p.x() - a.x(), p.y() - a.y())
        t = max(0.0, min(1.0,
            ((p.x() - a.x()) * dx + (p.y() - a.y()) * dy) / (dx * dx + dy * dy)))
        return math.hypot(p.x() - (a.x() + t * dx), p.y() - (a.y() + t * dy))

    def set_anchor_locked(self, locked: bool):
        """
        Kétlépéses horgánypont-lerakás: ha locked=True, ezen a canvas-on
        nem lehet új horgánypontot lerakni (zárolt oldal vizuális jelzéssel).
        """
        self._anchor_locked = locked
        self.update()

    def set_pending_anchor(self, norm_pos: tuple | None):
        """
        A kattintott, de párba még nem helyezett horgánypont jelölőjét
        állítja be ezen a canvas-on (None = törlés).
        """
        self._pending_anchor_norm = norm_pos
        self.update()

    # ────────────────────────────────────────────────────────
    # KOORDINÁTA KONVERZIÓK
    # ────────────────────────────────────────────────────────

    def _w2n(self, wp: QPointF) -> tuple[float, float]:
        if self._pixmap is None:
            return 0.0, 0.0
        ix = (wp.x() - self._offset.x()) / (self._pixmap.width()  * self._zoom)
        iy = (wp.y() - self._offset.y()) / (self._pixmap.height() * self._zoom)
        return (max(0.0, min(1.0, ix)),
                max(0.0, min(1.0, iy)))

    def _n2w(self, nx: float, ny: float) -> QPointF:
        if self._pixmap is None:
            return QPointF()
        return QPointF(
            nx * self._pixmap.width()  * self._zoom + self._offset.x(),
            ny * self._pixmap.height() * self._zoom + self._offset.y()
        )

    def _hit_r_norm(self) -> float:
        if self._pixmap is None:
            return 0.03
        return HIT_PX / (self._pixmap.width() * self._zoom)

    # ────────────────────────────────────────────────────────
    # FESTÉS
    # ────────────────────────────────────────────────────────

    def paintEvent(self, _: QPaintEvent):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)

        p.fillRect(self.rect(), QColor(BG_CANVAS))

        if self._pixmap:
            img_rect = QRectF(
                self._offset.x(), self._offset.y(),
                self._pixmap.width()  * self._zoom,
                self._pixmap.height() * self._zoom
            )
            p.drawPixmap(img_rect, self._pixmap, QRectF(self._pixmap.rect()))
            p.setPen(QPen(QColor("#222"), 1))
            p.drawRect(img_rect)

        if not self._ro:
            self._paint_persistent_lines(p)  # rögzített vonal objektumok
            self._paint_preview_overlay(p)   # ellenpár előnézet (szaggatott)
            self._paint_groups(p)
            self._paint_points(p)
            self._paint_pending_anchor(p)    # kétlépéses: várakozó pont
            self._paint_line_preview(p)      # vonal rajzolás közben
            self._paint_curve_segment(p)     # görbe rajzolás közben
            self._paint_rubber_band(p)       # kijelölő téglalap
        else:
            self._paint_preview_hint(p)

        # Horgánypont-eszköz: zárolt oldal jelzése (legfelül, mindent takar)
        if self._anchor_locked and self._tool == 'anchor':
            overlay = QColor("#000000")
            overlay.setAlpha(80)
            p.fillRect(self.rect(), overlay)
            p.setPen(QColor("#ff6600"))
            p.setFont(QFont("Segoe UI", 11, QFont.Bold))
            p.drawText(self.rect(), Qt.AlignCenter,
                       "⏳  Várakozás…\nA másik képre kattints")

        p.end()

    def _paint_preview_overlay(self, p: QPainter):
        """Ellenpár előnézet – szaggatott vonal a másik oldal jósolt pozícióival."""
        pts = self._preview_norm
        if not pts:
            return
        wpts = [self._n2w(*pt) for pt in pts]

        # Glow réteg
        glow_c = QColor("#ff8800")
        glow_c.setAlpha(45)
        pen_glow = QPen(glow_c, 6.0, Qt.DashLine)
        pen_glow.setDashPattern([6, 5])
        p.setPen(pen_glow)
        for i in range(1, len(wpts)):
            p.drawLine(wpts[i - 1], wpts[i])

        # Szaggatott fővonal (narancssárga – kontrasztban a kék/lila rajzolással)
        pen = QPen(QColor("#ffaa33"), 1.6, Qt.DashLine)
        pen.setDashPattern([6, 5])
        p.setPen(pen)
        for i in range(1, len(wpts)):
            p.drawLine(wpts[i - 1], wpts[i])

        # Kis előnézeti körök
        p.setPen(QPen(QColor("#ffaa33"), 1.2))
        p.setBrush(QBrush(QColor("#332200")))
        for wp in wpts:
            p.drawEllipse(wp, 4.0, 4.0)

    def _paint_groups(self, p: QPainter):
        """Összekötő vonalak csoportokon belül."""
        for gid, grp in self.ppm._groups.items():
            pts = self.ppm.get_pairs_in_group(gid)
            if len(pts) < 2:
                continue
            coords = []
            for pair in pts:
                coord = pair.src if self._side == 'src' else pair.tgt
                coords.append(self._n2w(*coord))
            pen = QPen(QColor(grp.line_color), LINE_WIDTH)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            for i in range(1, len(coords)):
                p.drawLine(coords[i - 1], coords[i])

    def _paint_points(self, p: QPainter):
        """Az összes pontpár megjelenítése."""
        blink = self._blink_on

        for pair in self.ppm.pairs:
            coord = pair.src if self._side == 'src' else pair.tgt
            wpt   = self._n2w(*coord)
            base_r = pair.radius
            color  = QColor(pair.display_color)

            is_this_dragging = (
                self._state == St.DRAGGING and self._hold_pair_id == pair.id
            )
            selected_or_dragging = pair.selected or is_this_dragging
            r = base_r + 4 if is_this_dragging else base_r

            # Villogó / drag keret
            if selected_or_dragging and blink:
                glow = QColor(color)
                glow.setAlpha(200)
                p.setPen(QPen(glow, 2.5))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(wpt, r + 5, r + 5)

            if pair.is_anchor:
                pen_w = 3.0 if is_this_dragging else 2.5
                p.setPen(QPen(color, pen_w))
                p.setBrush(QBrush(QColor("#330000")))
                p.drawEllipse(wpt, r, r)
                arm = r - 3
                p.drawLine(QPointF(wpt.x() - arm, wpt.y()),
                           QPointF(wpt.x() + arm, wpt.y()))
                p.drawLine(QPointF(wpt.x(), wpt.y() - arm),
                           QPointF(wpt.x(), wpt.y() + arm))
            else:
                pen_w = 2.0 if is_this_dragging else 1.5
                p.setPen(QPen(color.darker(130), pen_w))
                p.setBrush(QBrush(color))
                p.drawEllipse(wpt, r, r)

            self._draw_label(p, wpt, pair, r)

    def _draw_label(self, p: QPainter, wpt: QPointF, pair: PointPair,
                    draw_r: int | None = None):
        icons = {'anchor': '⚓', 'auto': '🤖', 'line': '', 'curve': ''}
        icon  = icons.get(pair.point_type, '')
        text  = f"{icon}{pair.id + 1}"

        font = QFont("Segoe UI", 8, QFont.Bold)
        p.setFont(font)
        fm  = QFontMetrics(font)
        tw  = fm.horizontalAdvance(text)
        pad = 3

        r_off = draw_r if draw_r is not None else pair.radius
        lx = wpt.x() + r_off + 4
        ly = wpt.y() + 4

        bg = QColor("#0d0d0d")
        bg.setAlpha(180)
        p.setBrush(QBrush(bg))
        p.setPen(QPen(QColor(pair.display_color), 1))
        p.drawRoundedRect(QRectF(lx - pad, ly - fm.ascent() - pad,
                                  tw + pad * 2, fm.height() + pad), 3, 3)
        p.setPen(QColor(pair.display_color))
        p.drawText(QPointF(lx, ly), text)

    def _paint_line_preview(self, p: QPainter):
        """Polyline: lerakott csúcsok + összekötő vonalak + szaggatott gumivonal az egérig."""
        if self._state != St.LINE_DRAWING:
            return
        verts = self._line_vertices
        if not verts:
            return

        wpts = [self._n2w(*v) for v in verts]

        # ── Összekötő vonalak: glow + élénk fővonal ──────────
        if len(wpts) >= 2:
            # 1. Glow réteg (szélesebb, félátlátszó)
            glow_c = QColor(DRAW_LINE_GLOW)
            glow_c.setAlpha(80)
            pen_glow = QPen(glow_c, DRAW_GLOW_W)
            pen_glow.setCapStyle(Qt.RoundCap)
            p.setPen(pen_glow)
            for i in range(1, len(wpts)):
                p.drawLine(wpts[i - 1], wpts[i])
            # 2. Fővonal
            pen = QPen(QColor(DRAW_LINE_COLOR), DRAW_PEN_W)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            for i in range(1, len(wpts)):
                p.drawLine(wpts[i - 1], wpts[i])

        # ── Csúcspontok ───────────────────────────────────────
        for i, wp in enumerate(wpts):
            r = POINT_RADIUS + 1
            # Glow
            glow_c = QColor(DRAW_LINE_COLOR)
            glow_c.setAlpha(60)
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(glow_c))
            p.drawEllipse(wp, r + 4, r + 4)
            # Pont
            p.setPen(QPen(QColor(DRAW_LINE_COLOR), 1.5))
            p.setBrush(QBrush(QColor("#ffffff") if i == len(wpts) - 1 else QColor(LINE_PT_COLOR)))
            p.drawEllipse(wp, r, r)

        # ── Gumivonal az utolsó csúcstól az egérig ───────────
        if self._line_last_norm is not None and self._line_mouse_norm is not None:
            start = self._n2w(*self._line_last_norm)
            end   = self._n2w(*self._line_mouse_norm)
            # Glow
            glow_c = QColor(DRAW_LINE_GLOW)
            glow_c.setAlpha(60)
            pen_glow = QPen(glow_c, DRAW_GLOW_W * 0.7, Qt.DashLine)
            pen_glow.setDashPattern(PREVIEW_DASH)
            p.setPen(pen_glow)
            p.drawLine(start, end)
            # Szaggatott fővonal
            pen = QPen(QColor(DRAW_LINE_COLOR), DRAW_RUBBER_W, Qt.DashLine)
            pen.setDashPattern(PREVIEW_DASH)
            p.setPen(pen)
            p.drawLine(start, end)
            # Előnézeti kör az egérnél (célkereszt)
            p.setPen(QPen(QColor(DRAW_LINE_COLOR), 1.5))
            p.setBrush(QBrush(QColor("#ffffff")))
            p.drawEllipse(end, POINT_RADIUS, POINT_RADIUS)

    def _paint_curve_segment(self, p: QPainter):
        """Görbe: a jelenlegi drag szegmens + commit-olt pontok vonala."""
        if self._state not in (St.CURVE_ACTIVE, St.CURVE):
            return
        all_pts = list(self._curve_committed) + self._curve_seg_n
        if len(all_pts) < 2:
            return
        wpts = [self._n2w(*pt) for pt in all_pts]

        # ── Glow réteg ────────────────────────────────────────
        glow_c = QColor(DRAW_CURVE_GLOW)
        glow_c.setAlpha(90)
        pen_glow = QPen(glow_c, DRAW_GLOW_W)
        pen_glow.setCapStyle(Qt.RoundCap)
        p.setPen(pen_glow)
        for i in range(1, len(wpts)):
            p.drawLine(wpts[i - 1], wpts[i])

        # ── Fővonal ───────────────────────────────────────────
        pen = QPen(QColor(DRAW_CURVE_COLOR), DRAW_PEN_W)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        for i in range(1, len(wpts)):
            p.drawLine(wpts[i - 1], wpts[i])

        # ── Görbe kezdőpontja + jelenlegi kurzornál jelölő ────
        if all_pts:
            wp0 = self._n2w(*all_pts[0])
            glow_c2 = QColor(DRAW_CURVE_COLOR)
            glow_c2.setAlpha(60)
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(glow_c2))
            p.drawEllipse(wp0, POINT_RADIUS + 4, POINT_RADIUS + 4)
            p.setPen(QPen(QColor(DRAW_CURVE_COLOR), 1.5))
            p.setBrush(QBrush(QColor(LINE_PT_COLOR)))
            p.drawEllipse(wp0, POINT_RADIUS + 1, POINT_RADIUS + 1)
        if len(all_pts) > 1:
            wpe = self._n2w(*all_pts[-1])
            p.setPen(QPen(QColor(DRAW_CURVE_COLOR), 1.5))
            p.setBrush(QBrush(QColor("#ffffff")))
            p.drawEllipse(wpe, POINT_RADIUS, POINT_RADIUS)

    def _paint_rubber_band(self, p: QPainter):
        if self._state != St.RUBBER_BAND:
            return
        rect = QRectF(self._rb_start, self._rb_end).normalized()
        fill = QColor(NEON_CYAN)
        fill.setAlpha(20)
        p.setBrush(QBrush(fill))
        p.setPen(QPen(QColor(NEON_CYAN), 1, Qt.DashLine))
        p.drawRect(rect)

    def _paint_persistent_lines(self, p: QPainter):
        """Rögzített vonal objektumok festése, kijelölési állapottal."""
        if not self._persistent_lines:
            return
        for line in self._persistent_lines:
            verts = line.src_verts if self._side == 'src' else line.tgt_verts
            if len(verts) < 2:
                continue
            wpts = [self._n2w(*v) for v in verts]
            is_sel_line  = (line.id == self._sel_line_id)
            is_psel_line = (line.id == self._psel_line_id)

            # ── Vonal glow ────────────────────────────────────
            glow_c = QColor(DRAW_LINE_GLOW)
            glow_c.setAlpha(90 if is_sel_line else 60)
            pen_glow = QPen(glow_c, DRAW_GLOW_W * (1.4 if is_sel_line else 1.0))
            pen_glow.setCapStyle(Qt.RoundCap)
            p.setPen(pen_glow)
            for i in range(1, len(wpts)):
                p.drawLine(wpts[i - 1], wpts[i])

            # ── Fővonal ───────────────────────────────────────
            pen_w = DRAW_PEN_W * (1.5 if is_sel_line else 1.0)
            pen = QPen(QColor(DRAW_LINE_COLOR), pen_w)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            for i in range(1, len(wpts)):
                p.drawLine(wpts[i - 1], wpts[i])

            # ── Csúcspontok ───────────────────────────────────
            for i, wp in enumerate(wpts):
                is_endpoint = (i == 0 or i == len(wpts) - 1)
                is_selected = is_sel_line  and i == self._sel_vert_idx
                is_partner  = is_psel_line and i == self._psel_vert_idx

                if is_selected:
                    # Kijelölt csúcs: nagy, fehér glow + narancssárga
                    r = POINT_RADIUS + 6
                    gl = QColor("#ffffff"); gl.setAlpha(80)
                    p.setPen(Qt.NoPen); p.setBrush(QBrush(gl))
                    p.drawEllipse(wp, r + 7, r + 7)
                    p.setPen(QPen(QColor("#ffffff"), 2.2))
                    p.setBrush(QBrush(QColor(DRAW_LINE_COLOR)))
                    p.drawEllipse(wp, r, r)
                elif is_partner:
                    # Partner csúcs (másik canvas kijelölte): sárga szaggatott gyűrű
                    r = POINT_RADIUS + 4
                    p.setPen(Qt.NoPen)
                    p.setBrush(QBrush(QColor("#ffee44")))
                    p.drawEllipse(wp, r, r)
                    pen_d = QPen(QColor("#ffee44"), 1.5, Qt.DashLine)
                    pen_d.setDashPattern([3, 3])
                    p.setPen(pen_d); p.setBrush(Qt.NoBrush)
                    p.drawEllipse(wp, r + 6, r + 6)
                else:
                    # Normál csúcs
                    r = POINT_RADIUS + 2 if is_endpoint else POINT_RADIUS
                    glow2 = QColor(DRAW_LINE_COLOR); glow2.setAlpha(50)
                    p.setPen(Qt.NoPen); p.setBrush(QBrush(glow2))
                    p.drawEllipse(wp, r + 4, r + 4)
                    p.setPen(QPen(QColor(DRAW_LINE_COLOR), 1.8))
                    fill = QColor("#ffffff") if is_endpoint else QColor(DRAW_LINE_GLOW)
                    p.setBrush(QBrush(fill))
                    p.drawEllipse(wp, r, r)

            # ── Vonal ID felirat ──────────────────────────────
            if wpts:
                lp = wpts[0]
                p.setFont(QFont("Segoe UI", 8, QFont.Bold))
                p.setPen(QColor(DRAW_LINE_COLOR))
                p.drawText(QPointF(lp.x() + POINT_RADIUS + 3,
                                   lp.y() - POINT_RADIUS - 2),
                           f"L{line.id + 1}")

    def _paint_pending_anchor(self, p: QPainter):
        """
        Kétlépéses horgánypont-lerakás: az első kattintás utáni várakozó pont.
        Narancssárgán villogó ⊕ jelölő, a tényleges lerakás előtt.
        """
        if self._pending_anchor_norm is None:
            return
        wp = self._n2w(*self._pending_anchor_norm)
        r = ANCHOR_RADIUS + 2
        # Háttér kör
        bg = QColor("#331100")
        bg.setAlpha(200)
        p.setBrush(QBrush(bg))
        p.setPen(QPen(QColor("#ff8800"), 2.5))
        p.drawEllipse(wp, r, r)
        # Keresztvonal (⊕)
        arm = r - 3
        p.drawLine(QPointF(wp.x() - arm, wp.y()), QPointF(wp.x() + arm, wp.y()))
        p.drawLine(QPointF(wp.x(), wp.y() - arm), QPointF(wp.x(), wp.y() + arm))
        # Szaggatott külső jelölő (figyelem-kör)
        pen = QPen(QColor("#ff8800"), 1.2, Qt.DashLine)
        pen.setDashPattern([4, 3])
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(wp, r + 7, r + 7)

    def _paint_preview_hint(self, p: QPainter):
        if self._pixmap is None:
            p.setPen(QColor("#333"))
            p.setFont(QFont("Segoe UI", 13))
            p.drawText(self.rect(), Qt.AlignCenter,
                       "Morph előnézet\n(pontpárok megadása után)")

    # ────────────────────────────────────────────────────────
    # EGÉR ESEMÉNYEK
    # ────────────────────────────────────────────────────────

    def mousePressEvent(self, ev: QMouseEvent):
        pos  = ev.position()

        # Pan mindkét módban engedélyezett (readonly is)
        if ev.button() == Qt.MiddleButton:
            self._pan_start = pos
            self.setCursor(Qt.ClosedHandCursor)
            return

        if ev.button() == Qt.RightButton:
            # Jobb gomb: pan indul (húzásnál), klikknél a szokásos törlés/mégse
            self._rpan_start  = pos
            self._rpan_active = False
            return

        if self._ro:
            return

        norm = self._w2n(pos)
        if ev.button() == Qt.LeftButton:
            self._press_pos = pos
            self._handle_left_press(pos, norm)

    def _handle_left_press(self, pos: QPointF, norm: tuple):
        nx, ny = norm

        if self._tool == 'select':
            self._handle_select_press(pos, nx, ny)

        elif self._tool == 'anchor':
            if self._anchor_locked:
                return  # Ez az oldal éppen zárolt – a másik vár kattintásra
            pid = self.ppm.hit_test(self._side, nx, ny, self._hit_r_norm())
            if pid is not None:
                # Azonnali drag meglévő ponton
                self.ppm.select_only(pid)
                self._hold_pair_id = pid
                self._state = St.DRAGGING
                self._blink_timer.start(BLINK_MS)
                self.setCursor(Qt.ClosedHandCursor)
            else:
                self._place_single_point(nx, ny)

        elif self._tool == 'point':
            pid = self.ppm.hit_test(self._side, nx, ny, self._hit_r_norm())
            if pid is not None:
                # 200ms hold → drag
                self._hold_pair_id = pid
                self._state = St.HOLD
                self._hold_timer.start(HOLD_MS)
            else:
                self._place_single_point(nx, ny)

        elif self._tool == 'line':
            if self._state == St.IDLE:
                # 1. Rögzített vonal csúcspontján → azonnali húzás
                hit_line, hit_vidx = self._hit_line_vertex(nx, ny)
                if hit_line is not None:
                    self._sel_line_id   = hit_line.id
                    self._sel_vert_idx  = hit_vidx
                    self._state = St.LINE_VERT_DRAG
                    self.setCursor(Qt.ClosedHandCursor)
                    self.line_vertex_selected.emit(hit_line.id, hit_vidx)
                    self.update()
                    return
                # 2. Rögzített vonal szakaszán → egész vonal húzás
                hit_line2, _sidx = self._hit_line_segment(nx, ny)
                if hit_line2 is not None:
                    verts = (hit_line2.src_verts if self._side == 'src'
                             else hit_line2.tgt_verts)
                    self._body_drag_line  = hit_line2
                    self._body_drag_start = norm
                    self._body_drag_snap  = list(verts)
                    self._state = St.LINE_BODY_DRAG
                    self.setCursor(Qt.ClosedHandCursor)
                    self.update()
                    return
                # 3. Üres területre klikk → szelekció törlése
                if self._sel_line_id >= 0:
                    self._sel_line_id  = -1
                    self._sel_vert_idx = -1
                    self.line_vertex_selected.emit(-1, -1)
                    self.update()
            # 4. Vonal rajzolás (IDLE → LINE_DRAWING, vagy LINE_DRAWING → új csúcs)
            self._handle_line_click(nx, ny)

        elif self._tool == 'curve':
            if self._state == St.IDLE:
                # IDLE: ha meglévő ponton kattintunk → 200ms hold-to-drag
                pid = self.ppm.hit_test(self._side, nx, ny, self._hit_r_norm())
                if pid is not None:
                    self._hold_pair_id = pid
                    self._state = St.HOLD
                    self._hold_timer.start(HOLD_MS)
                    return
                # Első pont: görbe indítása (LOKÁLIS, nem emittálunk PPM-be)
                self._state = St.CURVE_ACTIVE
                self._curve_committed = [(nx, ny)]
                self._curve_segments  = []          # szegmensek listája
                self._curve_seg_w = []
                self._curve_seg_n = []
                self.drawing_preview.emit(list(self._curve_committed))
                self.update()
            elif self._state == St.CURVE_ACTIVE:
                # Press: lehet drag vagy waypoint – eldől a mouseMoveEvent/Release-ben
                self._curve_seg_w = [pos]
                self._curve_seg_n = [(nx, ny)]
                self._state = St.CURVE
                self.update()

    def mouseMoveEvent(self, ev: QMouseEvent):
        pos  = ev.position()
        norm = self._w2n(pos)
        self.cursor_moved.emit(*norm)

        # Közép gombos pan
        if self._pan_start is not None:
            d = pos - self._pan_start
            self._offset += d
            self._pan_start = pos
            self.update()
            return

        # Jobb gombos pan
        if self._rpan_start is not None:
            d = (pos - self._rpan_start).manhattanLength()
            if self._rpan_active or d > RB_THRESHOLD:
                if not self._rpan_active:
                    self._rpan_active = True
                    self.setCursor(Qt.ClosedHandCursor)
                self._offset += pos - self._rpan_start
                self._rpan_start = pos
                self.update()
                return

        if self._ro:
            return

        if self._state == St.DRAGGING:
            if self._side == 'src':
                self.ppm.update_src(self._hold_pair_id, norm)
            else:
                self.ppm.update_tgt(self._hold_pair_id, norm)

        elif self._state == St.LINE_VERT_DRAG:
            line = self._get_persistent_line(self._sel_line_id)
            if line is not None:
                verts = line.src_verts if self._side == 'src' else line.tgt_verts
                if 0 <= self._sel_vert_idx < len(verts):
                    verts[self._sel_vert_idx] = norm
            self.update()

        elif self._state == St.LINE_BODY_DRAG:
            if self._body_drag_line is not None and self._body_drag_start is not None:
                verts = (self._body_drag_line.src_verts if self._side == 'src'
                         else self._body_drag_line.tgt_verts)
                dx = norm[0] - self._body_drag_start[0]
                dy = norm[1] - self._body_drag_start[1]
                for i, (bx, by) in enumerate(self._body_drag_snap):
                    verts[i] = (max(0.0, min(1.0, bx + dx)),
                                max(0.0, min(1.0, by + dy)))
            self.update()

        elif self._state == St.HOLD:
            d = (pos - self._press_pos).manhattanLength()
            if d > RB_THRESHOLD and self._hold_pair_id < 0:
                self._hold_timer.stop()
                self._state = St.RUBBER_BAND
                self._rb_start = self._press_pos
                self._rb_end   = pos
                self.update()

        elif self._state == St.RUBBER_BAND:
            self._rb_end = pos
            self.update()

        elif self._state == St.LINE_DRAWING:
            self._line_mouse_norm = norm
            # Előnézet: összes pont + egér pozíció
            preview = list(self._line_vertices) + [norm]
            self.drawing_preview.emit(preview)
            self.update()

        # ── Kurzor visszajelzés vonal eszköznél (IDLE) ────────
        if (self._tool == 'line' and self._state == St.IDLE
                and not self._ro and self._rpan_start is None):
            hl, _vi = self._hit_line_vertex(*norm)
            if hl is not None:
                self.setCursor(Qt.SizeAllCursor)
            else:
                hl2, _si = self._hit_line_segment(*norm)
                self.setCursor(Qt.OpenHandCursor if hl2 is not None
                               else Qt.CrossCursor)

        elif self._state == St.CURVE:
            # Drag szegmens pontgyűjtés – csak képen belüli pozíciók
            lpos = self._curve_seg_w
            if not lpos or (pos - lpos[-1]).manhattanLength() > 3:
                # Nyers (nem clampelt) koordináta ellenőrzés – képen kívüli pontokat kizárjuk
                in_bounds = True
                if self._pixmap is not None:
                    raw_ix = (pos.x() - self._offset.x()) / (self._pixmap.width()  * self._zoom)
                    raw_iy = (pos.y() - self._offset.y()) / (self._pixmap.height() * self._zoom)
                    in_bounds = 0.0 <= raw_ix <= 1.0 and 0.0 <= raw_iy <= 1.0
                if in_bounds:
                    self._curve_seg_w.append(pos)
                    self._curve_seg_n.append(norm)
                    # Throttled preview
                    self._curve_preview_counter += 1
                    if self._curve_preview_counter % 4 == 0:
                        preview = list(self._curve_committed) + self._curve_seg_n[::2]
                        self.drawing_preview.emit(preview)
                self.update()

    def mouseReleaseEvent(self, ev: QMouseEvent):
        pos = ev.position()

        if ev.button() == Qt.MiddleButton:
            self._pan_start = None
            self.setCursor(Qt.CrossCursor if self._tool != 'select'
                           else Qt.ArrowCursor)
            return

        if ev.button() == Qt.RightButton:
            was_pan = self._rpan_active
            self._rpan_start  = None
            self._rpan_active = False
            self.setCursor(Qt.CrossCursor if self._tool != 'select'
                           else Qt.ArrowCursor)
            if not was_pan and not self._ro:
                # Nem húzás volt → eredeti jobb-klikk (törlés / görbe mégse)
                norm = self._w2n(pos)
                self._handle_right_click(pos, *norm)
            return

        if self._ro or ev.button() != Qt.LeftButton:
            return

        if self._state == St.LINE_VERT_DRAG:
            # Csúcspont húzás vége → jelezze a főablaknak, maradjon kijelölve
            self.line_changed.emit(self._sel_line_id)
            self._state = St.IDLE
            self.setCursor(Qt.SizeAllCursor)  # marad, mert a pont kijelölve van
            self.update()

        elif self._state == St.LINE_BODY_DRAG:
            if self._body_drag_line is not None:
                self.line_changed.emit(self._body_drag_line.id)
            self._body_drag_line  = None
            self._body_drag_start = None
            self._body_drag_snap  = []
            self._state = St.IDLE
            self.setCursor(Qt.CrossCursor)
            self.update()

        elif self._state == St.HOLD:
            self._hold_timer.stop()
            hit = self._hold_pair_id
            if hit < 0:
                self.ppm.deselect_all()
            else:
                self.ppm.select_only(hit)
            self._state = St.IDLE
            self._hold_pair_id = -1

        elif self._state == St.DRAGGING:
            self._blink_timer.stop()
            self._blink_on = False
            self._state = St.IDLE
            self._hold_pair_id = -1
            self.update()

        elif self._state == St.RUBBER_BAND:
            n0 = self._w2n(self._rb_start)
            n1 = self._w2n(self._rb_end)
            self.ppm.select_in_rect(self._side, *n0, *n1)
            self._state = St.IDLE
            self.update()

        elif self._state == St.CURVE:
            # Szegmens befejezése: drag volt vagy csak waypoint?
            moved = (pos - self._press_pos).manhattanLength()
            raw_n = self._curve_seg_n
            new_seg: list[tuple] = []

            if moved < DRAG_THRESH or len(raw_n) < 3:
                # Waypoint klikk – bounds ellenőrzés
                px, py = self._press_pos.x(), self._press_pos.y()
                in_bounds = True
                if self._pixmap is not None:
                    raw_ix = (px - self._offset.x()) / (self._pixmap.width()  * self._zoom)
                    raw_iy = (py - self._offset.y()) / (self._pixmap.height() * self._zoom)
                    in_bounds = 0.0 <= raw_ix <= 1.0 and 0.0 <= raw_iy <= 1.0
                if in_bounds:
                    click_pt = self._w2n(self._press_pos)
                    if self._curve_committed:
                        prev = self._curve_committed[-1]
                        arc  = math.hypot(click_pt[0] - prev[0],
                                          click_pt[1] - prev[1])
                        n_sub = self.ppm.arc_length_to_sample_count(arc)
                        for i in range(1, n_sub):
                            t  = i / (n_sub - 1)
                            ix = prev[0] + t * (click_pt[0] - prev[0])
                            iy = prev[1] + t * (click_pt[1] - prev[1])
                            new_seg.append((ix, iy))
                    else:
                        new_seg.append(click_pt)
            else:
                # Freehand szegmens mintavételezése – LOKÁLISAN rögzítjük
                arc = sum(
                    math.hypot(raw_n[i][0] - raw_n[i-1][0],
                               raw_n[i][1] - raw_n[i-1][1])
                    for i in range(1, len(raw_n))
                )
                n_pts = self.ppm.arc_length_to_sample_count(arc)
                new_seg = self.ppm.resample_curve(raw_n, n_pts)

            # Lokálisan tároljuk (nem emittálunk PPM-be!)
            if new_seg:
                self._curve_segments.append(new_seg)
                self._curve_committed.extend(new_seg)

            self._curve_seg_w = []
            self._curve_seg_n = []
            self._curve_preview_counter = 0
            self._state = St.CURVE_ACTIVE
            self.drawing_preview.emit(list(self._curve_committed))
            self.update()

    def mouseDoubleClickEvent(self, ev: QMouseEvent):
        """Dupla klikk: vonal → lezárja rajzolást; kész vonalon → pont beszúrása."""
        if self._ro:
            return
        if ev.button() != Qt.LeftButton:
            return
        if self._tool == 'line':
            if self._state == St.LINE_DRAWING:
                # Rajzolás lezárása ≥2 csúcsnál
                if len(self._line_vertices) >= 2:
                    self._finish_line_movable()
            elif self._state == St.IDLE:
                # Kész vonalon: pontbeszúrás a szakaszba
                norm = self._w2n(ev.position())
                line, seg_idx = self._hit_line_segment(*norm)
                if line is not None:
                    self.line_vertex_inserted.emit(line.id, seg_idx, norm)
        elif self._tool == 'curve' and self._state in (St.CURVE_ACTIVE, St.CURVE):
            if len(self._curve_committed) >= 2:
                self._finish_curve_emit()

    def wheelEvent(self, ev: QWheelEvent):
        factor = 1.12 if ev.angleDelta().y() > 0 else 1 / 1.12
        pos = ev.position()
        old = self._zoom
        self._zoom = max(0.05, min(self._zoom * factor, 20.0))
        s = self._zoom / old
        self._offset = QPointF(
            pos.x() - s * (pos.x() - self._offset.x()),
            pos.y() - s * (pos.y() - self._offset.y())
        )
        self.update()

    def keyPressEvent(self, ev: QKeyEvent):
        if ev.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            ids = [p.id for p in self.ppm.pairs if p.selected]
            for pid in ids:
                self.pair_deleted.emit(pid)

        elif ev.key() in (Qt.Key_Return, Qt.Key_Enter):
            # Enter: vonal eszköznél → mozgatható rögzítés (mint a dupla klikk)
            #        görbe eszköznél → szokásos stroke_placed
            if self._state == St.LINE_DRAWING:
                if len(self._line_vertices) >= 2:
                    self._finish_line_movable()
            elif self._state in (St.CURVE_ACTIVE, St.CURVE):
                self._finish_curve_emit()

        elif ev.key() == Qt.Key_Escape:
            # Escape: rajzolás megszakítása (lokális puffer törlése, PPM nem változik)
            self._cancel_current_drawing()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if self._pixmap:
            self.zoom_fit()

    # ────────────────────────────────────────────────────────
    # JOBB KLIKK
    # ────────────────────────────────────────────────────────

    def _handle_right_click(self, pos: QPointF, nx: float, ny: float):
        # ── Rajzolás közben: vonal / görbe szerkesztő menü ──────
        if self._tool == 'line' and self._state == St.LINE_DRAWING:
            self._show_drawing_menu(pos, 'line')
            return
        if self._tool == 'curve' and self._state in (St.CURVE_ACTIVE, St.CURVE):
            self._show_drawing_menu(pos, 'curve')
            return

        # ── Rögzített vonal csúcspontján (line eszköz): kontextus menü ──
        if self._tool == 'line' and self._state == St.IDLE:
            line, vidx = self._hit_line_vertex(nx, ny)
            if line is not None:
                self._show_completed_vertex_menu(pos, line, vidx)
                return

        # ── Lerakott ponton: mini kontextus-menü ────────────────
        pid = self.ppm.hit_test(self._side, nx, ny, self._hit_r_norm())
        if pid is not None:
            self._show_point_menu(pos, pid)

    def _show_completed_vertex_menu(self, pos: QPointF, line, vidx: int):
        """Kontextus-menü kész vonal csúcspontján (jobb klikk)."""
        _style = (
            "QMenu { background: #1a1a2e; border: 1px solid #334; color: #ccc; "
            "font-size: 12px; padding: 4px; }"
            "QMenu::item { padding: 6px 20px; border-radius: 3px; }"
            "QMenu::item:selected { background: #2a3a5a; color: #fff; }"
            "QMenu::separator { height: 1px; background: #334; margin: 4px 0; }"
        )
        menu = QMenu(self)
        menu.setStyleSheet(_style)

        n = len(line.src_verts)

        act_del_v = menu.addAction(
            f"✕  Pont törlése  ({vidx + 1}/{n}. csúcs)")
        act_del_v.setToolTip(
            "Ezt a csúcspontot törli – a szomszédok összekötnek.\n"
            "A másik canvason is ugyanez történik.")
        if n <= 2:
            act_del_v.setEnabled(False)
            act_del_v.setToolTip("Legalább 2 csúcs kell a vonal megőrzéséhez.")

        menu.addSeparator()

        act_conv = menu.addAction(f"⚡  Pontokká alakítás  (L{line.id + 1})")
        act_conv.setToolTip(
            "A vonalat PPM pontpárokká alakítja morpháláshoz.\n"
            "Utána ↖ Kijelölés eszközzel mozgathatók.")

        act_del_l = menu.addAction(f"✕  Vonal törlése  (L{line.id + 1})")
        act_del_l.setToolTip("Az egész vonalat törli mindkét canvasról.")

        chosen = menu.exec(self.mapToGlobal(pos.toPoint()))
        if chosen == act_del_v:
            self.line_vertex_deleted.emit(line.id, vidx)
        elif chosen == act_conv:
            self.line_convert.emit(line.id)
        elif chosen == act_del_l:
            self.line_deleted.emit(line.id)

    def _show_point_menu(self, pos: QPointF, pair_id: int):
        """Mini kontextus-menü lerakott pontokon (jobb klikk)."""
        pair = next((p for p in self.ppm.pairs if p.id == pair_id), None)
        if pair is None:
            return

        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu { background: #1a1a2e; border: 1px solid #334; color: #ccc; "
            "font-size: 12px; padding: 4px; }"
            "QMenu::item { padding: 6px 20px; border-radius: 3px; }"
            "QMenu::item:selected { background: #2a3a5a; color: #fff; }"
            "QMenu::separator { height: 1px; background: #334; margin: 4px 0; }"
        )

        type_label = {
            'anchor': '⚓ horgánypont',
            'point':  '● morfálási pont',
            'line':   '╱ vonalpont',
            'curve':  '〜 görbepont',
            'auto':   '🤖 auto pont',
        }.get(pair.point_type, 'pont')

        act_del = menu.addAction(f"✕  {type_label.capitalize()} törlése  (#{pair_id + 1})")
        act_del.setToolTip("Ezt a pontot és párját törli a másik képen is")

        # Ha csoporthoz tartozik → csoport törlése is felajánlható
        act_grp = None
        if pair.group_id >= 0:
            grp = self.ppm._groups.get(pair.group_id)
            if grp:
                n_in_grp = len(self.ppm.get_pairs_in_group(pair.group_id))
                act_grp = menu.addAction(
                    f"✕  Egész {grp.group_type} törlése  ({n_in_grp} pont)"
                )
                act_grp.setToolTip("A teljes vonalat / görbét törli az összes pontjával")

        chosen = menu.exec(self.mapToGlobal(pos.toPoint()))
        if chosen == act_del:
            self.pair_deleted.emit(pair_id)
        elif act_grp is not None and chosen == act_grp:
            # Csoport összes pontjának törlése
            pairs_in_grp = self.ppm.get_pairs_in_group(pair.group_id)
            for p in pairs_in_grp:
                self.pair_deleted.emit(p.id)

    # ────────────────────────────────────────────────────────
    # HOLD-TO-DRAG TIMER
    # ────────────────────────────────────────────────────────

    def _on_hold_fired(self):
        if self._hold_pair_id < 0:
            return
        self.ppm.select_only(self._hold_pair_id)
        self._state = St.DRAGGING
        self._blink_timer.start(BLINK_MS)
        self.setCursor(Qt.ClosedHandCursor)

    def _on_blink(self):
        self._blink_on = not self._blink_on
        self.update()

    # ────────────────────────────────────────────────────────
    # ESZKÖZ LOGIKA – VONAL
    # ────────────────────────────────────────────────────────

    def _place_single_point(self, nx: float, ny: float):
        self.point_placed.emit(nx, ny, self._tool, -1)

    def _handle_select_press(self, pos: QPointF, nx: float, ny: float):
        pid = self.ppm.hit_test(self._side, nx, ny, self._hit_r_norm())
        self._hold_pair_id = pid if pid is not None else -1
        self._state = St.HOLD
        self._hold_timer.start(HOLD_MS)

    def _handle_line_click(self, nx: float, ny: float):
        """Vonal eszköz: csúcspontot rak le a LOKÁLIS pufferbe (PPM nem változik)."""
        if self._state != St.LINE_DRAWING:
            # Első csúcspont – rajzolás indítása
            self._state = St.LINE_DRAWING
            self._line_vertices  = [(nx, ny)]
            self._line_last_norm = (nx, ny)
        else:
            # Következő csúcspont – csak hozzáadjuk a helyi listához
            self._line_vertices.append((nx, ny))
            self._line_last_norm = (nx, ny)

        # Ellenpár előnézet frissítése
        self.drawing_preview.emit(list(self._line_vertices))

    def _finish_line(self):
        """Vonal állapot reset (lokális puffer törlése)."""
        self._state           = St.IDLE
        self._line_last_norm  = None
        self._line_mouse_norm = None
        self._line_group_id   = -1
        self._line_vertices   = []
        self.drawing_preview.emit([])
        self.update()

    def _show_drawing_menu(self, pos: QPointF, tool: str):
        """Jobb klikk helyi menü vonal/görbe rajzolás közben."""
        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu { background: #1a1a2e; border: 1px solid #334; color: #ccc; "
            "font-size: 12px; padding: 4px; }"
            "QMenu::item { padding: 6px 20px; border-radius: 3px; }"
            "QMenu::item:selected { background: #2a3a5a; color: #fff; }"
            "QMenu::separator { height: 1px; background: #334; margin: 4px 0; }"
        )

        label = "vonalat" if tool == 'line' else "görbét"
        n = len(self._line_vertices) if tool == 'line' else len(self._curve_committed)

        act_del = menu.addAction(f"✕  Utolsó pont törlése")
        act_del.setToolTip("Eltávolítja a legutóbb lerakott csúcspontot / szegmenst")
        if (tool == 'line' and len(self._line_vertices) <= 1) or \
           (tool == 'curve' and not self._curve_segments):
            act_del.setEnabled(False)

        menu.addSeparator()

        act_done = menu.addAction(f"✔  {label.capitalize()} befejezése  (dupla klikk)")
        act_done.setToolTip(
            "A rajzolt vonalat rögzíti objektumként.\n"
            "Utána a csúcsok húzhatók, pontok törölhetők/szúrhatók be."
        )
        if n < 2:
            act_done.setEnabled(False)

        menu.addSeparator()
        act_cancel = menu.addAction("✕  Rajzolás törlése  (Escape)")
        act_cancel.setToolTip("Az egész rajzolás törlése.")

        chosen = menu.exec(self.mapToGlobal(pos.toPoint()))

        if chosen == act_del:
            if tool == 'line':
                self._line_delete_last()
            else:
                self._curve_delete_last_segment()
        elif chosen == act_done:
            if tool == 'line':
                self._finish_line_movable()
            else:
                self._finish_curve_emit()
        elif chosen == act_cancel:
            self._cancel_current_drawing()

    def _line_delete_last(self):
        """Utolsó vonal-csúcspont eltávolítása."""
        if len(self._line_vertices) > 1:
            self._line_vertices.pop()
            self._line_last_norm = self._line_vertices[-1]
        elif len(self._line_vertices) == 1:
            self._line_vertices = []
            self._line_last_norm = None
            self._state = St.IDLE
        self.drawing_preview.emit(list(self._line_vertices))
        self.update()

    def _finish_line_movable(self):
        """Vonalat rögzíti 'line_committed' szignállal – nem robban szét pontokká."""
        pts = list(self._line_vertices)
        self._finish_line()
        if len(pts) >= 2:
            self.line_committed.emit(pts)

    def _finish_line_subdivided(self):
        """Szegmenseket közbülső pontokra osztja, majd emittálja."""
        verts = list(self._line_vertices)
        self._finish_line()
        if not verts:
            return
        pts: list[tuple] = [verts[0]]
        for i in range(1, len(verts)):
            prev, curr = verts[i - 1], verts[i]
            arc = math.hypot(curr[0] - prev[0], curr[1] - prev[1])
            n_sub = self.ppm.arc_length_to_sample_count(arc)
            for j in range(1, n_sub):
                t = j / (n_sub - 1)
                pts.append((prev[0] + t * (curr[0] - prev[0]),
                             prev[1] + t * (curr[1] - prev[1])))
        self.stroke_placed.emit(pts, 'line_sub')

    # ────────────────────────────────────────────────────────
    # ESZKÖZ LOGIKA – GÖRBE
    # ────────────────────────────────────────────────────────

    def _add_curve_point(self, nx: float, ny: float):
        """[Visszafelé-kompatibilis] – most már nem használjuk közvetlen emisszióra."""
        self._curve_committed.append((nx, ny))

    def _curve_delete_last_segment(self):
        """Utolsó görbe-szegmens eltávolítása."""
        if not self._curve_segments:
            return
        last_seg = self._curve_segments.pop()
        n = len(last_seg)
        if n <= len(self._curve_committed):
            self._curve_committed = self._curve_committed[:-n]
        # Ha csak a kezdőpont maradt, azt megtartjuk
        if not self._curve_committed:
            self._cancel_current_drawing()
            return
        self.drawing_preview.emit(list(self._curve_committed))
        self.update()

    def _finish_curve_emit(self, dense: bool = False):
        """Görbe lezárása: összes committed pont emittálása stroke_placed szignállal."""
        pts = list(self._curve_committed)
        mode = 'curve_dense' if dense else 'curve'
        self._finish_curve()
        if pts:
            self.stroke_placed.emit(pts, mode)

    def _finish_curve(self):
        """Görbe állapot reset (lokális puffer törlése)."""
        self._state = St.IDLE
        self._curve_group_id = -1
        self._curve_committed = []
        self._curve_segments  = []
        self._curve_seg_w = []
        self._curve_seg_n = []
        self._curve_preview_counter = 0
        self.drawing_preview.emit([])
        self.update()

    # ────────────────────────────────────────────────────────
    # RAJZOLÁS MEGSZAKÍTÁSA
    # ────────────────────────────────────────────────────────

    def _cancel_current_drawing(self):
        self._hold_timer.stop()
        self._blink_timer.stop()
        self._blink_on = False
        self._state = St.IDLE
        self._hold_pair_id    = -1
        # Vonal rajzolás puffer
        self._line_group_id   = -1
        self._line_vertices   = []
        self._line_last_norm  = None
        self._line_mouse_norm = None
        # Rögzített vonal szerkesztés
        self._sel_line_id     = -1
        self._sel_vert_idx    = -1
        self._body_drag_line  = None
        self._body_drag_start = None
        self._body_drag_snap  = []
        # Görbe puffer
        self._curve_group_id  = -1
        self._curve_committed = []
        self._curve_segments  = []
        self._curve_seg_w     = []
        self._curve_seg_n     = []
        self._curve_preview_counter = 0
        self._preview_norm    = []
        # Horgánypont-zár NEM kerül visszaállításra itt – azt a főablak kezeli
        self.line_vertex_selected.emit(-1, -1)   # partner deselect
        self.drawing_preview.emit([])
        self.update()
