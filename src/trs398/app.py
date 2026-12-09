"""Streamlit web app for TRS-398 Rev.1 photon beam calibration.

Run with ``trs398 app`` or ``streamlit run src/trs398/app.py``.
"""

from __future__ import annotations

import json
import tomllib

import streamlit as st

from trs398 import __version__, clinical, data, report
from trs398.beam_quality import tpr2010_from_pdd10, tpr2010_from_pdd2010
from trs398.calibration import PhotonCalibration
from trs398.chambers import all_chambers, get_chamber
from trs398.cli import EXAMPLE_FFF, EXAMPLE_SSD
from trs398.corrections import k_s, k_tp, k_vol_fff
from trs398.units import pressure_to_kpa

st.set_page_config(page_title="TRS-398 Rev.1 photon calibration", page_icon="☢", layout="wide")


def _flatten(values: dict) -> dict:
    flat: dict = {}
    for k, v in values.items():
        if isinstance(v, dict):
            flat.update(v)
        else:
            flat[k] = v
    if "pressure" in flat:
        flat["pressure_kpa"] = pressure_to_kpa(flat.pop("pressure"), flat.pop("pressure_unit", "kPa"))
    return flat


def _parse_list(text: str) -> list[float] | None:
    parts = text.replace(",", " ").replace(";", " ").split()
    return [float(p) for p in parts] if parts else None


def _optf(value) -> float | None:
    return None if value is None else float(value)


def _fmt_list(values) -> str:
    if values is None:
        return ""
    if isinstance(values, (int, float)):
        return f"{values:g}"
    return ", ".join(f"{v:g}" for v in values)


if "src" not in st.session_state:
    st.session_state.src = _flatten(tomllib.loads(EXAMPLE_SSD))
    st.session_state.load_id = 0
src: dict = st.session_state.src
kid = st.session_state.load_id
CHAMBERS = list(all_chambers())
NAMES = [c.name for c in CHAMBERS]


def key(name: str) -> str:
    return f"{name}_{kid}"


# ------------------------------------------------------------------------------------------
with st.sidebar:
    st.title("TRS-398 Rev.1")
    st.caption(f"High-energy photon beam calibration · v{__version__}")
    st.markdown("**Load inputs**")
    up = st.file_uploader("TOML or JSON input file", type=["toml", "json"], label_visibility="collapsed")
    if up is not None and st.session_state.get("uploaded") != up.file_id:
        try:
            raw = up.getvalue().decode("utf-8")
            values = json.loads(raw) if up.name.lower().endswith(".json") else tomllib.loads(raw)
            PhotonCalibration.from_dict(values)  # validate field names
            st.session_state.src = _flatten(values)
            st.session_state.load_id += 1
            st.session_state.uploaded = up.file_id
            st.rerun()
        except Exception as exc:  # noqa: BLE001 - show any parsing problem to the user
            st.error(f"Could not load {up.name}: {exc}")
    c1, c2 = st.columns(2)
    if c1.button("6 MV example", width="stretch"):
        st.session_state.src = _flatten(tomllib.loads(EXAMPLE_SSD))
        st.session_state.load_id += 1
        st.rerun()
    if c2.button("10 FFF example", width="stretch"):
        st.session_state.src = _flatten(tomllib.loads(EXAMPLE_FFF))
        st.session_state.load_id += 1
        st.rerun()
    st.divider()
    st.markdown(
        "kQ data: TRS-398 Rev.1 Table 16 / Eq. (34), consensus values of "
        "[Andreo et al. 2020](https://doi.org/10.1088/1361-6560/ab807b).\n\n"
        "⚠️ Not a medical device. Verify results against the official IAEA publication "
        "and an independent calculation before clinical use."
    )

tab_ws, tab_kq, tab_tools, tab_about = st.tabs(["Worksheet", "kQ explorer", "Tools", "What changed in Rev.1"])

# ------------------------------------------------------------------------------------------
with tab_ws:
    left, right = st.columns([1.15, 1], gap="large")
    with left:
        st.subheader("1. Treatment unit and reference conditions")
        a, b, c = st.columns(3)
        accelerator = a.text_input("Accelerator", src.get("accelerator", ""), key=key("acc"))
        energy = b.text_input("Nominal energy", src.get("nominal_energy", ""), key=key("en"))
        fff = c.toggle("FFF beam", bool(src.get("fff", False)), key=key("fff"))
        a, b, c = st.columns(3)
        tpr = a.number_input("TPR20,10", 0.50, 0.86, float(src.get("tpr2010", 0.668)), 0.001, format="%.3f", key=key("tpr"))
        setup = b.radio("Set-up", ["SSD", "SAD"], index=0 if src.get("setup", "SSD") == "SSD" else 1, horizontal=True, key=key("setup"))
        distance = c.number_input(f"{setup} (cm)", 50.0, 200.0, float(src.get("distance_cm", 100.0)), 1.0, key=key("dist"))
        a, b, _ = st.columns(3)
        field = a.number_input("Field size (cm)", 1.0, 40.0, float(src.get("field_size_cm", 10.0)), 1.0, key=key("fs"))
        zref = b.number_input("z_ref (g/cm²)", 1.0, 30.0, float(src.get("z_ref", 10.0)), 0.5, key=key("zref"))

        st.subheader("2. Chamber and electrometer")
        try:
            default_ch = NAMES.index(get_chamber(src.get("chamber", "PTW 30013")).name)
        except Exception:  # noqa: BLE001
            default_ch = 0
        a, b = st.columns([2, 1])
        chamber_name = a.selectbox("Ionization chamber (Rev.1 Table 16)", NAMES, index=default_ch, key=key("ch"))
        chamber = CHAMBERS[NAMES.index(chamber_name)]
        unit = b.radio("Reading unit", ["nC", "rdg"], index=0 if src.get("reading_unit", "nC") == "nC" else 1, horizontal=True, key=key("unit"))
        if not chamber.reference_class:
            st.warning(chamber.note)
        a, b, c = st.columns(3)
        ndw = a.number_input(f"N_D,w,Q0 (Gy/{unit})", 0.0, 10.0, float(src.get("ndw", 0.0533)), 0.0001, format="%.5f", key=key("ndw"))
        cal_is_co = str(src.get("calibration_quality", "Co-60")).lower().replace("-", "") in ("co60", "60co", "cobalt")
        cal_kind = b.radio("Calibration quality", ["60Co", "Photon beam"], index=0 if cal_is_co else 1, horizontal=True, key=key("calk"))
        cal_tpr = None
        if cal_kind == "Photon beam":
            cal_tpr = c.number_input("Calibration TPR20,10", 0.55, 0.85, 0.68 if cal_is_co else float(src["calibration_quality"]), 0.001, format="%.3f", key=key("caltpr"))
        a, b, c, d = st.columns(4)
        t0 = a.number_input("T0 (°C)", 15.0, 25.0, float(src.get("t0_c", 20.0)), 0.5, key=key("t0"))
        p0 = b.number_input("P0 (kPa)", 90.0, 110.0, float(src.get("p0_kpa", 101.325)), 0.001, format="%.3f", key=key("p0"))
        k_elec = c.number_input("k_elec", 0.9, 1.1, float(src.get("k_elec", 1.0)), 0.0001, format="%.4f", key=key("kelec"))
        polarity = d.radio("User polarity", ["+", "-"], index=0 if src.get("user_polarity", "+") == "+" else 1, horizontal=True, key=key("pol"))

        st.subheader("3. Readings and influence quantities")
        a, b = st.columns([2, 1])
        readings_txt = a.text_input(f"Readings at V1, user polarity ({unit})", _fmt_list(src.get("readings")), key=key("rd"))
        mu = b.number_input("MU per reading", 1.0, 10000.0, float(src.get("monitor_units", 100)), 1.0, key=key("mu"))
        a, b, c, d = st.columns(4)
        temp = a.number_input("Temperature (°C)", 0.0, 50.0, float(src.get("temperature_c", 20.0)), 0.1, format="%.1f", key=key("t"))
        p_unit = c.selectbox("Pressure unit", ["kPa", "hPa", "mbar", "mmHg"], key=key("punit"))
        p_default = pressure_to_kpa(1.0, "kPa") * float(src.get("pressure_kpa", 101.325)) / pressure_to_kpa(1.0, p_unit)
        press = b.number_input(f"Pressure ({p_unit})", 0.0, 2000.0, round(p_default, 3), 0.01, key=key(f"p_{p_unit}"))
        rh = d.number_input("RH (%)", 0.0, 100.0, _optf(src.get("humidity_pct")), 1.0, key=key("rh"))
        opp_label = "-" if polarity == "+" else "+"
        opp_default = src.get("readings_minus") if polarity == "+" else src.get("readings_plus")
        opp_txt = st.text_input(f"(c) Readings at {opp_label}V1 for k_pol", _fmt_list(opp_default), key=key("opp"))
        a, b, c, d = st.columns(4)
        v1 = a.number_input("(d) V1 (V)", 1.0, 1000.0, float(src.get("v1") or 300), 10.0, key=key("v1"))
        v2 = b.number_input("V2 (V)", 1.0, 1000.0, float(src.get("v2") or 100), 10.0, key=key("v2"))
        rv2_txt = c.text_input(f"Readings at V2 ({unit})", _fmt_list(src.get("readings_v2")), key=key("rv2"))
        beam_type = d.selectbox("Beam type", ["pulsed", "pulsed-scanned"], index=0 if src.get("beam_type", "pulsed") == "pulsed" else 1, key=key("bt"))
        cavity = None
        if fff:
            nominal = chamber.cavity_length_cm
            cavity = st.number_input("(e) Cavity length L (cm) for k_vol", 0.0, 5.0,
                                     float(src.get("cavity_length_cm") or nominal or 2.3), 0.01, format="%.2f", key=key("cav"),
                                     help="Nominal manufacturer value pre-filled; confirm against your chamber's data sheet.")

        st.subheader("5. Dose at z_max")
        a, b, c = st.columns(3)
        pdd = tmr = None
        if setup == "SSD":
            pdd = a.number_input("PDD(z_ref) for 10×10 (%)", 20.0, 100.0, _optf(src.get("pdd_zref")), 0.1, key=key("pdd"))
        else:
            tmr = a.number_input("TMR(z_ref) for 10×10", 0.3, 1.0, _optf(src.get("tmr_zref")), 0.001, format="%.4f", key=key("tmr"))
        expected = b.number_input("Expected (cGy/MU)", 0.1, 10.0, float(src.get("expected_cgy_per_mu", 1.0)), 0.01, key=key("exp"))
        tol = c.number_input("Tolerance (%)", 0.1, 10.0, float(src.get("tolerance_pct", 2.0)), 0.1, key=key("tol"))

    with right:
        st.subheader("Result")
        try:
            readings = _parse_list(readings_txt)
            if not readings:
                raise ValueError("Enter at least one reading at V1")
            opp = _parse_list(opp_txt)
            cal = PhotonCalibration(
                tpr2010=tpr, chamber=chamber, ndw=ndw, readings=readings, monitor_units=mu,
                temperature_c=temp, pressure_kpa=pressure_to_kpa(press, p_unit), accelerator=accelerator,
                nominal_energy=energy, fff=fff, setup=setup, distance_cm=distance, field_size_cm=field, z_ref=zref,
                reading_unit=unit, calibration_quality=cal_tpr if cal_tpr else "Co-60", t0_c=t0, p0_kpa=p0,
                k_elec=k_elec, user_polarity=polarity, humidity_pct=rh,
                readings_plus=readings if polarity == "+" else opp, readings_minus=opp if polarity == "+" else readings,
                v1=v1, v2=v2, readings_v2=_parse_list(rv2_txt), beam_type=beam_type, cavity_length_cm=cavity,
                pdd_zref=pdd, tmr_zref=tmr, expected_cgy_per_mu=expected, tolerance_pct=tol,
            )
            r = cal.calculate()
        except Exception as exc:  # noqa: BLE001
            st.error(str(exc))
            st.stop()

        m1, m2, m3 = st.columns(3)
        m1.metric("Dw(z_ref), cGy/MU", f"{r.dose_zref_cgy_per_mu:.4f}")
        if r.dose_zmax_cgy_per_mu is not None:
            m2.metric("Dw(z_max), cGy/MU", f"{r.dose_zmax_cgy_per_mu:.4f}")
            m3.metric("vs expected", f"{r.deviation_pct:+.2f}%",
                      delta="within tolerance" if abs(r.deviation_pct) <= tol else "outside tolerance",
                      delta_color="normal" if abs(r.deviation_pct) <= tol else "inverse")
        else:
            m2.metric("kQ,Q0", f"{r.kq:.4f}")
        factors = {
            "k_TP": r.k_tp, "k_elec": r.k_elec, "k_pol": r.k_pol, "k_s": r.k_s, "k_vol": r.k_vol,
            f"M_Q ({unit}/MU)": r.m_q, "k_Q,Q0": r.kq, "N_D,w,Q0": ndw,
        }
        st.table({"Factor": list(factors), "Value": [f"{v:.6g}" if k.startswith("M_Q") or k.startswith("N_D") else f"{v:.4f}" for k, v in factors.items()]})
        st.caption(f"kQ: {r.kq_method}"
                   + (f" · Table 16 check {r.kq_table:.4f}" if r.kq_table else "")
                   + (f" · TRS-398 (2000): {r.kq_legacy_2000:.4f} → Rev.1 changes Dw by {r.legacy_dose_change_pct:+.2f}%" if r.kq_legacy_2000 else ""))
        if r.recombination:
            st.caption(f"k_s: {r.recombination.method}; V1/V2 = {r.recombination.voltage_ratio:.2f}, M1/M2 = {r.recombination.reading_ratio:.5f}")
        for f in r.findings:
            if f.level == "warning":
                st.warning(f.message)
            else:
                st.info(f.message)
        d1, d2, d3 = st.columns(3)
        stem = (accelerator or "calibration").replace(" ", "_")
        d1.download_button("HTML worksheet", report.to_html(r), f"{stem}_TRS398.html", "text/html", width="stretch")
        d2.download_button("Results (JSON)", report.to_json(r), f"{stem}_TRS398.json", "application/json", width="stretch")
        d3.download_button("Inputs (JSON)", json.dumps(cal.to_dict(), indent=2, default=str), f"{stem}_inputs.json",
                           "application/json", width="stretch")

# ------------------------------------------------------------------------------------------
with tab_kq:
    import altair as alt
    import pandas as pd

    st.subheader("Beam quality correction factors kQ,Q0 (Q0 = 60Co)")
    picks = st.multiselect("Chambers", NAMES, default=["NE 2571 Farmer", "PTW 30013 Farmer", "IBA FC65-G Farmer"])
    show_legacy = st.checkbox("Overlay superseded TRS-398 (2000) Table 14 values", value=True)
    rows = []
    for name in picks:
        ch = CHAMBERS[NAMES.index(name)]
        for i in range(0, 61):
            t = 0.56 + i * 0.0045
            rows.append({"chamber": name, "TPR20,10": t, "kQ": ch.kq(t), "source": "Rev.1 fit"})
        for t, v in zip(ch.tpr_columns, ch.kq_table):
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
        st.caption("Lines: Rev.1 Eq. (34) fit · dots: Rev.1 Table 16 · triangles: TRS-398 (2000) Table 14")
    st.dataframe(
        pd.DataFrame([{"Chamber": c.name, "a": c.a, "b": c.b, **{f"{t:.2f}": v for t, v in zip(c.tpr_columns, c.kq_table)},
                       "Reference class": "yes" if c.reference_class else "no / not shown"} for c in CHAMBERS]),
        hide_index=True, width="stretch",
        column_config={"a": st.column_config.NumberColumn(format="%.5f"), "b": st.column_config.NumberColumn(format="%.5f"),
                       **{f"{t:.2f}": st.column_config.NumberColumn(format="%.4f") for t in CHAMBERS[0].tpr_columns}})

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
