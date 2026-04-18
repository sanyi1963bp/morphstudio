"""
MorphStudio - ImageProcessor
Képelőkészítés: vágás, méretezés, normalizálás.
"""

import cv2
import numpy as np
from pathlib import Path


class ImageProcessor:
    """Képek betöltése, vágása és egységes felbontásra hozása."""

    SUPPORTED = {".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif", ".webp"}

    @staticmethod
    def load(path: str) -> np.ndarray:
        img = cv2.imread(path, cv2.IMREAD_COLOR)
        if img is None:
            raise FileNotFoundError(f"Nem olvasható: {path}")
        return cv2.cvtColor(img, cv2.COLOR_BGR2RGB)

    @staticmethod
    def save(img: np.ndarray, path: str):
        cv2.imwrite(path, cv2.cvtColor(img, cv2.COLOR_RGB2BGR))

    @staticmethod
    def resize_to_match(src: np.ndarray, tgt: np.ndarray,
                        strategy: str = "smaller") -> tuple[np.ndarray, np.ndarray]:
        """
        Mindkét képet azonos felbontásra hozza.
        strategy: 'smaller' = a kisebb kép méretét veszi (nem upscale)
                  'larger'  = a nagyobb kép méretéhez igazít
                  (w, h)    = explicit méret
        """
        sh, sw = src.shape[:2]
        th, tw = tgt.shape[:2]

        if isinstance(strategy, tuple):
            tw, th = strategy
            sw, sh = strategy

        elif strategy == "smaller":
            if sw * sh <= tw * th:
                tw, th = sw, sh
            else:
                sw, sh = tw, th
        elif strategy == "larger":
            if sw * sh >= tw * th:
                tw, th = sw, sh
            else:
                sw, sh = tw, th

        src_r = cv2.resize(src, (sw, sh), interpolation=cv2.INTER_CUBIC)
        tgt_r = cv2.resize(tgt, (tw, th), interpolation=cv2.INTER_CUBIC)
        return src_r, tgt_r

    @staticmethod
    def crop_to_ratio(img: np.ndarray, target_w: int, target_h: int) -> np.ndarray:
        """Képet a megadott arányra vágja középre igazítva."""
        h, w = img.shape[:2]
        target_ratio = target_w / target_h
        current_ratio = w / h

        if current_ratio > target_ratio:
            new_w = int(h * target_ratio)
            x = (w - new_w) // 2
            return img[:, x:x + new_w]
        else:
            new_h = int(w / target_ratio)
            y = (h - new_h) // 2
            return img[y:y + new_h, :]

    @staticmethod
    def auto_crop_pair(src: np.ndarray, tgt: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """
        Automatikus vágás: azonos arányra hozza a két képet
        a kisebb kép aránya alapján, majd azonos felbontásra méretezi.
        LightGlue-alapú precíz vágás: következő fázisban.
        """
        sh, sw = src.shape[:2]
        th, tw = tgt.shape[:2]

        # Célméret: kisebb kép felbontása
        if sw * sh <= tw * th:
            out_w, out_h = sw, sh
        else:
            out_w, out_h = tw, th

        src_c = ImageProcessor.crop_to_ratio(src, out_w, out_h)
        tgt_c = ImageProcessor.crop_to_ratio(tgt, out_w, out_h)

        src_r = cv2.resize(src_c, (out_w, out_h), interpolation=cv2.INTER_CUBIC)
        tgt_r = cv2.resize(tgt_c, (out_w, out_h), interpolation=cv2.INTER_CUBIC)

        return src_r, tgt_r

    @staticmethod
    def numpy_to_pixmap(img: np.ndarray):
        """NumPy RGB kép → QPixmap."""
        from PySide6.QtGui import QImage, QPixmap
        h, w, ch = img.shape
        qi = QImage(img.data, w, h, ch * w, QImage.Format_RGB888)
        return QPixmap.fromImage(qi)
