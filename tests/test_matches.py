"""Chambers that Rev.1 does not list: the matches, whose kQ is used, and what the worksheet says about it."""

import io
import json
import math
import re
from pathlib import Path

import pytest

from trs398 import (
    ChamberNotFound,
    ElectronCalibration,
    PhotonCalibration,
    all_chambers,
    cross_calibrate,
    data,
    electron_chambers,
    get_chamber,
    get_electron_chamber,
    report,
    rev1_chambers,
    rev1_electron_chambers,
)
from trs398.chambers import library_order
from trs398.cli import EXAMPLE_SSD, interactive, main
from trs398.matches import GRADE_LIMIT_PCT

EVIDENCE = json.loads((Path(__file__).parent / "data" / "match_evidence.json").read_text(encoding="utf-8"))
MATCHES = data.chamber_matches()
MEASURED = dict(ndw=0.0533, readings=[18.7, 18.71], monitor_units=100, temperature_c=21.0, pressure_kpa=100.9,
                readings_minus=18.72, v1=300, v2=100, readings_v2=18.6)
PHOTON = {**MEASURED, "tpr2010": 0.668, "pdd_zref": 66.9}
ELECTRON = {**MEASURED, "r50": 5.1, "pdd_zref": 99.6}


def quoted():
    """Every match in the data file as (chamber id, beam, match)."""
    for row in MATCHES["chambers"]:
        for beam in ("photon", "electron"):
            if row[beam] is not None:
                yield row["id"], beam, row[beam]
    for key, row in MATCHES["electron_matches"].items():
        yield key, "electron", row


def published_difference(kind, one, two):
    """Largest difference (percent) between the kQ of two chambers in the same publication."""
    a, b = EVIDENCE[kind]["rows"][one], EVIDENCE[kind]["rows"][two]
    if kind in ("T14", "T18"):
        lo, hi = (0.62, 0.80) if kind == "T14" else (4.0, 10.0)
        pairs = [(x, y) for q, x, y in zip(EVIDENCE[kind]["columns"], a, b) if lo <= q <= hi]
    elif kind == "MR10":
        pairs = [tuple(sum(c * q**n for n, c in enumerate(p)) for p in (a, b)) for q in (0.623 + i / 1000 for i in range(183))]
    elif kind == "MR14":
        pairs = [tuple(k * (p + q * r**-c) for k, p, q, c in (a, b)) for r in (3 + i / 10 for i in range(71))]
    elif kind == "PP14":
        pairs = [tuple(p + q * math.exp(-r / c) for p, q, c in (a, b)) for r in (1 + i / 10 for i in range(91))]
    else:
        pairs = [(a, b)]
    return max(abs(x / y - 1) for x, y in pairs) * 100


# --- the data ------------------------------------------------------------------------------------------------


def test_library_size():
    real = {c.id for c in (*all_chambers(), *electron_chambers()) if not c.id.startswith("other_")}
    assert len(rev1_chambers()) == 23 and len(rev1_electron_chambers()) == 16
    assert len(real) == 122
    # every cylindrical chamber can be selected for both beam types
    assert {c.id for c in all_chambers()} == {c.id for c in electron_chambers() if c.cylindrical}


def test_quoted_differences_follow_from_the_published_data():
    checked = 0
    for key, beam, m in quoted():
        if m["to"] is None:
            assert len(m["reason"]) > 30, key
            continue
        assert m["grade"] in GRADE_LIMIT_PCT and m["basis"], key
        if "evidence" in m:
            checked += 1
            assert m["difference_pct"] == pytest.approx(published_difference(*m["evidence"]), abs=0.006), (key, beam)
            assert m["difference_pct"] <= GRADE_LIMIT_PCT[m["grade"]] + 1e-9, (key, beam)
            assert m["difference_source"].startswith(EVIDENCE["sources"][m["evidence"][0]]), key
        else:
            assert m["difference_pct"] is None and not m["difference_source"], key
    assert checked > 70


def test_matches_point_to_chambers_with_their_own_rev1_values():
    photon, electron = {c.id for c in rev1_chambers()}, {c.id for c in rev1_electron_chambers()}
    for key, beam, m in quoted():
        assert m["to"] is None or m["to"] in (photon if beam == "photon" else electron), key
        assert m["to"] != key


@pytest.mark.parametrize("library,get", [(all_chambers, get_chamber), (electron_chambers, get_electron_chamber)])
def test_every_name_and_alias_finds_its_own_chamber(library, get):
    for c in library():
        for text in (c.id, c.name, c.model, *c.aliases):
            assert get(text) is c, text


def test_matching_rule_holds_among_the_rev1_chambers():
    """Same wall and electrode, nearest cavity radius: Rev.1's own photon kQ then agree within 0.5%.

    Wall, aluminium electrode, cavity radius (mm) of the reference-class chambers that have a same-wall partner.
    """
    spec = {"capintec_pr06c": ("C-552", 0, 3.2), "exradin_a1sl": ("C-552", 0, 2.0), "exradin_a12": ("C-552", 0, 3.05),
            "exradin_a12s": ("C-552", 0, 3.05), "exradin_a18": ("C-552", 0, 2.45), "exradin_a19": ("C-552", 0, 3.05),
            "exradin_a26": ("C-552", 0, 1.65), "iba_cc13": ("C-552", 0, 3.0), "iba_cc25": ("C-552", 0, 3.0),
            "iba_fc23c": ("C-552", 0, 3.1), "iba_fc65g": ("graphite", 1, 3.1), "ne_2561": ("graphite", 1, 3.7),
            "ne_2571": ("graphite", 1, 3.2), "ptw_30012": ("graphite", 1, 3.05), "ptw_30010": ("PMMA", 1, 3.05),
            "ptw_30013": ("PMMA", 1, 3.05), "ptw_31010": ("PMMA", 1, 2.75), "ptw_31013": ("PMMA", 1, 2.75)}
    for one, (wall, al, radius) in spec.items():
        others = {k: abs(v[2] - radius) for k, v in spec.items() if k != one and v[:2] == (wall, al)}
        for two in (k for k, d in others.items() if d <= min(others.values()) + 1e-9):
            a, b = get_chamber(one), get_chamber(two)
            worst = max(abs(a.kq(0.62 + i / 100) / b.kq(0.62 + i / 100) - 1) for i in range(19)) * 100
            assert worst < GRADE_LIMIT_PCT["close"], (one, two, worst)


# --- whose values are used -----------------------------------------------------------------------------------


@pytest.mark.parametrize("chamber", [c for c in all_chambers() if c.match], ids=lambda c: c.id)
def test_photon_worksheet_of_every_matched_chamber(chamber):
    cal = PhotonCalibration(chamber=chamber.name, **PHOTON)
    if not chamber.has_kq:
        with pytest.raises(ValueError, match="no listed chamber is a sound match"):
            cal.calculate()
        r = PhotonCalibration(chamber=chamber.name, kq_override=0.99, kq_source="lab certificate", **PHOTON).calculate()
        assert r.kq == 0.99 and r.match is None and report.to_pdf(r).startswith(b"%PDF")
        assert any("no value to compare it with" in f.message for f in r.findings)
        return
    r = cal.calculate()
    rev1 = PhotonCalibration(chamber=chamber.match.chamber_name, **PHOTON).calculate()
    assert r.kq == rev1.kq and r.dose_zmax_gy_per_mu == rev1.dose_zmax_gy_per_mu
    note = next(f for f in r.findings if "is not listed in TRS-398 Rev.1" in f.message)
    assert "TRS-398 Rev.1 (2024) Table 16 / Eq. (34) for the " + chamber.match.chamber_name in note.message
    assert note.level == ("warning" if chamber.match.grade == "approximate" else "info")
    assert report.to_pdf(r).startswith(b"%PDF")


@pytest.mark.parametrize("chamber", [c for c in electron_chambers() if c.match], ids=lambda c: c.id)
def test_electron_worksheet_of_every_matched_chamber(chamber):
    quality = "Co-60" if chamber.in_table20 else 7.5
    cal = ElectronCalibration(chamber=chamber.name, calibration_quality=quality, **ELECTRON)
    if not chamber.has_kq:
        with pytest.raises(ValueError, match="no listed chamber is a sound match"):
            cal.calculate()
        for q in ("Co-60", 7.5):
            r = ElectronCalibration(chamber=chamber.name, kq_override=0.91, calibration_quality=q, **ELECTRON).calculate()
            assert r.kq == 0.91 and r.match is None and report.to_pdf(r).startswith(b"%PDF")
        return
    r = cal.calculate()
    rev1 = ElectronCalibration(chamber=chamber.match.chamber_id, calibration_quality=quality, **ELECTRON).calculate()
    assert r.kq == rev1.kq and r.dose_zmax_gy_per_mu == rev1.dose_zmax_gy_per_mu
    table = "Table 20" if chamber.cylindrical else "Table 21"
    assert any(f"TRS-398 Rev.1 (2024) {table} for the {chamber.match.chamber_name}" in f.message for f in r.findings)
    assert report.to_pdf(r).startswith(b"%PDF")


def test_own_dimensions_are_kept():
    """Only kQ comes from the matched chamber: k_vol and the 0.5 r_cyl shift use the chamber's own cavity."""
    cc04, cc13 = (PhotonCalibration(chamber=c, fff=True, **PHOTON).calculate() for c in ("CC04", "CC13"))
    assert (cc04.cavity_length_cm, cc13.cavity_length_cm) == (0.36, 0.58)
    assert cc04.kq == cc13.kq and cc04.k_vol < cc13.k_vol
    r = ElectronCalibration(chamber="CC13", **ELECTRON).calculate()
    assert r.z_chamber - r.z_ref == pytest.approx(0.15)
    assert get_chamber("FC23-C").cavity_length_cm == pytest.approx(0.88)


def test_cobalt_kq_is_not_taken_from_another_plane_parallel_chamber():
    for c in electron_chambers():
        if c.match and not c.cylindrical:
            assert not c.in_table20, c.name
    with pytest.raises(ValueError, match="NACP-01 has no kQ for a 60Co calibration"):
        ElectronCalibration(chamber="NACP-01", **ELECTRON).calculate()


def test_old_model_shows_its_own_2000_value():
    r = PhotonCalibration(chamber="PTW 31014", **PHOTON).calculate()
    assert r.kq_legacy_2000 == get_chamber("31014").legacy_kq_2000(0.668) is not None


def test_plane_parallel_chamber_in_a_photon_beam():
    for name in ("Roos", "NACP-02", "P11TW"):
        with pytest.raises(ChamberNotFound, match="plane-parallel chamber: TRS-398 Rev.1 has no kQ"):
            get_chamber(name)


# --- what the worksheet says -----------------------------------------------------------------------------------


def test_every_report_names_the_chamber_and_the_document():
    r = PhotonCalibration(chamber="Rosalina FAR 65-GB", **PHOTON).calculate()
    for text in (report.to_text(r), report.to_markdown(r), report.to_html(r)):
        assert "Rosalina FAR 65-GB Farmer is not listed in TRS-398 Rev.1." in text
        assert "IBA FC65-G Farmer, TRS-398 Rev.1 (2024) (close match, see findings)" in text
    d = json.loads(report.to_json(r))["chamber"]
    assert d["kq_match"]["chamber_id"] == "iba_fc65g" and not d["in_rev1_table16"]
    assert "Alissa" not in report.to_html(r)
    e = ElectronCalibration(chamber="FC65-P", **ELECTRON).calculate()
    assert "IBA FC65-P Farmer has no values in TRS-398 Rev.1 Tables 20 and 21." in report.to_text(e)
    assert "values of the PTW 30013 Farmer (matched chamber)" in e.kq_method
    assert e.to_dict()["chamber"]["kq_match"]["difference_pct"] == 0.21


def test_listed_chambers_are_unaffected():
    for cal in (PhotonCalibration(chamber="NE 2571", **PHOTON), ElectronCalibration(chamber="NE 2571", **ELECTRON)):
        r = cal.calculate()
        assert r.match is None and not any("match" in f.message for f in r.findings)
        assert "match" not in report.to_text(r)


def test_match_is_added_to_the_uncertainty():
    def total(chamber, **kw):
        return report.uncertainty_budget(PhotonCalibration(chamber=chamber, **PHOTON, **kw).calculate())["combined_total"]

    own = total("FC65-G")
    assert total("IC70") == own  # the same chamber
    assert total("FAR 65-GB") == pytest.approx(math.hypot(own, 0.5 / 3**0.5))
    assert total("NE 2505/A") == pytest.approx(math.hypot(own, 1.0 / 3**0.5))
    assert total("NE 2505/A", kq_override=0.99) == own
    e = ElectronCalibration(chamber="CC13", **ELECTRON).calculate()
    assert e.uncertainty["combined_total"] == pytest.approx(math.hypot(1.1, 0.5 / 3**0.5))


def test_cross_calibration_names_the_match():
    c = cross_calibrate("PTW 30010", "Other plane-parallel chamber", 7.6, 0.2341, 0.0125, 0.0533)
    assert c.kq_reference == get_electron_chamber("30013").kq_co60(7.6)
    assert "PTW 30013 Farmer" in c.findings[0].message
    with pytest.raises(ValueError, match="no listed chamber is a sound match"):
        cross_calibrate("A18", "Roos", 7.6, 0.2341, 0.0125, 0.0533)


# --- interfaces ----------------------------------------------------------------------------------------------------


def test_command_line(capsys):
    assert main(["chambers"]) == 0
    out = capsys.readouterr().out
    assert all(c.name in out for c in all_chambers())
    assert re.search(r"Rosalina FAR 65-GB Farmer +IBA FC65-G Farmer \(close match\)", out)
    assert main(["kq", "IC70", "0.668"]) == 0
    assert "for the IBA FC65-G Farmer" in capsys.readouterr().out
    assert main(["ekq", "CC13", "5"]) == 0
    assert "Table 20 for the Exradin A19 Farmer" in capsys.readouterr().out
    for argv in (["kq", "NE 2581", "0.668"], ["ekq", "PinPoint 31014", "5"]):
        assert main(argv) != 0
        assert "no listed chamber is a sound match" in capsys.readouterr().err


def test_wizard_asks_for_kq_when_nothing_matches():
    answers = iter([
        "", "6 MV", "n", "y", "0.668", "SSD", "",
        "NE 2581", "0.991", "standards laboratory",  # the chamber has no match: kQ and its source
        "nC", "", "0.0533", "y", "", "", "", "+",
        "18.70 18.71", "100", "21", "kPa", "100.9", "", "18.72", "300", "100", "18.6", "pulsed", "66.9", "",
    ])
    out = io.StringIO()
    r = interactive(lambda _prompt: next(answers), out).calculate()
    assert next(answers, None) is None
    assert r.kq == 0.991 and "standards laboratory" in r.kq_method
    assert "no listed chamber is a sound match" in out.getvalue()


def test_desktop_app_lists_and_searches_the_library():
    tk = pytest.importorskip("tkinter")
    try:
        root = tk.Tk()
    except tk.TclError as exc:  # no display
        pytest.skip(f"no display: {exc}")
    from trs398.gui import App

    try:
        root.withdraw()
        app = App(root)
        app.load_toml_text(EXAMPLE_SSD)
        box = app.rows["chamber"][1]

        def offered(typed):
            app.vars["chamber"].set(typed)
            app._list_chambers()
            return list(box["values"])

        assert offered("PTW 30013 Farmer") == [c.name for c in library_order(all_chambers())]
        assert offered("far 65") == ["Rosalina FAR 65-GB Farmer"]
        app.vars["chamber"].set("Rosalina FAR 65-GB Farmer")
        assert app.recalculate().match.chamber_name == "IBA FC65-G Farmer"
        assert "IBA FC65-G Farmer (close match)" in app.chamber_info.get()
        assert "is not listed in TRS-398 Rev.1" in app.findings.get("1.0", "end")
        app.vars["chamber"].set("NE 2581")
        assert app.recalculate() is None and "no listed chamber is a sound match" in app.error
        assert app.error in app.findings.get("1.0", "end") and len(app.status.get()) <= 110  # must not widen the window
        app.vars["kq_override"].set("0.991")
        assert app.recalculate().kq == 0.991
    finally:
        root.destroy()


def test_library_order():
    names = [c.name for c in library_order(all_chambers())]
    assert names[-1] == "Other cylindrical chamber (enter kQ)"
    assert names[:-1] == sorted(names[:-1], key=str.lower)


def test_web_app_uses_the_length_of_the_selected_chamber():
    """Changing the chamber in an FFF beam must not keep the cavity length of the previous one."""
    testing = pytest.importorskip("streamlit.testing.v1")
    import trs398

    at = testing.AppTest.from_file(str(Path(trs398.__file__).with_name("app.py")), default_timeout=90).run()
    next(b for b in at.button if b.label == "10 FFF").click().run()

    def choose(name):
        next(b for b in at.selectbox if b.label == "Ionization chamber").set_value(name).run()
        assert not at.exception
        return next(n for n in at.number_input if "Cavity length" in n.label).value

    assert choose("IBA CC04 (IC04)") == 0.36
    assert any("for the IBA CC13" in i.value for i in at.info)
    assert choose("PTW 30001 Farmer") == 2.3
    assert choose("Exradin A19MR") is None and any("cavity_length_cm" in e.value for e in at.error)
    choose("NE 2581/2581A Robust Farmer")
    assert any("Enter kQ,Q0 under Advanced" in w.value for w in at.warning) and at.error


def test_published_chamber_list_is_up_to_date():
    import runpy

    tool = runpy.run_path(str(Path(__file__).resolve().parents[1] / "tools" / "chamber_table.py"))
    assert tool["TARGET"].read_text(encoding="utf-8") == tool["render"](), "run: python tools/chamber_table.py"
