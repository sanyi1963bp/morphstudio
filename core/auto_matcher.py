"""
MorphStudio - AutoMatcher
Automatikus pontpárosítás két kép között.

Elérhető módszerek:
  SIFT      – SIFT + BFMatcher + Lowe-arány teszt  (opencv 4.4+)
  ORB       – ORB  + BFMatcher + Lowe-arány teszt  (mindig elérhető)
  LightGlue – DISK + LightGlue  (pip install lightglue torch)
  LoFTR     – Transformer-alapú sűrű illesztés (pip install kornia)

Kombinált mód:
  Több módszer egyszerre fut, az eredmények összeolvasztódnak.
  Duplikátumok eltávolítása küszöbtávolság alapján.

Eredmény: lista[(src_norm, tgt_norm, confidence)]
  src_norm, tgt_norm: (x, y) normalizált 0..1 koordináták
  confidence: 0..1 arány
"""

from __future__ import annotations
import cv2
import numpy as np
from typing import Optional


# ─────────────────────────────────────────────────────────────
# Segédfüggvények
# ─────────────────────────────────────────────────────────────

def _to_gray(img: np.ndarray) -> np.ndarray:
    if img.ndim == 3:
        return cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    return img


def _norm(kp: cv2.KeyPoint, W: int, H: int) -> tuple[float, float]:
    return (kp.pt[0] / W, kp.pt[1] / H)


def _dedup(pairs: list, threshold: float = 0.025) -> list:
    """
    Duplikátum-szűrés: ha két pár src-távolsága < threshold,
    csak a magasabb confidence-ű marad meg.
    """
    if not pairs:
        return pairs
    kept = []
    for s, t, c in pairs:
        too_close = False
        for ks, kt, kc in kept:
            dx = s[0] - ks[0]
            dy = s[1] - ks[1]
            if dx*dx + dy*dy < threshold * threshold:
                too_close = True
                break
        if not too_close:
            kept.append((s, t, c))
    return kept


# ─────────────────────────────────────────────────────────────
# Matcher osztályok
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

    def match(self, src_gray, tgt_gray, ratio=0.75):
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
                results.append((_norm(kp1[m.queryIdx], W, H),
                                _norm(kp2[m.trainIdx], tW, tH),
                                float(conf)))
        return results


class _OrbMatcher:
    """ORB + BFMatcher + Lowe-arány teszt (mindig elérhető)."""
    NAME = "ORB"

    @staticmethod
    def available() -> bool:
        return True

    def match(self, src_gray, tgt_gray, ratio=0.75):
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
                results.append((_norm(kp1[m.queryIdx], W, H),
                                _norm(kp2[m.trainIdx], tW, tH),
                                float(conf)))
        return results


class _LightGlueMatcher:
    """DISK + LightGlue (pip install lightglue torch)."""
    NAME = "DISK+LightGlue"

    @staticmethod
    def available() -> bool:
        try:
            import torch
            import lightglue
            return True
        except ImportError:
            return False

    def match(self, src_img, tgt_img, ratio=0.75):
        import torch
        from lightglue import LightGlue, DISK
        from lightglue.utils import rbd

        device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
        extractor = DISK(max_num_keypoints=2048).eval().to(device)
        matcher   = LightGlue(features='disk').eval().to(device)

        def _to_tensor(img):
            rgb = img if img.ndim == 3 else np.stack([img]*3, -1)
            t = torch.from_numpy(rgb).permute(2, 0, 1).float() / 255.0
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


class _LoFTRMatcher:
    """
    LoFTR – Transformer-alapú sűrű illesztés (kornia könyvtár).
    pip install kornia
    Nem keypoint-alapú: az egész képen sűrű egyezéseket keres.
    Nagyon jó ismétlődő textúrákon és régi fotókon.
    """
    NAME = "LoFTR"

    @staticmethod
    def available() -> bool:
        try:
            import kornia
            import torch
            return True
        except ImportError:
            return False

    def match(self, src_img, tgt_img, ratio=0.75):
        import torch
        import kornia.feature as KF

        device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')

        # LoFTR 'outdoor' preset – városképekhez optimális
        matcher = KF.LoFTR(pretrained='outdoor').eval().to(device)

        def _prep(img):
            gray = _to_gray(img).astype(np.float32) / 255.0
            t = torch.from_numpy(gray).unsqueeze(0).unsqueeze(0).to(device)
            return t

        H0, W0 = src_img.shape[:2]
        H1, W1 = tgt_img.shape[:2]

        # LoFTR bemenete: szürkeárnyalatos, [0,1], 4D tensor
        inp = {
            'image0': _prep(src_img),
            'image1': _prep(tgt_img),
        }

        with torch.no_grad():
            out = matcher(inp)

        kpts0 = out['keypoints0'].cpu().numpy()  # Nx2 pixel koordináták
        kpts1 = out['keypoints1'].cpu().numpy()
        conf  = out['confidence'].cpu().numpy()

        # Konfidencia küszöb: ratio-hoz igazítva (LoFTR 0..1)
        min_conf = max(0.1, 1.0 - ratio)

        results = []
        for (x0, y0), (x1, y1), c in zip(kpts0, kpts1, conf):
            if c < min_conf:
                continue
            src_n = (float(x0) / W0, float(y0) / H0)
            tgt_n = (float(x1) / W1, float(y1) / H1)
            results.append((src_n, tgt_n, float(c)))
        return results


# ─────────────────────────────────────────────────────────────
# Elérhető módszerek listája
# ─────────────────────────────────────────────────────────────

ALL_MATCHERS = [_LoFTRMatcher, _LightGlueMatcher, _SiftMatcher, _OrbMatcher]

def available_methods() -> list[str]:
    """Telepített és elérhető módszerek nevei."""
    return [m.NAME for m in ALL_MATCHERS if m.available()]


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
    method: str = "auto",
) -> tuple[list, str]:
    """
    Egyetlen módszerrel futtat illesztést.

    method: 'auto' = legjobb elérhető; vagy 'SIFT', 'ORB', 'LoFTR', 'DISK+LightGlue'
    """
    src_gray = _to_gray(src_img)
    tgt_gray = _to_gray(tgt_img)

    # Módszer kiválasztása
    matcher_cls = None
    if method == "auto":
        for cls in ALL_MATCHERS:
            if cls.available():
                matcher_cls = cls
                break
    else:
        for cls in ALL_MATCHERS:
            if cls.NAME == method and cls.available():
                matcher_cls = cls
                break

    if matcher_cls is None:
        matcher_cls = _OrbMatcher  # végső fallback

    matcher = matcher_cls()

    # RGB-t kapnak a neurális hálók, szürkeárnyalatosat a klasszikusak
    if isinstance(matcher, (_LoFTRMatcher, _LightGlueMatcher)):
        raw = matcher.match(src_img, tgt_img, ratio=ratio)
    else:
        raw = matcher.match(src_gray, tgt_gray, ratio=ratio)

    return _postprocess(raw, min_confidence, max_pairs), matcher.NAME


def find_matches_combined(
    src_img: np.ndarray,
    tgt_img: np.ndarray,
    *,
    methods: list[str],
    ratio: float = 0.75,
    min_confidence: float = 0.3,
    max_pairs: int = 120,
    dedup_threshold: float = 0.025,
    progress_cb=None,
) -> tuple[list, str]:
    """
    Több módszer kombinált futtatása.

    methods: módszernevek listája, pl. ['LoFTR', 'SIFT']
    dedup_threshold: ennél közelebb lévő forráspontok duplikátumnak számítanak
    progress_cb(method_name, n_found): opcionális haladás-jelzés
    """
    src_gray = _to_gray(src_img)
    tgt_gray = _to_gray(tgt_img)

    combined: list = []
    used_methods: list[str] = []

    for method_name in methods:
        cls = next((c for c in ALL_MATCHERS
                    if c.NAME == method_name and c.available()), None)
        if cls is None:
            continue

        try:
            matcher = cls()
            if isinstance(matcher, (_LoFTRMatcher, _LightGlueMatcher)):
                raw = matcher.match(src_img, tgt_img, ratio=ratio)
            else:
                raw = matcher.match(src_gray, tgt_gray, ratio=ratio)

            # Konfidencia szűrés
            filtered = [(s, t, c) for s, t, c in raw if c >= min_confidence]
            # Konfidencia szerint rendezve hozzáfűzzük
            filtered.sort(key=lambda x: x[2], reverse=True)
            combined.extend(filtered)
            used_methods.append(f"{method_name}({len(filtered)})")

            if progress_cb:
                progress_cb(method_name, len(filtered))

        except Exception as e:
            print(f"[AutoMatcher] {method_name} hiba: {e}")
            if progress_cb:
                progress_cb(method_name, 0)

    if not combined:
        return [], " + ".join(methods) if methods else "–"

    # Rendezés konfidencia szerint (legjobb elöl)
    combined.sort(key=lambda x: x[2], reverse=True)

    # RANSAC geometriai szűrés
    if len(combined) >= 8:
        combined = _ransac_filter(combined)

    # Duplikátum-eltávolítás (közel azonos pontok)
    combined = _dedup(combined, threshold=dedup_threshold)

    # Max. darab
    result = combined[:max_pairs]

    method_label = " + ".join(used_methods)
    return result, method_label


def _postprocess(raw, min_confidence, max_pairs):
    """Konfidencia-szűrés, RANSAC, limit."""
    filtered = [(s, t, c) for s, t, c in raw if c >= min_confidence]
    filtered.sort(key=lambda x: x[2], reverse=True)
    if len(filtered) >= 8:
        filtered = _ransac_filter(filtered)
    return filtered[:max_pairs]


def _ransac_filter(pairs):
    """RANSAC homográfia szűrő: outlier egyeztetések eltávolítása."""
    src_pts = np.float32([s for s, _, _ in pairs])
    tgt_pts = np.float32([t for _, t, _ in pairs])
    if len(src_pts) < 4:
        return pairs
    scale = 1000.0
    _, mask = cv2.findHomography(
        tgt_pts * scale, src_pts * scale,
        cv2.RANSAC, ransacReprojThreshold=30.0
    )
    if mask is None:
        return pairs
    inliers = [p for p, m in zip(pairs, mask.ravel()) if m]
    return inliers if len(inliers) >= 4 else pairs
