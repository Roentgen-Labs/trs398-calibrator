"""Unit conversions for barometer and thermometer readings."""

from __future__ import annotations

_PRESSURE_TO_KPA = {
    "kpa": 1.0,
    "hpa": 0.1,
    "mbar": 0.1,
    "mmhg": 0.133322387415,
    "torr": 0.133322368421,
    "inhg": 3.38638815789,
    "psi": 6.89475729317,
    "atm": 101.325,
}

PRESSURE_UNITS = tuple(_PRESSURE_TO_KPA)


def pressure_to_kpa(value: float, unit: str = "kPa") -> float:
    """Convert a pressure reading to kPa. ``unit`` is case-insensitive."""
    key = unit.strip().lower().replace(" ", "")
    if key not in _PRESSURE_TO_KPA:
        raise ValueError(f"Unknown pressure unit {unit!r}; use one of {', '.join(PRESSURE_UNITS)}")
    return float(value) * _PRESSURE_TO_KPA[key]


def fahrenheit_to_celsius(value: float) -> float:
    return (float(value) - 32.0) * 5.0 / 9.0
