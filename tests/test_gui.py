"""Desktop app: form conversion (no display needed) and a smoke test of the Tk window."""

import tomllib
from pathlib import Path

import pytest

from trs398 import PhotonCalibration
from trs398.cli import EXAMPLE_FFF, EXAMPLE_SSD, load_input
from trs398.gui import N_ROWS, form_defaults, form_from_inputs, inputs_from_form, read_input_file, to_toml

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


@pytest.mark.parametrize("name", ["6MV_SSD.toml", "10MV_FFF_SAD.toml", "halcyon_6FFF_SSD.toml"])
def test_form_round_trip_gives_the_same_result(name):
    cal, unit = read_input_file(EXAMPLES / name)
    values, notes = form_from_inputs(cal, unit)
    again = PhotonCalibration.from_dict(inputs_from_form(values)).calculate()
    original = cal.calculate()
    # The two built-in examples have a separate single reading at +V1 for k_pol; the form uses M1 instead.
    separate = name != "halcyon_6FFF_SSD.toml"
    assert any("k_pol are not shown" in n for n in notes) == separate
    rel = 1e-4 if separate else 1e-12
    assert again.dose_zref_gy_per_mu == pytest.approx(original.dose_zref_gy_per_mu, rel=rel)
    assert again.k_tp == pytest.approx(original.k_tp, rel=1e-12)
    assert again.k_pol == pytest.approx(original.k_pol, rel=rel)
    assert again.k_s == pytest.approx(original.k_s, rel=1e-12)


def test_halcyon_form_shows_values_as_on_the_worksheet():
    values, _ = form_from_inputs(*read_input_file(EXAMPLES / "halcyon_6FFF_SSD.toml"))
    assert (values["m2_0"], values["m2_2"]) == ("11.930", "11.929")
    assert values["pressure_unit"] == "mbar" and values["p_0"] == "992.5" and values["p0"] == "1013.2"
    assert values["ndw_dose_unit"] == "cGy" and values["chamber"] == "Sun Nuclear SNC600c Farmer"


def test_form_errors_name_the_field():
    values = form_defaults()
    with pytest.raises(ValueError, match="TPR20,10: please enter a value"):
        inputs_from_form(values)
    values.update(tpr2010="0.67", ndw="5.3", m1_0="abc")
    with pytest.raises(ValueError, match="Reading M1 #1: 'abc' is not a number"):
        inputs_from_form(values)


def test_decimal_comma_is_accepted():
    values, _ = form_from_inputs(load_input(EXAMPLES / "6MV_SSD.toml"))
    values["m1_0"] = values["m1_0"].replace(".", ",")
    assert inputs_from_form(values)["readings"][0] == pytest.approx(12.421)


def test_saved_toml_reloads(tmp_path):
    values, _ = form_from_inputs(*read_input_file(EXAMPLES / "halcyon_6FFF_SSD.toml"))
    path = tmp_path / "in.toml"
    path.write_text(to_toml(inputs_from_form(values)), encoding="utf-8")
    assert tomllib.loads(path.read_text(encoding="utf-8"))["ndw_unit"] == "cGy/nC"
    a = load_input(path).calculate()
    b = load_input(EXAMPLES / "halcyon_6FFF_SSD.toml").calculate()
    assert a.dose_zmax_gy_per_mu == pytest.approx(b.dose_zmax_gy_per_mu, rel=1e-12)


def test_more_readings_than_rows_are_reported():
    cal = load_input(EXAMPLES / "6MV_SSD.toml")
    cal.readings = [12.42] * (N_ROWS + 2)
    _, notes = form_from_inputs(cal)
    assert any("Only the first" in n for n in notes)


@pytest.fixture
def tk_root():
    tk = pytest.importorskip("tkinter")
    try:
        root = tk.Tk()
    except tk.TclError as exc:  # no display
        pytest.skip(f"no display: {exc}")
    root.withdraw()
    yield root
    root.destroy()


def test_window_calculates_and_exports(tk_root, tmp_path):
    from trs398.gui import App

    app = App(tk_root)
    assert app.recalculate() is None and "TPR20,10" in app.error  # empty form
    app.load_toml_text(EXAMPLE_SSD)
    assert app.result is not None
    assert app.card_vars["zmax"].get() == f"{app.result.dose_zmax_cgy_per_mu:.4f}"
    app.load_toml_text(EXAMPLE_FFF)
    assert app.result.k_vol > 1.0
    app.open_path(EXAMPLES / "halcyon_6FFF_SSD.toml")
    assert app.card_vars["zmax"].get() == "1.0065"
    pdf = app.export_pdf(tmp_path / "w.pdf")
    assert pdf.read_bytes().startswith(b"%PDF")
    app.save_inputs(tmp_path / "in.json")
    assert load_input(tmp_path / "in.json").calculate().dose_zmax_cgy_per_mu == pytest.approx(1.0065, abs=1e-4)
    app.vars["m1_0"].set("oops")
    assert app.recalculate() is None and "not a number" in app.error
    app.clear()
    assert app.vars["m1_0"].get() == ""


def test_example_constants_parse():
    for text in (EXAMPLE_SSD, EXAMPLE_FFF):
        PhotonCalibration.from_dict(tomllib.loads(text))
