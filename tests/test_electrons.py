"""Electron beams: Rev.1 data, formulas, cross-calibration, command line, desktop and web app."""

import io
import json
import re
from pathlib import Path

import pytest

from trs398 import ElectronCalibration, PhotonCalibration, calibration_from_dict, cross_calibrate, data, report
from trs398.chambers import ChamberNotFound
from trs398.cli import EXAMPLE_ELECTRON, EXAMPLE_SSD, interactive_electron, load_input, main
from trs398.electrons import (
    electron_chambers,
    electron_uncertainty,
    get_electron_chamber,
    r50_from_i50,
    z_ref_electron,
)

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
ELECTRON_EXAMPLES = {"electron_12MeV_Roos.toml": 0.9993, "electron_6MeV_Roos_crosscal.toml": 0.9956,
                     "electron_18MeV_NE2571.toml": 0.9912}


def run(capsys, *argv):
    code = main(list(argv))
    out = capsys.readouterr()
    return code, out.out, out.err


# --- data ---------------------------------------------------------------------------------------------------


def test_chamber_list():
    chambers = electron_chambers()
    assert len(chambers) == 16
    assert sum(c.in_table20 for c in chambers) == 8
    assert sum(c.table_qint is not None for c in chambers) == 10
    assert all(c.in_table20 or c.table_qint for c in chambers)


def test_tables_decrease_with_energy():
    """kQ falls steadily with R50 for every chamber: catches a mistyped digit."""
    for c in electron_chambers():
        for row in (c.table_co60, c.table_qint):
            values = [v for v in row or () if v is not None]
            assert values == sorted(values, reverse=True), c.name


def test_table_rows_follow_the_rev1_functional_form():
    """Each row lies on a + b exp(-R50/c) or a + b R50^-c: a second check on the transcription."""
    for c in electron_chambers():
        for row, fit, limit in ((c.table_co60, c.fit_co60, 3e-4), (c.table_qint, c.fit_qint, 3e-4)):
            if row is None:
                continue
            a, b, k = fit
            for x, v in zip(c.r50_columns, row):
                if v is not None:
                    shape = x ** -k if c.cylindrical else 2.718281828459045 ** (-x / k)
                    assert a + b * shape == pytest.approx(v, abs=limit), (c.name, x)


def test_published_fits_reproduce_table_20():
    """Table 47 parameters, transcribed separately, give the Table 20 values between and at the table points."""
    checked = [c for c in electron_chambers() if c.fit_co60_published]
    assert len(checked) == 5
    for c in checked:
        for n in range(int(c.r50_min * 20), 201):
            assert c.kq_published_fit(n / 20) == pytest.approx(c.kq_co60(n / 20), abs=6e-4), (c.name, n / 20)


def test_tables_20_and_21_agree():
    """kQ,Qint is kQ normalised at R50 = 7.5 g/cm2, so the two tables must be consistent."""
    for name in ("Roos", "NACP-02"):
        c = get_electron_chamber(name)
        for x, v in zip(c.r50_columns, c.table_qint):
            assert c.kq_co60(x) / c.kq_co60(7.5) == pytest.approx(v, abs=2e-4)


def test_qint_is_one_at_the_intermediate_quality():
    for c in electron_chambers():
        assert c.kq_qint(7.5) == pytest.approx(1.0, abs=2e-4), c.name


def test_uncertainty():
    assert electron_uncertainty("cylindrical", "co60")["combined_total"] == 1.1
    assert electron_uncertainty("plane-parallel", "co60")["combined_total"] == 1.2
    assert electron_uncertainty("plane-parallel", "electron")["combined_total"] == 0.9
    for step, total in zip(data.uncertainty_electron()["co60"]["steps"], ((0.6, 0.6), (0.9, 1.0))):
        for col in (0, 1):
            assert sum(c[1 + col] ** 2 for c in step["components"]) ** 0.5 == pytest.approx(total[col], abs=0.06)


# --- formulas ------------------------------------------------------------------------------------------------


def test_r50_and_reference_depth():
    assert r50_from_i50(5.0) == pytest.approx(1.029 * 5.0 - 0.06)
    assert r50_from_i50(10.0) == pytest.approx(10.23)
    assert r50_from_i50(12.0) == pytest.approx(1.059 * 12.0 - 0.37)
    assert z_ref_electron(7.5) == pytest.approx(4.4)


def test_chamber_lookup():
    assert get_electron_chamber("roos").name == "PTW 34001 Roos"
    assert get_electron_chamber("34045").name == "PTW 34045 Advanced Markus"
    with pytest.raises(ChamberNotFound, match="no electron-beam data in TRS-398 Rev.1"):
        get_electron_chamber("SNC600c")
    with pytest.raises(ChamberNotFound, match="No chamber called 'nonsense'"):
        get_electron_chamber("nonsense")


def test_cylindrical_chamber_axis_is_shifted():
    values = dict(r50=7.6, ndw=0.04527, readings=23.0, monitor_units=100, temperature_c=20, pressure_kpa=101.325)
    r = ElectronCalibration(chamber="NE 2571", **values).calculate()
    assert r.z_ref == pytest.approx(4.46)
    assert r.z_chamber == pytest.approx(4.46 + 0.16)  # 0.5 r_cyl = 1.6 mm
    r = ElectronCalibration(chamber="Roos", **values).calculate()
    assert r.z_chamber == r.z_ref


def test_cross_calibration_gives_the_dose_of_the_reference_chamber():
    """Calibrating with the transferred N_D,w in the same beam returns the reference chamber's dose."""
    c = cross_calibrate("NE 2571", "Advanced Markus", 7.6, 0.2341, 0.0125, 0.04527)
    ref = get_electron_chamber("NE 2571")
    assert c.dose_gy_per_mu == pytest.approx(0.2341 * 0.04527 * ref.kq_co60(7.6))
    common = dict(monitor_units=1, temperature_c=20, pressure_kpa=101.325, k_pol_override=1.0, k_s_override=1.0)
    same = ElectronCalibration(chamber="Advanced Markus", r50=7.6, calibration_quality=7.6, ndw=c.ndw_field_gy,
                               readings=0.0125, **common).calculate()
    assert same.kq == pytest.approx(1.0)
    assert same.dose_zref_gy_per_mu == pytest.approx(c.dose_gy_per_mu)
    low = ElectronCalibration(chamber="Advanced Markus", r50=2.4, calibration_quality=7.6, ndw=c.ndw_field_gy,
                              readings=0.0125, **common).calculate()
    field = get_electron_chamber("Advanced Markus")
    assert low.kq == pytest.approx(field.kq_qint(2.4) / field.kq_qint(7.6))


def test_the_two_routes_agree_for_the_same_chamber():
    """60Co kQ directly, or through a cross-calibration against itself, must give the same dose."""
    for name in ("Roos", "NACP-02", "NE 2571", "PTW 30013"):
        c = get_electron_chamber(name)
        x = cross_calibrate(c, c, 8.0, 1.0, 1.0, 0.08)
        for r50 in (3.2, 5.0, 9.1):
            assert x.ndw_field_gy * c.kq_q0(r50, 8.0) == pytest.approx(0.08 * c.kq_co60(r50), rel=3e-4)


def test_cross_calibration_warns_and_rejects():
    assert "highest-energy" in cross_calibrate("NE 2571", "Roos", 5.0, 1, 1, 0.05).findings[0].message
    with pytest.raises(ValueError, match="not in TRS-398 Rev.1 Table 20"):
        cross_calibrate("Advanced Markus", "Roos", 8.0, 1, 1, 0.05)
    with pytest.raises(ValueError, match="positive"):
        cross_calibrate("NE 2571", "Roos", 8.0, 0, 1, 0.05)


# --- files, reports and command line -----------------------------------------------------------------------------


def test_beam_type_is_recognised():
    measured = dict(chamber="NE 2571", ndw=0.045, readings=20, monitor_units=100, temperature_c=20, pressure_kpa=101)
    assert isinstance(calibration_from_dict({"beam": {"r50": 5.0}, **measured}), ElectronCalibration)
    assert isinstance(calibration_from_dict({"i50": 5.0, **measured}), ElectronCalibration)
    assert isinstance(calibration_from_dict({"tpr2010": 0.67, **measured}), PhotonCalibration)
    assert isinstance(calibration_from_dict({"beam": {"modality": "photon"}, "tpr2010": 0.67, **measured}), PhotonCalibration)
    with pytest.raises(ValueError, match="modality must be"):
        calibration_from_dict({"modality": "proton", **measured})
    with pytest.raises(ValueError, match="unknown input field.*tpr2010"):
        calibration_from_dict({"modality": "electron", "tpr2010": 0.67, "r50": 5.0, **measured})


@pytest.mark.parametrize("name,dose", ELECTRON_EXAMPLES.items())
def test_examples(name, dose, tmp_path, capsys):
    pdf, html = tmp_path / "w.pdf", tmp_path / "w.html"
    code, out, _ = run(capsys, "calibrate", "-i", str(EXAMPLES / name), "--strict", "--pdf", str(pdf), "--html", str(html))
    assert code == 0  # --strict: no warnings
    assert f"{dose:.4f}" in out and "electron" in out.lower()
    assert pdf.read_bytes().startswith(b"%PDF")
    assert "R<sub>50" in html.read_text(encoding="utf-8") or "R50" in html.read_text(encoding="utf-8")
    assert "k_vol" not in out


def test_example_constant_matches_the_file(capsys):
    assert (EXAMPLES / "electron_12MeV_Roos.toml").read_text(encoding="utf-8") == EXAMPLE_ELECTRON
    assert run(capsys, "example", "--electron")[1] == EXAMPLE_ELECTRON


def test_json_result_names_the_beam_type():
    r = load_input(EXAMPLES / "electron_6MeV_Roos_crosscal.toml").calculate()
    payload = json.loads(report.to_json(r))
    assert payload["modality"] == "electron"
    assert payload["results"]["kq_qint_calibration"] == pytest.approx(get_electron_chamber("Roos").kq_qint(7.6))
    assert calibration_from_dict(payload["inputs"]).calculate().dose_zref_gy_per_mu == r.dose_zref_gy_per_mu


def test_converted_pressures_are_printed_without_rounding_noise():
    """100.73 kPa is 1007.3 hPa, not 1007.3000000000001."""
    for decimals_of in ([100.75 * 10, 100.73 * 10], [1007.5, 1007.3]):
        assert report.decimals(decimals_of) == 1


def test_lookup_commands(capsys):
    code, out, _ = run(capsys, "ekq", "Roos", "2.5", "--calibration-r50", "7.5")
    table = get_electron_chamber("Roos")
    assert code == 0 and f"{table.table_co60[3]:.4f}" in out and f"{table.table_qint[3]:.4f}" in out
    assert "requires a plane-parallel chamber" in run(capsys, "ekq", "NE2571", "2.5")[2]
    assert "R50 = 5.085" in run(capsys, "r50", "5")[1]
    code, out, _ = run(capsys, "echambers")
    assert code == 0 and all(c.name in out for c in electron_chambers())
    code, out, _ = run(capsys, "cross-cal", "--reference", "NE2571", "--ndw-ref", "0.04527", "--field", "Roos", "--r50", "7.6",
                       "--m-ref", "23.41", "--m-field", "12.63")
    assert code == 0 and "0.07621" in out


def test_electron_wizard():
    answers = iter([
        "Linac", "6 MeV", "n", "2.36", "", "",  # R50 from the ionization curve
        "NE2571", "Roos", "", "", "0.0762", "n", "7.6", "", "", "", "",  # cylindrical chamber refused at this energy
        "12.40 12.41", "", "21.5", "hPa", "1005", "", "12.42", "", "", "12.33", "",
        "99.5", "",
    ])
    out = io.StringIO()
    cal = interactive_electron(lambda prompt: next(answers), out)
    assert "requires a plane-parallel chamber" in out.getvalue()
    assert next(answers, None) is None
    assert (cal.i50, cal.calibration_quality, cal.v1, cal.v2) == (2.36, 7.6, 200, 50)
    assert cal.pressure_kpa == pytest.approx(100.5)
    r = cal.calculate()
    assert r.warnings == [] or all("tolerance" in w.message for w in r.warnings)
    assert r.kq == pytest.approx(1.0530, abs=1e-4)


# --- desktop app ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", ELECTRON_EXAMPLES)
def test_form_round_trip(name):
    from trs398.gui import form_from_inputs, inputs_from_form, read_input_file

    cal, unit = read_input_file(EXAMPLES / name)
    values, _ = form_from_inputs(cal, unit)
    assert values["modality"] == "electron"
    again = calibration_from_dict(inputs_from_form(values)).calculate()
    assert again.dose_zref_gy_per_mu == pytest.approx(cal.calculate().dose_zref_gy_per_mu, rel=1e-4)


def test_window_switches_between_beams(tmp_path):
    tk = pytest.importorskip("tkinter")
    from trs398.gui import App

    try:
        root = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"no display: {exc}")
    root.withdraw()
    try:
        app = App(root)
        app.load_toml_text(EXAMPLE_SSD)
        photon = app.result.dose_zmax_gy_per_mu
        app.vars["accelerator"].set("Linac 7")
        app.vars["modality"].set("electron")
        app.switch_modality()
        assert app.result is None and "R50" in app.error
        assert app.vars["accelerator"].get() == "Linac 7"  # copied into the empty form
        assert app.vars["m1_0"].get() == app.vars["t_0"].get() == app.vars["p_0"].get() == ""  # measurements are not
        assert not app.rows["tpr2010"][1].grid_info() and app.rows["r50"][1].grid_info()
        app.load_toml_text(EXAMPLE_ELECTRON)
        assert app.card_vars["zmax"].get() == "0.9993" and "electron" in root.title()
        assert app.export_pdf(tmp_path / "e.pdf").read_bytes().startswith(b"%PDF")
        app.save_inputs(tmp_path / "e.toml")
        assert load_input(tmp_path / "e.toml").calculate().dose_zmax_cgy_per_mu == pytest.approx(0.9993, abs=1e-4)
        app.vars["modality"].set("photon")
        app.switch_modality()
        assert app.result.dose_zmax_gy_per_mu == pytest.approx(photon)
        app.clear()
        assert app.mode == "photon"
    finally:
        root.destroy()


# --- web app -----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(p.name for p in EXAMPLES.glob("*.toml")))
def test_web_app_gives_the_same_result(name):
    testing = pytest.importorskip("streamlit.testing.v1")
    import trs398

    cal = load_input(EXAMPLES / name)
    mode = "electron" if isinstance(cal, ElectronCalibration) else "photon"
    at = testing.AppTest.from_file(str(Path(trs398.__file__).with_name("app.py")), default_timeout=90).run()
    at.session_state.srcs[mode] = cal.to_dict()
    at.session_state.load_id = 1
    at.session_state.mode = mode
    at.run()
    assert not at.exception and not at.error
    r = cal.calculate()
    assert at.metric[1].value == f"{r.dose_zmax_cgy_per_mu:.4f}"
    assert re.fullmatch(r"[+-]\d+\.\d\d%", at.metric[2].value)
