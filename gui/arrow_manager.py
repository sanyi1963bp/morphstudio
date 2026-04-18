"""
MorphStudio - ArrowManager
Nyílpárok adatmodellje és kezelése.

Minden nyílpár tartalmaz:
  - forrás oldali kezdő- és végpontot (képkoordinátákban)
  - cél oldali kezdő- és végpontot (képkoordinátákban)
  - egyedi azonosítót, színt, sorszámot
  - típust: 'manual' | 'curve' | 'auto'
"""

from dataclasses import dataclass, field
from typing import Optional
from PySide6.QtCore import QObject, Signal
from gui.styles import ARROW_COLORS


@dataclass
class ArrowPair:
    """Egyetlen nyílpár adatai (forrás + cél oldal)."""
    id: int

    # Forrás oldali nyíl (képkoordinátákban, 0.0–1.0 normalizálva)
    src_tail: tuple   # (x, y) - tő
    src_head: tuple   # (x, y) - hegy

    # Cél oldali nyíl
    tgt_tail: tuple
    tgt_head: tuple

    color: str = "#00d4ff"
    arrow_type: str = "manual"   # 'manual' | 'curve' | 'auto'
    visible: bool = True
    selected: bool = False

    @property
    def number(self) -> int:
        return self.id + 1

    def get_src_arrow(self):
        return self.src_tail, self.src_head

    def get_tgt_arrow(self):
        return self.tgt_tail, self.tgt_head

    def hit_test_src(self, px: float, py: float, radius: float = 0.015) -> Optional[str]:
        """
        Megvizsgálja, hogy a (px,py) pont (normalizált koord.) érinti-e
        a forrás oldali nyíl tőjét vagy hegyét.
        Visszatér: 'tail' | 'head' | None
        """
        if self._dist(px, py, *self.src_tail) < radius:
            return 'tail'
        if self._dist(px, py, *self.src_head) < radius:
            return 'head'
        return None

    def hit_test_tgt(self, px: float, py: float, radius: float = 0.015) -> Optional[str]:
        if self._dist(px, py, *self.tgt_tail) < radius:
            return 'tail'
        if self._dist(px, py, *self.tgt_head) < radius:
            return 'head'
        return None

    @staticmethod
    def _dist(x1, y1, x2, y2) -> float:
        return ((x1 - x2) ** 2 + (y1 - y2) ** 2) ** 0.5


class ArrowManager(QObject):
    """
    Nyílpárok teljes kezelése:
    - hozzáadás, törlés, módosítás
    - undo/redo history
    - TPS-alapú elhelyezési javaslat (3+ nyíl után)
    - szignálok a GUI frissítéséhez
    """

    arrows_changed = Signal()      # bármilyen változás után
    selection_changed = Signal(int)  # kijelölt nyíl id-ja (-1 = nincs)

    def __init__(self):
        super().__init__()
        self._arrows: list[ArrowPair] = []
        self._next_id = 0
        self._selected_id = -1

        # Undo/redo stack (egyszerű snapshot-alapú)
        self._history: list[list] = []
        self._future:  list[list] = []

    # ─────────────────────────────────────────────────────────
    # ALAP MŰVELETEK
    # ─────────────────────────────────────────────────────────

    def add_arrow(self,
                  src_tail: tuple, src_head: tuple,
                  tgt_tail: tuple, tgt_head: tuple,
                  arrow_type: str = "manual") -> ArrowPair:
        """Új nyílpár hozzáadása."""
        self._save_history()
        color = ARROW_COLORS[self._next_id % len(ARROW_COLORS)]
        arrow = ArrowPair(
            id=self._next_id,
            src_tail=src_tail, src_head=src_head,
            tgt_tail=tgt_tail, tgt_head=tgt_head,
            color=color,
            arrow_type=arrow_type
        )
        self._arrows.append(arrow)
        self._next_id += 1
        self.arrows_changed.emit()
        return arrow

    def update_arrow_point(self, arrow_id: int, side: str, end: str, point: tuple):
        """
        Egy nyíl tőjét vagy hegyét frissíti.
        side: 'src' | 'tgt'
        end:  'tail' | 'head'
        """
        arrow = self._get(arrow_id)
        if arrow is None:
            return
        if side == 'src':
            if end == 'tail':
                arrow.src_tail = point
            else:
                arrow.src_head = point
        else:
            if end == 'tail':
                arrow.tgt_tail = point
            else:
                arrow.tgt_head = point
        self.arrows_changed.emit()

    def delete_arrow(self, arrow_id: int):
        self._save_history()
        self._arrows = [a for a in self._arrows if a.id != arrow_id]
        if self._selected_id == arrow_id:
            self._selected_id = -1
        self.arrows_changed.emit()

    def delete_selected(self):
        if self._selected_id >= 0:
            self.delete_arrow(self._selected_id)

    def clear_all(self):
        self._save_history()
        self._arrows.clear()
        self._selected_id = -1
        self.arrows_changed.emit()

    def clear_by_type(self, arrow_type: str):
        """Csak egy adott típusú nyilakat töröl ('manual'|'curve'|'auto')."""
        self._save_history()
        self._arrows = [a for a in self._arrows if a.arrow_type != arrow_type]
        self.arrows_changed.emit()

    # ─────────────────────────────────────────────────────────
    # KIJELÖLÉS
    # ─────────────────────────────────────────────────────────

    def select(self, arrow_id: int):
        for a in self._arrows:
            a.selected = (a.id == arrow_id)
        self._selected_id = arrow_id
        self.selection_changed.emit(arrow_id)

    def deselect_all(self):
        for a in self._arrows:
            a.selected = False
        self._selected_id = -1
        self.selection_changed.emit(-1)

    def get_selected(self) -> Optional[ArrowPair]:
        return self._get(self._selected_id)

    # ─────────────────────────────────────────────────────────
    # LEKÉRDEZÉSEK
    # ─────────────────────────────────────────────────────────

    @property
    def arrows(self) -> list[ArrowPair]:
        return [a for a in self._arrows if a.visible]

    @property
    def count(self) -> int:
        return len(self._arrows)

    def get_point_pairs(self) -> tuple[list, list]:
        """
        Visszaadja a forrás és cél oldali pontpárokat RBF warphoz.
        Minden nyílból 2 pontpár keletkezik: (tő, hegy).
        Visszatér: (src_points, tgt_points) - normalizált koordináták
        """
        src_pts, tgt_pts = [], []
        for a in self._arrows:
            if a.visible:
                src_pts.append(a.src_tail)
                src_pts.append(a.src_head)
                tgt_pts.append(a.tgt_tail)
                tgt_pts.append(a.tgt_head)
        return src_pts, tgt_pts

    def hit_test(self, side: str, px: float, py: float, radius: float = 0.015):
        """
        Megkeresi, melyik nyíl tője/hegye van a (px,py) közelében.
        Visszatér: (arrow_id, end) vagy (None, None)
        side: 'src' | 'tgt'
        """
        for a in reversed(self._arrows):  # legfelső nyíl előnyben
            if not a.visible:
                continue
            if side == 'src':
                result = a.hit_test_src(px, py, radius)
            else:
                result = a.hit_test_tgt(px, py, radius)
            if result:
                return a.id, result
        return None, None

    # ─────────────────────────────────────────────────────────
    # ELHELYEZÉSI JAVASLAT (TPS-alapú, 3+ nyíl után)
    # ─────────────────────────────────────────────────────────

    def suggest_counterpart(self, side: str,
                             tail: tuple, head: tuple) -> tuple[tuple, tuple]:
        """
        Ha már van 3+ nyílpár, TPS transzformációval javasolja
        a másik oldalon a nyíl helyzetét.
        Ha kevesebb, arányos (1:1) elhelyezést ad.

        side: 'src' -> a forrás oldalon rajzoltunk, tgt javaslatot ad
              'tgt' -> a cél oldalon rajzoltunk, src javaslatot ad
        """
        if self.count < 3:
            # Arányos – azonos pozíció
            return tail, head

        try:
            return self._tps_suggest(side, tail, head)
        except Exception:
            # Ha a TPS hibázik, arányos fallback
            return tail, head

    def _tps_suggest(self, side: str, tail: tuple, head: tuple):
        """Thin-Plate Spline alapú koordináta-javaslat."""
        import numpy as np
        from scipy.interpolate import RBFInterpolator

        src_pts, tgt_pts = [], []
        for a in self._arrows:
            src_pts += [list(a.src_tail), list(a.src_head)]
            tgt_pts += [list(a.tgt_tail), list(a.tgt_head)]

        src_arr = np.array(src_pts)
        tgt_arr = np.array(tgt_pts)

        if side == 'src':
            # Forrásból → cél javaslat
            rbf = RBFInterpolator(src_arr, tgt_arr, kernel='thin_plate_spline')
            query = np.array([list(tail), list(head)])
            result = rbf(query)
            return tuple(result[0].tolist()), tuple(result[1].tolist())
        else:
            # Célból → forrás javaslat
            rbf = RBFInterpolator(tgt_arr, src_arr, kernel='thin_plate_spline')
            query = np.array([list(tail), list(head)])
            result = rbf(query)
            return tuple(result[0].tolist()), tuple(result[1].tolist())

    # ─────────────────────────────────────────────────────────
    # UNDO / REDO
    # ─────────────────────────────────────────────────────────

    def undo(self):
        if not self._history:
            return
        self._future.append(self._snapshot())
        state = self._history.pop()
        self._restore(state)
        self.arrows_changed.emit()

    def redo(self):
        if not self._future:
            return
        self._history.append(self._snapshot())
        state = self._future.pop()
        self._restore(state)
        self.arrows_changed.emit()

    def _save_history(self):
        self._history.append(self._snapshot())
        self._future.clear()
        # Max 50 lépés az előzményekben
        if len(self._history) > 50:
            self._history.pop(0)

    def _snapshot(self) -> list:
        import copy
        return copy.deepcopy(self._arrows)

    def _restore(self, state: list):
        import copy
        self._arrows = copy.deepcopy(state)
        self._selected_id = -1

    # ─────────────────────────────────────────────────────────
    # SEGÉD
    # ─────────────────────────────────────────────────────────

    def _get(self, arrow_id: int) -> Optional[ArrowPair]:
        for a in self._arrows:
            if a.id == arrow_id:
                return a
        return None
