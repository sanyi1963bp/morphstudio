"""
MorphStudio - PointPairManager
Pontpárok adatmodellje és kezelése.

Típusok:
  'anchor'  – horgonypont (piros, nagy) – igazításhoz
  'manual'  – kézzel rakott egyedi pont
  'line'    – polyline eszközzel rajzolt pont (kék vonal, zöld pont)
  'curve'   – szabad kézzel rajzolt görbe pontja (lila)
  'auto'    – DISK+LightGlue automatikus egyeztetés (szürke)
"""

from __future__ import annotations
import math
import copy
from dataclasses import dataclass, field
from typing import Optional
from PySide6.QtCore import QObject, Signal

# ── Színek ──────────────────────────────────────────────────
ANCHOR_COLOR   = "#ff3333"   # piros – horgánypontok
LINE_COLOR     = "#2277ff"   # kék – polyline szár
LINE_PT_COLOR  = "#00cc44"   # zöld – polyline pontok
CURVE_COLOR    = "#aa44ff"   # lila – görbe
AUTO_COLOR     = "#888888"   # szürke – auto

MANUAL_PALETTE = [
    "#00d4ff", "#ff6b35", "#ffe000", "#bf5fff",
    "#ff4444", "#44ffee", "#ffaa00", "#88ff00",
    "#ff88cc", "#00aaff", "#ffcc00", "#00ff88",
]

ANCHOR_RADIUS = 9
POINT_RADIUS  = 6


def _dist(x1, y1, x2, y2) -> float:
    return math.hypot(x1 - x2, y1 - y2)


# ────────────────────────────────────────────────────────────
@dataclass
class PointPair:
    """Egyetlen korrespondencia-pontpár (forrás ↔ cél)."""
    id: int
    src: tuple          # (x, y) normalizált 0..1 a forrás képen
    tgt: tuple          # (x, y) normalizált 0..1 a cél képen
    color: str
    point_type: str     # 'anchor'|'manual'|'line'|'curve'|'auto'
    group_id: int = -1  # polyline/görbe csoportazonosító, -1 = önálló
    selected: bool = False
    visible: bool = True
    use_in_morph: bool = True  # horgonypontnál checkbox kapcsolja

    @property
    def is_anchor(self) -> bool:
        return self.point_type == 'anchor'

    @property
    def radius(self) -> int:
        return ANCHOR_RADIUS if self.is_anchor else POINT_RADIUS

    @property
    def display_color(self) -> str:
        if self.is_anchor:   return ANCHOR_COLOR
        if self.point_type == 'auto': return AUTO_COLOR
        if self.point_type == 'line': return LINE_PT_COLOR
        if self.point_type == 'curve': return CURVE_COLOR
        return self.color


@dataclass
class DrawingGroup:
    """Polyline vagy görbe csoport – összefüggő pontpárok."""
    id: int
    group_type: str      # 'line' | 'curve'
    color: str
    pair_ids: list = field(default_factory=list)

    @property
    def line_color(self) -> str:
        return LINE_COLOR if self.group_type == 'line' else CURVE_COLOR

    @property
    def point_color(self) -> str:
        return LINE_PT_COLOR if self.group_type == 'line' else CURVE_COLOR


# ────────────────────────────────────────────────────────────
class PointPairManager(QObject):
    """Pontpárok teljes kezelése: CRUD, kijelölés, TPS javaslat, undo/redo."""

    pairs_changed     = Signal()
    selection_changed = Signal()

    def __init__(self):
        super().__init__()
        self._pairs:  list[PointPair]         = []
        self._groups: dict[int, DrawingGroup] = {}
        self._next_pair_id  = 0
        self._next_group_id = 0
        self._manual_color_idx = 0
        self._history: list = []
        self._future:  list = []

    # ── Hozzáadás ────────────────────────────────────────────

    def add_anchor(self, src: tuple, tgt: tuple) -> PointPair:
        self._save_history()
        p = PointPair(id=self._next_pair_id, src=src, tgt=tgt,
                      color=ANCHOR_COLOR, point_type='anchor')
        self._append(p)
        return p

    def add_manual(self, src: tuple, tgt: tuple) -> PointPair:
        self._save_history()
        color = MANUAL_PALETTE[self._manual_color_idx % len(MANUAL_PALETTE)]
        self._manual_color_idx += 1
        p = PointPair(id=self._next_pair_id, src=src, tgt=tgt,
                      color=color, point_type='manual')
        self._append(p)
        return p

    def start_group(self, group_type: str) -> int:
        """Új polyline/görbe csoport. Visszaadja a group_id-t."""
        gid = self._next_group_id
        self._next_group_id += 1
        color = MANUAL_PALETTE[self._manual_color_idx % len(MANUAL_PALETTE)]
        self._manual_color_idx += 1
        self._groups[gid] = DrawingGroup(id=gid, group_type=group_type, color=color)
        return gid

    def add_to_group(self, group_id: int, src: tuple, tgt: tuple) -> PointPair:
        """Pontpár hozzáadása csoporthoz (nem ment historyt – caller felelős)."""
        grp = self._groups.get(group_id)
        pt  = grp.point_color if grp else LINE_PT_COLOR
        ptype = grp.group_type if grp else 'line'
        p = PointPair(id=self._next_pair_id, src=src, tgt=tgt,
                      color=pt, point_type=ptype, group_id=group_id)
        self._pairs.append(p)
        self._next_pair_id += 1
        if grp:
            grp.pair_ids.append(p.id)
        self.pairs_changed.emit()
        return p

    def add_auto_pairs(self, pair_list: list[tuple[tuple, tuple]]):
        """LightGlue eredmények tömeges hozzáadása."""
        self._save_history()
        for src, tgt in pair_list:
            p = PointPair(id=self._next_pair_id, src=src, tgt=tgt,
                          color=AUTO_COLOR, point_type='auto')
            self._pairs.append(p)
            self._next_pair_id += 1
        self.pairs_changed.emit()

    # ── Frissítés ─────────────────────────────────────────────

    def update_src(self, pair_id: int, pos: tuple):
        p = self._get(pair_id)
        if p:
            p.src = pos
            self.pairs_changed.emit()

    def update_tgt(self, pair_id: int, pos: tuple):
        p = self._get(pair_id)
        if p:
            p.tgt = pos
            self.pairs_changed.emit()

    # ── Törlés ───────────────────────────────────────────────

    def delete_pair(self, pair_id: int):
        self._save_history()
        self._remove_from_group(pair_id)
        self._pairs = [p for p in self._pairs if p.id != pair_id]
        self.pairs_changed.emit()

    def delete_selected(self):
        ids = [p.id for p in self._pairs if p.selected]
        if not ids:
            return
        self._save_history()
        for pid in ids:
            self._remove_from_group(pid)
        id_set = set(ids)
        self._pairs = [p for p in self._pairs if p.id not in id_set]
        self.pairs_changed.emit()

    def delete_group(self, group_id: int):
        """Töröl minden pontpárt a megadott csoportból (görbe/vonal törlés)."""
        self._save_history()
        self._pairs = [p for p in self._pairs if p.group_id != group_id]
        if group_id in self._groups:
            del self._groups[group_id]
        self.pairs_changed.emit()

    def clear_all(self):
        self._save_history()
        self._pairs.clear()
        self._groups.clear()
        self.pairs_changed.emit()

    def clear_by_type(self, pt_type: str):
        self._save_history()
        self._pairs = [p for p in self._pairs if p.point_type != pt_type]
        self.pairs_changed.emit()

    def set_anchor_morph(self, enabled: bool):
        for p in self._pairs:
            if p.is_anchor:
                p.use_in_morph = enabled
        self.pairs_changed.emit()

    # ── Kijelölés ─────────────────────────────────────────────

    def select_only(self, pair_id: int):
        for p in self._pairs:
            p.selected = (p.id == pair_id)
        self.selection_changed.emit()

    def toggle_select(self, pair_id: int):
        p = self._get(pair_id)
        if p:
            p.selected = not p.selected
        self.selection_changed.emit()

    def select_in_rect(self, side: str, x0, y0, x1, y1):
        rx0, rx1 = min(x0, x1), max(x0, x1)
        ry0, ry1 = min(y0, y1), max(y0, y1)
        changed = False
        for p in self._pairs:
            coord = p.src if side == 'src' else p.tgt
            cx, cy = coord
            if rx0 <= cx <= rx1 and ry0 <= cy <= ry1:
                p.selected = True
                changed = True
        if changed:
            self.selection_changed.emit()

    def deselect_all(self):
        for p in self._pairs:
            p.selected = False
        self.selection_changed.emit()

    # ── Lekérdezések ──────────────────────────────────────────

    @property
    def pairs(self) -> list[PointPair]:
        return [p for p in self._pairs if p.visible]

    @property
    def morph_pairs(self) -> list[PointPair]:
        return [p for p in self._pairs if p.visible and p.use_in_morph]

    @property
    def count(self) -> int:
        return len(self._pairs)

    @property
    def selected_count(self) -> int:
        return sum(1 for p in self._pairs if p.selected)

    def get_group(self, gid: int) -> Optional[DrawingGroup]:
        return self._groups.get(gid)

    def get_pairs_in_group(self, gid: int) -> list[PointPair]:
        return [p for p in self._pairs if p.group_id == gid]

    def hit_test(self, side: str, nx: float, ny: float,
                 radius: float = 0.025) -> Optional[int]:
        """Legközelebbi pont pair_id-je (nx,ny) közelében, None ha nincs."""
        best_id, best_d = None, radius
        # Horgonypontok előnyt kapnak (végigmegyünk fordítva, legfelső nyer)
        for p in reversed(self._pairs):
            if not p.visible:
                continue
            coord = p.src if side == 'src' else p.tgt
            d = _dist(nx, ny, *coord)
            if d < best_d:
                best_d = d
                best_id = p.id
        return best_id

    def get_src_tgt_arrays(self):
        """NumPy tömbök az RBF warphoz."""
        import numpy as np
        pts = self.morph_pairs
        if len(pts) < 3:
            return None, None
        return (np.array([p.src for p in pts]),
                np.array([p.tgt for p in pts]))

    # ── TPS javaslat ──────────────────────────────────────────

    def suggest_counterpart(self, side: str, pos: tuple) -> tuple:
        """
        TPS-alapú elhelyezési javaslat a másik oldalra.

        Csak 'anchor' és 'manual' pontpárokat használunk TPS alapként –
        ezek a felhasználó által explicit elhelyezett pontok.
        A line/curve/auto párok NEM kerülnek a TPS tanítóadatba, mert
        maguk is TPS-javaslatból születtek → körfüggőség és kaszkád-hiba
        keletkezne, ha visszacsatolnánk őket.

        Fallback sorrend:
          1. anchor + manual párok (ha >= 3 db)
          2. összes pár (ha az előző < 3)
          3. azonos pozíció visszaadása (ha < 3 pár összesen)
        """
        # Csak explicit felhasználói pontok – nem auto/line/curve
        control = [p for p in self._pairs if p.point_type in ('anchor', 'manual')]
        if len(control) < 3:
            control = list(self._pairs)
        if len(control) < 3:
            return pos
        try:
            import numpy as np
            from scipy.interpolate import RBFInterpolator
            src_arr = np.array([p.src for p in control])
            tgt_arr = np.array([p.tgt for p in control])
            # smoothing=1e-3: enyhe regularizáció – megakadályozza a szinguláris
            # mátrixot közel-azonos pontoknál és csökkenti az extrapolációs
            # oszcillációt a kontrollpontokon kívüli területeken
            if side == 'src':
                rbf = RBFInterpolator(src_arr, tgt_arr,
                                      kernel='thin_plate_spline', smoothing=1e-3)
            else:
                rbf = RBFInterpolator(tgt_arr, src_arr,
                                      kernel='thin_plate_spline', smoothing=1e-3)
            r = rbf(np.array([list(pos)]))[0]
            rx, ry = float(r[0]), float(r[1])
            # Ha az extrapoláció teljesen ámokfut (> 0.5 normalizált egység
            # eltérés), simítsuk vissza a bemeneti pozíció felé
            dist = math.hypot(rx - pos[0], ry - pos[1])
            if dist > 0.5:
                t = 0.5 / dist
                rx = pos[0] + t * (rx - pos[0])
                ry = pos[1] + t * (ry - pos[1])
            return (float(max(0.0, min(1.0, rx))),
                    float(max(0.0, min(1.0, ry))))
        except Exception:
            return pos

    # ── Görbe mintavételezés ──────────────────────────────────

    @staticmethod
    def resample_curve(points: list[tuple], n: int) -> list[tuple]:
        """Normalizált pontlistát n egyenlő ívhossz-arányos pontra mintavételez."""
        if len(points) < 2:
            return points
        lengths = [0.0]
        for i in range(1, len(points)):
            lengths.append(lengths[-1] + _dist(*points[i-1], *points[i]))
        total = lengths[-1]
        if total < 1e-9:
            return points
        result = []
        for k in range(n):
            target = total * k / (n - 1)
            for i in range(1, len(lengths)):
                if lengths[i] >= target - 1e-9:
                    t = (target - lengths[i-1]) / max(lengths[i] - lengths[i-1], 1e-9)
                    x = points[i-1][0] + t * (points[i][0] - points[i-1][0])
                    y = points[i-1][1] + t * (points[i][1] - points[i-1][1])
                    result.append((x, y))
                    break
        return result

    @staticmethod
    def arc_length_to_sample_count(arc_length_norm: float) -> int:
        """Normalizált ívhossz → ajánlott pontszám."""
        DENSITY, MIN_PTS, MAX_PTS = 20, 2, 25
        return max(MIN_PTS, min(MAX_PTS, round(arc_length_norm * DENSITY)))

    @staticmethod
    def reconcile_counts(n1: int, n2: int) -> int:
        """Két görbére közös pontszám: átlag."""
        return max(2, round((n1 + n2) / 2))

    # ── Undo / Redo ───────────────────────────────────────────

    def undo(self):
        if not self._history:
            return
        self._future.append(self._snapshot())
        self._restore(self._history.pop())
        self.pairs_changed.emit()

    def redo(self):
        if not self._future:
            return
        self._history.append(self._snapshot())
        self._restore(self._future.pop())
        self.pairs_changed.emit()

    def _save_history(self):
        self._history.append(self._snapshot())
        self._future.clear()
        if len(self._history) > 50:
            self._history.pop(0)

    def _snapshot(self):
        return (copy.deepcopy(self._pairs),
                copy.deepcopy(self._groups),
                self._next_pair_id,
                self._next_group_id,
                self._manual_color_idx)

    def _restore(self, state):
        (self._pairs, self._groups,
         self._next_pair_id, self._next_group_id,
         self._manual_color_idx) = state

    # ── Mentés / Betöltés ─────────────────────────────────────

    def to_dict(self) -> dict:
        """Teljes állapot szótárba – JSON mentéshez."""
        return {
            "version": 1,
            "pairs": [
                {
                    "id":           p.id,
                    "src":          list(p.src),
                    "tgt":          list(p.tgt),
                    "color":        p.color,
                    "point_type":   p.point_type,
                    "group_id":     p.group_id,
                    "visible":      p.visible,
                    "use_in_morph": p.use_in_morph,
                }
                for p in self._pairs
            ],
            "groups": [
                {
                    "id":         g.id,
                    "group_type": g.group_type,
                    "color":      g.color,
                    "pair_ids":   list(g.pair_ids),
                }
                for g in self._groups.values()
            ],
            "next_pair_id":      self._next_pair_id,
            "next_group_id":     self._next_group_id,
            "manual_color_idx":  self._manual_color_idx,
        }

    def from_dict(self, data: dict):
        """Állapot visszaállítása szótárból – JSON betöltéshez."""
        self._pairs.clear()
        self._groups.clear()

        for pd in data.get("pairs", []):
            p = PointPair(
                id          = pd["id"],
                src         = tuple(pd["src"]),
                tgt         = tuple(pd["tgt"]),
                color       = pd["color"],
                point_type  = pd["point_type"],
                group_id    = pd.get("group_id", -1),
                visible     = pd.get("visible", True),
                use_in_morph= pd.get("use_in_morph", True),
            )
            self._pairs.append(p)

        for gd in data.get("groups", []):
            g = DrawingGroup(
                id          = gd["id"],
                group_type  = gd["group_type"],
                color       = gd["color"],
                pair_ids    = list(gd["pair_ids"]),
            )
            self._groups[g.id] = g

        self._next_pair_id     = data.get("next_pair_id",     len(self._pairs))
        self._next_group_id    = data.get("next_group_id",    len(self._groups))
        self._manual_color_idx = data.get("manual_color_idx", 0)
        self._history.clear()
        self._future.clear()
        self.pairs_changed.emit()

    # ── Belső segédek ─────────────────────────────────────────

    def _append(self, p: PointPair):
        self._pairs.append(p)
        self._next_pair_id += 1
        self.pairs_changed.emit()

    def _get(self, pid: int) -> Optional[PointPair]:
        for p in self._pairs:
            if p.id == pid:
                return p
        return None

    def _remove_from_group(self, pid: int):
        p = self._get(pid)
        if p and p.group_id >= 0:
            grp = self._groups.get(p.group_id)
            if grp:
                grp.pair_ids = [x for x in grp.pair_ids if x != pid]
