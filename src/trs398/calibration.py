"""Absorbed dose to water in a high-energy photon beam (TRS-398 Rev.1, Chapter 6).

The :class:`PhotonCalibration` dataclass follows the sections of the Rev.1 worksheet:

1. treatment unit and reference conditions,
2. ionization chamber and electrometer,
3. dosimeter reading and corrections for influence quantities,
4. absorbed dose to water at ``z_ref``,
5. absorbed dose to water at ``z_max``.

Example
-------
>>> from trs398 import PhotonCalibration
>>> cal = PhotonCalibration(
...     tpr2010=0.668, chamber="PTW 30013", ndw=5.364e-2,
...     readings=[18.712, 18.715, 18.710], monitor_units=100,
...     temperature_c=22.4, pressure_kpa=100.62,
...     readings_plus=[18.712], readings_minus=[18.735],
...     v1=400, v2=100, readings_v2=[18.528], pdd_zref=66.9)
>>> result = cal.calculate()
>>> round(result.dose_zmax_cgy_per_mu, 3)  # doctest: +SKIP
1.002
"""

from __future__ import annotations

import math
import statistics
from dataclasses import asdict, dataclass, field, fields
from typing import Any, Literal, Sequence

from . import constants as C
from .beam_quality import kq_q0_from_intermediate
from .chambers import Chamber, get_chamber
from .corrections import RecombinationResult, k_pol, k_s, k_tp, k_vol_fff

Level = Literal["info", "warning"]
_CO60_NAMES = {"co60", "co-60", "60co", "cobalt", "cobalt60", "cobalt-60", "60-co"}
_NDW_DOSE_UNITS = {"gy": 1.0, "cgy": 0.01, "mgy": 0.001}
#: spread of temperature / pressure readings worth mentioning, and worth a warning
_T_RANGE_INFO, _T_RANGE_WARN = 0.5, 2.0  # degrees C
_P_RANGE_INFO, _P_RANGE_WARN = 0.2, 0.5  # kPa


@dataclass(frozen=True)
class Finding:
    """A note or warning raised while checking the inputs and results."""

    level: Level
    message: str

    def __str__(self) -> str:
        return f"[{self.level.upper()}] {self.message}"


def _as_list(values: float | Sequence[float] | None) -> list[float] | None:
    if values is None:
        return None
    if isinstance(values, (int, float)):
        return [float(values)]
    out = [float(v) for v in values]
    return out or None


def _mean(values: list[float]) -> float:
    return statistics.fmean(values)


@dataclass
class PhotonCalibration:
    """Inputs for a TRS-398 Rev.1 high-energy photon reference dosimetry measurement.

    Readings may be in nC or in electrometer reading units ("rdg"), as long as ``ndw``
    (and ``k_elec``, when the electrometer was calibrated separately) are consistent.
    """

    # --- required -----------------------------------------------------------------------
    tpr2010: float  #: beam quality index of the user beam
    chamber: str | Chamber  #: chamber model, e.g. "PTW 30013", "NE2571", "FC65-G"
    ndw: float  #: N_D,w,Q0 from the calibration certificate (Gy/nC or Gy/rdg)
    readings: float | Sequence[float]  #: readings at V1 and the user polarity
    monitor_units: float  #: MU delivered for each reading
    temperature_c: float | Sequence[float]  #: air temperature (degrees C); several readings are averaged
    pressure_kpa: float | Sequence[float]  #: air pressure (kPa); several readings are averaged

    # --- 1. treatment unit and reference conditions ---------------------------------------
    institution: str = ""  #: printed in the report header
    accelerator: str = ""
    nominal_energy: str = ""  #: label only, e.g. "6 MV" or "10 MV FFF"
    fff: bool = False  #: flattening-filter-free beam (applies k_vol)
    setup: Literal["SSD", "SAD"] = "SSD"
    distance_cm: float = C.REFERENCE_CONDITIONS["distance_cm"]  #: SSD or SAD
    field_size_cm: float = C.REFERENCE_CONDITIONS["field_size_cm"]
    z_ref: float = C.REFERENCE_CONDITIONS["z_ref_g_cm2"]  #: g/cm^2
    nominal_dose_rate: float | None = None  #: MU/min
    phantom: str = ""  #: e.g. "water, 1D scanning tank"
    user: str = ""  #: measured by
    checked_by: str = ""
    date: str = ""

    # --- 2. chamber, electrometer and calibration -----------------------------------------
    reading_unit: str = "nC"  #: "nC" or "rdg"
    ndw_unit: str = ""  #: unit of ``ndw``: "Gy/nC" (default), "cGy/nC" or "mGy/nC" (or per rdg)
    chamber_serial: str = ""
    electrometer: str = ""
    electrometer_serial: str = ""
    calibration_quality: str | float = "Co-60"  #: "Co-60" or the TPR20,10 of a photon calibration beam
    calibration_laboratory: str = ""
    calibration_date: str = ""
    t0_c: float = C.T0_C  #: reference temperature of the certificate
    p0_kpa: float = C.P0_KPA  #: reference pressure of the certificate
    polarizing_voltage: float | None = None  #: V1, for the record (defaults to ``v1``)
    user_polarity: Literal["+", "-"] = "+"
    kpol_at_calibration: float = 1.0  #: k_pol at Q0, if the laboratory did NOT correct for polarity
    k_elec: float = 1.0  #: electrometer calibration factor (1 if calibrated together with the chamber)
    humidity_pct: float | None = None

    # --- 3(c) polarity ---------------------------------------------------------------------
    readings_plus: float | Sequence[float] | None = None  #: readings at +V1
    readings_minus: float | Sequence[float] | None = None  #: readings at -V1
    k_pol_override: float | None = None

    # --- 3(d) recombination ------------------------------------------------------------------
    v1: float | None = None  #: normal polarizing voltage (V)
    v2: float | None = None  #: reduced polarizing voltage (V)
    readings_v1: float | Sequence[float] | None = None  #: defaults to ``readings``
    readings_v2: float | Sequence[float] | None = None
    beam_type: Literal["pulsed", "pulsed-scanned", "continuous"] = "pulsed"
    ks_method: Literal["auto", "quadratic", "linear"] = "auto"
    k_s_override: float | None = None  #: e.g. from a Jaffe plot

    # --- 3(e) volume averaging (FFF) -------------------------------------------------------
    cavity_length_cm: float | None = None  #: overrides the nominal value in the chamber table
    sdd_cm: float | None = None  #: source-detector distance; default SSD + z_ref (SSD) or SAD

    # --- 4. beam quality correction --------------------------------------------------------
    kq_override: float | None = None  #: kQ,Q0 from another source (e.g. measured at a standards lab)
    kq_source: str = ""

    # --- 5. dose at z_max --------------------------------------------------------------------
    pdd_zref: float | None = None  #: PDD at z_ref for 10x10 in percent (SSD set-up)
    tmr_zref: float | None = None  #: TMR at z_ref for 10x10 as a fraction (SAD set-up)
    z_max: float | None = None  #: g/cm^2, for the record

    # --- output check ----------------------------------------------------------------------
    expected_cgy_per_mu: float = 1.0  #: intended calibration at the normalisation point
    tolerance_pct: float = 2.0
    notes: str = ""

    # ------------------------------------------------------------------------------------
    @classmethod
    def from_dict(cls, values: dict[str, Any]) -> "PhotonCalibration":
        """Build from a flat or one-level-nested mapping (e.g. parsed TOML/JSON).

        Section names are ignored, so ``{"beam": {"tpr2010": 0.67}}`` and ``{"tpr2010": 0.67}``
        are equivalent. ``pressure`` (one value or a list) + ``pressure_unit`` may be given instead of
        ``pressure_kpa``, and ``p0`` (in the same unit) instead of ``p0_kpa``.
        """
        from .units import pressure_to_kpa

        flat: dict[str, Any] = {}
        for key, value in values.items():
            if isinstance(value, dict):
                for k, v in value.items():
                    if k in flat:
                        raise ValueError(f"key {k!r} appears more than once")
                    flat[k] = v
            else:
                if key in flat:
                    raise ValueError(f"key {key!r} appears more than once")
                flat[key] = value
        unit = flat.pop("pressure_unit", None)
        if unit is not None and "pressure" not in flat and "p0" not in flat:
            raise ValueError("'pressure_unit' needs 'pressure' or 'p0'")

        def to_kpa(value: Any) -> Any:
            if isinstance(value, (list, tuple)):
                return [pressure_to_kpa(v, unit or "kPa") for v in value]
            return pressure_to_kpa(value, unit or "kPa")

        if "pressure" in flat:
            if "pressure_kpa" in flat:
                raise ValueError("give either 'pressure' (+ 'pressure_unit') or 'pressure_kpa', not both")
            flat["pressure_kpa"] = to_kpa(flat.pop("pressure"))
        if "p0" in flat:
            if "p0_kpa" in flat:
                raise ValueError("give either 'p0' (+ 'pressure_unit') or 'p0_kpa', not both")
            flat["p0_kpa"] = to_kpa(flat.pop("p0"))
        valid = {f.name for f in fields(cls)}
        unknown = sorted(set(flat) - valid)
        if unknown:
            raise ValueError(f"unknown input field(s): {', '.join(unknown)}")
        return cls(**flat)

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {}
        for f in fields(self):
            v = getattr(self, f.name)
            if isinstance(v, Chamber):
                v = v.name
            elif isinstance(v, tuple):
                v = list(v)
            d[f.name] = v
        return d

    # ------------------------------------------------------------------------------------
    def temperatures(self) -> list[float]:
        """Every temperature reading (degrees C)."""
        return _as_list(self.temperature_c) or []

    def pressures_kpa(self) -> list[float]:
        """Every pressure reading (kPa)."""
        return _as_list(self.pressure_kpa) or []

    def ndw_unit_label(self) -> str:
        return self.ndw_unit.strip() or f"Gy/{self.reading_unit or 'nC'}"

    def ndw_gy(self) -> float:
        """N_D,w,Q0 in Gy per reading unit, whatever unit it was entered in."""
        label = self.ndw_unit_label()
        dose, _, per = label.partition("/")
        factor = _NDW_DOSE_UNITS.get(dose.strip().lower())
        if factor is None or not per.strip():
            raise ValueError(f"ndw_unit must look like 'Gy/nC', 'cGy/nC' or 'mGy/nC', got {label!r}")
        if per.strip().lower() != (self.reading_unit or "nC").strip().lower():
            raise ValueError(f"ndw_unit {label!r} does not match reading_unit {self.reading_unit!r}")
        return float(self.ndw) * factor

    # ------------------------------------------------------------------------------------
    def calculate(self) -> "CalibrationResult":
        """Validate the inputs and compute every factor of the worksheet."""
        findings: list[Finding] = []

        def warn(msg: str) -> None:
            findings.append(Finding("warning", msg))

        def info(msg: str) -> None:
            findings.append(Finding("info", msg))

        chamber = get_chamber(self.chamber)
        self._validate()

        # 1. reference conditions --------------------------------------------------------
        tpr = float(self.tpr2010)
        lo, hi = chamber.fit_range
        if self.kq_override is None and not lo <= tpr <= hi:
            where = "Rev.1 Table 16" if chamber.in_rev1 else "the data behind the published fit"
            warn(f"TPR20,10 = {tpr:.3f} is outside the range of {where} ({lo:g}-{hi:g}); "
                 "kQ is extrapolated from the fit.")
        if self.fff and tpr > C.FFF_TPR_UPPER:
            warn("Rev.1 covers FFF beams up to 10 MV; for higher-energy FFF beams see IAEA TRS-483.")
        if not math.isclose(self.field_size_cm, C.REFERENCE_CONDITIONS["field_size_cm"]):
            warn(f"Field size {self.field_size_cm:g} cm differs from the 10 cm x 10 cm reference field (Table 15).")
        if not math.isclose(self.z_ref, C.REFERENCE_CONDITIONS["z_ref_g_cm2"]):
            warn(f"Reference depth {self.z_ref:g} g/cm^2 differs from 10 g/cm^2 (Table 15).")
        if self.setup == "SSD" and not math.isclose(self.distance_cm, C.REFERENCE_CONDITIONS["distance_cm"]):
            warn(f"SSD {self.distance_cm:g} cm differs from the 100 cm reference distance (Table 15).")
        if not chamber.reference_class:
            warn(f"{chamber.name}: {chamber.note}")
        elif not chamber.in_rev1 and self.kq_override is None:
            info(f"{chamber.name}: {chamber.note} Confirm that this source is accepted by your local protocol.")

        # 3. readings ----------------------------------------------------------------------
        readings = _as_list(self.readings)
        m_raw = _mean(readings)
        rel_sd = statistics.stdev(readings) / abs(m_raw) if len(readings) > 1 else 0.0
        if rel_sd > 0.002:
            warn(f"Spread of repeated readings is {rel_sd * 100:.2f}% (1 SD); check stability and set-up.")
        m_per_mu = m_raw / self.monitor_units

        temps, pressures = self.temperatures(), self.pressures_kpa()
        t_mean, p_mean = _mean(temps), _mean(pressures)
        ktp = k_tp(t_mean, p_mean, self.t0_c, self.p0_kpa)
        if not 15.0 <= t_mean <= 30.0:
            warn(f"Temperature {t_mean:g} C is unusual for a treatment room; "
                 "make sure the phantom and chamber are in thermal equilibrium.")
        t_range = max(temps) - min(temps)
        if t_range > _T_RANGE_WARN:
            warn(f"Temperature readings span {t_range:.1f} C; the chamber may not have been in thermal "
                 "equilibrium. Consider correcting each reading set with its own k_TP.")
        elif t_range > _T_RANGE_INFO:
            info(f"Temperature readings span {t_range:.1f} C; k_TP uses their mean, {t_mean:.2f} C "
                 f"(each 1 C changes k_TP by about 0.34%).")
        p_range = max(pressures) - min(pressures)
        if p_range > _P_RANGE_WARN:
            warn(f"Pressure readings span {p_range:.2f} kPa; check the barometer and consider correcting "
                 "each reading set separately.")
        elif p_range > _P_RANGE_INFO:
            info(f"Pressure readings span {p_range:.2f} kPa; k_TP uses their mean, {p_mean:.3f} kPa.")
        if self.humidity_pct is not None and not C.RH_MIN <= self.humidity_pct <= C.RH_MAX:
            warn(f"Relative humidity {self.humidity_pct:g}% is outside 20-80%; k_h = 1 may not hold.")

        # polarity
        if self.k_pol_override is not None:
            kpol_user = float(self.k_pol_override)
            info(f"k_pol entered directly: {kpol_user:.4f}.")
        else:
            plus = _as_list(self.readings_plus)
            minus = _as_list(self.readings_minus)
            if self.user_polarity == "+" and plus is None:
                plus = readings
            if self.user_polarity == "-" and minus is None:
                minus = readings
            if plus is None or minus is None:
                kpol_user = 1.0
                warn("Polarity readings not given; k_pol assumed to be 1.000.")
            else:
                m_plus, m_minus = _mean(plus), _mean(minus)
                kpol_user = k_pol(m_plus, m_minus, m_plus if self.user_polarity == "+" else m_minus)
        kpol = kpol_user / self.kpol_at_calibration
        if not math.isclose(self.kpol_at_calibration, 1.0):
            info(f"k_pol divided by k_pol at the calibration quality ({self.kpol_at_calibration:.4f}) "
                 "because the laboratory did not correct for the polarity effect.")
        if abs(kpol_user - 1.0) > C.POLARITY_EFFECT_LIMIT:
            warn(f"Polarity effect {abs(kpol_user - 1) * 100:.2f}% exceeds the 0.4% reference-class criterion.")

        # recombination
        recomb: RecombinationResult | None = None
        if self.k_s_override is not None:
            ks = float(self.k_s_override)
            info(f"k_s entered directly: {ks:.4f}.")
        elif self.v1 is not None and self.v2 is not None and self.readings_v2 is not None:
            m1 = _mean(_as_list(self.readings_v1) or readings)
            m2 = _mean(_as_list(self.readings_v2))
            recomb = k_s(abs(m1), abs(m2), self.v1, self.v2, self.beam_type, self.ks_method)
            ks = recomb.k_s
            if recomb.cross_check is not None and abs(recomb.cross_check - ks) > 0.001:
                info(f"The two two-voltage expressions differ by {abs(recomb.cross_check - ks) * 100:.2f}% "
                     f"({ks:.4f} vs {recomb.cross_check:.4f}).")
            if recomb.voltage_ratio < 2.0:
                warn("V1/V2 below 2 gives a poorly determined k_s; a ratio of 3 or more is preferable.")
        else:
            ks = 1.0
            warn("Recombination not measured (need v1, v2 and readings_v2); k_s assumed to be 1.000.")
        if ks > C.KS_REVIEW_LIMIT:
            warn(f"k_s = {ks:.4f} is large; check the dose per pulse, the voltages and the chamber.")
        if ks < 0.999:
            warn(f"k_s = {ks:.4f} is below 1: M1 is smaller than M2. Check the readings and voltages.")

        # volume averaging
        sdd = None
        length = None
        if self.fff:
            length = self.cavity_length_cm if self.cavity_length_cm is not None else chamber.cavity_length_cm
            if length is None:
                raise ValueError(
                    f"FFF beam: give cavity_length_cm for {chamber.name} (no nominal length on file) to compute k_vol")
            sdd = self.sdd_cm if self.sdd_cm is not None else (
                self.distance_cm + self.z_ref if self.setup == "SSD" else self.distance_cm)
            kvol = k_vol_fff(tpr, length, sdd)
            if self.cavity_length_cm is None:
                info(f"k_vol uses the nominal cavity length {length:g} cm of the {chamber.name}; "
                     "confirm it against the chamber data sheet.")
        else:
            kvol = 1.0
            if self.cavity_length_cm is not None or self.sdd_cm is not None:
                info("Cavity length / SDD ignored: k_vol applies to FFF beams only.")

        m_q = m_per_mu * self.k_elec * ktp * kpol * ks * kvol

        # 4. kQ and dose at z_ref -------------------------------------------------------------
        kq_table = None
        kq_legacy = None
        kq_similar = None
        cal_tpr = self._calibration_tpr()

        def kq_of(ch: Chamber) -> float:
            k = ch.kq(tpr)
            return k if cal_tpr is None else kq_q0_from_intermediate(k, ch.kq(cal_tpr))

        kq_fit_value = kq_of(chamber)
        fit_name = ("Rev.1 Eq. (34) fit" if chamber.in_rev1
                    else "Alissa et al. 2022 fit in the Rev.1 Eq. (34) form (chamber not in Rev.1 Table 16)")
        if cal_tpr is None:
            if chamber.has_table and C.TPR_TABLE_MIN <= tpr <= C.TPR_TABLE_MAX:
                kq_table = chamber.kq_from_table(tpr)
            kq_legacy = chamber.legacy_kq_2000(tpr)
        similar = chamber.similar_chamber()
        if similar is not None:
            kq_similar = (similar.name, kq_of(similar))
        if self.kq_override is not None:
            kq = float(self.kq_override)
            kq_method = f"entered directly ({self.kq_source})" if self.kq_source else "entered directly"
            diff = (kq / kq_fit_value - 1.0) * 100.0
            if abs(diff) >= 0.05:
                info(f"kQ,Q0 entered directly ({kq:.4f}) differs by {diff:+.2f}% from the {fit_name} "
                     f"for the {chamber.name} ({kq_fit_value:.4f}).")
        elif cal_tpr is None:
            kq = kq_fit_value
            kq_method = f"{fit_name}, Q0 = 60Co"
        else:
            kq = kq_fit_value
            kq_method = f"{fit_name}, kQ,Co / kQ0,Co with Q0 = TPR20,10 {cal_tpr:.3f}"
        ndw_gy = self.ndw_gy()
        dose_zref = m_q * ndw_gy * kq

        # 5. dose at z_max --------------------------------------------------------------------
        dose_zmax = None
        if self.setup == "SSD" and self.pdd_zref is not None:
            dose_zmax = 100.0 * dose_zref / self.pdd_zref
        elif self.setup == "SAD" and self.tmr_zref is not None:
            dose_zmax = dose_zref / self.tmr_zref
        else:
            info("PDD(z_ref) / TMR(z_ref) not given: dose reported at z_ref only.")

        deviation = None
        if dose_zmax is not None and self.expected_cgy_per_mu:
            ratio = dose_zmax * 100.0 / self.expected_cgy_per_mu
            deviation = (ratio - 1.0) * 100.0
            if abs(deviation) > self.tolerance_pct:
                warn(f"Output differs from the expected {self.expected_cgy_per_mu:g} cGy/MU by "
                     f"{deviation:+.2f}%, outside the {self.tolerance_pct:g}% tolerance.")
            if ratio > 20.0 or ratio < 0.05:
                warn(f"The dose is {ratio:.3g} times the expected output: check the unit of N_D,w "
                     f"(entered as {self.ndw:g} {self.ndw_unit_label()}) and the monitor units.")

        return CalibrationResult(
            inputs=self, chamber=chamber, m_raw=m_raw, m_raw_rel_sd=rel_sd, m_per_mu=m_per_mu,
            temperature_c=t_mean, pressure_kpa=p_mean, ndw_gy=ndw_gy,
            k_elec=self.k_elec, k_tp=ktp, k_pol=kpol, k_pol_user=kpol_user, k_s=ks, k_vol=kvol,
            recombination=recomb, cavity_length_cm=length, sdd_cm=sdd, m_q=m_q,
            kq=kq, kq_method=kq_method, kq_table=kq_table, kq_legacy_2000=kq_legacy,
            kq_fit=kq_fit_value, kq_similar=kq_similar,
            dose_zref_gy_per_mu=dose_zref, dose_zmax_gy_per_mu=dose_zmax,
            deviation_pct=deviation, findings=findings,
        )

    # ------------------------------------------------------------------------------------
    def _calibration_tpr(self) -> float | None:
        q = self.calibration_quality
        if isinstance(q, str):
            if q.strip().lower().replace(" ", "") in _CO60_NAMES:
                return None
            try:
                q = float(q)
            except ValueError:
                raise ValueError(f"calibration_quality must be 'Co-60' or a TPR20,10 value, got {q!r}") from None
        q = float(q)
        if not C.TPR_ABS_MIN <= q <= C.TPR_ABS_MAX:
            raise ValueError(f"calibration-beam TPR20,10 {q} is not plausible")
        if math.isclose(q, C.TPR_CO60, abs_tol=0.005):
            return None
        return q

    def _validate(self) -> None:
        if not C.TPR_ABS_MIN <= self.tpr2010 <= C.TPR_ABS_MAX:
            raise ValueError(f"TPR20,10 = {self.tpr2010} is not plausible for a MV photon beam (expected about 0.6-0.82)")
        if self.ndw <= 0:
            raise ValueError("N_D,w must be positive")
        if self.monitor_units <= 0:
            raise ValueError("monitor_units must be positive")
        readings = _as_list(self.readings)
        if not readings:
            raise ValueError("at least one reading is required")
        if any(r == 0 for r in readings):
            raise ValueError("readings must be non-zero")
        pressures, temps = self.pressures_kpa(), self.temperatures()
        if not pressures:
            raise ValueError("at least one pressure reading is required")
        if not temps:
            raise ValueError("at least one temperature reading is required")
        for p in pressures:
            if not 60.0 <= p <= 115.0:
                if 600.0 <= p <= 1150.0:
                    raise ValueError(f"pressure {p:g} looks like hPa/mbar; give it in kPa "
                                     f"({p / 10:.2f} kPa) or set pressure_unit")
                raise ValueError(f"pressure {p:g} kPa is not plausible")
        for t in temps:
            if not 0.0 <= t <= 50.0:
                raise ValueError(f"temperature {t:g} is not plausible in degrees C")
        if not 60.0 <= self.p0_kpa <= 115.0:
            raise ValueError(f"reference pressure P0 = {self.p0_kpa:g} kPa is not plausible "
                             "(use p0 + pressure_unit for hPa/mbar)")
        self.ndw_gy()  # checks ndw_unit
        if self.setup not in ("SSD", "SAD"):
            raise ValueError("setup must be 'SSD' or 'SAD'")
        if self.user_polarity not in ("+", "-"):
            raise ValueError("user_polarity must be '+' or '-'")
        if self.beam_type not in ("pulsed", "pulsed-scanned", "continuous"):
            raise ValueError("beam_type must be 'pulsed', 'pulsed-scanned' or 'continuous'")
        if self.ks_method not in ("auto", "quadratic", "linear"):
            raise ValueError("ks_method must be 'auto', 'quadratic' or 'linear'")
        if self.k_elec <= 0 or self.kpol_at_calibration <= 0:
            raise ValueError("k_elec and kpol_at_calibration must be positive")
        if self.pdd_zref is not None and not 20.0 < self.pdd_zref <= 100.0:
            raise ValueError("pdd_zref must be in percent (e.g. 66.8)")
        if self.tmr_zref is not None and not 0.3 < self.tmr_zref <= 1.0:
            if 30.0 < self.tmr_zref <= 100.0:
                raise ValueError(f"tmr_zref must be a fraction, e.g. {self.tmr_zref / 100:.3f}, not percent")
            raise ValueError("tmr_zref must be a fraction between 0.3 and 1.0")
        if self.setup == "SSD" and self.tmr_zref is not None and self.pdd_zref is None:
            raise ValueError("SSD set-up uses pdd_zref (TMR is for the SAD set-up)")
        if self.setup == "SAD" and self.pdd_zref is not None and self.tmr_zref is None:
            raise ValueError("SAD set-up uses tmr_zref (PDD is for the SSD set-up)")
        for name in ("k_pol_override", "k_s_override", "kq_override"):
            v = getattr(self, name)
            if v is not None and not 0.8 < v < 1.2:
                raise ValueError(f"{name} = {v} is not plausible")


@dataclass
class CalibrationResult:
    """Every intermediate factor of the worksheet, the doses and any findings."""

    inputs: PhotonCalibration
    chamber: Chamber
    m_raw: float  #: mean raw reading at V1, user polarity
    m_raw_rel_sd: float
    m_per_mu: float  #: M1 = mean reading / MU
    temperature_c: float  #: mean temperature used for k_TP
    pressure_kpa: float  #: mean pressure used for k_TP
    ndw_gy: float  #: N_D,w,Q0 in Gy per reading unit
    k_elec: float
    k_tp: float
    k_pol: float
    k_pol_user: float
    k_s: float
    k_vol: float
    recombination: RecombinationResult | None
    cavity_length_cm: float | None
    sdd_cm: float | None
    m_q: float  #: fully corrected reading per MU
    kq: float
    kq_method: str
    kq_table: float | None  #: Table 16 interpolation, as a cross-check of the fit
    kq_legacy_2000: float | None  #: superseded TRS-398 (2000) value, for comparison
    dose_zref_gy_per_mu: float
    dose_zmax_gy_per_mu: float | None
    deviation_pct: float | None
    kq_fit: float | None = None  #: fit value for the chamber (differs from ``kq`` only if kQ was entered)
    kq_similar: tuple[str, float] | None = None  #: (name, kQ) of the most similar Rev.1 chamber
    findings: list[Finding] = field(default_factory=list)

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
    def legacy_dose_change_pct(self) -> float | None:
        """How much Dw changes moving from the 2000 kQ to the Rev.1 kQ (percent)."""
        if self.kq_legacy_2000 is None:
            return None
        return (self.kq / self.kq_legacy_2000 - 1.0) * 100.0

    def to_dict(self) -> dict[str, Any]:
        rec = None
        if self.recombination is not None:
            rec = asdict(self.recombination)
        return {
            "code_of_practice": "IAEA TRS-398 Rev.1 (2024)",
            "inputs": self.inputs.to_dict(),
            "chamber": {
                "id": self.chamber.id, "name": self.chamber.name, "a": self.chamber.a, "b": self.chamber.b,
                "tpr_co60": self.chamber.tpr_co60, "reference_class": self.chamber.reference_class,
                "in_rev1_table16": self.chamber.in_rev1, "kq_source": self.chamber.source,
            },
            "results": {
                "m_raw": self.m_raw, "m_raw_rel_sd": self.m_raw_rel_sd, "m_per_mu": self.m_per_mu,
                "temperature_c": self.temperature_c, "pressure_kpa": self.pressure_kpa, "ndw_gy": self.ndw_gy,
                "kq_fit": self.kq_fit,
                "kq_similar_chamber": None if self.kq_similar is None else {
                    "name": self.kq_similar[0], "kq": self.kq_similar[1]},
                "k_elec": self.k_elec, "k_tp": self.k_tp, "k_pol": self.k_pol, "k_pol_user": self.k_pol_user,
                "k_s": self.k_s, "recombination": rec, "k_vol": self.k_vol,
                "cavity_length_cm": self.cavity_length_cm, "sdd_cm": self.sdd_cm, "m_q": self.m_q,
                "kq": self.kq, "kq_method": self.kq_method, "kq_table16": self.kq_table,
                "kq_trs398_2000": self.kq_legacy_2000, "dose_change_vs_2000_pct": self.legacy_dose_change_pct,
                "dose_zref_gy_per_mu": self.dose_zref_gy_per_mu,
                "dose_zmax_gy_per_mu": self.dose_zmax_gy_per_mu,
                "deviation_pct": self.deviation_pct,
            },
            "findings": [{"level": f.level, "message": f.message} for f in self.findings],
        }
