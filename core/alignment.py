"""
MorphStudio - SimilarityAligner
Hasonlósági transzformáció (eltolás + forgatás + egyenletes zoom)
horgánypontok alapján, majd axis-aligned crop a közös tartalomra.
"""

from __future__ import annotations
import cv2
import numpy as np
from typing import Optional


class SimilarityAligner:
    """
    Két kép igazítása horgánypontok alapján.

    Csak 4-DOF hasonlósági transzformáció engedélyezett:
      ✓ Eltolás (tx, ty)
      ✓ Forgatás (θ)
      ✓ Egyenletes zoom (s)
      ✗ Nyújtás / torzítás

    Mátrix alakja:
      [ s·cos(θ)  -s·sin(θ)  tx ]
      [ s·sin(θ)   s·cos(θ)  ty ]
    """

    def __init__(self):
        self._M: Optional[np.ndarray] = None   # 2×3 affin mátrix
        self._crop: Optional[tuple]   = None   # (x, y, w, h)

    # ── Transzformáció számítás ───────────────────────────────

    def compute(self,
                src_pts: list[tuple],
                tgt_pts: list[tuple]) -> bool:
        """
        Legjobb hasonlósági transzformáció kiszámítása RANSAC-kal.
        src_pts: horgánypontok a forrás képen (pixel)
        tgt_pts: horgánypontok a cél képen (pixel)
        Visszatér: True ha sikeres
        """
        if len(src_pts) < 2 or len(tgt_pts) < 2:
            return False

        s = np.float32(src_pts)
        t = np.float32(tgt_pts)

        # estimateAffinePartial2D = similarity transform (nem shear/non-uniform scale)
        M, inliers = cv2.estimateAffinePartial2D(
            t, s,
            method=cv2.RANSAC,
            ransacReprojThreshold=5.0,
            maxIters=2000,
            confidence=0.995
        )

        if M is None:
            # Fallback: 2 pontból zárt megoldás
            M = self._closed_form(s, t)

        if M is None:
            return False

        self._M = M
        return True

    @staticmethod
    def _closed_form(src: np.ndarray, tgt: np.ndarray) -> Optional[np.ndarray]:
        """2 pontból analitikus hasonlósági transzformáció."""
        if len(src) < 2:
            return None
        # Procrustes 2-pont megoldás
        dx_s = src[1, 0] - src[0, 0];  dy_s = src[1, 1] - src[0, 1]
        dx_t = tgt[1, 0] - tgt[0, 0];  dy_t = tgt[1, 1] - tgt[0, 1]
        len_t = np.hypot(dx_t, dy_t)
        len_s = np.hypot(dx_s, dy_s)
        if len_t < 1e-6:
            return None
        s = len_s / len_t
        cos_t = (dx_t * dx_s + dy_t * dy_s) / (len_t * len_s)
        sin_t = (dx_t * dy_s - dy_t * dx_s) / (len_t * len_s)
        cos_t = np.clip(cos_t, -1, 1)
        sin_t = np.clip(sin_t, -1, 1)
        sc, ss = s * cos_t, s * sin_t
        tx = src[0, 0] - sc * tgt[0, 0] + ss * tgt[0, 1]
        ty = src[0, 1] - ss * tgt[0, 0] - sc * tgt[0, 1]
        return np.float32([[sc, -ss, tx],
                           [ss,  sc, ty]])

    # ── Transzformáció alkalmazása ────────────────────────────

    def align(self,
              src_img: np.ndarray,
              tgt_img: np.ndarray) -> tuple[np.ndarray, np.ndarray, dict]:
        """
        tgt_img-t igazítja src_img koordináta-rendszerébe,
        majd mindkettőt a közös tartalomra vágja.

        Visszatér: (src_cropped, tgt_cropped, info_dict)
        """
        if self._M is None:
            raise RuntimeError("Előbb hívd meg a compute() metódust!")

        H, W = src_img.shape[:2]

        # Cél kép igazítása
        tgt_aligned = cv2.warpAffine(
            tgt_img, self._M, (W, H),
            flags=cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=(0, 0, 0)
        )

        # Közös tartalom meghatározása és vágás
        crop = self._find_axis_aligned_crop(tgt_aligned, W, H)
        if crop is None:
            info = self.transform_info()
            info['crop'] = None
            info['warning'] = 'Nem sikerült érvényes vágási területet találni'
            return src_img, tgt_aligned, info

        x, y, cw, ch = crop
        self._crop = crop

        src_cropped = src_img[y:y+ch, x:x+cw].copy()
        tgt_cropped = tgt_aligned[y:y+ch, x:x+cw].copy()

        info = self.transform_info()
        info['crop'] = crop
        info['output_size'] = (cw, ch)
        return src_cropped, tgt_cropped, info

    def _find_axis_aligned_crop(self,
                                 aligned: np.ndarray,
                                 W: int, H: int) -> Optional[tuple]:
        """
        Megtalálja a legnagyobb axis-aligned téglalapot ahol az igazított kép
        tartalmaz érvényes pixelt (nem fekete szél).

        Megközelítés:
          1. Érvényes maszk → oszlopok és sorok ahol MINDEN pixel érvényes
          2. Az így kapott tartomány garantáltan tartalmaz képtartalmat
          3. Ha ez üres, lazább feltétellel próbálkozik
        """
        # Érvényes maszk
        if aligned.ndim == 3:
            gray = cv2.cvtColor(aligned, cv2.COLOR_RGB2GRAY)
        else:
            gray = aligned
        _, mask = cv2.threshold(gray, 8, 255, cv2.THRESH_BINARY)

        # 1. kísérlet: sorok és oszlopok ahol MINDEN pixel érvényes
        row_all = (mask == 255).all(axis=1)
        col_all = (mask == 255).all(axis=0)
        ry = np.where(row_all)[0]
        cx = np.where(col_all)[0]

        if len(ry) > 10 and len(cx) > 10:
            y0, y1 = int(ry[0]),  int(ry[-1])
            x0, x1 = int(cx[0]),  int(cx[-1])
            if (x1 - x0) > W * 0.1 and (y1 - y0) > H * 0.1:
                return (x0, y0, x1 - x0 + 1, y1 - y0 + 1)

        # 2. kísérlet: konzervatív bounding box + margin
        rows = np.where((mask > 0).any(axis=1))[0]
        cols = np.where((mask > 0).any(axis=0))[0]
        if len(rows) == 0 or len(cols) == 0:
            return None

        y0, y1 = int(rows[0]), int(rows[-1])
        x0, x1 = int(cols[0]), int(cols[-1])

        # Margin: a szélső pixelek bizonytalan – kis ráhagyás
        margin = max(3, int(min(W, H) * 0.02))
        y0 += margin;  y1 -= margin
        x0 += margin;  x1 -= margin

        if y1 <= y0 + 10 or x1 <= x0 + 10:
            return None

        return (x0, y0, x1 - x0, y1 - y0)

    # ── Horgánypont-transzformáció ────────────────────────────

    def transform_anchor_points(self,
                                 tgt_pts_pixel: list[tuple],
                                 crop_offset: tuple = (0, 0)
                                 ) -> list[tuple]:
        """
        Cél oldali horgánypontokat a forrás koordináta-rendszerébe transzformálja,
        figyelembe véve a vágási eltolást.
        """
        if self._M is None:
            return tgt_pts_pixel
        ox, oy = crop_offset
        result = []
        for px, py in tgt_pts_pixel:
            nx = self._M[0, 0] * px + self._M[0, 1] * py + self._M[0, 2] - ox
            ny = self._M[1, 0] * px + self._M[1, 1] * py + self._M[1, 2] - oy
            result.append((float(nx), float(ny)))
        return result

    # ── Információ ───────────────────────────────────────────

    def transform_info(self) -> dict:
        """Transzformáció paraméterei olvasható formában."""
        if self._M is None:
            return {}
        M = self._M
        scale = float(np.sqrt(M[0, 0]**2 + M[1, 0]**2))
        angle = float(np.degrees(np.arctan2(M[1, 0], M[0, 0])))
        return {
            'scale':     round(scale, 4),
            'angle_deg': round(angle, 2),
            'tx':        round(float(M[0, 2]), 1),
            'ty':        round(float(M[1, 2]), 1),
        }

    @property
    def matrix(self) -> Optional[np.ndarray]:
        return self._M

    @property
    def crop_rect(self) -> Optional[tuple]:
        return self._crop


# ── Segédfüggvény ─────────────────────────────────────────────

def align_images(src_img: np.ndarray,
                 tgt_img: np.ndarray,
                 src_anchors_px: list[tuple],
                 tgt_anchors_px: list[tuple]
                 ) -> tuple[np.ndarray, np.ndarray, dict]:
    """
    Egyszerűsített hívás: két kép + horgánypontok → igazított képpár.
    A két kép lehet különböző méretű – a kisebb lesz a célméret.
    """
    # Ha a cél kép nagyobb, előbb ahhoz méretezünk
    sh, sw = src_img.shape[:2]
    th, tw = tgt_img.shape[:2]

    if sw * sh > tw * th:
        # src a nagyobb – átméretezzük
        scale = min(tw / sw, th / sh)
        new_w, new_h = int(sw * scale), int(sh * scale)
        src_img = cv2.resize(src_img, (new_w, new_h), interpolation=cv2.INTER_CUBIC)
        src_anchors_px = [(x * scale, y * scale) for x, y in src_anchors_px]

    aligner = SimilarityAligner()
    if not aligner.compute(src_anchors_px, tgt_anchors_px):
        return src_img, cv2.resize(tgt_img, (src_img.shape[1], src_img.shape[0]),
                                    interpolation=cv2.INTER_CUBIC), {'error': 'Nem sikerült transzformációt számítani'}

    return aligner.align(src_img, tgt_img)
