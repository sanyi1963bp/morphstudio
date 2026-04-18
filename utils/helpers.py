"""
MorphStudio - Segédfüggvények
"""

import math


def clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def lerp(a: float, b: float, t: float) -> float:
    """Lineáris interpoláció t ∈ [0,1]."""
    return a + (b - a) * clamp(t, 0.0, 1.0)


def lerp_tuple(a: tuple, b: tuple, t: float) -> tuple:
    return tuple(lerp(ai, bi, t) for ai, bi in zip(a, b))


def dist2d(p1: tuple, p2: tuple) -> float:
    return math.hypot(p1[0] - p2[0], p1[1] - p2[1])
