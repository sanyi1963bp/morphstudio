"""
MorphStudio - AutoMatcher
Automatikus pontpárosítás két kép között.

Stratégia (fallback sorrendben):
  1. DISK + LightGlue  (ha elérhető: pip install lightglue)
  2. SIFT  + BFMatcher + Lowe-arány teszt  (opencv-python 4.4+)
  3. ORB   + BFMatcher + Lowe-arány teszt  (mindig elérhető)

Eredmény: lista[(src_norm, tgt_norm, confidence)]
  src_norm, tgt_norm: (x, y) normalizált 0..1 koordináták
  confidence: 0..1 arány (SIFT/ORB esetén az arány tesztet tükrözi)
"""

from __future__ import annotations
import cv2
import numpy as np
from typing import Optional


# ─────────────────────────────────────────────────────────────
# Segédfüggvények
# ─────────────────────────────────────────────────────────────

def _to_gray(img: np.ndarray) -> np.ndarray:
    """RGB → szürkeárnyalatos konverzió."""
    if img.ndim == 3:
        return cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    return img


def _norm(kp: cv2.KeyPoint, W: int, H: int) -> tuple[float, float]:
    """KeyPoint pixel → normalizált koordináta."""
    return (kp.pt[0] / W, kp.pt[1] / H)


# ─────────────────────────────────────────────────────────────
# Egyéni matcher osztályok
# ─────────────────────────────────────────────────────────────

class _SiftMatcher:
    """SIFT + BFMatcher + Lowe-arány teszt."""

    NAME = "SIFT"

    @staticmethod
    def available() -> bool:
        try:
            cv2.SIFT_create()
            return True
        except AttributeError:
            return False

    def match(self, src_gray: np.ndarray, tgt_gray: np.ndarray,
              ratio: float = 0.75
              ) -> list[tuple[tuple, tuple, float]]:
        detector = cv2.SIFT_create(nfeatures=2000)
        kp1, des1 = detector.detectAndCompute(src_gray, None)
        kp2, des2 = detector.detectAndCompute(tgt_gray, None)

        if des1 is None or des2 is None or len(kp1) < 4 or len(kp2) < 4:
            return []

        bf = cv2.BFMatcher(cv2.NORM_L2)
        raw = bf.knnMatch(des1, des2, k=2)

        H, W = src_gray.shape[:2]
        tH, tW = tgt_gray.shape[:2]

        results = []
        for m_pair in raw:
            if len(m_pair) < 2:
                continue
            m, n = m_pair
            if m.distance < ratio * n.distance:
                conf = 1.0 - (m.distance / (n.distance + 1e-6))
                src_n = _norm(kp1[m.queryIdx], W, H)
                tgt_n = _norm(kp2[m.trainIdx], tW, tH)
                results.append((src_n, tgt_n, float(conf)))
        return results


class _OrbMatcher:
    """ORB + BFMatcher + Lowe-arány teszt (garantáltan elérhető)."""

    NAME = "ORB"

    @staticmethod
    def available() -> bool:
        return True

    def match(self, src_gray: np.ndarray, tgt_gray: np.ndarray,
              ratio: float = 0.75
              ) -> list[tuple[tuple, tuple, float]]:
        detector = cv2.ORB_create(nfeatures=1500)
        kp1, des1 = detector.detectAndCompute(src_gray, None)
        kp2, des2 = detector.detectAndCompute(tgt_gray, None)

        if des1 is None or des2 is None or len(kp1) < 4 or len(kp2) < 4:
            return []

        bf = cv2.BFMatcher(cv2.NORM_HAMMING)
        try:
            raw = bf.knnMatch(des1, des2, k=2)
        except cv2.error:
            return []

        H, W = src_gray.shape[:2]
        tH, tW = tgt_gray.shape[:2]

        results = []
        for m_pair in raw:
            if len(m_pair) < 2:
                continue
            m, n = m_pair
            if m.distance < ratio * n.distance:
                conf = 1.0 - (m.distance / (n.distance + 1e-6))
                src_n = _norm(kp1[m.queryIdx], W, H)
                tgt_n = _norm(kp2[m.trainIdx], tW, tH)
                results.append((src_n, tgt_n, float(conf)))
        return results


class _LightGlueMatcher:
    """DISK + LightGlue (ha elérhető)."""

    NAME = "DISK+LightGlue"

    @staticmethod
    def available() -> bool:
        try:
            import torch          # noqa: F401
            import lightglue      # noqa: F401
            return True
        except ImportError:
            return False

    def match(self, src_img: np.ndarray, tgt_img: np.ndarray,
              ratio: float = 0.75
              ) -> list[tuple[tuple, tuple, float]]:
        import torch
        from lightglue import LightGlue, DISK
        from lightglue.utils import rbd

        device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')

        extractor = DISK(max_num_keypoints=2048).eval().to(device)
        matcher   = LightGlue(features='disk').eval().to(device)

        def _to_tensor(img: np.ndarray) -> torch.Tensor:
            rgb = img if img.ndim == 3 else np.stack([img]*3, -1)
            t   = torch.from_numpy(rgb).permute(2, 0, 1).float() / 255.0
            return t.unsqueeze(0).to(device)

        H0, W0 = src_img.shape[:2]
        H1, W1 = tgt_img.shape[:2]

        with torch.no_grad():
            feats0 = extractor.extract(_to_tensor(src_img))
            feats1 = extractor.extract(_to_tensor(tgt_img))
            matches01 = matcher({'image0': feats0, 'image1': feats1})
            feats0, feats1, matches01 = rbd(feats0), rbd(feats1), rbd(matches01)

        kp0 = feats0['keypoints'].cpu().numpy()
        kp1 = feats1['keypoints'].cpu().numpy()
        m01 = matches01['matches'].cpu().numpy()
        sc  = matches01.get('matching_scores0', None)
        scores = sc.cpu().numpy() if sc is not None else np.ones(len(m01))

        results = []
        for (i, j), conf in zip(m01, scores):
            if conf < (1.0 - ratio):
                continue
            src_n = (float(kp0[i, 0]) / W0, float(kp0[i, 1]) / H0)
            tgt_n = (float(kp1[j, 0]) / W1, float(kp1[j, 1]) / H1)
            results.append((src_n, tgt_n, float(conf)))
        return results


# ─────────────────────────────────────────────────────────────
# Fő API
# ─────────────────────────────────────────────────────────────

def find_matches(
    src_img: np.ndarray,
    tgt_img: np.ndarray,
    *,
    ratio: float = 0.75,
    min_confidence: float = 0.3,
    max_pairs: int = 80,
    prefer_lightglue: bool = True,
) -> tuple[list[tuple[tuple, tuple, float]], str]:
    """
    Automatikus pontpárosítás a legjobb elérhető módszerrel.

    Visszatér: (párok, módszer neve)
      párok: [(src_norm, tgt_norm, confidence), ...]
        – src_norm, tgt_norm: (x, y) 0..1 normalizált
        – confidence: 0..1

    Paraméterek:
      ratio           – Lowe-arány teszt küszöbe (0.65–0.85)
      min_confidence  – minimális konfidencia szűrés után
      max_pairs       – maximum visszaadott párok száma
      prefer_lightglue – próbálja-e a LightGlue-t először
    """
    src_gray = _to_gray(src_img)
    tgt_gray = _to_gray(tgt_img)

    # Matcher kiválasztása
    matchers = []
    if prefer_lightglue and _LightGlueMatcher.available():
        matchers.append(_LightGlueMatcher())
    if _SiftMatcher.available():
        matchers.append(_SiftMatcher())
    matchers.append(_OrbMatcher())

    matcher = matchers[0]
    method_name = matcher.NAME

    # Futtatás
    if isinstance(matcher, _LightGlueMatcher):
        raw = matcher.match(src_img, tgt_img, ratio=ratio)
    else:
        raw = matcher.match(src_gray, tgt_gray, ratio=ratio)

    # Szűrés konfidencia alapján
    filtered = [(s, t, c) for s, t, c in raw if c >= min_confidence]

    # Rendezés konfidencia szerint (legjobb elöl)
    filtered.sort(key=lambda x: x[2], reverse=True)

    # Geometriai szűrés (RANSAC homográfia) – outlier eldobás
    if len(filtered) >= 8:
        filtered = _ransac_filter(filtered)

    # Maximális darab
    result = filtered[:max_pairs]

    return result, method_name


def _ransac_filter(
    pairs: list[tuple[tuple, tuple, float]]
) -> list[tuple[tuple, tuple, float]]:
    """
    RANSAC homográfia szűrő: outlier egyeztetések eltávolítása.
    A koordinátákat pixel-szerűen kezeli (0..1 skálán).
    """
    src_pts = np.float32([s for s, _, _ in pairs])
    tgt_pts = np.float32([t for _, t, _ in pairs])

    # Minimális 4 pont kell homográfiához
    if len(src_pts) < 4:
        return pairs

    # Hamis skálázás (0..1 → 0..1000 px) hogy a RANSAC küszöb értelmes legyen
    scale = 1000.0
    _, mask = cv2.findHomography(
        tgt_pts * scale, src_pts * scale,
        cv2.RANSAC, ransacReprojThreshold=30.0
    )

    if mask is None:
        return pairs

    inliers = [p for p, m in zip(pairs, mask.ravel()) if m]
    return inliers if len(inliers) >= 4 else pairs
