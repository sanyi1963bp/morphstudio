"""
MorphStudio - WarpEngine
RBF (Thin-Plate Spline) alapú képtorzítás és cross-dissolve morph.

Kétszintű számítás:
  Preview:  durva rács (50×50) + preview felbontás → ~30-80ms
  Full-res: finom rács (200×200) + teljes felbontás → háttérszálon

Algoritmus:
  1. RBFInterpolator illesztése a pontpárokra
  2. Durva rácson kiértékelés → displacement field
  3. Bicubic interpoláció teljes felbontásra (cv2.resize)
  4. cv2.remap → pixelek átrendezése
  5. Cross-dissolve: (1-t)*warp_src + t*warp_tgt
"""

from __future__ import annotations
import cv2
import numpy as np
from typing import Optional
from threading import Thread, Event


class WarpEngine:
    """Képpár morfálása pontpárok alapján."""

    PREVIEW_MAX  = 640    # px – preview max. szélesség/magasság
    GRID_PREVIEW = 50     # rácspontok száma preview-hoz (50×50)
    GRID_FULL    = 200    # rácspontok száma full-res-hez (200×200)

    def __init__(self):
        self._src: Optional[np.ndarray] = None
        self._tgt: Optional[np.ndarray] = None
        self._rbf_fwd = None    # src→tgt RBF
        self._rbf_bwd = None    # tgt→src RBF
        self._ready   = False
        self._cache: dict[float, np.ndarray] = {}  # t → morph kép cache

        # Háttérszál full-res számításhoz
        self._bg_thread: Optional[Thread] = None
        self._bg_cancel = Event()
        self.on_full_res_ready = None   # callback(t, img)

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

        if len(src_pts) < 3 or len(tgt_pts) < 3:
            self._ready = False
            return False

        try:
            self._rbf_fwd = RBFInterpolator(
                src_pts, tgt_pts, kernel='thin_plate_spline', smoothing=0.0)
            self._rbf_bwd = RBFInterpolator(
                tgt_pts, src_pts, kernel='thin_plate_spline', smoothing=0.0)
            self._ready = True
            self._cache.clear()
            return True
        except Exception as e:
            print(f"[WarpEngine] RBF hiba: {e}")
            self._ready = False
            return False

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
        if t_key in self._cache:
            return self._cache[t_key]

        result = self._compute_morph(t, preview=True)
        if result is not None:
            self._cache[t_key] = result
        return result

    def morph_full_res(self, t: float,
                        callback=None):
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
        """Morph kép kiszámítása adott t értékre."""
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
            # Forrás kép warpja a cél felé (t erősséggel)
            map_x_s, map_y_s = self._build_remap(
                self._rbf_fwd, t, pw, ph, grid_n)
            src_warped = cv2.remap(
                src_w, map_x_s, map_y_s,
                interpolation=cv2.INTER_LINEAR,
                borderMode=cv2.BORDER_REFLECT)

            # Cél kép warpja a forrás felé ((1-t) erősséggel)
            map_x_t, map_y_t = self._build_remap(
                self._rbf_bwd, 1.0 - t, pw, ph, grid_n)
            tgt_warped = cv2.remap(
                tgt_w, map_x_t, map_y_t,
                interpolation=cv2.INTER_LINEAR,
                borderMode=cv2.BORDER_REFLECT)

            # Cross-dissolve
            result = cv2.addWeighted(
                src_warped, 1.0 - t,
                tgt_warped, t, 0)

            return result

        except Exception as e:
            print(f"[WarpEngine] Warp hiba t={t:.2f}: {e}")
            # Fallback: csak dissolve
            src_r = cv2.resize(self._src, (pw, ph)) if preview else self._src
            tgt_r = cv2.resize(self._tgt, (pw, ph)) if preview else self._tgt
            return cv2.addWeighted(src_r, 1.0-t, tgt_r, t, 0)

    def _build_remap(self, rbf, t: float,
                      W: int, H: int, grid_n: int
                      ) -> tuple[np.ndarray, np.ndarray]:
        """
        Displacement field építése RBF alapján.
        1. Durva rácson RBF kiértékelés
        2. Bicubic interpoláció teljes felbontásra
        3. Inverz warp map (map_x, map_y) generálása
        """
        # Durva rács (normalizált)
        gx = np.linspace(0, 1, grid_n, dtype=np.float32)
        gy = np.linspace(0, 1, grid_n, dtype=np.float32)
        gx2, gy2 = np.meshgrid(gx, gy)
        grid_pts = np.column_stack([gx2.ravel(), gy2.ravel()])

        # RBF kiértékelés
        displaced = rbf(grid_pts).astype(np.float32)

        # Eltolás = cél - forrás, t-vel skálázva
        dx_coarse = ((displaced[:, 0] - grid_pts[:, 0]) * t
                     ).reshape(grid_n, grid_n)
        dy_coarse = ((displaced[:, 1] - grid_pts[:, 1]) * t
                     ).reshape(grid_n, grid_n)

        # Interpoláció teljes felbontásra
        dx_full = cv2.resize(dx_coarse, (W, H),
                              interpolation=cv2.INTER_CUBIC)
        dy_full = cv2.resize(dy_coarse, (W, H),
                              interpolation=cv2.INTER_CUBIC)

        # map_x, map_y: honnan jön az adott pixel
        base_x = np.tile(
            np.linspace(0, 1, W, dtype=np.float32), (H, 1))
        base_y = np.tile(
            np.linspace(0, 1, H, dtype=np.float32)[:, None], (1, W))

        map_x = np.clip((base_x + dx_full) * W, 0, W - 1).astype(np.float32)
        map_y = np.clip((base_y + dy_full) * H, 0, H - 1).astype(np.float32)

        return map_x, map_y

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
