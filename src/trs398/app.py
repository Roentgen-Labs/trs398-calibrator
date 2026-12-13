"""Streamlit web app for TRS-398 Rev.1 photon and electron beam calibration.

Run with ``trs398 app`` or ``streamlit run src/trs398/app.py``.
"""

from __future__ import annotations

import json
import tomllib

import streamlit as st

from trs398 import __version__, clinical, data, report
from trs398.beam_quality import tpr2010_from_pdd10, tpr2010_from_pdd2010
from trs398.calibration import _as_list
from trs398.chambers import all_chambers, get_chamber, library_order, rev1_chambers
from trs398.cli import EXAMPLE_ELECTRON, EXAMPLE_FFF, EXAMPLE_SSD
from trs398.corrections import k_s, k_tp, k_vol_fff
from trs398.electrons import (
    ElectronCalibration,
    calibration_from_dict,
    cross_calibrate,
    electron_chambers,
    get_electron_chamber,
    r50_from_i50,
    rev1_electron_chambers,
    z_ref_electron,
)
from trs398.logo import LogoError, load_logo
from trs398.units import pressure_to_kpa

st.set_page_config(page_title="TRS-398 Rev.1 calibration", page_icon="☢", layout="wide")


def _parse_list(text: str) -> list[float] | None:
    parts = text.replace(",", " ").replace(";", " ").split()
    return [float(p) for p in parts] if parts else None


def _optf(value) -> float | None:
    return None if value is None else float(value)


def _fmt_list(values) -> str:
    return ", ".join(f"{v:.10g}" for v in _as_list(values) or [])


def load(values: dict) -> None:
    """Make a parsed input file or example the current worksheet (its beam type decides the form)."""
    cal = calibration_from_dict(values)
    new_mode = "electron" if isinstance(cal, ElectronCalibration) else "photon"
    st.session_state.srcs[new_mode] = cal.to_dict()
    st.session_state.mode = new_mode
    st.session_state.load_id += 1


def on_beam_change() -> None:
    """Keep the last valid worksheet of the beam type being left."""
    old = "photon" if st.session_state.mode == "electron" else "electron"
    if old in st.session_state.last:
        st.session_state.srcs[old] = st.session_state.last[old]
    st.session_state.load_id += 1


if "srcs" not in st.session_state:
    st.session_state.srcs = {"photon": calibration_from_dict(tomllib.loads(EXAMPLE_SSD)).to_dict(),
                             "electron": calibration_from_dict(tomllib.loads(EXAMPLE_ELECTRON)).to_dict()}
    st.session_state.last = {}
    st.session_state.load_id = 0
    st.session_state.mode = "photon"
CHAMBERS = library_order(all_chambers())
NAMES = [c.name for c in CHAMBERS]
E_CHAMBERS = library_order(electron_chambers())
E_NAMES = [c.name for c in E_CHAMBERS]


# ------------------------------------------------------------------------------------------
with st.sidebar:
    st.title("TRS-398 Rev.1")
    st.caption(f"Photon and electron beam calibration · v{__version__}")
    st.markdown("**Load inputs**")
    up = st.file_uploader("TOML or JSON input file", type=["toml", "json"], label_visibility="collapsed")
    if up is not None and st.session_state.get("uploaded") != up.file_id:
        try:
            raw = up.getvalue().decode("utf-8")
            load(json.loads(raw) if up.name.lower().endswith(".json") else tomllib.loads(raw))
            st.session_state.uploaded = up.file_id
            st.rerun()
        except Exception as exc:  # noqa: BLE001 - show any parsing problem to the user
            st.error(f"Could not load {up.name}: {exc}")
    for column, label, text_ in zip(st.columns(3), ("6 MV", "10 FFF", "12 MeV"),
                                    (EXAMPLE_SSD, EXAMPLE_FFF, EXAMPLE_ELECTRON)):
        if column.button(label, width="stretch", help=f"Load the {label} example"):
            load(tomllib.loads(text_))
            st.rerun()
    st.markdown("**Logo on the report**")
    logo_up = st.file_uploader("PNG or JPEG logo", type=["png", "jpg", "jpeg"], key="logo_file", label_visibility="collapsed",
                               help="Printed with the institution name at the top of the PDF and HTML worksheets. "
                                    "It is kept for this browser session only.")
    logo = None
    if logo_up is not None:
        try:
            logo = load_logo(logo_up.getvalue(), logo_up.name)
        except LogoError as exc:
            st.error(str(exc))
        else:
            st.image(logo_up.getvalue(), width=160)
            st.caption(logo.describe())
    st.divider()
    st.markdown(
        "Photon kQ: TRS-398 Rev.1 Table 16 / Eq. (34), consensus values of "
        "[Andreo et al. 2020](https://doi.org/10.1088/1361-6560/ab807b); SNC600c/SNC125c from "
        "[Alissa et al. 2022](https://doi.org/10.1016/j.ejmp.2021.12.012) (not in Rev.1). "
        "Electron kQ: Rev.1 Tables 20 and 21. Other chambers use the Rev.1 values of the closest listed chamber, "
        "matched by the rule of AAPM TG-51, Section XI.\n\n"
        "⚠️ Not a medical device. Verify results against the official IAEA publication "
        "and an independent calculation before clinical use."
    )

tab_ws, tab_kq, tab_tools, tab_about, tab_lab = st.tabs(["Worksheet", "kQ explorer", "Tools", "What changed in Rev.1",
                                                          "Output lab (training)"])

# ------------------------------------------------------------------------------------------
with tab_ws:
    st.radio("Beam", ["photon", "electron"], key="mode", horizontal=True, on_change=on_beam_change,
             format_func=lambda m: f"{m.capitalize()} beam", label_visibility="collapsed")
    mode: str = st.session_state.mode
    electron = mode == "electron"
    src: dict = st.session_state.srcs[mode]

    def key(name: str) -> str:
        return f"{mode}_{name}_{st.session_state.load_id}"

    def number(where, label: str, name: str, lo: float, hi: float, value: float | None, step: float, **kw):
        """number_input whose limits always admit the loaded value (the calculation does the checking)."""
        if value is not None:
            lo, hi = min(lo, value), max(hi, value)
        return where.number_input(label, lo, hi, value, step, key=key(name), **kw)

    def text(where, label: str, name: str) -> str:
        return where.text_input(label, src.get(name) or "", key=key(name))

    def given(name: str, default: float) -> float:
        value = src.get(name)
        return float(default if value is None else value)

    inp: dict = {"modality": mode}  # everything the calculation gets
    left, right = st.columns([1.15, 1], gap="large")
    with left:
        st.subheader("1. Treatment unit and reference conditions")
        a, b, c = st.columns(3)
        inp["accelerator"] = text(a, "Accelerator", "accelerator")
        inp["nominal_energy"] = text(b, "Nominal energy", "nominal_energy")
        if electron:
            fff = False
            basis = c.radio("Beam quality from", ["R50", "R50,ion"], index=0 if src.get("i50") is None else 1,
                            horizontal=True, key=key("basis"),
                            help="R50 from the depth-dose curve, or R50,ion from the depth-ionization curve "
                                 "(converted with Eq. 37).")
            a, b, c = st.columns(3)
            if basis == "R50":
                r50 = inp["r50"] = number(a, "R50 (g/cm²)", "r50", 1.0, 10.0, given("r50", 5.0), 0.01, format="%.3f")
            else:
                inp["i50"] = number(a, "R50,ion (g/cm²)", "i50", 1.0, 10.0, given("i50", 5.0), 0.01, format="%.3f")
                r50 = r50_from_i50(inp["i50"])
            inp["ssd_cm"] = number(b, "SSD (cm)", "ssd", 50.0, 200.0, given("ssd_cm", 100.0), 1.0)
            inp["field_size_cm"] = number(c, "Field size (cm)", "fs", 1.0, 40.0, given("field_size_cm", 10.0), 1.0)
            a, b, c = st.columns(3)
            inp["z_ref"] = number(a, "z_ref (blank = 0.6 R50 − 0.1)", "zref", 0.1, 10.0, _optf(src.get("z_ref")), 0.05)
            rate = number(b, "Dose rate (MU/min)", "rate", 0.0, 5000.0, _optf(src.get("nominal_dose_rate")), 10.0)
            inp["applicator"] = text(c, "Applicator", "applicator")
            st.caption(f"R50 = {r50:.2f} g/cm²: z_ref = 0.6 R50 − 0.1 = **{z_ref_electron(r50):.2f} g/cm²**, "
                       "in a water phantom")
        else:
            fff = inp["fff"] = c.toggle("FFF beam", bool(src.get("fff", False)), key=key("fff"))
            a, b, c = st.columns(3)
            inp["tpr2010"] = number(a, "TPR20,10", "tpr", 0.50, 0.86, given("tpr2010", 0.668), 0.001, format="%.3f")
            setup = inp["setup"] = b.radio("Set-up", ["SSD", "SAD"], index=0 if src.get("setup", "SSD") == "SSD" else 1,
                                           horizontal=True, key=key("setup"))
            inp["distance_cm"] = number(c, f"{setup} (cm)", "dist", 50.0, 200.0, given("distance_cm", 100.0), 1.0)
            a, b, c = st.columns(3)
            inp["field_size_cm"] = number(a, "Field size (cm)", "fs", 1.0, 40.0, given("field_size_cm", 10.0), 1.0)
            inp["z_ref"] = number(b, "z_ref (g/cm²)", "zref", 1.0, 30.0, given("z_ref", 10.0), 0.5)
            rate = number(c, "Dose rate (MU/min)", "rate", 0.0, 5000.0, _optf(src.get("nominal_dose_rate")), 10.0)
        inp["nominal_dose_rate"] = rate or None
        with st.expander("Institution, people, serial numbers and date (printed on the worksheet)"):
            a, b = st.columns(2)
            inp["institution"] = text(a, "Institution", "institution")
            inp["phantom"] = b.text_input("Phantom", src.get("phantom") or "Water", key=key("phantom"))
            a, b, c = st.columns(3)
            inp["user"] = text(a, "Measured by", "user")
            inp["checked_by"] = text(b, "Checked by", "checked_by")
            inp["date"] = text(c, "Date", "date")
            a, b, c = st.columns(3)
            inp["chamber_serial"] = text(a, "Chamber serial no.", "chamber_serial")
            inp["electrometer"] = text(b, "Electrometer", "electrometer")
            inp["electrometer_serial"] = text(c, "Electrometer serial no.", "electrometer_serial")
            a, b, c = st.columns(3)
            inp["calibration_laboratory"] = text(a, "Calibration laboratory", "calibration_laboratory")
            inp["calibration_date"] = text(b, "Calibration date", "calibration_date")
            if electron:
                inp["calibration_method"] = text(c, "Calibration method", "calibration_method")
            inp["notes"] = st.text_area("Notes", src.get("notes") or "", key=key("notes"))

        st.subheader("2. Chamber and electrometer")
        names = E_NAMES if electron else NAMES
        try:
            find = get_electron_chamber if electron else get_chamber
            default_ch = names.index(find(src.get("chamber", "")).name)
        except Exception:  # noqa: BLE001
            default_ch = 0
        a, b = st.columns([2, 1])
        chamber_name = inp["chamber"] = a.selectbox(
            "Ionization chamber", names, index=default_ch, key=key("ch"),
            help="Type to search. Chambers without their own TRS-398 Rev.1 values use those of the closest listed chamber; "
                 "the worksheet names it.")
        unit = inp["reading_unit"] = b.radio("Reading unit", ["nC", "rdg"], horizontal=True, key=key("unit"),
                                             index=0 if src.get("reading_unit", "nC") == "nC" else 1)
        if electron:
            e_chamber = E_CHAMBERS[E_NAMES.index(chamber_name)]
            if not e_chamber.has_kq:
                st.warning(e_chamber.match_note() + " Enter kQ,Q0 under Advanced.")
            elif e_chamber.match:
                st.caption(f"Uses the Rev.1 values of the {e_chamber.match.summary()}.")
            if e_chamber.has_kq and not e_chamber.in_table20:
                st.info(f"Rev.1 has no 60Co kQ for the {e_chamber.name}: it needs an electron-beam or cross-calibration.")
        else:
            chamber = CHAMBERS[NAMES.index(chamber_name)]
            if not chamber.has_kq:
                st.warning(chamber.match_note() + " Enter kQ,Q0 under Advanced.")
            elif chamber.match:
                st.caption(f"Uses the Rev.1 Table 16 values of the {chamber.match.summary()}.")
            if not chamber.reference_class:
                st.warning(chamber.note)
            elif not chamber.in_rev1 and chamber.note:
                st.info(chamber.note)
        a, b, c = st.columns(3)
        dose_units = ["Gy", "cGy", "mGy"]
        src_unit = (src.get("ndw_unit") or "Gy/").split("/")[0].strip().lower()
        ndw_unit = inp["ndw_unit"] = a.selectbox(
            "N_D,w unit", [f"{d}/{unit}" for d in dose_units], key=key("ndwu"),
            index=next((n for n, d in enumerate(dose_units) if d.lower() == src_unit), 0))
        inp["ndw"] = number(a, f"N_D,w,Q0 ({ndw_unit})", "ndw", 0.0, 1000.0, given("ndw", 0.0533), 0.0001, format="%.6f")
        try:
            src_q = float(src.get("calibration_quality", "Co-60"))
        except ValueError:
            src_q = None
        cal_kind = b.radio("Calibration quality", ["60Co", "Electron beam" if electron else "Photon beam"],
                           index=0 if src_q is None else 1, horizontal=True, key=key("calk"))
        inp["calibration_quality"] = "Co-60"
        if cal_kind != "60Co" and electron:
            inp["calibration_quality"] = number(c, "R50 of the calibration beam (g/cm²)", "calq", 1.0, 10.0,
                                                src_q or 7.5, 0.01, format="%.3f")
        elif cal_kind != "60Co":
            inp["calibration_quality"] = number(c, "Calibration TPR20,10", "calq", 0.55, 0.85, src_q or 0.68, 0.001,
                                                format="%.3f")
        a, b, c, d = st.columns(4)
        inp["t0_c"] = number(a, "T0 (°C)", "t0", 15.0, 25.0, given("t0_c", 20.0), 0.5)
        inp["p0_kpa"] = number(b, "P0 (kPa)", "p0", 90.0, 110.0, given("p0_kpa", 101.325), 0.001, format="%.3f")
        inp["k_elec"] = number(c, "k_elec", "kelec", 0.9, 1.1, given("k_elec", 1.0), 0.0001, format="%.4f")
        polarity = inp["user_polarity"] = d.radio("User polarity", ["+", "-"], horizontal=True, key=key("pol"),
                                                  index=0 if src.get("user_polarity", "+") == "+" else 1)

        st.subheader("3. Readings and influence quantities")
        a, b = st.columns([2, 1])
        readings_txt = a.text_input(f"Readings at V1, user polarity ({unit})", _fmt_list(src.get("readings")), key=key("rd"))
        inp["monitor_units"] = number(b, "MU per reading", "mu", 1.0, 10000.0, given("monitor_units", 100.0), 1.0)
        a, b, c, d = st.columns(4)
        temp_txt = a.text_input("Temperature(s) (°C)", _fmt_list(src.get("temperature_c", 20.0)), key=key("t"),
                                help="One value, or several separated by commas: they are averaged.")
        p_unit = c.selectbox("Pressure unit", ["kPa", "hPa", "mbar", "mmHg"], key=key("punit"))
        per = pressure_to_kpa(1.0, p_unit)
        press_src = ", ".join(f"{float(x) / per:.7g}" for x in _as_list(src.get("pressure_kpa", 101.325)) or [])
        press_txt = b.text_input(f"Pressure(s) ({p_unit})", press_src, key=key(f"p_{p_unit}"),
                                 help="One value, or several separated by commas.")
        inp["humidity_pct"] = number(d, "RH (%)", "rh", 0.0, 100.0, _optf(src.get("humidity_pct")), 1.0)
        opp_key, same_key = ("readings_minus", "readings_plus") if polarity == "+" else ("readings_plus", "readings_minus")
        opp_txt = st.text_input(f"(c) Readings at {'-' if polarity == '+' else '+'}V1 for k_pol",
                                _fmt_list(src.get(opp_key)), key=key(f"opp{polarity}"))
        a, b, c, d = st.columns(4)
        v1 = src.get("v1") or src.get("polarizing_voltage") or (200 if electron else 300)
        inp["v1"] = number(a, "(d) V1 (V)", "v1", 1.0, 1000.0, float(v1), 10.0)
        inp["v2"] = number(b, "V2 (V)", "v2", 1.0, 1000.0, given("v2", 50.0 if electron else 100.0), 10.0)
        rv2_txt = c.text_input(f"Readings at V2 ({unit})", _fmt_list(src.get("readings_v2")), key=key("rv2"))
        beams = ["pulsed", "pulsed-scanned"] + (["continuous"] if src.get("beam_type") == "continuous" else [])
        inp["beam_type"] = d.selectbox("Beam type", beams, index=beams.index(src.get("beam_type", "pulsed")), key=key("bt"))
        if fff:
            # the loaded length belongs to the loaded chamber only
            length = _optf(src.get("cavity_length_cm")) if NAMES[default_ch] == chamber_name else None
            inp["cavity_length_cm"] = number(
                st, "(e) Cavity length L (cm) for k_vol", f"cav_{chamber.id}", 0.0, 5.0, length or chamber.cavity_length_cm,
                0.01, format="%.2f", help="Nominal manufacturer value pre-filled where it is on file; confirm against your "
                                          "chamber's data sheet.")
        overrides = {"kq_override": "kQ,Q0 entered directly", "k_s_override": "k_s entered directly",
                     "k_pol_override": "k_pol entered directly"}
        with st.expander("Advanced (leave blank to use the code of practice)",
                         expanded=any(src.get(k) is not None for k in overrides)):
            a, b, c = st.columns(3)
            for where, (name, label) in zip((a, b, c), overrides.items()):
                inp[name] = number(where, label, name, 0.5, 1.5, _optf(src.get(name)), 0.0001, format="%.4f")
            kq_source = text(a, "Source of the entered kQ,Q0", "kq_source")
            inp["kq_source"] = kq_source if inp["kq_override"] is not None else ""
            methods = ["auto", "quadratic", "linear"]
            inp["ks_method"] = b.selectbox("k_s method", methods, index=methods.index(src.get("ks_method", "auto")),
                                           key=key("ksm"))
            inp["kpol_at_calibration"] = number(c, "k_pol at Q0 (if not corrected by the lab)", "kpolcal", 0.9, 1.1,
                                                given("kpol_at_calibration", 1.0), 0.0001, format="%.4f")
            if electron:
                inp["cavity_radius_mm"] = number(a, "Cavity radius r_cyl (mm)", "rcyl", 0.5, 10.0,
                                                 _optf(src.get("cavity_radius_mm")), 0.05,
                                                 help="Cylindrical chambers only; blank = nominal value.")
            else:
                inp["sdd_cm"] = number(a, "Source-detector distance for k_vol (cm)", "sdd", 50.0, 250.0,
                                       _optf(src.get("sdd_cm")), 1.0)

        st.subheader("5. Dose at z_max")
        a, b, c, d = st.columns(4)
        if electron or setup == "SSD":
            inp["pdd_zref"] = number(a, "PDD(z_ref) (%)", "pdd", 20.0, 100.0, _optf(src.get("pdd_zref")), 0.1, format="%.2f")
        else:
            inp["tmr_zref"] = number(a, "TMR(z_ref)", "tmr", 0.3, 1.0, _optf(src.get("tmr_zref")), 0.001, format="%.4f")
        inp["z_max"] = number(b, "z_max (g/cm²)", "zmax", 0.1, 10.0, _optf(src.get("z_max")), 0.1)
        inp["expected_cgy_per_mu"] = number(c, "Expected (cGy/MU)", "exp", 0.1, 10.0, given("expected_cgy_per_mu", 1.0),
                                            0.01, format="%.4f")
        tol = inp["tolerance_pct"] = number(d, "Tolerance (%)", "tol", 0.1, 10.0, given("tolerance_pct", 2.0), 0.1)

    with right:
        st.subheader("Result")
        r = None
        try:
            readings = _parse_list(readings_txt)
            if not readings:
                raise ValueError("Enter at least one reading at V1")
            temps, pressures = _parse_list(temp_txt), _parse_list(press_txt)
            if not temps or not pressures:
                raise ValueError("Enter the temperature and the pressure")
            inp.update(readings=readings, temperature_c=temps, readings_v2=_parse_list(rv2_txt),
                       pressure_kpa=[pressure_to_kpa(x, p_unit) for x in pressures])
            inp[opp_key] = _parse_list(opp_txt)
            # separate series for k_pol / k_s in a loaded file apply as long as the main readings are unchanged
            main = _as_list(src.get("readings"))
            separate = [k for k in (same_key, "readings_v1") if src.get(k) is not None and _as_list(src[k]) != main]
            if separate and readings == main:
                inp.update({k: src[k] for k in separate})
                st.caption("Using the separate V1 readings for "
                           + " and ".join("k_s" if k == "readings_v1" else "k_pol" for k in separate) + " from the loaded file.")
            cal = calibration_from_dict(inp)
            r = cal.calculate()
        except Exception as exc:  # noqa: BLE001
            st.error(str(exc))
        if r is not None:
            st.session_state.last[mode] = cal.to_dict()
            m1, m2, m3 = st.columns(3)
            m1.metric("Dw(z_ref), cGy/MU", f"{r.dose_zref_cgy_per_mu:.4f}")
            if r.dose_zmax_cgy_per_mu is not None:
                ok = abs(r.deviation_pct) <= tol
                m2.metric("Dw(z_max), cGy/MU", f"{r.dose_zmax_cgy_per_mu:.4f}")
                m3.metric("vs expected", f"{r.deviation_pct:+.2f}%", delta="within tolerance" if ok else "outside tolerance",
                          delta_color="normal" if ok else "inverse")
            else:
                m2.metric("kQ,Q0", f"{r.kq:.4f}")
            factors = {"k_TP": r.k_tp, "k_elec": r.k_elec, "k_pol": r.k_pol, "k_s": r.k_s}
            if not electron:
                factors["k_vol"] = r.k_vol
            factors |= {f"M_Q ({unit}/MU)": r.m_q, "k_Q,Q0": r.kq, f"N_D,w,Q0 (Gy/{unit})": r.ndw_gy}
            st.table({"Factor": list(factors),
                      "Value": [f"{v:.6g}" if k.startswith(("M_Q", "N_D")) else f"{v:.4f}" for k, v in factors.items()]})
            if r.modality == "electron":
                st.caption(f"kQ: {r.kq_method}"
                           + (f" · Eq. (98)/(99) with Table 47 parameters: {r.kq_fit_published:.4f}" if r.kq_fit_published else "")
                           + (f" · kQ,Qint {r.kq_qint_user:.4f} at Q, {r.kq_qint_calibration:.4f} at Q0" if r.kq_qint_user else ""))
            else:
                st.caption(f"kQ: {r.kq_method}"
                           + (f" · Table 16 check {r.kq_table:.4f}" if r.kq_table else "")
                           + (f" · similar chamber {r.kq_similar[0]}: {r.kq_similar[1]:.4f}" if r.kq_similar else "")
                           + (f" · TRS-398 (2000): {r.kq_legacy_2000:.4f} → Rev.1 changes Dw by {r.legacy_dose_change_pct:+.2f}%"
                              if r.kq_legacy_2000 else ""))
            if r.recombination:
                st.caption(f"k_s: {r.recombination.method}; V1/V2 = {r.recombination.voltage_ratio:.2f}, "
                           f"M1/M2 = {r.recombination.reading_ratio:.5f}")
            for f in r.findings:
                if f.level == "warning":
                    st.warning(f.message)
                else:
                    st.info(f.message)
            stem = "_".join(x.replace(" ", "") for x in (inp["accelerator"], inp["nominal_energy"], inp["date"]) if x) or "calibration"
            st.download_button("PDF worksheet (all readings)", report.to_pdf(r, logo=logo), f"{stem}_TRS398.pdf", "application/pdf",
                               type="primary", width="stretch")
            d1, d2, d3 = st.columns(3)
            d1.download_button("HTML worksheet", report.to_html(r, logo=logo), f"{stem}_TRS398.html", "text/html", width="stretch")
            d2.download_button("Results (JSON)", report.to_json(r), f"{stem}_TRS398.json", "application/json", width="stretch")
            d3.download_button("Inputs (JSON)", json.dumps({"modality": mode, **cal.to_dict()}, indent=2, default=str),
                               f"{stem}_inputs.json", "application/json", width="stretch")

# ------------------------------------------------------------------------------------------
with tab_kq:
    import altair as alt
    import pandas as pd

    st.subheader("Photon beams: kQ,Q0 (Q0 = 60Co)")
    picks = st.multiselect("Chambers", [c.name for c in CHAMBERS if c.has_kq], default=["NE 2571 Farmer", "PTW 30013 Farmer", "IBA FC65-G Farmer"])
    show_legacy = st.checkbox("Overlay superseded TRS-398 (2000) Table 14 values", value=True)
    rows = []
    for name in picks:
        ch = CHAMBERS[NAMES.index(name)]
        for i in range(0, 61):
            t = 0.56 + i * 0.0045
            rows.append({"chamber": name, "TPR20,10": t, "kQ": ch.kq(t), "source": "Rev.1 fit"})
        for t, v in zip(ch.tpr_columns, ch.kq_table):  # empty for chambers not in Table 16
            rows.append({"chamber": name, "TPR20,10": t, "kQ": v, "source": "Rev.1 Table 16"})
        if show_legacy:
            legacy = next((c for c in data.photon_kq_legacy()["chambers"] if c["id"] == ch.id), None)
            if legacy:
                for t, v in zip(data.photon_kq_legacy()["tpr_columns"], legacy["kq_table"]):
                    if 0.56 <= t <= 0.84:
                        rows.append({"chamber": name, "TPR20,10": t, "kQ": v, "source": "TRS-398 (2000)"})
    if rows:
        df = pd.DataFrame(rows)
        base = alt.Chart(df).encode(x=alt.X("TPR20,10:Q", scale=alt.Scale(domain=[0.55, 0.85])),
                                    y=alt.Y("kQ:Q", scale=alt.Scale(zero=False)), color="chamber:N")
        chart = (base.transform_filter(alt.datum.source == "Rev.1 fit").mark_line()
                 + base.transform_filter(alt.datum.source == "Rev.1 Table 16").mark_point(filled=True, size=40)
                 + base.transform_filter(alt.datum.source == "TRS-398 (2000)").mark_point(shape="triangle", size=50, opacity=0.6))
        st.altair_chart(chart.properties(height=420), width="stretch")
        st.caption("Lines: Rev.1 Eq. (34) fit (or the published fit for chambers not in Rev.1) · dots: Rev.1 Table 16 · "
                   "triangles: TRS-398 (2000) Table 14")
    cols16 = rev1_chambers()[0].tpr_columns
    st.markdown(f"**Chamber library** · {len(CHAMBERS) - 1} cylindrical chambers")
    st.dataframe(
        pd.DataFrame([{"Chamber": c.name,
                       "kQ values": "own, Rev.1 Table 16" if c.in_rev1 else c.match.summary() if c.match else c.source,
                       "a": c.a, "b": c.b, **{f"{t:.2f}": v for t, v in zip(cols16, c.kq_table or [None] * len(cols16))},
                       "Reference class": "yes" if c.reference_class else "no / not shown",
                       "Basis of the match": "" if c.match is None else c.match.basis or c.match.reason}
                      for c in CHAMBERS if not c.id.startswith("other_")]),
        hide_index=True, width="stretch",
        column_config={"a": st.column_config.NumberColumn(format="%.5f"), "b": st.column_config.NumberColumn(format="%.5f"),
                       **{f"{t:.2f}": st.column_config.NumberColumn(format="%.4f") for t in cols16}})
    st.caption("SNC600c and SNC125c are not in TRS-398 Rev.1; their fits (Alissa et al., Phys. Med. 94 (2022) 17-23) "
               "use the same functional form, so only the fitted curve is shown.")

    st.subheader("Electron beams")
    route = st.radio("Chamber calibrated in", ["60Co (Table 20)", "an electron beam (Table 21, Qint: R50 = 7.5 g/cm²)"],
                     horizontal=True)
    co60 = route.startswith("60Co")
    usable = [c for c in E_CHAMBERS if c.in_table20 or (c.has_kq and not co60)]
    e_picks = st.multiselect("Electron chambers", [c.name for c in usable],
                             default=[c.name for c in rev1_electron_chambers() if c.in_table20 or not co60][:3],
                             key=f"epick_{co60}")
    rows = []
    for ech in (c for c in usable if c.name in e_picks):
        for i in range(0, 91):
            x = 1.0 + i * 0.1
            if x >= ech.r50_min - 1e-9:
                rows.append({"chamber": ech.name, "R50": x, "value": ech.kq_co60(x) if co60 else ech.kq_qint(x),
                             "source": "interpolated"})
        for x, v in zip(ech.r50_columns, (ech.table_co60 if co60 else ech.table_qint) or ()):
            if v is not None:
                rows.append({"chamber": ech.name, "R50": x, "value": v, "source": "table"})
    if rows:
        base = alt.Chart(pd.DataFrame(rows)).encode(
            x=alt.X("R50:Q", title="R50 (g/cm²)"), color="chamber:N",
            y=alt.Y("value:Q", title="kQ" if co60 else "kQ,Qint", scale=alt.Scale(zero=False)))
        st.altair_chart((base.transform_filter(alt.datum.source == "interpolated").mark_line()
                         + base.transform_filter(alt.datum.source == "table").mark_point(filled=True, size=40)
                         ).properties(height=380), width="stretch")
        st.caption("Dots: tabulated Rev.1 values · lines: interpolation used by the worksheet. Cylindrical chambers only for "
                   "R50 ≥ 3 g/cm²; their kQ,Qint is derived from Table 20 as kQ / kQ(7.5).")

    st.markdown(f"**Chamber library** · {len(E_CHAMBERS) - 2} chambers for electron beams")
    st.dataframe(
        pd.DataFrame([{"Chamber": c.name, "Type": c.type, "kQ values": c.match.summary() if c.match else "own, Rev.1",
                       "60Co calibration": "yes" if c.in_table20 else "no",
                       "Electron calibration": "yes" if c.has_kq else "no",
                       "Basis of the match": "" if c.match is None else c.match.basis or c.match.reason}
                      for c in E_CHAMBERS if not c.id.startswith("other_")]), hide_index=True, width="stretch")

# ------------------------------------------------------------------------------------------
with tab_tools:
    a, b = st.columns(2, gap="large")
    with a:
        st.markdown("#### k_TP")
        t = st.number_input("Temperature (°C)", value=22.0, key="tool_t")
        p = st.number_input("Pressure (kPa)", value=101.3, key="tool_p")
        st.code(f"k_TP = {k_tp(t, p):.4f}")
        st.markdown("#### k_s (two-voltage)")
        cc = st.columns(4)
        tv1 = cc[0].number_input("V1", value=300.0)
        tv2 = cc[1].number_input("V2", value=100.0)
        tm1 = cc[2].number_input("M1", value=20.00, format="%.4f")
        tm2 = cc[3].number_input("M2", value=19.90, format="%.4f")
        tb = st.radio("Beam", ["pulsed", "pulsed-scanned", "continuous"], horizontal=True)
        try:
            res = k_s(tm1, tm2, tv1, tv2, tb)
            st.code(f"k_s = {res.k_s:.4f}  [{res.method}]" + (f"\ncross-check {res.cross_check:.4f}" if res.cross_check else ""))
        except ValueError as exc:
            st.error(str(exc))
        st.markdown("#### k_vol (FFF)")
        cc = st.columns(3)
        kt = cc[0].number_input("TPR20,10", value=0.63, format="%.3f", key="kv_t")
        kl = cc[1].number_input("L (cm)", value=2.3, key="kv_l")
        ks_ = cc[2].number_input("SDD (cm)", value=100.0, key="kv_s")
        st.code(f"k_vol = {k_vol_fff(kt, kl, ks_):.4f}")
    with b:
        st.markdown("#### TPR20,10 from depth dose")
        pdd10 = st.number_input("PDD(10) (%)", value=66.8)
        pr = st.number_input("PDD20,10 ratio", value=0.580, format="%.3f")
        st.code(f"from PDD(10):   TPR20,10 = {tpr2010_from_pdd10(pdd10):.3f}\nfrom PDD20,10:  TPR20,10 = {tpr2010_from_pdd2010(pr):.3f}")
        st.markdown("#### Equivalent square")
        cc = st.columns(2)
        x = cc[0].number_input("X (cm)", value=10.0)
        y = cc[1].number_input("Y (cm)", value=20.0)
        st.code(f"equivalent square = {clinical.equivalent_square(x, y):.2f} cm")
        st.markdown("#### PDD at a new SSD (Mayneord F)")
        cc = st.columns(5)
        mp = cc[0].number_input("PDD (%)", value=66.8)
        s1 = cc[1].number_input("SSD1", value=100.0)
        s2 = cc[2].number_input("SSD2", value=110.0)
        dd = cc[3].number_input("depth", value=10.0)
        zm = cc[4].number_input("zmax", value=1.5)
        f = clinical.mayneord_f(s1, s2, dd, zm)
        st.code(f"F = {f:.4f}   PDD at SSD {s2:g} = {mp * f:.2f} %")

    st.divider()
    a, b = st.columns(2, gap="large")
    with a:
        st.markdown("#### Electron R50 and z_ref")
        ion = st.number_input("R50,ion (g/cm²)", 0.5, 20.0, 5.00, 0.01, format="%.3f")
        st.code(f"R50 = {r50_from_i50(ion):.3f} g/cm²\nz_ref = {z_ref_electron(r50_from_i50(ion)):.2f} g/cm²")
    with b:
        st.markdown("#### Cross-calibration in an electron beam")
        cc = st.columns(2)
        x_names = [c.name for c in E_CHAMBERS if c.in_table20]
        x_ref = cc[0].selectbox("Reference chamber (60Co)", x_names, index=x_names.index("NE 2571 Farmer"))
        x_fld = cc[1].selectbox("Chamber to calibrate", E_NAMES)
        cc = st.columns(4)
        x_ndw = cc[0].number_input("N_D,w ref (Gy/nC)", value=0.04527, format="%.5f")
        x_r50 = cc[1].number_input("R50 (g/cm²)", value=7.60)
        x_mr = cc[2].number_input("M_ref (nC)", value=23.41, format="%.4f", help="Corrected for k_TP, k_pol, k_s and k_elec")
        x_mf = cc[3].number_input("M_field (nC)", value=12.63, format="%.4f", help="Corrected, same MU")
        try:
            xcal = cross_calibrate(x_ref, x_fld, x_r50, x_mr, x_mf, x_ndw)
            st.code(f"N_D,w,Qcross = {xcal.ndw_field_gy:.5g} Gy/nC   (kQcross of the reference chamber {xcal.kq_reference:.4f})\n"
                    f"use it with calibration quality R50 = {xcal.r50:g} g/cm²")
            for f in xcal.findings:
                (st.warning if f.level == "warning" else st.info)(f.message)
        except ValueError as exc:
            st.error(str(exc))

# ------------------------------------------------------------------------------------------
with tab_about:
    unc = data.uncertainty()
    st.markdown(
        """
### TRS-398 (2000) → TRS-398 Rev.1 (2024): what changes for MV photons

| | 2000 edition | Rev.1 (2024) |
|---|---|---|
| kQ,Q0 data | Calculated (Bragg-Gray, sw,air · p), Table 14 | Consensus Monte Carlo + measured values (Andreo et al. 2020), Table 16 and analytical fit Eq. (34) |
| Key data | ICRU 37/49 | ICRU Report 90 |
| Uncertainty of kQ | 1.0 % | 0.6 % |
| Combined uncertainty of Dw,Q | 1.5 % | 1.0 % (Table 17) |
| FFF beams | not covered | covered up to 10 MV; volume-averaging correction k_vol (Section 4.4.3.5, Table 11) |
| k_TP | 273.2 | 273.15 |
| Chambers | many legacy types | 23 types; PinPoint 3D flagged as not reference class |
| Corrected reading | M_raw k_elec k_TP k_pol k_s | M_raw k_elec k_TP k_pol k_s **k_vol** |

For the 13 chamber types listed in both editions, the Rev.1 kQ values change Dw by between about +0.1 % and -0.8 % relative to the 2000 values - mostly lower, and more so at higher energies. Use the kQ explorer to see your chamber.
"""
    )
    st.markdown(f"Combined standard uncertainty of Dw,Q: **{unc['combined_total']} %** (was {unc['previous_edition_total']} %).")
    e_unc = data.uncertainty_electron()
    e_rows = "\n".join(
        f"| Uncertainty of Dw,Q: {label}, {kind} chamber | {e_unc[q]['combined_total_2000'][n]} % | {e_unc[q]['combined_total'][n]} % |"
        for q, label in (("co60", "60Co calibration"), ("electron", "electron-beam calibration"))
        for n, kind in enumerate(("cylindrical", "plane-parallel")))
    st.markdown(
        f"""
### What changes for electrons

| | 2000 edition | Rev.1 (2024) |
|---|---|---|
| Beam quality range | R50 up to 20 g/cm² | R50 up to 10 g/cm² (about 25 MeV) |
| Cylindrical chambers | R50 ≥ 4 g/cm² | R50 ≥ 3 g/cm² |
| Plastic phantoms | allowed at low energies | not allowed |
{e_rows}
"""
    )

# ------------------------------------------------------------------------------------------
with tab_lab:
    from trs398.lab import lab_html

    st.markdown(
        "**Photon output lab**: a training simulation of a TRS-398 photon output calibration. Set up the water phantom and "
        "chamber in the vault, measure at the console, fill in worksheet 6.9 and see what influenced your result. "
        "It uses the same chamber data, k<sub>Q</sub> fit and Table 10 as the calculator. In the worksheet, "
        "**Download inputs** gives a file to load in the sidebar for the full calculation and PDF.",
        unsafe_allow_html=True,
    )
    lab_page = lab_html()
    st.download_button("Download the lab (one HTML file, works offline)", lab_page, "trs398_output_lab.html", "text/html")
    if hasattr(st, "iframe"):  # newer Streamlit; the page is this package's own file, never user input
        st.iframe(lab_page, height=1500)
    else:
        from streamlit.components.v1 import html as html_component

        html_component(lab_page, height=1500, scrolling=True)
