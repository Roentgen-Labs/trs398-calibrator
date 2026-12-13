"""The photon output lab: its data come from the library, it opens everywhere, and its export loads in the calculator."""

import json
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

from trs398 import cli, data, get_chamber, lab
from trs398.cli import load_input

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")


def _data_block(page: str) -> dict:
    block = re.search(r'<script id="trs398-data">window\.TRS398 = (.*?);</script>', page, re.S)
    assert block, "data block not filled in"
    return json.loads(block.group(1))


def _main_script(page: str) -> str:
    return re.findall(r"<script>(.*?)</script>", page, re.S)[-1]


def test_lab_takes_its_data_from_the_library():
    page = lab.lab_html()
    assert lab.PLACEHOLDER not in page
    block = _data_block(page)
    assert block == lab.lab_data() and block["version"] == lab.__version__
    for key, chamber_id in lab.LAB_CHAMBERS.items():
        c, d = get_chamber(chamber_id), block["chambers"][key]
        assert (d["a"], d["b"], d["length_mm"], d["reference_class"]) == (c.a, c.b, round(c.cavity_length_cm * 10, 3),
                                                                           c.reference_class)
    pulsed = data.recombination()["pulsed"]
    assert block["table10"] == sorted([float(k), *v] for k, v in pulsed.items())


def test_values_written_in_the_page_agree_with_the_library():
    """Opened on its own, without trs398, the page falls back to the values in its script: they must be the same."""
    script = _main_script(lab.LAB_FILE.read_text(encoding="utf-8"))
    for key, chamber_id in lab.LAB_CHAMBERS.items():
        c = get_chamber(chamber_id)
        entry = re.search(rf'"{key}":\{{name:"[^"]*",vol:[\d.]+,Lmm:([\d.]+),.*?a:([-\d.]+),b:([-\d.]+),', script)
        assert entry, key
        assert (float(entry.group(1)), float(entry.group(2)), float(entry.group(3))) == pytest.approx(
            (c.cavity_length_cm * 10, c.a, c.b)), key
        assert ("refClass:false" in script.split(f'"{key}":', 1)[1].split("\n", 1)[0]) == (not c.reference_class), key
    rows = re.search(r"const TABLE10=(\[\[.*?\]\]);", script).group(1)
    assert json.loads(rows) == lab.lab_data()["table10"]


def test_save_and_open(tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(lab.webbrowser, "open", opened.append)
    monkeypatch.setattr(lab.tempfile, "gettempdir", lambda: str(tmp_path))
    path = lab.open_lab()
    assert path == tmp_path / "trs398_output_lab.html" and opened == [path.resolve().as_uri()]
    assert _data_block(path.read_text(encoding="utf-8"))["version"] == lab.__version__
    assert cli.main(["lab", "--save", str(tmp_path / "lab.html")]) == 0
    assert (tmp_path / "lab.html").read_text(encoding="utf-8") == lab.lab_html()
    assert cli.main(["lab"]) == 0 and len(opened) == 2


def test_desktop_app_opens_the_lab(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"no display: {exc}")
    root.withdraw()
    try:
        from trs398.gui import App

        opened = []
        monkeypatch.setenv("TRS398_HOME", str(tmp_path / "home"))
        monkeypatch.setattr(lab.webbrowser, "open", opened.append)
        monkeypatch.setattr(lab.tempfile, "gettempdir", lambda: str(tmp_path))
        app = App(root)
        assert app.open_lab() == tmp_path / "trs398_output_lab.html" and len(opened) == 1
        assert "Output lab opened" in app.status.get()
    finally:
        root.destroy()


# -- the page's own JavaScript, run with Node ---------------------------------------------------
@needs_node
def test_page_script_is_valid_javascript(tmp_path):
    page = lab.lab_html()
    for n, script in enumerate(re.findall(r"<script[^>]*>(.*?)</script>", page, re.S)):
        path = tmp_path / f"s{n}.js"
        path.write_text(script, encoding="utf-8")
        result = subprocess.run([NODE, "--check", str(path)], capture_output=True, text=True)
        assert result.returncode == 0, result.stderr


def _lab_toml(tmp_path: Path, inputs: dict) -> str:
    """Run the page's labToml() with ``inputs`` (sets given as lists, dates as ISO text)."""
    script = _main_script(lab.LAB_FILE.read_text(encoding="utf-8"))
    export = re.search(r"// <export>.*?// </export>", script, re.S).group(0)
    driver = export + """
const x = JSON.parse(require("fs").readFileSync(process.argv[2], "utf8"));
for (const k in x.ws.sel) x.ws.sel[k] = new Set(x.ws.sel[k]);
x.when = new Date(x.when);
process.stdout.write(labToml(x));
"""
    (tmp_path / "export.js").write_text(driver, encoding="utf-8")
    (tmp_path / "in.json").write_text(json.dumps(inputs), encoding="utf-8")
    result = subprocess.run([NODE, str(tmp_path / "export.js"), str(tmp_path / "in.json")],
                            capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, result.stderr
    return result.stdout


def _row(n, value, hv, mu=100.0):
    return {"n": n, "value": value, "hv": hv, "mu": mu, "energy": "6X"}


BEAM_6X = {"label": "6 MV", "fff": False}
BEAM_6FFF = {"label": "6 MV FFF", "fff": True}
FARMER = {"name": "PTW 30013 Farmer", "serial": "011482", "ND": 0.05382, "Lmm": 23.0}


def _ws(**changes):
    ws = {"user": "Trainee", "acc": "Linac, vault 2", "energy": "6X", "dr": "600", "Q": "0.668", "setup": "SSD",
          "refDist": "100", "zref": "10", "V1": "300", "V2": "100", "userPol": "+", "T": "21.85", "P": "100.92",
          "RH": "52", "fff": False, "SDD": "110", "zmax": "1.5", "pdd": "66.86", "tmr": "",
          "sel": {"M1": [1, 2, 3], "Mp": [1, 2, 3], "Mm": [4, 5], "M2": [6, 7], "T10": [], "T20": []}}
    ws.update(changes)
    return ws


LOG = [_row(1, 12.432, 300), _row(2, 12.436, 300), _row(3, 12.434, 300), _row(4, -12.447, -300),
       _row(5, -12.449, -300), _row(6, 12.381, 100), _row(7, 12.383, 100), _row(8, 0.002, 300, mu=0)]


@needs_node
def test_exported_inputs_load_in_the_calculator(tmp_path):
    text = _lab_toml(tmp_path, {"ws": _ws(), "log": LOG, "beam": BEAM_6X, "chamber": FARMER, "kelec": 1.0006,
                                "when": "2026-12-13T09:30:00Z", "expected": 1.0})
    t = tomllib.loads(text)
    assert t["readings"]["readings"] == [12.432, 12.436, 12.434] and t["readings"]["monitor_units"] == 100
    assert t["polarity"] == {"readings_plus": [12.432, 12.436, 12.434], "readings_minus": [-12.447, -12.449]}
    assert t["recombination"] == {"v1": 300, "v2": 100, "readings_v2": [12.381, 12.383], "beam_type": "pulsed"}
    assert t["unit"]["fff"] is False and "cavity_length_cm" not in t["chamber"]
    assert t["dose_max"] == {"pdd_zref": 66.86, "z_max": 1.5, "expected_cgy_per_mu": 1.0, "tolerance_pct": 2.0}
    path = tmp_path / "lab.toml"
    path.write_text(text, encoding="utf-8")
    r = load_input(path).calculate()
    assert r.chamber.id == "ptw_30013" and r.k_elec == 1.0006 and r.inputs.date == "2026-12-13"
    # the worksheet steps of the lab, done by hand
    m1 = (12.432 + 12.436 + 12.434) / 3 / 100
    k_tp = (273.15 + 21.85) / 293.15 * 101.325 / 100.92
    k_pol = ((12.432 + 12.436 + 12.434) / 3 + (12.447 + 12.449) / 2) / (2 * m1 * 100)
    ratio = m1 * 100 / ((12.381 + 12.383) / 2)
    k_s = 1.198 - 0.875 * ratio + 0.677 * ratio ** 2
    expected = m1 * k_tp * 1.0006 * k_pol * k_s * 0.05382 * r.kq * 100 / 66.86 * 100
    assert r.dose_zmax_cgy_per_mu == pytest.approx(expected, rel=1e-9)


@needs_node
def test_export_scales_mixed_mu_and_handles_fff_and_sad(tmp_path):
    log = [_row(1, 12.4, 300), _row(2, 6.21, 300, mu=50.0), _row(3, -12.45, -300)]
    ws = _ws(energy="6FFF", setup="SAD", tmr="0.7600", pdd="", fff=False, userPol="-",
             sel={"M1": [3], "Mp": [1, 2], "Mm": [3], "M2": [], "T10": [], "T20": []})
    text = _lab_toml(tmp_path, {"ws": ws, "log": log, "beam": BEAM_6FFF, "chamber": FARMER, "kelec": 1.0006,
                                "when": "2026-12-13T09:30:00Z", "expected": 1.07})
    t = tomllib.loads(text)
    assert "scaled to 100 MU" in text and "did not apply k_vol" in text
    assert t["polarity"]["readings_plus"] == [12.4, 12.42] and t["chamber"]["user_polarity"] == "-"
    assert t["unit"]["fff"] is True and t["chamber"]["cavity_length_cm"] == 2.3 and t["chamber"]["sdd_cm"] == 110
    assert "recombination" not in t and t["dose_max"]["tmr_zref"] == 0.76 and "pdd_zref" not in t["dose_max"]
    path = tmp_path / "fff.toml"
    path.write_text(text, encoding="utf-8")
    r = load_input(path).calculate()
    assert r.k_vol > 1.0 and r.dose_zmax_cgy_per_mu > 0


@needs_node
def test_names_with_quotes_survive_the_export(tmp_path):
    ws = _ws(acc='Linac "B", vault\\2', user="O'Neil")
    t = tomllib.loads(_lab_toml(tmp_path, {"ws": ws, "log": LOG, "beam": BEAM_6X, "chamber": FARMER, "kelec": 1.0,
                                           "when": "2026-12-13T09:30:00Z", "expected": 1.0}))
    assert t["unit"]["accelerator"] == 'Linac "B", vault\\2' and t["unit"]["user"] == "O'Neil"
