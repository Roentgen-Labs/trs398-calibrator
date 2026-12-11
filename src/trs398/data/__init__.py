"""Tabulated data from IAEA TRS-398 Rev.1, bundled as JSON.

Every file records its source. See ``docs/DATA_SOURCES.md`` for provenance and
how each table was verified.
"""

from __future__ import annotations

import json
from functools import cache
from importlib import resources
from typing import Any


@cache
def load(name: str) -> Any:
    """Return the parsed contents of ``<name>.json`` from this package."""
    text = resources.files(__name__).joinpath(f"{name}.json").read_text(encoding="utf-8")
    return json.loads(text)


def photon_kq() -> dict:
    """Rev.1 Table 16 / Eq. (34) chamber data."""
    return load("photon_kq_rev1")


def photon_kq_supplementary() -> dict:
    """Chambers not in Rev.1 Table 16, with published kQ fits in the Rev.1 form."""
    return load("photon_kq_supplementary")


def photon_kq_legacy() -> dict:
    """Superseded TRS-398 (2000) Table 14 values, kept for comparison."""
    return load("photon_kq_2000_legacy")


def chamber_matches() -> dict:
    """Chambers without their own Rev.1 values, matched to a Rev.1 chamber (see :mod:`trs398.matches`)."""
    return load("chamber_matches")


def recombination() -> dict:
    """Rev.1 Table 10 two-voltage coefficients."""
    return load("recombination_rev1")


def kvol_generic() -> dict:
    """Rev.1 Table 11 generic k_vol values for FFF beams."""
    return load("kvol_generic_rev1")


def uncertainty() -> dict:
    """Rev.1 Table 17 uncertainty budget."""
    return load("uncertainty_rev1")


def electron_kq() -> dict:
    """Rev.1 Tables 20, 21 and 47: kQ and kQ,Qint for electron beams."""
    return load("electron_kq_rev1")


def uncertainty_electron() -> dict:
    """Rev.1 Tables 24 and 25: uncertainty of Dw,Q in electron beams."""
    return load("uncertainty_electron_rev1")
