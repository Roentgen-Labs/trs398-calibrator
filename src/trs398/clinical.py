"""Small clinical helpers that often accompany a calibration."""

from __future__ import annotations


def equivalent_square(x_cm: float, y_cm: float) -> float:
    """Side of the square field equivalent to an X x Y rectangle (area/perimeter rule: 2XY/(X+Y))."""
    if x_cm <= 0 or y_cm <= 0:
        raise ValueError("field dimensions must be positive")
    return 2.0 * x_cm * y_cm / (x_cm + y_cm)


def mayneord_f(ssd1_cm: float, ssd2_cm: float, depth_cm: float, zmax_cm: float) -> float:
    """Mayneord F-factor to convert a PDD measured at ``ssd1`` to ``ssd2``.

    ``F = [(SSD2 + zmax)/(SSD1 + zmax)]^2 * [(SSD1 + d)/(SSD2 + d)]^2``
    """
    if min(ssd1_cm, ssd2_cm) <= 0 or depth_cm < 0 or zmax_cm < 0:
        raise ValueError("distances must be positive")
    return ((ssd2_cm + zmax_cm) / (ssd1_cm + zmax_cm)) ** 2 * ((ssd1_cm + depth_cm) / (ssd2_cm + depth_cm)) ** 2


def pdd_at_new_ssd(pdd_percent: float, ssd1_cm: float, ssd2_cm: float, depth_cm: float, zmax_cm: float) -> float:
    """Approximate PDD at ``ssd2`` from the PDD at ``ssd1`` (same field size at the surface)."""
    return pdd_percent * mayneord_f(ssd1_cm, ssd2_cm, depth_cm, zmax_cm)


def inverse_square(d1_cm: float, d2_cm: float) -> float:
    """Factor ``(d1/d2)^2`` scaling a dose rate from distance ``d1`` to ``d2``."""
    if d1_cm <= 0 or d2_cm <= 0:
        raise ValueError("distances must be positive")
    return (d1_cm / d2_cm) ** 2
