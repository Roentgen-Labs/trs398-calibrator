"""Corrections for influence quantities (TRS-398 Rev.1, Section 4.4.3).

``M_Q = M_raw * k_elec * k_TP * k_pol * k_s * k_vol``
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

from . import data
from .beam_quality import interpolate
from .constants import KELVIN_OFFSET, P0_KPA, T0_C

BeamType = Literal["pulsed", "pulsed-scanned", "continuous"]


def k_tp(temperature_c: float, pressure_kpa: float, t0_c: float = T0_C, p0_kpa: float = P0_KPA) -> float:
    """Air density correction: ``k_TP = (273.15 + T)/(273.15 + T0) * P0/P``.

    ``T0`` and ``P0`` must be the reference conditions stated on the calibration certificate.
    """
    if pressure_kpa <= 0:
        raise ValueError("pressure must be positive")
    return ((KELVIN_OFFSET + temperature_c) / (KELVIN_OFFSET + t0_c)) * (p0_kpa / pressure_kpa)


def k_pol(m_plus: float, m_minus: float, m_user: float) -> float:
    """Polarity correction: ``k_pol = (|M+| + |M-|) / (2 |M|)``.

    ``m_user`` is the reading at the polarity used routinely (i.e. ``m_plus`` or ``m_minus``).
    """
    if m_user == 0:
        raise ValueError("the user-polarity reading must be non-zero")
    return (abs(m_plus) + abs(m_minus)) / (2.0 * abs(m_user))


@dataclass(frozen=True)
class RecombinationResult:
    k_s: float
    method: str
    voltage_ratio: float
    reading_ratio: float
    cross_check: float | None = None
    cross_check_method: str | None = None


def _tabulated_coefficients(beam: str, ratio: float, tol: float = 0.01) -> tuple[float, float, float] | None:
    table = data.recombination()
    if beam not in ("pulsed", "pulsed-scanned"):
        return None
    for key, coeffs in table[beam].items():
        if abs(float(key) - ratio) <= tol:
            return tuple(coeffs)  # type: ignore[return-value]
    return None


def ks_quadratic(m1: float, m2: float, v1: float, v2: float, beam: BeamType = "pulsed") -> float:
    """Two-voltage method with the Rev.1 Table 10 coefficients (Method 1).

    ``k_s = a0 + a1 (M1/M2) + a2 (M1/M2)^2`` for pulsed or pulsed-scanned beams.
    ``V1/V2`` must be one of the tabulated ratios (2, 2.5, 3, 3.5, 4 or 5).
    """
    ratio = v1 / v2
    coeffs = _tabulated_coefficients(beam, ratio)
    if coeffs is None:
        raise ValueError(
            f"No Table 10 coefficients for a {beam} beam with V1/V2 = {ratio:.3f}; "
            "tabulated ratios are 2.0, 2.5, 3.0, 3.5, 4.0 and 5.0 (use the linear method otherwise)"
        )
    a0, a1, a2 = coeffs
    q = m1 / m2
    return a0 + a1 * q + a2 * q * q


def ks_linear(m1: float, m2: float, v1: float, v2: float, beam: BeamType = "pulsed") -> float:
    """Two-voltage method in closed form (Method 2), valid for any voltage ratio n = V1/V2.

    pulsed / pulsed-scanned: ``k_s = (n - 1) / (n - M1/M2)``
    continuous:              ``k_s = (n^2 - 1) / (n^2 - M1/M2)``
    """
    n = v1 / v2
    q = m1 / m2
    if beam == "continuous":
        n = n * n
    if math.isclose(n, q):
        raise ValueError("M1/M2 equals the voltage ratio; check the readings")
    return (n - 1.0) / (n - q)


def k_s(
    m1: float,
    m2: float,
    v1: float,
    v2: float,
    beam: BeamType = "pulsed",
    method: Literal["auto", "quadratic", "linear"] = "auto",
) -> RecombinationResult:
    """Recombination correction by the two-voltage method.

    ``method="auto"`` uses the Table 10 quadratic when ``V1/V2`` is tabulated for the beam type and
    falls back to the closed-form expression otherwise. The other method is reported as a cross-check.
    """
    if v2 <= 0 or v1 <= v2:
        raise ValueError("V1 (normal) must be greater than V2 (reduced), both positive")
    if m1 <= 0 or m2 <= 0:
        raise ValueError("readings M1 and M2 must be positive (use magnitudes)")
    ratio = v1 / v2
    q = m1 / m2
    tabulated = _tabulated_coefficients(beam, ratio) is not None
    if method == "quadratic" or (method == "auto" and tabulated):
        value = ks_quadratic(m1, m2, v1, v2, beam)
        return RecombinationResult(
            value, f"two-voltage, Table 10 quadratic ({beam})", ratio, q,
            ks_linear(m1, m2, v1, v2, beam), "closed form (n-1)/(n-M1/M2)",
        )
    value = ks_linear(m1, m2, v1, v2, beam)
    label = "(n^2-1)/(n^2-M1/M2)" if beam == "continuous" else "(n-1)/(n-M1/M2)"
    cross = ks_quadratic(m1, m2, v1, v2, beam) if tabulated else None
    return RecombinationResult(
        value, f"two-voltage, closed form {label} ({beam})", ratio, q,
        cross, "Table 10 quadratic" if cross is not None else None,
    )


def k_vol_fff(tpr2010: float, cavity_length_cm: float, sdd_cm: float = 100.0) -> float:
    """Volume averaging correction for FFF beams (Rev.1 worksheet, Section 4.4.3.5).

    ``k_vol = 1 + (0.0062 Q - 0.0036) (100/SDD)^2 L^2`` with Q = TPR20,10, L the cavity
    length in cm and SDD the source-to-detector distance in cm. Use 1.000 for WFF beams.
    """
    if cavity_length_cm < 0 or sdd_cm <= 0:
        raise ValueError("cavity length must be >= 0 and SDD > 0")
    return 1.0 + (0.0062 * tpr2010 - 0.0036) * (100.0 / sdd_cm) ** 2 * cavity_length_cm**2


def k_vol_generic_table(tpr2010: float, cavity_length_cm: float) -> float:
    """Bilinear interpolation in Rev.1 Table 11 (generic values at SDD = 100 cm)."""
    t = data.kvol_generic()
    lengths, tprs, values = t["cavity_length_cm"], t["tpr_columns"], t["values"]
    by_length = [interpolate(tpr2010, tprs, row) for row in values]
    return interpolate(cavity_length_cm, lengths, by_length)
