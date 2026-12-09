import io
import json
from pathlib import Path

import pytest

from trs398 import PhotonCalibration, clinical, report
from trs398.cli import EXAMPLE_FFF, EXAMPLE_SSD, interactive, load_input, main

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def run(capsys, *argv):
    code = main(list(argv))
    out = capsys.readouterr()
    return code, out.out, out.err


def test_examples_are_in_sync_with_cli():
    assert (EXAMPLES / "6MV_SSD.toml").read_text(encoding="utf-8") == EXAMPLE_SSD
    assert (EXAMPLES / "10MV_FFF_SAD.toml").read_text(encoding="utf-8") == EXAMPLE_FFF


@pytest.mark.parametrize("name", ["6MV_SSD.toml", "10MV_FFF_SAD.toml"])
def test_examples_calibrate_to_one_cgy_per_mu(name):
    r = load_input(EXAMPLES / name).calculate()
    assert r.dose_zmax_cgy_per_mu == pytest.approx(1.0, abs=0.002)
    assert r.warnings == []


def test_calibrate_writes_reports(tmp_path, capsys):
    html, js, md = tmp_path / "r.html", tmp_path / "r.json", tmp_path / "r.md"
    code, out, _ = run(capsys, "calibrate", "-i", str(EXAMPLES / "6MV_SSD.toml"), "--html", str(html),
                       "--json", str(js), "--markdown", str(md), "--strict")
    assert code == 0
    assert "D_w,Q(z_ref)" in out
    payload = json.loads(js.read_text(encoding="utf-8"))
    assert payload["results"]["dose_zmax_gy_per_mu"] == pytest.approx(0.0100, abs=2e-5)
    assert "<html" in html.read_text(encoding="utf-8")
    assert md.read_text(encoding="utf-8").startswith("# Absorbed dose")


def test_calibrate_from_json_input(tmp_path, capsys):
    path = tmp_path / "in.json"
    path.write_text(json.dumps(load_input(EXAMPLES / "6MV_SSD.toml").to_dict()), encoding="utf-8")
    code, out, _ = run(capsys, "calibrate", "-i", str(path), "-q")
    assert code == 0 and out == ""


def test_strict_mode_fails_on_warnings(tmp_path, capsys):
    path = tmp_path / "in.toml"
    path.write_text(EXAMPLE_SSD.replace("pdd_zref = 66.8", "pdd_zref = 60.0"), encoding="utf-8")
    code, _, _ = run(capsys, "calibrate", "-i", str(path), "--strict", "-q")
    assert code == 2


def test_errors_are_reported_cleanly(tmp_path, capsys):
    code, _, err = run(capsys, "kq", "fc65", "0.7")
    assert code == 1 and "several chambers" in err
    code, _, err = run(capsys, "calibrate", "-i", str(tmp_path / "missing.toml"))
    assert code == 1 and "error" in err


@pytest.mark.parametrize(
    "argv,expected",
    [
        (["kq", "30013", "0.668"], "Rev.1 Eq. (34) fit : 0.9895"),
        (["kq", "NE2571", "0.70", "--calibration-tpr", "0.68"], "kQ,Q0 with Q0 = photon beam"),
        (["ktp", "20", "1013.25", "--unit", "hpa"], "k_TP = 1.0000"),
        (["kpol", "20.00", "-20.04"], "k_pol = 1.0010"),
        (["ks", "--v1", "300", "--v2", "100", "--m1", "20.16", "--m2", "20.0"], "Table 10 quadratic"),
        (["kvol", "0.72", "2.5"], "1.0054"),
        (["tpr", "--pdd10", "66.8"], "TPR20,10 = 0.667"),
        (["eqsq", "10", "20"], "13.33 cm"),
        (["pdd-ssd", "66.8", "100", "110", "10", "1.5"], "Mayneord F"),
        (["chambers"], "PTW 31021 Semiflex 3D"),
        (["chambers", "ptw 300"], "PTW 30013 Farmer"),
        (["example"], "[recombination]"),
    ],
)
def test_subcommands(capsys, argv, expected):
    code, out, _ = run(capsys, *argv)
    assert code == 0
    assert expected in out


def test_interactive_wizard():
    answers = iter([
        "Linac 3", "6 MV", "n",            # accelerator, energy, not FFF
        "y", "0.668", "SSD", "",           # TPR known, value, setup, SSD default 100
        "fc65",                             # ambiguous chamber -> choose from list
        "1",
        "nC", "", "0.0481", "y", "", "", "", "+",  # unit, N_D,w unit (Gy), N_D,w, 60Co, T0, P0, k_elec, polarity
        "16.20 16.21", "100", "21.5", "kPa", "100.9", "",
        "16.215",                           # opposite polarity
        "300", "100", "16.08", "pulsed",
        "67.0", "",                         # PDD, expected default
    ])
    cal = interactive(inp=lambda _prompt: next(answers), out=io.StringIO())
    assert cal.chamber.name == "IBA FC65-G Farmer"
    r = cal.calculate()
    assert r.k_s > 1.0 and r.dose_zmax_cgy_per_mu is not None


def test_report_formats_contain_key_numbers():
    r = load_input(EXAMPLES / "10MV_FFF_SAD.toml").calculate()
    html = report.to_html(r)
    assert f"{r.dose_zref_cgy_per_mu:.4f}" in html and "k_vol (FFF)" in html and "Table 17" in html
    assert "TMR(z_ref)" in report.to_text(r)
    assert "| k_TP |" in report.to_markdown(r)
    assert json.loads(report.to_json(r))["results"]["k_vol"] > 1.0


def test_html_escapes_user_text():
    cal = PhotonCalibration.from_dict({**load_input(EXAMPLES / "6MV_SSD.toml").to_dict(), "accelerator": "<script>x</script>"})
    assert "<script>x" not in report.to_html(cal.calculate())


def test_clinical_helpers():
    assert clinical.equivalent_square(10, 20) == pytest.approx(13.333, abs=1e-3)
    assert clinical.mayneord_f(100, 100, 10, 1.5) == 1.0
    f = clinical.mayneord_f(100, 110, 10, 1.5)
    assert f == pytest.approx((111.5 / 101.5) ** 2 * (110 / 120) ** 2)
    assert clinical.pdd_at_new_ssd(66.8, 100, 110, 10, 1.5) == pytest.approx(66.8 * f)
    assert clinical.inverse_square(100, 110) == pytest.approx((100 / 110) ** 2)
