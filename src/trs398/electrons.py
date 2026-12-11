"""Absorbed dose to water in a high-energy electron beam (TRS-398 Rev.1, Chapter 7).

The worksheet follows the same five sections as for photons, with the electron beam quality index
R50 instead of TPR20,10:

* R50 from the depth-dose curve, or from the depth-ionization curve with Rev.1 Eq. (37);
* z_ref = 0.6 R50 - 0.1 g/cm2, SSD 100 cm, 10 cm x 10 cm at the phantom surface (Table 19);
* k_Q for a chamber calibrated in 60Co from Table 20, or k_Q,Q0 = k_Q,Qint / k_Q0,Qint for a chamber
  calibrated in an electron beam (directly or by cross-calibration) from Table 21, Qint: R50 = 7.5 g/cm2;
* D_w(z_max) = 100 D_w(z_ref) / PDD(z_ref).

Chambers without electron data in Rev.1 use the values of the closest chamber that has them (see
:mod:`trs398.matches`), or need a kQ from the user.

Example
-------
>>> from trs398 import ElectronCalibration
>>> result = ElectronCalibration(
...     chamber="Roos", ndw=0.0832, r50=5.10, readings=[16.21, 16.22], monitor_units=100,
...     temperature_c=21.3, pressure_kpa=100.9, readings_minus=[16.25],
...     v1=200, v2=67, readings_v2=[16.09], pdd_zref=99.6).calculate()
>>> round(result.kq, 4)  # doctest: +SKIP
0.9118
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, fields
from difflib import get_close_matches
from functools import cache
from typing import Any, ClassVar, Literal, Sequence

from . import constants as C
from . import data
from .calibration import _CO60_NAMES, Finding, MeasurementMixin, ReadingCorrections, correct_readings, flatten_inputs
from .calibration import PhotonCalibration, output_check
from .chambers import ChamberNotFound, _norm, all_chambers
from .matches import ChamberMatch, need_kq, with_match_uncertainty

ChamberType = Literal["plane-parallel", "cylindrical"]

#: where the electron kQ data come from, as named in notes
ELECTRON_TABLES = "Tables 20 and 21"
#: Rev.1 scope for electron beams: R50 up to 10 g/cm2 (about 25 MeV).
R50_MAX: float = 10.0
#: Cylindrical chambers may be used only for R50 >= 3 g/cm2 (Rev.1 Tables 18 and 19).
CYLINDRICAL_R50_MIN: float = 3.0
#: Lowest R50 covered by the plane-parallel uncertainty estimate of Tables 24 and 25.
PP_UNCERTAINTY_R50_MIN: float = 2.0
#: Intermediate beam quality used for k_Q,Qint (Table 21).
QINT_R50: float = 7.5
#: Highest-energy beams are preferred for cross-calibration (R50 > 7 g/cm2).
CROSS_CALIBRATION_R50_MIN: float = 7.0
#: Hard plausibility limits for R50 (g/cm2).
R50_ABS_MIN, R50_ABS_MAX = 0.5, 20.0
SSD_REF_CM: float = 100.0
FIELD_REF_CM: float = 10.0


def r50_from_i50(i50: float) -> float:
    """R50 (g/cm2) from the half-value depth of the depth-ionization curve, Rev.1 Eq. (37)."""
    if i50 <= 10.0:
        return 1.029 * i50 - 0.06
    return 1.059 * i50 - 0.37


def z_ref_electron(r50: float) -> float:
    """Reference depth z_ref = 0.6 R50 - 0.1 (g/cm2), Rev.1 Table 19."""
    return 0.6 * r50 - 0.1


def _shape(kind: str, c: float, r50: float) -> float:
    return math.exp(-r50 / c) if kind == "plane-parallel" else r50 ** (-c)


def kq_electron_fit(kind: str, a: float, b: float, c: float, r50: float) -> float:
    """Rev.1 Eq. (98) (plane-parallel, a + b exp(-R50/c)) or Eq. (99) (cylindrical, a + b R50^-c)."""
    return a + b * _shape(kind, c, r50)


def _interpolate(kind: str, fit: tuple[float, float, float], cols: Sequence[float],
                 values: Sequence[float | None], r50: float) -> float:
    """Tabulated values interpolated in the Rev.1 functional form.

    The least-squares fit of the row carries the shape; the residuals (table - fit) are interpolated
    linearly, so every tabulated value is reproduced exactly. Outside the table the fit is used with
    the residual of the nearest end point.
    """
    pts = [(x, v) for x, v in zip(cols, values) if v is not None]
    a, b, c = fit
    res = [(x, v - kq_electron_fit(kind, a, b, c, x)) for x, v in pts]
    base = kq_electron_fit(kind, a, b, c, r50)
    if r50 <= res[0][0]:
        return base + res[0][1]
    if r50 >= res[-1][0]:
        return base + res[-1][1]
    for (x0, e0), (x1, e1) in zip(res, res[1:]):
        if x0 <= r50 <= x1:
            return base + e0 + (e1 - e0) * (r50 - x0) / (x1 - x0)
    raise AssertionError("unreachable")


@dataclass(frozen=True)
class ElectronChamber:
    id: str
    name: str
    manufacturer: str
    model: str
    type: ChamberType
    aliases: tuple[str, ...]
    r50_columns: tuple[float, ...]
    table_co60: tuple[float | None, ...] | None  #: Rev.1 Table 20 row (None: not tabulated)
    table_qint: tuple[float, ...] | None  #: Rev.1 Table 21 row (None: derived from Table 20)
    fit_co60: tuple[float, float, float] | None = None  #: fit of the Table 20 row (this project)
    fit_qint: tuple[float, float, float] | None = None  #: fit of the Table 21 row (this project)
    fit_co60_published: tuple[float, float, float] | None = None  #: Rev.1 Table 47
    cavity_radius_mm: float | None = None
    #: the Rev.1 chamber whose values are used, for chambers without electron data of their own
    match: ChamberMatch | None = None
    note: str = ""
    in_rev1: bool = True  #: False if the chamber is in none of the Rev.1 kQ tables (photon or electron)

    @property
    def has_kq(self) -> bool:
        """False if no Rev.1 chamber is a sound match: kQ has to be entered."""
        return self.table_co60 is not None or self.table_qint is not None

    def match_note(self) -> str:
        """The statement on whose kQ is used, or why there is none; empty for chambers with their own data."""
        return "" if self.match is None else self.match.note(
            self.name, ELECTRON_TABLES, listed=self.in_rev1, used="Table 20" if self.cylindrical else "Table 21")

    def require_kq(self) -> None:
        """Raise ValueError, with the reason, if the chamber has no kQ data."""
        if not self.has_kq:
            assert self.match is not None
            raise ValueError(need_kq(self.match, self.name, ELECTRON_TABLES, listed=self.in_rev1))

    @property
    def cylindrical(self) -> bool:
        return self.type == "cylindrical"

    @property
    def in_table20(self) -> bool:
        return self.table_co60 is not None

    @property
    def r50_min(self) -> float:
        """Lowest tabulated R50 for this chamber (3 g/cm2 for cylindrical chambers)."""
        if not self.has_kq:
            return CYLINDRICAL_R50_MIN if self.cylindrical else min(self.r50_columns)
        rows = self.table_co60 if self.table_co60 is not None else self.table_qint or ()
        return min(x for x, v in zip(self.r50_columns, rows) if v is not None)

    def kq_co60(self, r50: float) -> float:
        """k_Q for a chamber calibrated in 60Co (Rev.1 Table 20, interpolated)."""
        self.require_kq()
        if self.table_co60 is None or self.fit_co60 is None:
            raise ValueError(f"{self.name} is not in TRS-398 Rev.1 Table 20 (no kQ for a 60Co calibration); "
                             "calibrate it in an electron beam or by cross-calibration (Table 21)")
        return _interpolate(self.type, self.fit_co60, self.r50_columns, self.table_co60, r50)

    def kq_published_fit(self, r50: float) -> float | None:
        """Rev.1 Eq. (98)/(99) with the Table 47 parameters, when they are on file."""
        if self.fit_co60_published is None:
            return None
        return kq_electron_fit(self.type, *self.fit_co60_published, r50)

    @property
    def qint_source(self) -> str:
        text = "Rev.1 Table 21" if self.table_qint is not None else "Rev.1 Table 20, kQ / kQ(R50 = 7.5)"
        return text + self._of_match() if self.has_kq else "to be entered"

    def _of_match(self) -> str:
        return f", values of the {self.match.chamber_name} (matched chamber)" if self.match and self.match.found else ""

    def kq_qint(self, r50: float) -> float:
        """k_Q,Qint with Qint: R50 = 7.5 g/cm2 (Table 21; for cylindrical chambers derived from Table 20)."""
        if self.table_qint is not None and self.fit_qint is not None:
            return _interpolate(self.type, self.fit_qint, self.r50_columns, self.table_qint, r50)
        return self.kq_co60(r50) / self.kq_co60(QINT_R50)

    def kq_q0(self, r50: float, r50_calibration: float) -> float:
        """k_Q,Q0 for a chamber calibrated in an electron beam of quality R50 = ``r50_calibration``."""
        return self.kq_qint(r50) / self.kq_qint(r50_calibration)

    def search_keys(self) -> set[str]:
        keys = {self.id, self.name, self.model, f"{self.manufacturer} {self.model}", *self.aliases}
        keys |= {f"{self.manufacturer} {alias}" for alias in self.aliases}
        return {_norm(k) for k in keys if k}


@cache
def electron_chambers() -> tuple[ElectronChamber, ...]:
    """The 16 chamber types with Rev.1 electron data (Tables 20 and 21), then all others (``match`` is set)."""
    table = data.electron_kq()
    cols = tuple(table["r50_columns"])

    def abc(d: dict | None) -> tuple[float, float, float] | None:
        return None if d is None else (d["a"], d["b"], d["c"])

    out = []
    for row in table["chambers"]:
        out.append(ElectronChamber(
            id=row["id"], name=row["name"], manufacturer=row["manufacturer"], model=row["model"],
            type=row["type"], aliases=tuple(row["aliases"]), r50_columns=cols,
            table_co60=None if row["kq_co60"] is None else tuple(row["kq_co60"]),
            table_qint=None if row["kq_qint"] is None else tuple(row["kq_qint"]),
            fit_co60=abc(row.get("fit_co60")), fit_qint=abc(row.get("fit_qint")),
            fit_co60_published=abc(row.get("fit_co60_published")),
            cavity_radius_mm=row.get("cavity_radius_mm"),
        ))
    rev1 = {ch.id: ch for ch in out}
    names = {ch.id: ch.name for ch in out}

    def add(match_row: dict, **own: Any) -> None:
        match = ChamberMatch.from_row(match_row, names)
        to = rev1[match.chamber_id] if match.chamber_id else None
        values: dict[str, Any] = dict(table_co60=None, table_qint=None)
        if to:
            # the 60Co kQ of plane-parallel chamber types differs by several percent (wall correction in 60Co),
            # so only the energy dependence in electron beams (Table 21) is taken from a matched one
            co60 = own["type"] == "cylindrical" or match.grade == "equivalent"
            values = dict(table_co60=to.table_co60 if co60 else None, table_qint=to.table_qint,
                          fit_co60=to.fit_co60 if co60 else None, fit_qint=to.fit_qint,
                          fit_co60_published=to.fit_co60_published if co60 else None)
        out.append(ElectronChamber(r50_columns=cols, match=match, **own, **values))

    matches = data.chamber_matches()
    photon = {ch.id: ch for ch in all_chambers()}
    for key, row in matches["electron_matches"].items():
        ch = photon[key]
        add(row, id=ch.id, name=ch.name, manufacturer=ch.manufacturer, model=ch.model, type="cylindrical",
            aliases=ch.aliases, cavity_radius_mm=row["cavity_radius_mm"], in_rev1=ch.in_rev1)
    for row in matches["chambers"]:
        add(row["electron"], id=row["id"], name=row["name"], manufacturer=row["manufacturer"], model=row["model"],
            type=row["type"], aliases=tuple(row["aliases"]), cavity_radius_mm=row["cavity_radius_mm"],
            note=row["note"], in_rev1=False)
    return tuple(out)


def rev1_electron_chambers() -> tuple[ElectronChamber, ...]:
    """Only the 16 chamber types of TRS-398 Rev.1 Tables 20 and 21."""
    return tuple(c for c in electron_chambers() if c.match is None)


def find_electron_chambers(query: str, limit: int = 5) -> list[ElectronChamber]:
    """Electron chambers whose names resemble ``query``, best first."""
    q = _norm(query)
    if not q:
        return []
    exact = [ch for ch in electron_chambers() if q in ch.search_keys()]
    partial = [ch for ch in electron_chambers() if ch not in exact and any(q in k for k in ch.search_keys())]
    if exact or partial:
        return (exact + partial)[:limit]
    index = {k: ch for ch in electron_chambers() for k in ch.search_keys()}
    seen, result = set(), []
    for key in get_close_matches(q, index, n=limit * 3, cutoff=0.6):
        if index[key].id not in seen:
            seen.add(index[key].id)
            result.append(index[key])
    return result[:limit]


def get_electron_chamber(query: "str | ElectronChamber") -> ElectronChamber:
    """Resolve an electron chamber by id, model, name or alias (``"Roos"``, ``"NACP-02"``, ``"NE2571"``)."""
    if isinstance(query, ElectronChamber):
        return query
    q = _norm(str(query))
    exact = [ch for ch in electron_chambers() if q in ch.search_keys()]
    if len(exact) == 1:
        return exact[0]
    if len(exact) > 1:
        raise ChamberNotFound(query, exact, ambiguous=True)  # type: ignore[arg-type]
    partial = [ch for ch in electron_chambers() if q and any(q in k for k in ch.search_keys())]
    if len(partial) == 1:
        return partial[0]
    if len(partial) > 1:
        raise ChamberNotFound(query, partial, ambiguous=True)  # type: ignore[arg-type]
    raise ChamberNotFound(query, find_electron_chambers(str(query)))  # type: ignore[arg-type]


def electron_uncertainty(chamber_type: str, calibration: Literal["co60", "electron"]) -> dict[str, Any]:
    """Rev.1 Table 24 (60Co calibration) or Table 25 (electron calibration) for this chamber type."""
    unc = data.uncertainty_electron()[calibration]
    col = 0 if chamber_type == "cylindrical" else 1
    return {
        "table": unc["table"],
        "column": unc["columns"][chamber_type],
        "steps": [{"step": s["step"], "components": [(c[0], c[1 + col]) for c in s["components"]],
                   "combined": s["combined"][col]} for s in unc["steps"]],
        "combined_total": unc["combined_total"][col],
        "combined_total_2000": unc["combined_total_2000"][col],
    }


@dataclass
class ElectronCalibration(MeasurementMixin):
    """Inputs for a TRS-398 Rev.1 reference dosimetry measurement in a high-energy electron beam."""

    # --- required -----------------------------------------------------------------------
    chamber: str | ElectronChamber  #: "Roos", "NACP-02", "Advanced Markus", "NE 2571", ...
    ndw: float  #: N_D,w,Q0 from the certificate (Gy/nC by default; see ``ndw_unit``)
    readings: float | Sequence[float]  #: readings at V1 and the user polarity
    monitor_units: float
    temperature_c: float | Sequence[float]
    pressure_kpa: float | Sequence[float]
    r50: float | None = None  #: beam quality index R50 (g/cm2), from the depth-dose curve
    i50: float | None = None  #: R50,ion (g/cm2) from the depth-ionization curve, converted with Eq. (37)

    # --- 1. treatment unit and reference conditions ---------------------------------------
    institution: str = ""
    accelerator: str = ""
    nominal_energy: str = ""  #: label only, e.g. "12 MeV"
    ssd_cm: float = SSD_REF_CM
    field_size_cm: float = FIELD_REF_CM  #: field size (applicator) at the phantom surface
    applicator: str = ""  #: label only, e.g. "10 x 10 applicator"
    z_ref: float | None = None  #: g/cm2; default 0.6 R50 - 0.1
    nominal_dose_rate: float | None = None
    phantom: str = ""
    user: str = ""
    checked_by: str = ""
    date: str = ""

    # --- 2. chamber, electrometer and calibration -----------------------------------------
    reading_unit: str = "nC"
    ndw_unit: str = ""
    chamber_serial: str = ""
    electrometer: str = ""
    electrometer_serial: str = ""
    #: "Co-60", or the R50 (g/cm2) of the electron beam the chamber was calibrated or cross-calibrated in
    calibration_quality: str | float = "Co-60"
    calibration_method: str = ""  #: label only, e.g. "cross-calibration against NE 2571 at 18 MeV"
    calibration_laboratory: str = ""
    calibration_date: str = ""
    t0_c: float = C.T0_C
    p0_kpa: float = C.P0_KPA
    polarizing_voltage: float | None = None
    user_polarity: Literal["+", "-"] = "+"
    kpol_at_calibration: float = 1.0
    k_elec: float = 1.0
    humidity_pct: float | None = None
    cavity_radius_mm: float | None = None  #: cylindrical chambers: overrides the nominal radius

    # --- 3(c), 3(d) polarity and recombination ---------------------------------------------
    readings_plus: float | Sequence[float] | None = None
    readings_minus: float | Sequence[float] | None = None
    k_pol_override: float | None = None
    v1: float | None = None
    v2: float | None = None
    readings_v1: float | Sequence[float] | None = None
    readings_v2: float | Sequence[float] | None = None
    beam_type: Literal["pulsed", "pulsed-scanned", "continuous"] = "pulsed"
    ks_method: Literal["auto", "quadratic", "linear"] = "auto"
    k_s_override: float | None = None

    # --- 4. beam quality correction --------------------------------------------------------
    kq_override: float | None = None
    kq_source: str = ""

    # --- 5. dose at z_max --------------------------------------------------------------------
    pdd_zref: float | None = None  #: PDD at z_ref (percent of the maximum)
    z_max: float | None = None  #: g/cm2, for the record

    expected_cgy_per_mu: float = 1.0
    tolerance_pct: float = 2.0
    notes: str = ""

    # ------------------------------------------------------------------------------------
    @classmethod
    def from_dict(cls, values: dict[str, Any]) -> "ElectronCalibration":
        """Build from a flat or one-level-nested mapping, as :meth:`PhotonCalibration.from_dict`."""
        return cls(**flatten_inputs(values, {f.name for f in fields(cls)}))

    def beam_quality(self) -> tuple[float, str]:
        """R50 (g/cm2) and where it came from."""
        if self.r50 is not None:
            return float(self.r50), "measured R50 (depth-dose curve)"
        assert self.i50 is not None
        return r50_from_i50(float(self.i50)), f"from R50,ion = {self.i50:g} g/cm2 with Rev.1 Eq. (37)"

    def calibration_r50(self) -> float | None:
        """R50 of the electron calibration beam, or None for a 60Co calibration."""
        q = self.calibration_quality
        if isinstance(q, str):
            if q.strip().lower().replace(" ", "") in _CO60_NAMES:
                return None
            try:
                q = float(q)
            except ValueError:
                raise ValueError("calibration_quality must be 'Co-60' or the R50 (g/cm2) of the electron "
                                 f"calibration beam, got {q!r}") from None
        q = float(q)
        if 0.5 <= q < 1.0:
            raise ValueError(f"calibration_quality = {q:g} looks like a TPR20,10: for electron beams give 'Co-60' or "
                             "the R50 (g/cm2) of the electron beam the chamber was calibrated in")
        if not 1.0 <= q <= R50_ABS_MAX:
            raise ValueError(f"calibration-beam R50 = {q:g} g/cm2 is not plausible")
        return q

    # ------------------------------------------------------------------------------------
    def calculate(self) -> "ElectronResult":
        findings: list[Finding] = []

        def warn(msg: str) -> None:
            findings.append(Finding("warning", msg))

        def info(msg: str) -> None:
            findings.append(Finding("info", msg))

        self._check_types()
        chamber = get_electron_chamber(self.chamber)
        self._validate()
        r50, r50_basis = self.beam_quality()
        if self.i50 is not None:
            info(f"R50 = {r50:.3f} g/cm2 {r50_basis}.")
        cal_r50 = self.calibration_r50()
        match = chamber.match if self.kq_override is None else None
        if match is not None:
            if not match.found:
                raise ValueError(need_kq(match, chamber.name, ELECTRON_TABLES, listed=chamber.in_rev1))
            findings.append(Finding(match.level, chamber.match_note()))
        if chamber.note:
            info(f"{chamber.name}: {chamber.note}")

        # 1. reference conditions --------------------------------------------------------
        z_ref_cop = z_ref_electron(r50)
        z_ref = z_ref_cop if self.z_ref is None else float(self.z_ref)
        if abs(z_ref - z_ref_cop) > 0.05:
            warn(f"Reference depth {z_ref:g} g/cm2 differs from z_ref = 0.6 R50 - 0.1 = {z_ref_cop:.2f} g/cm2 "
                 "(Table 19).")
        if r50 > R50_MAX:
            warn(f"R50 = {r50:.2f} g/cm2 is above the {R50_MAX:g} g/cm2 limit of Rev.1 (about 25 MeV); "
                 "kQ is extrapolated.")
        if chamber.cylindrical and r50 < CYLINDRICAL_R50_MIN:
            msg = (f"Rev.1 requires a plane-parallel chamber for R50 < {CYLINDRICAL_R50_MIN:g} g/cm2 "
                   f"(R50 = {r50:.2f} g/cm2, {chamber.name} is cylindrical).")
            if self.kq_override is None:
                raise ValueError(msg)
            warn(msg)
        elif self.kq_override is None and r50 < chamber.r50_min:
            warn(f"R50 = {r50:.2f} g/cm2 is below the tabulated range ({chamber.r50_min:g} g/cm2); kQ is extrapolated.")
        if not chamber.cylindrical and r50 < PP_UNCERTAINTY_R50_MIN:
            info(f"The uncertainty estimates of Rev.1 Tables 24-25 apply to R50 >= {PP_UNCERTAINTY_R50_MIN:g} g/cm2; "
                 "expect a larger uncertainty at this beam quality.")
        if not math.isclose(self.ssd_cm, SSD_REF_CM):
            warn(f"SSD {self.ssd_cm:g} cm differs from the 100 cm reference distance (Table 19).")
        if self.field_size_cm < FIELD_REF_CM - 1e-9:
            warn(f"Field size {self.field_size_cm:g} cm is smaller than the 10 cm x 10 cm reference field (Table 19).")
        elif self.field_size_cm > FIELD_REF_CM + 1e-9:
            info(f"Field size {self.field_size_cm:g} cm: Table 19 gives 10 cm x 10 cm; a larger field (e.g. the one "
                 "used to normalise output factors) is acceptable.")

        radius = self.cavity_radius_mm if self.cavity_radius_mm is not None else chamber.cavity_radius_mm
        z_point = z_ref
        if chamber.cylindrical:
            if radius is None:
                info("Cylindrical chamber: place its axis 0.5 r_cyl deeper than z_ref (give cavity_radius_mm).")
            else:
                z_point = z_ref + 0.05 * radius
                info(f"Cylindrical chamber: place its axis at {z_point:.2f} g/cm2, i.e. 0.5 r_cyl = {0.5 * radius:.2f} mm "
                     f"deeper than z_ref = {z_ref:.2f} g/cm2 (r_cyl = {radius:g} mm"
                     + (", nominal" if self.cavity_radius_mm is None else "") + ").")
        else:
            info(f"Plane-parallel chamber: place the inner surface of the entrance window at z_ref = {z_ref:.2f} g/cm2, "
                 "taking the water-equivalent thickness of the window into account.")
        if not chamber.cylindrical and cal_r50 is None:
            info("Rev.1 prefers calibrating plane-parallel chambers in an electron beam (at a standards laboratory "
                 "or by cross-calibration); the 60Co route of Table 20 is allowed.")

        # 3. readings and corrections --------------------------------------------------------
        corr: ReadingCorrections = correct_readings(self, warn, info)
        m_q = corr.m_per_mu * self.k_elec * corr.k_tp * corr.k_pol * corr.k_s

        # 4. kQ and dose at z_ref -------------------------------------------------------------
        kq_qint_user = kq_qint_cal = None
        kq_fit_published = None
        if cal_r50 is None:
            if chamber.in_table20:
                kq_table = chamber.kq_co60(r50)
                kq_fit_published = chamber.kq_published_fit(r50)
                table_method = ("Rev.1 Table 20 (Q0 = 60Co), interpolated in the Eq. (98)/(99) form"
                                + chamber._of_match())
            elif self.kq_override is None:
                raise ValueError(chamber.name + " has no kQ for a 60Co calibration in Rev.1 Table 20: set "
                                 "calibration_quality to the R50 of the electron beam it was calibrated (or "
                                 "cross-calibrated) in, or give kq_override")
            else:
                kq_table, table_method = None, ""
        else:
            if cal_r50 > R50_MAX:
                warn(f"Calibration-beam R50 = {cal_r50:.2f} g/cm2 is outside the 1-10 g/cm2 range of Table 21.")
            if chamber.cylindrical and cal_r50 < CYLINDRICAL_R50_MIN:
                warn(f"Calibration-beam R50 = {cal_r50:.2f} g/cm2 is below 3 g/cm2, where cylindrical chambers "
                     "should not be used.")
            kq_table = None
            if chamber.has_kq:
                kq_qint_user, kq_qint_cal = chamber.kq_qint(r50), chamber.kq_qint(cal_r50)
                kq_table = kq_qint_user / kq_qint_cal
            table_method = (f"{chamber.qint_source}: kQ,Qint / kQ0,Qint with Q0: R50 = {cal_r50:g} g/cm2 "
                            f"(Qint: R50 = {QINT_R50:g} g/cm2)")
            if cal_r50 < CROSS_CALIBRATION_R50_MIN:
                info(f"Cross-calibration is preferably done in the highest-energy beam (R50 > "
                     f"{CROSS_CALIBRATION_R50_MIN:g} g/cm2); Q0 has R50 = {cal_r50:g} g/cm2.")
        if self.kq_override is not None:
            kq = float(self.kq_override)
            kq_method = f"entered directly ({self.kq_source})" if self.kq_source else "entered directly"
            if not chamber.has_kq:
                info(f"kQ,Q0 = {kq:.4f} entered for the {chamber.name}; TRS-398 Rev.1 has no value to compare it with.")
            elif kq_table is not None:
                diff = (kq / kq_table - 1.0) * 100.0
                if abs(diff) >= 0.05:
                    info(f"kQ,Q0 entered directly ({kq:.4f}) differs by {diff:+.2f}% from Rev.1 ({kq_table:.4f}).")
        else:
            assert kq_table is not None
            kq, kq_method = kq_table, table_method
        ndw_gy = self.ndw_gy()
        dose_zref = m_q * ndw_gy * kq

        # 5. dose at z_max --------------------------------------------------------------------
        dose_zmax = None
        if self.pdd_zref is not None:
            dose_zmax = 100.0 * dose_zref / self.pdd_zref
            if self.pdd_zref < 70.0:
                warn(f"PDD(z_ref) = {self.pdd_zref:g}% is low for an electron beam at z_ref = 0.6 R50 - 0.1; "
                     "check the depth-dose data.")
        else:
            info("PDD(z_ref) not given: dose reported at z_ref only.")
        deviation = output_check(dose_zmax, self, warn)

        unc = with_match_uncertainty(electron_uncertainty(chamber.type, "co60" if cal_r50 is None else "electron"), match)
        return ElectronResult(
            inputs=self, chamber=chamber, r50=r50, r50_basis=r50_basis, z_ref=z_ref, z_chamber=z_point,
            cavity_radius_mm=radius, calibration_r50=cal_r50,
            m_raw=corr.m_raw, m_raw_rel_sd=corr.m_raw_rel_sd, m_per_mu=corr.m_per_mu,
            temperature_c=corr.temperature_c, pressure_kpa=corr.pressure_kpa, ndw_gy=ndw_gy,
            k_elec=self.k_elec, k_tp=corr.k_tp, k_pol=corr.k_pol, k_pol_user=corr.k_pol_user, k_s=corr.k_s,
            recombination=corr.recombination, m_q=m_q, kq=kq, kq_method=kq_method, kq_rev1=kq_table,
            kq_fit_published=kq_fit_published, kq_qint_user=kq_qint_user, kq_qint_calibration=kq_qint_cal,
            dose_zref_gy_per_mu=dose_zref, dose_zmax_gy_per_mu=dose_zmax, deviation_pct=deviation,
            uncertainty=unc, findings=findings,
        )

    def _validate(self) -> None:
        if (self.r50 is None) == (self.i50 is None):
            raise ValueError("give the beam quality as r50 (from the depth-dose curve) or i50 "
                             "(R50,ion from the depth-ionization curve), not both")
        q = self.r50 if self.r50 is not None else self.i50
        assert q is not None
        if not R50_ABS_MIN <= q <= R50_ABS_MAX:
            raise ValueError(f"R50 = {q:g} g/cm2 is not plausible (expected about 1-10 g/cm2; "
                             "R50 is a depth, not the energy in MeV)")
        self._validate_measurement()
        if self.ssd_cm <= 0:
            raise ValueError("ssd_cm must be positive")
        if self.z_ref is not None and not 0.0 < self.z_ref < 10.0:
            raise ValueError(f"z_ref = {self.z_ref:g} g/cm2 is not plausible for an electron beam")
        if self.pdd_zref is not None and not 20.0 < self.pdd_zref <= 100.0:
            raise ValueError("pdd_zref must be in percent (e.g. 99.2)")
        if self.cavity_radius_mm is not None and not 0.5 <= self.cavity_radius_mm <= 10.0:
            raise ValueError("cavity_radius_mm must be in mm (e.g. 3.05)")


@dataclass
class ElectronResult:
    """Every intermediate factor of the electron worksheet, the doses and any findings."""

    modality: ClassVar[str] = "electron"
    inputs: ElectronCalibration
    chamber: ElectronChamber
    r50: float
    r50_basis: str
    z_ref: float
    z_chamber: float  #: depth of the chamber reference point (z_ref + 0.5 r_cyl for cylindrical chambers)
    cavity_radius_mm: float | None
    calibration_r50: float | None
    m_raw: float
    m_raw_rel_sd: float
    m_per_mu: float
    temperature_c: float
    pressure_kpa: float
    ndw_gy: float
    k_elec: float
    k_tp: float
    k_pol: float
    k_pol_user: float
    k_s: float
    recombination: Any
    m_q: float
    kq: float
    kq_method: str
    kq_rev1: float | None  #: the Rev.1 value (differs from ``kq`` only if kQ was entered directly)
    kq_fit_published: float | None  #: Eq. (98)/(99) with the Table 47 parameters, as a check
    kq_qint_user: float | None
    kq_qint_calibration: float | None
    dose_zref_gy_per_mu: float
    dose_zmax_gy_per_mu: float | None
    deviation_pct: float | None
    uncertainty: dict[str, Any] = field(default_factory=dict)
    findings: list[Finding] = field(default_factory=list)
    k_vol: float = 1.0  #: no volume-averaging correction for electron beams

    @property
    def dose_zref_cgy_per_mu(self) -> float:
        return self.dose_zref_gy_per_mu * 100.0

    @property
    def dose_zmax_cgy_per_mu(self) -> float | None:
        return None if self.dose_zmax_gy_per_mu is None else self.dose_zmax_gy_per_mu * 100.0

    @property
    def warnings(self) -> list[Finding]:
        return [f for f in self.findings if f.level == "warning"]

    @property
    def match(self) -> ChamberMatch | None:
        """The Rev.1 chamber whose kQ was used; None if the chamber has its own data or kQ was entered."""
        return self.chamber.match if self.inputs.kq_override is None else None

    def to_dict(self) -> dict[str, Any]:
        from dataclasses import asdict

        return {
            "code_of_practice": "IAEA TRS-398 Rev.1 (2024)",
            "modality": "electron",
            "inputs": self.inputs.to_dict(),
            "chamber": {"id": self.chamber.id, "name": self.chamber.name, "type": self.chamber.type,
                        "in_rev1_table20": self.chamber.in_table20 and self.chamber.match is None,
                        "kq_qint_source": self.chamber.qint_source,
                        "kq_match": None if self.match is None else self.match.to_dict()},
            "results": {
                "r50": self.r50, "r50_basis": self.r50_basis, "z_ref": self.z_ref, "z_chamber": self.z_chamber,
                "cavity_radius_mm": self.cavity_radius_mm, "calibration_r50": self.calibration_r50,
                "m_raw": self.m_raw, "m_raw_rel_sd": self.m_raw_rel_sd, "m_per_mu": self.m_per_mu,
                "temperature_c": self.temperature_c, "pressure_kpa": self.pressure_kpa, "ndw_gy": self.ndw_gy,
                "k_elec": self.k_elec, "k_tp": self.k_tp, "k_pol": self.k_pol, "k_pol_user": self.k_pol_user,
                "k_s": self.k_s, "recombination": None if self.recombination is None else asdict(self.recombination),
                "m_q": self.m_q, "kq": self.kq, "kq_method": self.kq_method, "kq_rev1": self.kq_rev1,
                "kq_fit_table47": self.kq_fit_published, "kq_qint_user": self.kq_qint_user,
                "kq_qint_calibration": self.kq_qint_calibration,
                "dose_zref_gy_per_mu": self.dose_zref_gy_per_mu, "dose_zmax_gy_per_mu": self.dose_zmax_gy_per_mu,
                "deviation_pct": self.deviation_pct,
                "uncertainty_pct": self.uncertainty.get("combined_total"),
            },
            "findings": [{"level": f.level, "message": f.message} for f in self.findings],
        }


def calibration_from_dict(values: dict[str, Any]) -> "PhotonCalibration | ElectronCalibration":
    """Build photon or electron inputs from a mapping (parsed TOML/JSON).

    ``modality = "photon"`` or ``"electron"`` decides; without it, ``r50`` or ``i50`` means electrons.
    """
    keys: dict[str, Any] = {}
    for key, value in values.items():
        keys.update(value if isinstance(value, dict) else {key: value})
    kind = keys.get("modality")
    if kind is None:
        kind = "electron" if "r50" in keys or "i50" in keys else "photon"
    kind = str(kind).strip().lower()
    if kind in ("electron", "electrons"):
        return ElectronCalibration.from_dict(values)
    if kind in ("photon", "photons"):
        return PhotonCalibration.from_dict(values)
    raise ValueError(f"modality must be 'photon' or 'electron', got {kind!r}")


@dataclass
class CrossCalibration:
    """N_D,w of a field chamber transferred from a 60Co-calibrated reference chamber in an electron beam."""

    r50: float
    reference: ElectronChamber
    field_chamber: ElectronChamber
    m_reference: float  #: fully corrected reading of the reference chamber (per MU)
    m_field: float  #: fully corrected reading of the field chamber (per MU)
    ndw_reference_gy: float
    kq_reference: float
    dose_gy_per_mu: float
    ndw_field_gy: float
    findings: list[Finding] = field(default_factory=list)


def cross_calibrate(reference: str | ElectronChamber, field_chamber: str | ElectronChamber, r50: float,
                    m_reference: float, m_field: float, ndw_reference_gy: float) -> CrossCalibration:
    """Cross-calibration in a high-energy electron beam (Rev.1 Chapter 7).

    ``m_reference`` and ``m_field`` are the readings per MU of each chamber at z_ref, each corrected for
    its own k_TP, k_pol, k_s and k_elec. The field chamber's N_D,w,Qcross is
    M_ref N_D,w,ref k_Qcross,ref / M_field; use it with ``calibration_quality = r50``.
    """
    ref = get_electron_chamber(reference)
    fld = get_electron_chamber(field_chamber)
    findings: list[Finding] = []
    if not R50_ABS_MIN <= r50 <= R50_ABS_MAX:
        raise ValueError(f"R50 = {r50:g} g/cm2 is not plausible")
    if m_reference <= 0 or m_field <= 0 or ndw_reference_gy <= 0:
        raise ValueError("readings and N_D,w must be positive")
    if r50 < CROSS_CALIBRATION_R50_MIN:
        findings.append(Finding("warning", f"Cross-calibrate in the highest-energy beam available (R50 > "
                                           f"{CROSS_CALIBRATION_R50_MIN:g} g/cm2); R50 = {r50:g} g/cm2."))
    if r50 > R50_MAX:
        findings.append(Finding("warning", f"R50 = {r50:g} g/cm2 is above the Rev.1 limit of {R50_MAX:g} g/cm2."))
    kq_ref = ref.kq_co60(r50)
    if ref.match is not None:
        findings.append(Finding(ref.match.level, ref.match_note()))
    dose = m_reference * ndw_reference_gy * kq_ref
    return CrossCalibration(r50=r50, reference=ref, field_chamber=fld, m_reference=m_reference, m_field=m_field,
                            ndw_reference_gy=ndw_reference_gy, kq_reference=kq_ref, dose_gy_per_mu=dose,
                            ndw_field_gy=dose / m_field, findings=findings)
