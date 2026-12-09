"""Beam quality specification and beam quality correction factors for MV photons."""

from __future__ import annotations

import math
from bisect import bisect_left
from typing import Sequence

from .constants import TPR_CO60


def kq_fit(tpr2010: float, a: float, b: float, tpr_co60: float = TPR_CO60) -> float:
    """Beam quality correction factor from the Rev.1 analytical fit (Eq. 34).

    ``kQ = [1 + exp((a - 0.57)/b)] / [1 + exp((a - TPR)/b)]``

    ``a`` and ``b`` are the chamber-type parameters of Andreo et al. (2020).
    The function equals 1 at ``tpr_co60`` (0.57 in Rev.1; some publications anchor it at 0.572).
    """
    return (1.0 + math.exp((a - tpr_co60) / b)) / (1.0 + math.exp((a - tpr2010) / b))


def interpolate(x: float, xs: Sequence[float], ys: Sequence[float]) -> float:
    """Piecewise-linear interpolation; raises outside the tabulated range."""
    if len(xs) != len(ys) or len(xs) < 2:
        raise ValueError("xs and ys must have the same length (>= 2)")
    if not xs[0] - 1e-12 <= x <= xs[-1] + 1e-12:
        raise ValueError(f"{x} is outside the tabulated range {xs[0]}-{xs[-1]}")
    i = min(max(bisect_left(xs, x), 1), len(xs) - 1)
    x0, x1, y0, y1 = xs[i - 1], xs[i], ys[i - 1], ys[i]
    return y0 + (y1 - y0) * (x - x0) / (x1 - x0)


def kq_q0_from_intermediate(kq_user_co60: float, kq_calibration_co60: float) -> float:
    """kQ,Q0 for a chamber calibrated at a photon quality Q0 instead of 60Co.

    ``kQ,Q0 = kQ,Co / kQ0,Co`` (Rev.1 Section 3, use of an intermediate quality).
    """
    return kq_user_co60 / kq_calibration_co60


def tpr2010_from_pdd2010(pdd20_10: float) -> float:
    """Estimate TPR20,10 from the ratio PDD(20)/PDD(10) at SSD 100 cm, 10x10 field.

    ``TPR20,10 = 1.2661 PDD20,10 - 0.0595`` (TRS-398, after Followill et al. 1998).
    Prefer a direct TPR20,10 measurement; this relation is informative.
    """
    if not 0.3 < pdd20_10 < 0.8:
        raise ValueError("PDD20,10 should be a ratio between about 0.4 and 0.75")
    return 1.2661 * pdd20_10 - 0.0595


def tpr2010_from_pdd10(pdd10_percent: float) -> float:
    """Estimate TPR20,10 from PDD(10) in percent (SSD 100 cm, 10x10 field).

    ``TPR20,10 = -0.7898 + 0.0329 PDD(10) - 0.000166 PDD(10)^2`` (TRS-398).
    """
    if not 50.0 < pdd10_percent < 95.0:
        raise ValueError("PDD(10) should be given in percent, between about 55 and 90")
    p = pdd10_percent
    return -0.7898 + 0.0329 * p - 0.000166 * p * p
