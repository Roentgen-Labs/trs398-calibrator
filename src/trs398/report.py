"""Render a :class:`~trs398.calibration.CalibrationResult` as text, Markdown, HTML or JSON."""

from __future__ import annotations

import json
import statistics
from datetime import date
from html import escape

from . import __version__, data
from .calibration import CalibrationResult


def _f(value: float | None, digits: int = 4, suffix: str = "") -> str:
    return "-" if value is None else f"{value:.{digits}f}{suffix}"


def decimals(values: list[float], minimum: int = 0, maximum: int = 6) -> int:
    """Number of decimals needed to show every value as it was entered (11.930 shows as 11.93)."""
    best = minimum
    for v in values:
        text = repr(float(v))
        if "e" in text or "E" in text:
            return maximum
        frac = text.split(".")[1].rstrip("0") if "." in text else ""
        best = max(best, len(frac))
    return min(best, maximum)


def _volts(v: float | None) -> str:
    return "" if v is None else f"{v:g} V"


def reading_sets(r: CalibrationResult) -> list[tuple[str, str, list[float]]]:
    """Every series of meter readings as (heading, role, values), in worksheet order."""
    from .calibration import _as_list

    i = r.inputs
    readings = _as_list(i.readings) or []
    user = i.user_polarity
    other = "-" if user == "+" else "+"
    v1 = i.v1 if i.v1 is not None else i.polarizing_voltage
    out = [(f"M at {user}{_volts(v1)}".strip() if v1 is not None else "M", "V1, user polarity", readings)]
    opposite = _as_list(i.readings_minus if user == "+" else i.readings_plus)
    if opposite and i.k_pol_override is None:
        out.append((f"M at {other}{_volts(v1)}".strip() if v1 is not None else f"M ({other})",
                    "V1, opposite polarity", opposite))
    same = _as_list(i.readings_plus if user == "+" else i.readings_minus)
    if same and same != readings and i.k_pol_override is None:
        out.append((f"M at {user}{_volts(v1)}".strip(), "V1, for k_pol", same))
    rv1 = _as_list(i.readings_v1)
    if rv1 and rv1 != readings and i.k_s_override is None:
        out.append((f"M at {user}{_volts(i.v1)}".strip(), "V1, for k_s", rv1))
    rv2 = _as_list(i.readings_v2)
    if rv2 and i.k_s_override is None:
        out.append((f"M at {user}{_volts(i.v2)}".strip(), "V2, for k_s", rv2))
    return out


def _series(values: list[float], unit: str, digits: int) -> str:
    text = ", ".join(f"{v:.{digits}f}" for v in values)
    if len(values) > 1:
        text += f"  (mean {statistics.fmean(values):.{digits + 1}f})"
    return f"{text} {unit}".rstrip()


def _rows(r: CalibrationResult) -> list[tuple[str, list[tuple[str, str]]]]:
    """Worksheet content as (section title, [(label, value)]) pairs, shared by all formats."""
    i = r.inputs
    unit = i.reading_unit or "nC"
    rec = r.recombination
    cal_tpr = i._calibration_tpr()
    s1 = [
        ("Accelerator", i.accelerator or "-"),
        ("Nominal energy", i.nominal_energy or "-"),
        ("Beam", "FFF" if i.fff else "With flattening filter"),
        ("Beam quality TPR20,10", f"{i.tpr2010:.3f}"),
        ("Set-up", f"{i.setup}, {'SSD' if i.setup == 'SSD' else 'SAD'} = {i.distance_cm:g} cm"),
        ("Field size", f"{i.field_size_cm:g} cm x {i.field_size_cm:g} cm"),
        ("Reference depth z_ref", f"{i.z_ref:g} g/cm2"),
    ]
    if i.nominal_dose_rate:
        s1.append(("Nominal dose rate", f"{i.nominal_dose_rate:g} MU/min"))
    if i.phantom:
        s1.append(("Phantom", i.phantom))
    s2 = [
        ("Chamber", r.chamber.name + (f" (s/n {i.chamber_serial})" if i.chamber_serial else "")),
        ("Electrometer", (i.electrometer or "-") + (f" (s/n {i.electrometer_serial})" if i.electrometer_serial else "")),
        ("N_D,w,Q0", f"{i.ndw:.6g} {i.ndw_unit_label()}"
         + ("" if i.ndw_unit_label() == f"Gy/{unit}" else f" = {r.ndw_gy:.6g} Gy/{unit}")),
        ("Calibration quality Q0", "60Co" if cal_tpr is None else f"photon beam, TPR20,10 = {cal_tpr:.3f}"),
        ("Reference conditions of calibration", f"P0 = {i.p0_kpa:g} kPa, T0 = {i.t0_c:g} C"),
        ("Calibration laboratory / date", f"{i.calibration_laboratory or '-'} / {i.calibration_date or '-'}"),
        ("Polarizing voltage / user polarity", f"{_volts(i.polarizing_voltage or i.v1) or '-'} / "
         + ("positive" if i.user_polarity == "+" else "negative")),
    ]
    sets = reading_sets(r)
    digits = decimals([v for _, _, vals in sets for v in vals], minimum=2)
    temps, pressures = i.temperatures(), i.pressures_kpa()
    s3 = [(f"Readings: {head} ({role})", _series(vals, unit, digits)) for head, role, vals in sets]
    s3 += [
        ("Mean reading at V1 (user polarity)", f"{r.m_raw:.5g} {unit} for {i.monitor_units:g} MU"
         + (f" (spread {r.m_raw_rel_sd * 100:.2f}%)" if r.m_raw_rel_sd else "")),
        ("M1 = reading / MU", f"{r.m_per_mu:.6g} {unit}/MU"),
        ("(a) Temperature", _series(temps, "C", decimals(temps, 1))),
        ("    Pressure", _series(pressures, "kPa", decimals(pressures, 2))
         + (f", RH = {i.humidity_pct:g}%" if i.humidity_pct is not None else "")),
        ("k_TP", _f(r.k_tp) + f"  (T = {r.temperature_c:.2f} C, P = {r.pressure_kpa:.3f} kPa)"),
        ("(b) k_elec", _f(r.k_elec)),
        ("(c) k_pol", _f(r.k_pol) + ("" if abs(r.k_pol - r.k_pol_user) < 1e-12 else f" (user {r.k_pol_user:.4f} / Q0 {i.kpol_at_calibration:.4f})")),
    ]
    if rec is not None:
        s3 += [
            ("(d) Voltages V1 / V2", f"{i.v1:g} V / {i.v2:g} V (ratio {rec.voltage_ratio:.3f})"),
            ("    Reading ratio M1/M2", f"{rec.reading_ratio:.5f}"),
            ("    Method", rec.method),
            ("k_s", _f(r.k_s) + (f" (cross-check {rec.cross_check:.4f})" if rec.cross_check is not None else "")),
        ]
    else:
        s3.append(("(d) k_s", _f(r.k_s)))
    if i.fff:
        s3.append(("(e) k_vol (FFF)", f"{r.k_vol:.4f}  (L = {r.cavity_length_cm:g} cm, SDD = {r.sdd_cm:g} cm)"))
    else:
        s3.append(("(e) k_vol", "1.0000 (WFF beam)"))
    s3.append(("M_Q = M1 k_TP k_elec k_pol k_s k_vol", f"{r.m_q:.6g} {unit}/MU"))
    s4 = [
        ("k_Q,Q0", f"{r.kq:.4f}  [{r.kq_method}]"),
    ]
    if r.kq_fit is not None and abs(r.kq_fit - r.kq) > 1e-9:
        s4.append(("    Fit value for this chamber", f"{r.kq_fit:.4f}  ({r.chamber.source})"))
    if r.kq_table is not None:
        s4.append(("    Table 16 interpolation (check)", f"{r.kq_table:.4f}"))
    if r.kq_similar is not None:
        s4.append(("    Similar Rev.1 chamber (check)", f"{r.kq_similar[1]:.4f}  ({r.kq_similar[0]})"))
    if r.kq_legacy_2000 is not None:
        s4.append(("    TRS-398 (2000) Table 14 value", f"{r.kq_legacy_2000:.4f}  (Rev.1 changes Dw by {r.legacy_dose_change_pct:+.2f}%)"))
    s4.append(("D_w,Q(z_ref) = M_Q N_D,w,Q0 k_Q,Q0", f"{r.dose_zref_gy_per_mu:.6f} Gy/MU  ({r.dose_zref_cgy_per_mu:.4f} cGy/MU)"))
    s4.append((f"    for {i.monitor_units:g} MU", f"{r.dose_zref_cgy_per_mu * i.monitor_units:.2f} cGy"))
    s5: list[tuple[str, str]] = []
    if i.z_max is not None:
        s5.append(("Depth of dose maximum z_max", f"{i.z_max:g} g/cm2"))
    if i.setup == "SSD" and i.pdd_zref is not None:
        s5.append(("PDD(z_ref) for 10 x 10", f"{i.pdd_zref:.2f}%"))
        s5.append(("D_w,Q(z_max) = 100 D_w,Q(z_ref) / PDD(z_ref)", f"{r.dose_zmax_gy_per_mu:.6f} Gy/MU  ({r.dose_zmax_cgy_per_mu:.4f} cGy/MU)"))
    elif i.setup == "SAD" and i.tmr_zref is not None:
        s5.append(("TMR(z_ref) for 10 x 10", f"{i.tmr_zref:.4f}"))
        s5.append(("D_w,Q(z_max) = D_w,Q(z_ref) / TMR(z_ref)", f"{r.dose_zmax_gy_per_mu:.6f} Gy/MU  ({r.dose_zmax_cgy_per_mu:.4f} cGy/MU)"))
    else:
        s5.append(("D_w,Q(z_max)", "not computed (no PDD/TMR given)"))
    if r.deviation_pct is not None:
        s5.append(("Deviation from expected " + f"{i.expected_cgy_per_mu:g} cGy/MU", f"{r.deviation_pct:+.2f}%  (tolerance +/-{i.tolerance_pct:g}%)"))
    return [
        ("1. Radiation treatment unit and reference conditions", s1),
        ("2. Ionization chamber and electrometer", s2),
        ("3. Dosimeter reading and correction for influence quantities", s3),
        ("4. Absorbed dose to water at the reference depth z_ref", s4),
        ("5. Absorbed dose to water at the depth of dose maximum z_max", s5),
    ]


def _header(r: CalibrationResult) -> list[tuple[str, str]]:
    i = r.inputs
    rows = [("Institution", i.institution)] if i.institution else []
    rows += [("Measured by", i.user or "-")]
    if i.checked_by:
        rows.append(("Checked by", i.checked_by))
    rows.append(("Date", i.date or date.today().isoformat()))
    return rows


def to_text(r: CalibrationResult) -> str:
    lines = ["Determination of the absorbed dose to water in a high energy photon beam",
             "IAEA TRS-398 Rev.1 (2024) - worksheet", "=" * 78]
    lines += [f"{k}: {v}" for k, v in _header(r)]
    for title, rows in _rows(r):
        lines += ["", title, "-" * len(title)]
        width = max(len(k) for k, _ in rows)
        lines += [f"  {k.ljust(width)}  {v}" for k, v in rows]
    if r.findings:
        lines += ["", "Findings", "--------"]
        lines += [f"  {f}" for f in r.findings]
    lines += ["", f"Generated by trs398 {__version__}. Verify against the official IAEA publication before clinical use."]
    return "\n".join(lines)


def to_markdown(r: CalibrationResult) -> str:
    out = ["# Absorbed dose to water in a high-energy photon beam", "",
           "*IAEA TRS-398 Rev.1 (2024) worksheet*", ""]
    out += [f"**{k}:** {v}  " for k, v in _header(r)]
    for title, rows in _rows(r):
        out += ["", f"## {title}", "", "| Quantity | Value |", "|---|---|"]
        out += [f"| {k.strip()} | {v} |" for k, v in rows]
    if r.findings:
        out += ["", "## Findings", ""]
        out += [f"- **{f.level}**: {f.message}" for f in r.findings]
    out += ["", f"_Generated by trs398 {__version__}. Verify against the official IAEA publication before clinical use._", ""]
    return "\n".join(out)


def to_json(r: CalibrationResult, indent: int = 2) -> str:
    return json.dumps(r.to_dict(), indent=indent, default=str)


def to_pdf(r: CalibrationResult, **kwargs) -> bytes:
    """Printable A4 PDF worksheet with every meter reading (see :mod:`trs398.pdf`)."""
    from .pdf import worksheet_pdf

    return worksheet_pdf(r, **kwargs)


_CSS = """
:root { --ink:#1b2430; --muted:#5b6675; --line:#d5dbe3; --accent:#0b5cad; --warn:#9a5b00; --warnbg:#fff6e5; }
* { box-sizing: border-box; }
body { font: 14px/1.45 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; color: var(--ink); margin: 0; background:#f4f6f9; }
main { max-width: 900px; margin: 24px auto; background: #fff; padding: 32px 40px; border: 1px solid var(--line); border-radius: 8px; }
h1 { font-size: 20px; margin: 0 0 4px; }
.sub { color: var(--muted); margin: 0 0 18px; }
h2 { font-size: 15px; margin: 26px 0 8px; padding-bottom: 4px; border-bottom: 2px solid var(--accent); }
table { width: 100%; border-collapse: collapse; }
td { padding: 5px 8px; border-bottom: 1px solid var(--line); vertical-align: top; }
td:first-child { color: var(--muted); width: 46%; }
td:last-child { font-variant-numeric: tabular-nums; }
.meta td:first-child { width: 20%; }
.key { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; margin: 18px 0 6px; }
.key div { border: 1px solid var(--line); border-radius: 6px; padding: 10px 12px; }
.key b { display: block; font-size: 20px; font-variant-numeric: tabular-nums; }
.key span { color: var(--muted); font-size: 12px; }
.findings li { margin: 4px 0; }
.findings .warning { color: var(--warn); background: var(--warnbg); padding: 2px 6px; border-radius: 4px; }
.small { color: var(--muted); font-size: 12px; }
.sign { display: grid; grid-template-columns: 1fr 1fr; gap: 40px; margin-top: 36px; }
.sign div { border-top: 1px solid var(--ink); padding-top: 4px; color: var(--muted); font-size: 12px; }
@media print { body { background: #fff; } main { border: 0; margin: 0; padding: 0; max-width: none; } }
"""


def to_html(r: CalibrationResult) -> str:
    i = r.inputs
    e = escape
    key = [("D<sub>w,Q</sub>(z<sub>ref</sub>)", f"{r.dose_zref_cgy_per_mu:.4f}", "cGy/MU")]
    if r.dose_zmax_cgy_per_mu is not None:
        key.append(("D<sub>w,Q</sub>(z<sub>max</sub>)", f"{r.dose_zmax_cgy_per_mu:.4f}", "cGy/MU"))
    if r.deviation_pct is not None:
        key.append(("Deviation from expected", f"{r.deviation_pct:+.2f}%", f"tolerance &plusmn;{i.tolerance_pct:g}%"))
    else:
        key.append(("k<sub>Q,Q0</sub>", f"{r.kq:.4f}", e(r.chamber.name)))
    parts = [
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width, initial-scale=1'>",
        f"<title>TRS-398 Rev.1 photon calibration - {e(i.accelerator or 'report')}</title>",
        f"<style>{_CSS}</style></head><body><main>",
        "<h1>Determination of the absorbed dose to water in a high energy photon beam</h1>",
        "<p class='sub'>IAEA TRS-398 Rev.1 (2024) &middot; Code of practice for high-energy photon beams</p>",
        "<table class='meta'>" + "".join(f"<tr><td>{e(k)}</td><td>{e(v)}</td></tr>" for k, v in _header(r)) + "</table>",
        "<div class='key'>" + "".join(f"<div><span>{t}</span><b>{v}</b><span>{u}</span></div>" for t, v, u in key) + "</div>",
    ]
    for title, rows in _rows(r):
        parts.append(f"<h2>{e(title)}</h2><table>")
        parts += [f"<tr><td>{e(k.strip())}</td><td>{e(v)}</td></tr>" for k, v in rows]
        parts.append("</table>")
    if r.findings:
        parts.append("<h2>Findings</h2><ul class='findings'>")
        parts += [f"<li><span class='{f.level}'>{e(f.level)}</span> {e(f.message)}</li>" for f in r.findings]
        parts.append("</ul>")
    unc = data.uncertainty()
    parts.append("<h2>Estimated relative standard uncertainty of D<sub>w,Q</sub> (Rev.1 Table 17)</h2><table>")
    for step in unc["steps"]:
        parts.append(f"<tr><td colspan='2'><b>{e(step['step'])}</b></td></tr>")
        parts += [f"<tr><td>{e(name)}</td><td>{val:.1f}%</td></tr>" for name, val in step["components"]]
        parts.append(f"<tr><td><i>Combined uncertainty of this step</i></td><td><i>{step['combined']:.1f}%</i></td></tr>")
    parts.append(f"<tr><td><b>Combined standard uncertainty of D<sub>w,Q</sub></b></td><td><b>{unc['combined_total']:.1f}%</b>"
                 f" <span class='small'>(1.5% in the 2000 edition)</span></td></tr></table>")
    if i.notes:
        parts.append(f"<h2>Notes</h2><p>{e(i.notes)}</p>")
    parts.append("<div class='sign'><div>Measured by</div><div>Independently checked by</div></div>")
    parts.append(f"<p class='small' style='margin-top:28px'>Generated by trs398 {__version__}. kQ data: TRS-398 Rev.1 Table 16 / Eq. (34) "
                 "(Andreo et al. 2020)" + ("" if r.chamber.in_rev1 else f"; {e(r.chamber.name)}: {e(r.chamber.source)}") + ". This software is not a medical device: verify results against the official IAEA "
                 "publication and an independent calculation before clinical use.</p>")
    parts.append("</main></body></html>")
    return "\n".join(parts)
