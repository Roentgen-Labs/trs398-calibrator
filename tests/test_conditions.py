"""A grid of working conditions, photon and electron, against a second calculation.

Every chamber is combined with beam quality, set-up, FFF, calibration route, voltages and beam type;
polarity, sign of the readings and N_D,w unit rotate through the grid.

The reference functions below were written from the formulas of the code of practice and do not use
the package's calculation code. They read only the tabulated chamber data (kQ fit parameters for
photons, table values for electrons) from the JSON files; every other constant is repeated here.
"""

import itertools
import json
import math
import re
import zlib
from pathlib import Path

import pytest

import trs398
from trs398 import calibration_from_dict, report
from trs398.cli import load_input
from trs398.gui import form_from_inputs, inputs_from_form, to_toml

DATA = Path(trs398.__file__).parent / "data"
PHOTON = json.loads((DATA / "photon_kq_rev1.json").read_text(encoding="utf-8"))["chambers"]
ELECTRON = json.loads((DATA / "electron_kq_rev1.json").read_text(encoding="utf-8"))

# Weinhous and Meli coefficients (Rev.1 Table 10)
QUADRATIC = {
    ("pulsed", 2.0): (2.337, -3.636, 2.299), ("pulsed", 3.0): (1.198, -0.875, 0.677),
    ("pulsed", 4.0): (1.022, -0.363, 0.341), ("pulsed", 5.0): (0.975, -0.188, 0.214),
    ("pulsed-scanned", 2.0): (4.711, -8.242, 4.533), ("pulsed-scanned", 3.0): (2.001, -2.402, 1.404),
    ("pulsed-scanned", 4.0): (1.468, -1.200, 0.734), ("pulsed-scanned", 5.0): (1.279, -0.750, 0.474),
}
VOLTAGES = [(300, 150), (300, 100), (400, 100), (500, 100), (300, 110)]  # the last ratio is not tabulated
BEAMS = ["pulsed", "pulsed-scanned"]
POLARITY = [("+", 1), ("+", -1), ("-", 1), ("-", -1)]  # user polarity, sign shown by the electrometer
UNITS = {"Gy": 1.0, "cGy": 100.0, "mGy": 1000.0}  # certificate value = factor x value in Gy
DISPLAY = list(itertools.product(POLARITY, UNITS))  # 12 combinations, rotated through the grids
T, P, T0, P0, MU, K_ELEC = (21.4, 21.6), (99.8, 99.9), 22.0, 101.3, 200.0, 1.0012
M1, M2, MV2 = (24.810, 24.822, 24.816), (24.790, 24.794), (24.650, 24.654)


def mean(x):
    return sum(x) / len(x)


def reference_reading(volts, beam):
    """Corrected reading per MU without k_vol."""
    ktp = (273.15 + mean(T)) / (273.15 + T0) * P0 / mean(P)
    kpol = (mean(M1) + mean(M2)) / (2 * mean(M1))
    n, q = volts[0] / volts[1], mean(M1) / mean(MV2)
    if (beam, n) in QUADRATIC:
        a0, a1, a2 = QUADRATIC[beam, n]
        ks = a0 + a1 * q + a2 * q**2
    else:
        ks = (n - 1) / (n - q)
    return mean(M1) / MU * K_ELEC * ktp * kpol * ks


def measurement(volts, beam, polarity, sign, unit, ndw):
    """The same measurement as the program gets it."""
    opposite = "readings_minus" if polarity == "+" else "readings_plus"
    return dict(readings=[sign * m for m in M1], monitor_units=MU, temperature_c=list(T), pressure_kpa=list(P),
                t0_c=T0, p0_kpa=P0, k_elec=K_ELEC, v1=volts[0], v2=volts[1], beam_type=beam, user_polarity=polarity,
                readings_v2=[sign * m for m in MV2], ndw=ndw * UNITS[unit], ndw_unit=f"{unit}/nC",
                **{opposite: [-sign * m for m in M2]})


def kq_photon(row, tpr):
    a, b = row["a"], row["b"]
    return (1 + math.exp((a - 0.57) / b)) / (1 + math.exp((a - tpr) / b))


@pytest.mark.parametrize("row", PHOTON, ids=lambda r: r["id"])
def test_photon_grid(row):
    length = 2.31
    readings = {(v, b): reference_reading(v, b) for v in VOLTAGES for b in BEAMS}
    grid = itertools.product((0.56, 0.60, 0.63, 0.67, 0.73, 0.78, 0.82), ("SSD", "SAD"), (False, True), ("Co-60", 0.68),
                             VOLTAGES, BEAMS)
    worst = 0.0
    for (tpr, setup, fff, q0, volts, beam), ((pol, sign), unit) in zip(grid, itertools.cycle(DISPLAY)):
        kq = kq_photon(row, tpr) / (1.0 if q0 == "Co-60" else kq_photon(row, q0))
        sdd = 110.0 if setup == "SSD" else 100.0
        kvol = 1 + (0.0062 * tpr - 0.0036) * (100 / sdd) ** 2 * length**2 if fff else 1.0
        expected = readings[volts, beam] * kvol * 0.0537 * kq
        zmax = {"pdd_zref": 66.5} if setup == "SSD" else {"tmr_zref": 0.78}
        r = calibration_from_dict(dict(
            tpr2010=tpr, chamber=row["id"], setup=setup, fff=fff, calibration_quality=q0,
            cavity_length_cm=length if fff else None, **zmax, **measurement(volts, beam, pol, sign, unit, 0.0537))).calculate()
        worst = max(worst, abs(r.dose_zref_gy_per_mu / expected - 1),
                    abs(r.dose_zmax_gy_per_mu / (expected / (0.665 if setup == "SSD" else 0.78)) - 1))
    assert worst < 1e-9


def lagrange(xs, ys, x):
    """Cubic through the four table points around x: a second way to interpolate."""
    k = min(max(sum(1 for v in xs if v <= x) - 2, 0), len(xs) - 4)
    xs, ys = xs[k:k + 4], ys[k:k + 4]
    return sum(y * math.prod((x - b) / (a - b) for b in xs if b != a) for a, y in zip(xs, ys))


def electron_row(row, key):
    pts = [(x, v) for x, v in zip(ELECTRON["r50_columns"], row[key]) if v is not None]
    return [x for x, _ in pts], [v for _, v in pts]


def kq_electron(row, r50, q0):
    if q0 == "Co-60":
        return lagrange(*electron_row(row, "kq_co60"), r50)
    table = electron_row(row, "kq_qint" if row["kq_qint"] else "kq_co60")
    return lagrange(*table, r50) / lagrange(*table, q0)


@pytest.mark.parametrize("row", ELECTRON["chambers"], ids=lambda r: r["id"])
def test_electron_grid(row):
    readings = {(v, b): reference_reading(v, b) for v in VOLTAGES for b in BEAMS}
    qualities = (3.0, 3.3, 4.1, 5.0, 6.4, 7.5, 8.7, 10.0)
    if row["type"] == "plane-parallel":
        qualities = (1.0, 1.4, 2.0, 2.37, *qualities)
    routes = (["Co-60"] if row["kq_co60"] else []) + [7.5, 8.3, 10.0]
    worst = 0.0
    grid = itertools.product(qualities, (False, True), routes, VOLTAGES, BEAMS)
    for (r50, ion, q0, volts, beam), ((pol, sign), unit) in zip(grid, itertools.cycle(DISPLAY)):
        # R50 = 1.029 R50,ion - 0.06, inverted (9.75 g/cm2 of ionization is R50 = 10)
        quality = {"i50": (r50 + 0.06) / 1.029} if ion else {"r50": r50}
        expected = readings[volts, beam] * 0.0819 * kq_electron(row, r50, q0)
        r = calibration_from_dict(dict(
            chamber=row["id"], calibration_quality=q0, pdd_zref=98.4, **quality,
            **measurement(volts, beam, pol, sign, unit, 0.0819))).calculate()
        assert abs(r.z_ref - (0.6 * r50 - 0.1)) < 1e-9 and r.k_vol == 1.0
        assert abs(r.dose_zmax_gy_per_mu * 0.984 / r.dose_zref_gy_per_mu - 1) < 1e-12
        worst = max(worst, abs(r.dose_zref_gy_per_mu / expected - 1))
    assert worst < 6e-4  # the two interpolations agree to 0.06 % between table points


@pytest.mark.parametrize("row", ELECTRON["chambers"], ids=lambda r: r["id"])
def test_electron_table_points_are_exact(row):
    for key, q0 in (("kq_co60", "Co-60"), ("kq_qint", 7.5)):
        if not row[key]:
            continue
        for r50, value in zip(*electron_row(row, key)):
            r = calibration_from_dict(dict(r50=r50, chamber=row["id"], calibration_quality=q0,
                                           **measurement((300, 100), "pulsed", "+", 1, "Gy", 0.0819))).calculate()
            assert r.kq == pytest.approx(value, abs=1.5e-4 if key == "kq_qint" else 1e-12)


# --- the same numbers through every way in and out ----------------------------------------------------------


def samples():
    common = dict(accelerator="Linac 1", date="2026-12-10")
    for n, (volts, beam, (pol, sign), unit) in enumerate(itertools.product(VOLTAGES[1:3], BEAMS, POLARITY, UNITS)):
        m = measurement(volts, beam, pol, sign, unit, 0.0537)
        row = PHOTON[n % len(PHOTON)]
        yield dict(tpr2010=0.60 + 0.004 * n, chamber=row["id"], setup="SSD", pdd_zref=66.0, fff=bool(n % 2),
                   cavity_length_cm=2.3 if n % 2 else None, calibration_quality="Co-60" if n % 3 else 0.68, **common, **m)
        e = ELECTRON["chambers"][n % len(ELECTRON["chambers"])]
        yield dict(r50=3.0 + 0.14 * n, chamber=e["id"], pdd_zref=97.5,
                   calibration_quality="Co-60" if e["kq_co60"] and n % 3 else 8.1, **common, **m)


@pytest.mark.parametrize("values", list(samples()), ids=lambda v: f"{v['chamber']}-{'e' if 'r50' in v else 'x'}")
def test_files_form_and_reports_agree(values, tmp_path):
    cal = calibration_from_dict(values)
    r = cal.calculate()
    dose = f"{r.dose_zmax_cgy_per_mu:.4f}"

    form, notes = form_from_inputs(cal)
    assert notes == []
    inputs = inputs_from_form(form)
    (tmp_path / "in.toml").write_text(to_toml(inputs), encoding="utf-8")
    (tmp_path / "in.json").write_text(json.dumps(cal.to_dict()), encoding="utf-8")
    for again in (calibration_from_dict(inputs), load_input(tmp_path / "in.toml"), load_input(tmp_path / "in.json")):
        assert type(again) is type(cal)
        assert again.calculate().dose_zmax_gy_per_mu == pytest.approx(r.dose_zmax_gy_per_mu, rel=1e-9)

    for text in (report.to_text(r), report.to_markdown(r), report.to_html(r)):
        assert dose in text
        assert "nan" not in text.lower().split()
    assert json.loads(report.to_json(r))["results"]["dose_zmax_gy_per_mu"] == r.dose_zmax_gy_per_mu
    streams = re.findall(rb"stream\n(.*?)\nendstream", report.to_pdf(r), re.S)
    pdf = b"".join(map(zlib.decompress, streams)).decode("latin-1")
    assert dose in pdf
    for reading in (*M1, *M2, *MV2):  # every meter reading is printed
        assert f"{reading:.3f}" in pdf


# --- what must not produce a dose ------------------------------------------------------------------------------

BASE = {
    "photon": dict(tpr2010=0.67, chamber="PTW 30013", ndw=0.0533, pdd_zref=66.8),
    "electron": dict(r50=5.1, chamber="Roos", ndw=0.0832, pdd_zref=99.6),
}
READ = dict(readings=[12.42, 12.43], readings_minus=[12.41], monitor_units=100, temperature_c=21.0, pressure_kpa=100.5,
            v1=300, v2=100, readings_v2=[12.36])
MISTAKES = [
    (dict(readings=[]), "at least one reading"),
    (dict(readings=[12.42, 0]), "non-zero"),
    (dict(readings=[12.42, -12.43]), "mixes positive and negative"),
    (dict(readings=[12.42, math.nan]), "not a number"),
    (dict(readings="12"), "readings must be a number"),
    (dict(readings=True), "readings must be a number"),
    (dict(readings_v2=[1.236]), "V1 and V2 differ too much"),
    (dict(readings_v2=[123.6]), "V1 and V2 differ too much"),
    (dict(readings_minus=[1.241]), "two polarities differ too much"),
    (dict(v1=100, v2=300), "V1 .* must be greater than V2"),
    (dict(v2=290, readings_v2=[12.30]), "k_s = .* not plausible"),
    (dict(monitor_units=0), "monitor_units must be positive"),
    (dict(monitor_units="100"), "monitor_units must be a number"),
    (dict(ndw=-0.05), "N_D,w must be positive"),
    (dict(ndw=math.inf), "ndw is not a finite number"),
    (dict(ndw_unit="rad/nC"), "ndw_unit must look like"),
    (dict(ndw_unit="Gy/rdg"), "does not match reading_unit"),
    (dict(temperature_c="21"), "temperature_c must be a number"),
    (dict(temperature_c=294.15), "not plausible in degrees C"),
    (dict(t0_c=293.15), "T0 = 293.15 is not plausible"),
    (dict(pressure_kpa=1005.0), "looks like hPa/mbar"),
    (dict(pressure_kpa=760.0), "looks like hPa/mbar"),
    (dict(p0_kpa=1013.25), "P0 = 1013.25 kPa is not plausible"),
    (dict(humidity_pct=500), "between 0 and 100"),
    (dict(k_elec=0), "k_elec must be positive"),
    (dict(kpol_at_calibration=5), "kpol_at_calibration = 5 is not plausible"),
    (dict(kq_override=9.9), "kq_override = 9.9 is not plausible"),
    (dict(k_s_override=0.5), "k_s_override = 0.5 is not plausible"),
    (dict(user_polarity="x"), "user_polarity must be"),
    (dict(beam_type="x"), "beam_type must be"),
    (dict(pdd_zref=0.668), "pdd_zref must be in percent"),
    (dict(field_size_cm=0), "field_size_cm must be positive"),
    (dict(z_ref=-1), "z_ref = -1 g/cm.* not plausible"),
    (dict(expected_cgy_per_mu=-1), "must not be negative"),
    (dict(calibration_quality=None), "calibration_quality must be a number"),
    (dict(calibration_quality="Cs-137"), "calibration_quality must be 'Co-60'"),
    (dict(bogus=1), "unknown input field"),
]
PHOTON_MISTAKES = [
    (dict(tpr2010=6), "TPR20,10 = 6 is not plausible"),
    (dict(tpr2010="0.67"), "tpr2010 must be a number"),
    (dict(fff="no"), "fff must be true or false"),
    (dict(fff=True, cavity_length_cm=23), "give the length in cm"),
    (dict(distance_cm=-100), "distance_cm and sdd_cm must be positive"),
    (dict(setup="SAD"), "SAD set-up uses tmr_zref"),
    (dict(setup="SAD", pdd_zref=None, tmr_zref=78), "must be a fraction"),
    (dict(calibration_quality=7.5), "TPR20,10 7.5 is not plausible"),
]
ELECTRON_MISTAKES = [
    (dict(r50=25), "a depth, not the energy"),
    (dict(r50="5.1"), "r50 must be a number"),
    (dict(r50=None), "give the beam quality as r50"),
    (dict(i50=5.0), "not both"),
    (dict(chamber="NE 2571", r50=2.9), "requires a plane-parallel chamber"),
    (dict(chamber="Advanced Markus"), "no kQ for a 60Co calibration"),
    (dict(calibration_quality=0.68), "looks like a TPR20,10"),
    (dict(calibration_quality=60), "R50 = 60 g/cm2 is not plausible"),
    (dict(ssd_cm=0), "ssd_cm must be positive"),
    (dict(chamber="NE 2571", cavity_radius_mm=0.32), "must be in mm"),
]


@pytest.mark.parametrize("modality,change,message", [
    *((m, c, t) for m in BASE for c, t in MISTAKES),
    *(("photon", c, t) for c, t in PHOTON_MISTAKES), *(("electron", c, t) for c, t in ELECTRON_MISTAKES)])
def test_mistakes_give_an_error_not_a_dose(modality, change, message):
    values = {"modality": modality, **BASE[modality], **READ}
    assert calibration_from_dict(values).calculate().dose_zref_gy_per_mu > 0
    with pytest.raises(ValueError, match=message):
        calibration_from_dict({**values, **change}).calculate()


@pytest.mark.parametrize("modality,change,message", [
    ("photon", dict(tpr2010=0.85), "extrapolated"),
    ("photon", dict(tpr2010=0.55), "extrapolated"),
    ("photon", dict(tpr2010=0.78, fff=True), "FFF beams up to 10 MV"),
    ("photon", dict(field_size_cm=5), "10 cm x 10 cm"),
    ("photon", dict(z_ref=5.0), "Reference depth"),
    ("photon", dict(distance_cm=90.0), "SSD 90 cm"),
    ("photon", dict(chamber="PTW 31016 PinPoint 3D"), "PinPoint"),
    ("electron", dict(r50=12.0), "kQ is extrapolated"),
    ("electron", dict(r50=0.9), "below the tabulated range"),
    ("electron", dict(z_ref=4.0), "Reference depth"),
    ("electron", dict(ssd_cm=110.0), "SSD 110 cm"),
    ("electron", dict(field_size_cm=6.0), "smaller than the 10 cm"),
    ("electron", dict(pdd_zref=60.0), "low for an electron beam"),
    *((m, c, t) for m in BASE for c, t in (
        (dict(readings_minus=None), "k_pol assumed"),
        (dict(readings_v2=None), "k_s assumed"),
        (dict(readings=[12.42, 12.60]), "Spread of repeated readings"),
        (dict(readings_minus=[12.55]), "Polarity effect"),
        (dict(temperature_c=35.0), "unusual for a treatment room"),
        (dict(temperature_c=[20.0, 23.0]), "thermal"),
        (dict(humidity_pct=90), "outside 20-80%"),
        (dict(k_elec=2.0), "k_elec = 2 is unusual"),
        (dict(ndw=53.3), "check the unit of N_D,w"),
        (dict(expected_cgy_per_mu=1.1), "outside the 2% tolerance"),
    )),
])
def test_departures_from_the_code_of_practice_give_a_warning(modality, change, message):
    r = calibration_from_dict({"modality": modality, **BASE[modality], **READ, **change}).calculate()
    assert any(message in w.message for w in r.warnings), [w.message for w in r.warnings]


@pytest.mark.parametrize("modality", BASE)
def test_sign_of_the_readings_does_not_change_the_dose(modality):
    """1.1.0 gave a negative dose when the electrometer showed negative readings."""
    plus = calibration_from_dict({"modality": modality, **BASE[modality], **READ}).calculate()
    negative = {k: [-x for x in READ[k]] for k in ("readings", "readings_v2")}
    minus = calibration_from_dict({"modality": modality, **BASE[modality], **READ, **negative}).calculate()
    assert minus.dose_zref_gy_per_mu == plus.dose_zref_gy_per_mu > 0
    assert minus.m_raw == -plus.m_raw
