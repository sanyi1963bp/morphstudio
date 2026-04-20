"""
MorphStudio - WarpEngine
Három cserélhető és kombinálható morph algoritmus:

  TPS      – Thin-Plate Spline, globális sima deformáció
  Delaunay – Háromszöghálós, helyi affin transzformáció, épületeknél ideális
  IDW      – Inverse Distance Weighting, sima helyi deformáció

Ha egyszerre több mód aktív, az elmozdítás-mezők átlagolódnak (warp-field blend).

Kétszintű számítás:
  Preview:  durva rács (50×50) + preview felbontás → ~30-80ms
  Full-res: finom rács (200×200) + teljes felbontás → háttérszálon
"""

from __future__ import annotations
import cv2
import numpy as np
from typing import Optional
from threading import Thread, Event


class WarpEngine:
    """Képpár morfálása pontpárok alapján – TPS / Delaunay / IDW módokkal."""

    PREVIEW_MAX  = 640    # px – preview max. szélesség/magasság
    GRID_PREVIEW = 50     # rácspontok száma preview-hoz (50×50)
    GRID_FULL    = 200    # rácspontok száma full-res-hez (200×200)

    VALID_MODES  = ('tps', 'delaunay', 'idw')

    def __init__(self):
        self._src: Optional[np.ndarray] = None
        self._tgt: Optional[np.ndarray] = None

        # TPS interpolátorok
        self._rbf_fwd = None          # TPS: src→tgt RBF
        self._rbf_bwd = None          # TPS: tgt→src RBF

        # Nyers pontpárok Delaunay/IDW-hez
        self._src_pts: Optional[np.ndarray] = None   # Nx2 normalizált src pontok
        self._tgt_pts: Optional[np.ndarray] = None   # Nx2 normalizált tgt pontok

        self._ready   = False
        self._mode: list[str] = ['tps']              # aktív módok listája
        self._cache: dict[tuple, np.ndarray] = {}    # (t_key, modes_tuple) → morph kép

        # Háttérszál full-res számításhoz
        self._bg_thread: Optional[Thread] = None
        self._bg_cancel = Event()
        self.on_full_res_ready = None   # callback(t, img)

    # ── Mód beállítása ────────────────────────────────────────

    def set_mode(self, modes: list[str]):
        """
        Aktív morfálási módok beállítása.
        modes: részlista ezekből: ['tps', 'delaunay', 'idw']
        Ha üres lista, visszaáll TPS-re.
        """
        valid = [m for m in modes if m in self.VALID_MODES]
        if not valid:
            valid = ['tps']
        self._mode = valid
        self._cache.clear()

    # ── Adatok beállítása ─────────────────────────────────────

    def set_images(self, src: np.ndarray, tgt: np.ndarray):
        """Forrás és cél kép beállítása (RGB, azonos méretű)."""
        self._src   = src.copy()
        self._tgt   = tgt.copy()
        self._cache.clear()
        self._ready = False

    def set_point_pairs(self, src_pts: np.ndarray, tgt_pts: np.ndarray) -> bool:
        """
        Pontpárok beállítása és RBF interpolátorok előkészítése.
        src_pts, tgt_pts: Nx2 normalizált koordináták (0..1)
        Visszatér: True ha sikeres (min. 3 pont szükséges)
        """
        from scipy.interpolate import RBFInterpolator

        src_pts = np.asarray(src_pts, dtype=np.float64)
        tgt_pts = np.asarray(tgt_pts, dtype=np.float64)

        if len(src_pts) < 3 or len(tgt_pts) < 3:
            self._ready = False
            return False

        # ── Duplikátumok eltávolítása ─────────────────────────
        # Ha két src pont közelebb van mint 1e-5, a másodikat kihagyjuk.
        keep = self._deduplicate_indices(src_pts)
        src_pts = src_pts[keep]
        tgt_pts = tgt_pts[keep]

        if len(src_pts) < 3:
            self._ready = False
            return False

        # Nyers pontok tárolása Delaunay/IDW-hez (float32 elég)
        self._src_pts = src_pts.astype(np.float32)
        self._tgt_pts = tgt_pts.astype(np.float32)

        # Adaptív smoothing: kis értéknél szinte exakt, de nem szinguláris.
        # Ha az első próba mégis elszáll, növeljük a smoothing-ot.
        for smoothing in (1e-6, 1e-3, 1e-1):
            try:
                self._rbf_fwd = RBFInterpolator(
                    src_pts, tgt_pts,
                    kernel='thin_plate_spline', smoothing=smoothing)
                self._rbf_bwd = RBFInterpolator(
                    tgt_pts, src_pts,
                    kernel='thin_plate_spline', smoothing=smoothing)
                self._ready = True
                self._cache.clear()
                return True
            except Exception:
                continue

        print("[WarpEngine] RBF illesztés sikertelen – cross-dissolve módra vált.")
        self._ready = False
        return False

    @staticmethod
    def _deduplicate_indices(pts: np.ndarray, tol: float = 1e-5) -> np.ndarray:
        """
        Visszaadja azon indexek listáját, ahol a pontok legalább `tol`
        távolságra vannak az összes korábban elfogadott ponttól.
        """
        if len(pts) == 0:
            return np.array([], dtype=int)
        keep = [0]
        for i in range(1, len(pts)):
            diffs = pts[keep] - pts[i]
            dists = np.hypot(diffs[:, 0], diffs[:, 1])
            if dists.min() > tol:
                keep.append(i)
        return np.array(keep, dtype=int)

    # ── Morph generálás ───────────────────────────────────────

    def morph_preview(self, t: float) -> Optional[np.ndarray]:
        """
        Gyors morph előnézet t ∈ [0,1].
        Alacsony felbontás, közel valós idejű.
        """
        t = float(np.clip(t, 0.0, 1.0))

        if self._src is None:
            return None

        # Végpontok: nincs warp szükséges
        if t == 0.0:
            return self._resize_preview(self._src)
        if t == 1.0:
            return self._resize_preview(self._tgt)

        if not self._ready:
            # Csak cross-dissolve, warp nélkül
            s = self._resize_preview(self._src)
            tg = self._resize_preview(self._tgt)
            return cv2.addWeighted(s, 1.0 - t, tg, t, 0)

        # Cache ellenőrzés (kerekítve 0.01-re)
        t_key = round(t, 2)
        cache_key = (t_key, tuple(sorted(self._mode)))
        if cache_key in self._cache:
            return self._cache[cache_key]

        result = self._compute_morph(t, preview=True)
        if result is not None:
            self._cache[cache_key] = result
        return result

    def morph_full_res(self, t: float, callback=None):
        """
        Full-res morph számítás háttérszálon.
        callback(t, img) hívódik meg amikor kész.
        """
        if not self._ready or self._src is None:
            return

        # Korábbi háttérszál leállítása
        if self._bg_thread and self._bg_thread.is_alive():
            self._bg_cancel.set()
            self._bg_thread.join(timeout=1.0)

        self._bg_cancel.clear()
        cb = callback or self.on_full_res_ready

        def worker():
            result = self._compute_morph(t, preview=False)
            if result is not None and not self._bg_cancel.is_set():
                if cb:
                    cb(t, result)

        self._bg_thread = Thread(target=worker, daemon=True)
        self._bg_thread.start()

    # ── Animáció kockák ───────────────────────────────────────

    def generate_frames(self, n_frames: int,
                         full_res: bool = False,
                         progress_cb=None) -> list[np.ndarray]:
        """
        Teljes animáció előállítása (n_frames kocka, t=0..1).
        progress_cb(i, n_frames): opcionális haladás jelzés.
        """
        frames = []
        for i in range(n_frames):
            t = i / max(n_frames - 1, 1)
            if full_res:
                frame = self._compute_morph(t, preview=False)
            else:
                frame = self.morph_preview(t)
            if frame is not None:
                frames.append(frame)
            if progress_cb:
                progress_cb(i + 1, n_frames)
        return frames

    # ── Belső számítás ────────────────────────────────────────

    def _compute_morph(self, t: float, preview: bool) -> Optional[np.ndarray]:
        """Morph kép kiszámítása adott t értékre – aktív módok blendjeként."""
        if self._src is None or self._tgt is None:
            return None

        H, W = self._src.shape[:2]
        grid_n = self.GRID_PREVIEW if preview else self.GRID_FULL

        if preview:
            scale = min(1.0, self.PREVIEW_MAX / max(W, H))
            pw = max(1, int(W * scale))
            ph = max(1, int(H * scale))
            src_w = cv2.resize(self._src, (pw, ph), interpolation=cv2.INTER_LINEAR)
            tgt_w = cv2.resize(self._tgt, (pw, ph), interpolation=cv2.INTER_LINEAR)
        else:
            pw, ph = W, H
            src_w = self._src
            tgt_w = self._tgt

        try:
            # Elmozdítás-mezők gyűjtése az aktív módokból
            dx_fwd_list, dy_fwd_list = [], []
            dx_bwd_list, dy_bwd_list = [], []

            for mode in self._mode:
                if mode == 'tps':
                    dx_f, dy_f = self._get_disp_tps(self._rbf_fwd, t,       grid_n)
                    dx_b, dy_b = self._get_disp_tps(self._rbf_bwd, 1.0 - t, grid_n)
                elif mode == 'delaunay':
                    dx_f, dy_f = self._get_disp_delaunay(forward=True,  t=t,         grid_n=grid_n)
                    dx_b, dy_b = self._get_disp_delaunay(forward=False, t=1.0 - t,   grid_n=grid_n)
                elif mode == 'idw':
                    dx_f, dy_f = self._get_disp_idw(forward=True,  t=t,         grid_n=grid_n)
                    dx_b, dy_b = self._get_disp_idw(forward=False, t=1.0 - t,   grid_n=grid_n)
                else:
                    continue

                dx_fwd_list.append(dx_f); dy_fwd_list.append(dy_f)
                dx_bwd_list.append(dx_b); dy_bwd_list.append(dy_b)

            # Blend (átlag)
            if not dx_fwd_list:
                return cv2.addWeighted(src_w, 1.0 - t, tgt_w, t, 0)

            dx_fwd = np.mean(dx_fwd_list, axis=0).astype(np.float32)
            dy_fwd = np.mean(dy_fwd_list, axis=0).astype(np.float32)
            dx_bwd = np.mean(dx_bwd_list, axis=0).astype(np.float32)
            dy_bwd = np.mean(dy_bwd_list, axis=0).astype(np.float32)

            # Remap map generálás
            map_x_s, map_y_s = self._disp_to_remap(dx_fwd, dy_fwd, pw, ph)
            map_x_t, map_y_t = self._disp_to_remap(dx_bwd, dy_bwd, pw, ph)

            src_warped = cv2.remap(src_w, map_x_s, map_y_s,
                                   interpolation=cv2.INTER_LINEAR,
                                   borderMode=cv2.BORDER_REFLECT)
            tgt_warped = cv2.remap(tgt_w, map_x_t, map_y_t,
                                   interpolation=cv2.INTER_LINEAR,
                                   borderMode=cv2.BORDER_REFLECT)

            # Cross-dissolve
            return cv2.addWeighted(src_warped, 1.0 - t, tgt_warped, t, 0)

        except Exception as e:
            print(f"[WarpEngine] Warp hiba t={t:.2f}: {e}")
            # Fallback: csak dissolve
            src_r = cv2.resize(self._src, (pw, ph)) if preview else self._src
            tgt_r = cv2.resize(self._tgt, (pw, ph)) if preview else self._tgt
            return cv2.addWeighted(src_r, 1.0 - t, tgt_r, t, 0)

    # ── Elmozdítás-mező számítók ──────────────────────────────

    def _get_disp_tps(self, rbf, t: float, grid_n: int
                       ) -> tuple[np.ndarray, np.ndarray]:
        """
        TPS elmozdítás-mező durva rácson.
        Visszatér: (dx_coarse, dy_coarse) – shape (grid_n, grid_n)
        """
        gx = np.linspace(0, 1, grid_n, dtype=np.float32)
        gy = np.linspace(0, 1, grid_n, dtype=np.float32)
        gx2, gy2 = np.meshgrid(gx, gy)
        grid_pts = np.column_stack([gx2.ravel(), gy2.ravel()])

        displaced = rbf(grid_pts).astype(np.float32)

        dx = ((displaced[:, 0] - grid_pts[:, 0]) * t).reshape(grid_n, grid_n)
        dy = ((displaced[:, 1] - grid_pts[:, 1]) * t).reshape(grid_n, grid_n)
        return dx, dy

    def _get_disp_delaunay(self, forward: bool, t: float, grid_n: int
                            ) -> tuple[np.ndarray, np.ndarray]:
        """
        Delaunay háromszöghálós elmozdítás-mező.

        Közbenső vezérlőpontokat számít ki (forward: src+t*(tgt-src)),
        háromszögesíti, majd minden rácspont baricentrikus koordinátáit
        használja a forráspozíció meghatározásához.

        Visszatér: (dx_coarse, dy_coarse) – shape (grid_n, grid_n)
        """
        from scipy.spatial import Delaunay

        if self._src_pts is None or self._tgt_pts is None:
            return self._get_disp_tps(
                self._rbf_fwd if forward else self._rbf_bwd, t, grid_n)

        src_pts = self._src_pts   # Nx2
        tgt_pts = self._tgt_pts   # Nx2

        if forward:
            # Forrás → cél irány: közbülső pontok a source oldalon
            ctrl_mid  = src_pts + t * (tgt_pts - src_pts)   # interpolált pozíciók
            ctrl_from = src_pts                              # honnan jövünk
        else:
            # Visszafele: cél → forrás
            ctrl_mid  = tgt_pts + t * (src_pts - tgt_pts)
            ctrl_from = tgt_pts

        # Rács pontok (normalizált)
        gx = np.linspace(0, 1, grid_n, dtype=np.float32)
        gy = np.linspace(0, 1, grid_n, dtype=np.float32)
        gx2, gy2 = np.meshgrid(gx, gy)
        grid_pts = np.column_stack([gx2.ravel(), gy2.ravel()])   # Mx2

        # Delaunay trianguláció a közbülső pontokon
        try:
            tri = Delaunay(ctrl_mid)
        except Exception:
            return self._get_disp_tps(
                self._rbf_fwd if forward else self._rbf_bwd, t, grid_n)

        # Háromszög keresés minden rácspont számára
        sid = tri.find_simplex(grid_pts)   # M, értéke -1 ha kívül esik

        M = len(grid_pts)
        displaced = np.empty((M, 2), dtype=np.float32)

        # Vektorizált baricentrikus számítás (csak belső pontokra)
        inside = sid >= 0
        if inside.any():
            s_in   = sid[inside]
            pts_in = grid_pts[inside]       # K x 2

            # tri.transform: (nsimplices, ndim+1, ndim)
            # [:2, :] = T mátrix, [2, :] = origin
            T      = tri.transform[s_in, :2, :]   # K x 2 x 2
            origin = tri.transform[s_in,  2, :]   # K x 2

            # Baricentrikus koordináták az első két csúcsra
            b_partial = np.einsum('kij,kj->ki', T, pts_in - origin)  # K x 2
            bary      = np.hstack([b_partial,
                                   (1.0 - b_partial.sum(axis=1, keepdims=True))])  # K x 3

            # Háromszög csúcsindexei
            vx = tri.simplices[s_in]   # K x 3
            # Forráspozíciók a csúcsokon
            src_vx = ctrl_from[vx]     # K x 3 x 2
            displaced[inside] = np.einsum('ki,kij->kj', bary, src_vx)

        # Kívül eső rácspont → legközelebbi vezérlőponttól IDW fallback
        if (~inside).any():
            pts_out = grid_pts[~inside]
            diff    = pts_out[:, None, :] - ctrl_mid[None, :, :]    # K' x N x 2
            dist2   = (diff ** 2).sum(axis=2) + 1e-8
            w       = 1.0 / dist2
            w      /= w.sum(axis=1, keepdims=True)
            displaced[~inside] = (w[:, :, None] * ctrl_from[None, :, :]).sum(axis=1)

        dx = (displaced[:, 0] - grid_pts[:, 0]).reshape(grid_n, grid_n)
        dy = (displaced[:, 1] - grid_pts[:, 1]).reshape(grid_n, grid_n)
        return dx.astype(np.float32), dy.astype(np.float32)

    def _get_disp_idw(self, forward: bool, t: float, grid_n: int
                       ) -> tuple[np.ndarray, np.ndarray]:
        """
        Inverse Distance Weighting elmozdítás-mező.
        Súlyok: 1/dist² (eps=1e-8 a nulladivízió ellen).
        Visszatér: (dx_coarse, dy_coarse) – shape (grid_n, grid_n)
        """
        if self._src_pts is None or self._tgt_pts is None:
            return self._get_disp_tps(
                self._rbf_fwd if forward else self._rbf_bwd, t, grid_n)

        src_pts = self._src_pts   # Nx2
        tgt_pts = self._tgt_pts   # Nx2

        if forward:
            ctrl_from = src_pts
            ctrl_to   = tgt_pts
        else:
            ctrl_from = tgt_pts
            ctrl_to   = src_pts

        # Közbenső vezérlőpontok (mint Delaunay-nál)
        ctrl_iv = ctrl_from + t * (ctrl_to - ctrl_from)  # közbülső

        # Rács pontok
        gx = np.linspace(0, 1, grid_n, dtype=np.float32)
        gy = np.linspace(0, 1, grid_n, dtype=np.float32)
        gx2, gy2 = np.meshgrid(gx, gy)
        grid_pts = np.column_stack([gx2.ravel(), gy2.ravel()])  # Mx2

        # IDW: súlyok a közbenső pozíciók alapján
        diff  = grid_pts[:, None, :] - ctrl_iv[None, :, :]  # M x N x 2
        dist2 = (diff ** 2).sum(axis=2) + 1e-8              # M x N
        w     = 1.0 / dist2                                  # M x N
        w    /= w.sum(axis=1, keepdims=True)

        # A cél-pozíció: honnan olvasunk (forrás oldal)
        displaced = (w[:, :, None] * ctrl_from[None, :, :]).sum(axis=1)  # M x 2

        dx = (displaced[:, 0] - grid_pts[:, 0]).reshape(grid_n, grid_n)
        dy = (displaced[:, 1] - grid_pts[:, 1]).reshape(grid_n, grid_n)
        return dx.astype(np.float32), dy.astype(np.float32)

    # ── Remap segédek ─────────────────────────────────────────

    def _disp_to_remap(self, dx_coarse: np.ndarray, dy_coarse: np.ndarray,
                        W: int, H: int) -> tuple[np.ndarray, np.ndarray]:
        """
        Durva rácsú elmozdítás-mező → teljes felbontású cv2.remap map.
        1. Bicubic interpoláció a teljes felbontásra
        2. map_x, map_y: honnan jön az adott pixel (pixel koordináta)
        """
        dx_full = cv2.resize(dx_coarse, (W, H), interpolation=cv2.INTER_CUBIC)
        dy_full = cv2.resize(dy_coarse, (W, H), interpolation=cv2.INTER_CUBIC)

        base_x = np.tile(
            np.linspace(0, 1, W, dtype=np.float32), (H, 1))
        base_y = np.tile(
            np.linspace(0, 1, H, dtype=np.float32)[:, None], (1, W))

        map_x = np.clip((base_x + dx_full) * W, 0, W - 1).astype(np.float32)
        map_y = np.clip((base_y + dy_full) * H, 0, H - 1).astype(np.float32)
        return map_x, map_y

    def _build_remap(self, rbf, t: float,
                      W: int, H: int, grid_n: int
                      ) -> tuple[np.ndarray, np.ndarray]:
        """Kompatibilitás: régi hívások TPS-sel futnak."""
        dx, dy = self._get_disp_tps(rbf, t, grid_n)
        return self._disp_to_remap(dx, dy, W, H)

    def _resize_preview(self, img: np.ndarray) -> np.ndarray:
        H, W = img.shape[:2]
        scale = min(1.0, self.PREVIEW_MAX / max(W, H))
        if scale >= 1.0:
            return img
        return cv2.resize(img, (int(W * scale), int(H * scale)),
                           interpolation=cv2.INTER_LINEAR)

    # ── Export segédek ────────────────────────────────────────

    @staticmethod
    def frames_to_gif(frames: list[np.ndarray],
                       path: str, fps: int = 24):
        """Képkockák mentése GIF-be (Pillow szükséges)."""
        from PIL import Image
        duration_ms = int(1000 / fps)
        pil_frames = [Image.fromarray(f) for f in frames]
        pil_frames[0].save(
            path,
            save_all=True,
            append_images=pil_frames[1:],
            loop=0,
            duration=duration_ms,
            optimize=False
        )

    @staticmethod
    def frames_to_mp4(frames: list[np.ndarray],
                       path: str, fps: int = 24):
        """Képkockák mentése MP4-be (OpenCV VideoWriter)."""
        if not frames:
            return
        H, W = frames[0].shape[:2]
        fourcc = cv2.VideoWriter_fourcc(*'mp4v')
        out    = cv2.VideoWriter(path, fourcc, fps, (W, H))
        for f in frames:
            out.write(cv2.cvtColor(f, cv2.COLOR_RGB2BGR))
        out.release()
