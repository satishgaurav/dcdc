"""Standard component values: E96 / E24 / E12 series and common inductor values."""
from __future__ import annotations

import math

E96 = [100, 102, 105, 107, 110, 113, 115, 118, 121, 124, 127, 130, 133, 137, 140, 143, 147, 150, 154, 158, 162,
       165, 169, 174, 178, 182, 187, 191, 196, 200, 205, 210, 215, 221, 226, 232, 237, 243, 249, 255, 261, 267,
       274, 280, 287, 294, 301, 309, 316, 324, 332, 340, 348, 357, 365, 374, 383, 392, 402, 412, 422, 432, 442,
       453, 464, 475, 487, 499, 511, 523, 536, 549, 562, 576, 590, 604, 619, 634, 649, 665, 681, 698, 715, 732,
       750, 768, 787, 806, 825, 845, 866, 887, 909, 931, 953, 976, 1000]
E24 = [10, 11, 12, 13, 15, 16, 18, 20, 22, 24, 27, 30, 33, 36, 39, 43, 47, 51, 56, 62, 68, 75, 82, 91, 100]
E12 = [10, 12, 15, 18, 22, 27, 33, 39, 47, 56, 68, 82, 100]
# common power-inductor values (µH)
STD_L = [0.1, 0.15, 0.22, 0.33, 0.47, 0.56, 0.68, 0.82, 1, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2,
         10, 12, 15, 18, 22, 27, 33, 39, 47, 56, 68, 82, 100]


def nearest(x: float, series: list[int] = E96) -> float:
    """The series value closest to x (any decade); NaN for non-positive or non-finite x."""
    if not (x > 0) or not math.isfinite(x):
        return math.nan
    top = series[-1]
    e = math.floor(math.log10(x))
    m = x / 10 ** e * (top / 10)
    best = min(series, key=lambda v: abs(v - m))
    return float(f"{best * 10 ** e / (top / 10):.3g}")


def next_up(x: float, values: list[float] = STD_L) -> float:
    """The first listed value at or above x."""
    return next((v for v in values if v >= x - 1e-12), math.nan)
