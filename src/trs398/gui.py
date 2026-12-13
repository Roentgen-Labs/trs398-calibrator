"""Desktop app: enter a calibration, see every factor update as you type, export a PDF worksheet.

Run with ``trs398 gui`` (or ``trs398-gui``). Uses Tkinter from the Python standard library.
The form logic (:func:`inputs_from_form`, :func:`form_from_inputs`) is independent of Tk and tested
on its own.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tomllib
from datetime import date
from pathlib import Path
from typing import Any, Sequence

from . import __version__, report
from .calibration import CalibrationResult, PhotonCalibration, _as_list
from .chambers import ChamberNotFound, all_chambers, find_chambers, get_chamber, library_order
from .cli import EXAMPLE_ELECTRON, EXAMPLE_FFF, EXAMPLE_SSD
from .electrons import (
    ElectronCalibration,
    ElectronResult,
    calibration_from_dict,
    electron_chambers,
    find_electron_chambers,
    get_electron_chamber,
)
from .logo import Logo, LogoError, forget_logo, load_logo, save_logo, saved_logo
from .report import decimals
from .units import pressure_to_kpa

N_ROWS = 5  #: reading rows in the grid
PRESSURE_UNITS = ("kPa", "hPa", "mbar", "mmHg")
READING_COLUMNS = ("m1", "m2", "m3")

# key -> (label, default). Every value in the form is a string except the check boxes.
FIELDS: dict[str, tuple[str, Any]] = {
    "modality": ("Beam", "photon"),
    "institution": ("Institution", ""),
    "accelerator": ("Accelerator", ""),
    "nominal_energy": ("Nominal energy", "6 MV"),
    "fff": ("Flattening-filter-free (FFF) beam", False),
    "date": ("Date of measurement", ""),
    "user": ("Measured by", ""),
    "checked_by": ("Checked by", ""),
    "tpr2010": ("TPR20,10", ""),
    "r50": ("R50 from the depth-dose curve (g/cm²)", ""),
    "i50": ("… or R50,ion from depth ionization (g/cm²)", ""),
    "applicator": ("Applicator", ""),
    "setup": ("Set-up", "SSD"),
    "distance_cm": ("SSD / SAD (cm)", "100"),
    "field_size_cm": ("Field size (cm)", "10"),
    "z_ref": ("Reference depth z_ref (g/cm²)", "10"),
    "nominal_dose_rate": ("Nominal dose rate (MU/min)", ""),
    "phantom": ("Phantom", "Water"),
    "chamber": ("Chamber model", "PTW 30013 Farmer"),
    "chamber_serial": ("Chamber serial no.", ""),
    "electrometer": ("Electrometer", ""),
    "electrometer_serial": ("Electrometer serial no.", ""),
    "ndw": ("N_D,w,Q0", ""),
    "ndw_dose_unit": ("N_D,w unit", "Gy"),
    "reading_unit": ("Reading unit", "nC"),
    "calibration_quality": ("Calibration quality (Co-60 or TPR20,10)", "Co-60"),
    "calibration_method": ("Calibration method (for the record)", ""),
    "calibration_laboratory": ("Calibration laboratory", ""),
    "calibration_date": ("Calibration date", ""),
    "t0_c": ("Reference temperature T0 (°C)", "20"),
    "p0": ("Reference pressure P0", "101.325"),
    "p0_unit": ("P0 unit", "kPa"),
    "k_elec": ("k_elec", "1"),
    "kpol_at_calibration": ("k_pol at Q0 (if not corrected by the lab)", "1"),
    "monitor_units": ("Monitor units per reading", "100"),
    "user_polarity": ("User polarity", "+"),
    "v1": ("Normal voltage V1 (V)", "300"),
    "v2": ("Reduced voltage V2 (V)", "100"),
    "beam_type": ("Beam type", "pulsed"),
    "pressure_unit": ("Pressure unit", "kPa"),
    "humidity_pct": ("Relative humidity (%)", ""),
    "pdd_zref": ("PDD(z_ref) for 10×10 (%) — SSD set-up", ""),
    "tmr_zref": ("TMR(z_ref) for 10×10 (fraction) — SAD set-up", ""),
    "z_max": ("Depth of dose maximum z_max (g/cm²)", ""),
    "expected_cgy_per_mu": ("Expected output at z_max (cGy/MU)", "1"),
    "tolerance_pct": ("Tolerance (%)", "2"),
    "ks_method": ("k_s method", "auto"),
    "kq_override": ("k_Q,Q0 entered directly (blank = from data)", ""),
    "kq_source": ("Source of the entered k_Q,Q0", ""),
    "k_s_override": ("k_s entered directly (blank = measured)", ""),
    "k_pol_override": ("k_pol entered directly (blank = measured)", ""),
    "cavity_length_cm": ("Cavity length L for k_vol (cm, blank = nominal)", ""),
    "sdd_cm": ("Source-detector distance for k_vol (cm, blank = auto)", ""),
    "cavity_radius_mm": ("Cavity radius r_cyl (mm, blank = nominal)", ""),
    "notes": ("Notes", ""),
}
for _col in READING_COLUMNS:
    for _k in range(N_ROWS):
        FIELDS[f"{_col}_{_k}"] = ("", "")
for _k in range(N_ROWS):
    FIELDS[f"t_{_k}"] = ("", "")
    FIELDS[f"p_{_k}"] = ("", "")

_TEXT_KEYS = ("institution", "accelerator", "nominal_energy", "date", "user", "checked_by", "phantom",
              "chamber_serial", "electrometer", "electrometer_serial", "calibration_laboratory",
              "calibration_date", "kq_source", "notes")
_FLOAT_KEYS = ("distance_cm", "field_size_cm", "z_ref", "t0_c", "k_elec", "kpol_at_calibration",
               "monitor_units", "expected_cgy_per_mu", "tolerance_pct")
_OPTIONAL_FLOAT_KEYS = ("nominal_dose_rate", "humidity_pct", "z_max", "kq_override", "k_s_override",
                        "k_pol_override", "cavity_length_cm", "sdd_cm")


PHOTON_ONLY = ("fff", "tpr2010", "setup", "tmr_zref", "cavity_length_cm", "sdd_cm")
ELECTRON_ONLY = ("r50", "i50", "applicator", "calibration_method", "cavity_radius_mm")
#: labels that read differently for electrons
ELECTRON_LABELS = {
    "distance_cm": "SSD (cm)",
    "field_size_cm": "Field size at the phantom surface (cm)",
    "z_ref": "Reference depth z_ref (g/cm², blank = 0.6 R50 − 0.1)",
    "calibration_quality": "Calibration quality (Co-60 or R50 in g/cm²)",
    "pdd_zref": "PDD(z_ref) (%)",
}
ELECTRON_DEFAULTS = {"modality": "electron", "nominal_energy": "12 MeV", "z_ref": "", "chamber": "PTW 34001 Roos",
                     "v1": "200", "v2": "50"}
#: entries copied into an empty form of the other beam type (never readings, temperature or pressure)
SESSION_KEYS = ("institution", "accelerator", "date", "user", "checked_by", "phantom", "electrometer",
                "electrometer_serial", "pressure_unit")


def form_defaults(modality: str = "photon") -> dict[str, Any]:
    values = {k: default for k, (_, default) in FIELDS.items()}
    values["date"] = date.today().isoformat()
    if modality == "electron":
        values.update(ELECTRON_DEFAULTS)
    return values


def _label(key: str) -> str:
    if key[:2] in ("m1", "m2", "m3") and key[2:3] == "_":
        return f"Reading {key[:2].upper()} #{int(key[3:]) + 1}"
    if key[:2] in ("t_", "p_"):
        return f"{'Temperature' if key[0] == 't' else 'Pressure'} #{int(key[2:]) + 1}"
    return FIELDS[key][0]


def _number(values: dict[str, Any], key: str, required: bool = True) -> float | None:
    text = str(values.get(key, "")).strip().replace(",", ".")
    if not text:
        if required:
            raise ValueError(f"{_label(key)}: please enter a value")
        return None
    try:
        return float(text)
    except ValueError:
        raise ValueError(f"{_label(key)}: {text!r} is not a number") from None


def _column(values: dict[str, Any], prefix: str) -> list[float]:
    out = []
    for k in range(N_ROWS):
        v = _number(values, f"{prefix}_{k}", required=False)
        if v is not None:
            out.append(v)
    return out


def inputs_from_form(values: dict[str, Any]) -> dict[str, Any]:
    """Turn form strings into inputs for :func:`calibration_from_dict` (raises ValueError)."""
    electron = values.get("modality") == "electron"
    v = {**form_defaults("electron" if electron else "photon"), **values}
    out: dict[str, Any] = {"modality": "electron"} if electron else {}
    out.update({k: str(v[k]).strip() for k in _TEXT_KEYS})
    for key in _FLOAT_KEYS:
        out[key] = _number(v, key, required=not (electron and key == "z_ref"))
    for key in _OPTIONAL_FLOAT_KEYS:
        if not (electron and key in PHOTON_ONLY):
            out[key] = _number(v, key, required=False)
    if electron:
        out["ssd_cm"] = out.pop("distance_cm")
        for key in ("r50", "i50", "cavity_radius_mm"):
            out[key] = _number(v, key, required=False)
        if out["r50"] is None and out["i50"] is None:
            raise ValueError("Beam quality: enter R50 (or R50,ion from the depth-ionization curve)")
        for key in ("applicator", "calibration_method"):
            out[key] = str(v[key]).strip()
    else:
        out["fff"] = bool(v["fff"])
        out["tpr2010"] = _number(v, "tpr2010")
        out["setup"] = v["setup"]
    out["chamber"] = str(v["chamber"]).strip()
    if not out["chamber"]:
        raise ValueError("Chamber model: please choose a chamber")
    out["ndw"] = _number(v, "ndw")
    out["reading_unit"] = v["reading_unit"]
    out["ndw_unit"] = f"{v['ndw_dose_unit']}/{v['reading_unit']}"
    q = str(v["calibration_quality"]).strip()
    out["calibration_quality"] = q or "Co-60"
    out["p0_kpa"] = pressure_to_kpa(_number(v, "p0"), v["p0_unit"])
    out["user_polarity"] = v["user_polarity"]
    out["beam_type"] = v["beam_type"]
    out["ks_method"] = v["ks_method"]

    m1, m2, m3 = (_column(v, c) for c in READING_COLUMNS)
    if not m1:
        raise ValueError("Readings: enter at least one reading M1 at V1 and the user polarity")
    out["readings"] = m1
    if m2:
        out["readings_minus" if v["user_polarity"] == "+" else "readings_plus"] = m2
    out["v1"] = _number(v, "v1", required=bool(m3))
    out["v2"] = _number(v, "v2", required=bool(m3))
    out["polarizing_voltage"] = out["v1"]
    if m3:
        out["readings_v2"] = m3
    temps = _column(v, "t")
    pressures = _column(v, "p")
    if not temps:
        raise ValueError("Temperature: enter at least one reading")
    if not pressures:
        raise ValueError("Pressure: enter at least one reading")
    out["temperature_c"] = temps if len(temps) > 1 else temps[0]
    kpa = [pressure_to_kpa(p, v["pressure_unit"]) for p in pressures]
    out["pressure_kpa"] = kpa if len(kpa) > 1 else kpa[0]
    if electron or v["setup"] == "SSD":
        out["pdd_zref"] = _number(v, "pdd_zref", required=False)
    else:
        out["tmr_zref"] = _number(v, "tmr_zref", required=False)
    if out["kq_override"] is None:
        out["kq_source"] = ""
    return out


def _g(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.10g}"
    return str(value)


def form_from_inputs(cal: PhotonCalibration | ElectronCalibration,
                     pressure_unit: str = "kPa") -> tuple[dict[str, Any], list[str]]:
    """Form values for an existing calibration, plus notes on anything the form cannot show."""
    notes: list[str] = []
    electron = isinstance(cal, ElectronCalibration)
    values = form_defaults("electron" if electron else "photon")
    d = cal.to_dict()
    if isinstance(cal, ElectronCalibration):
        d["distance_cm"] = cal.ssd_cm
        for key in ("r50", "i50", "applicator", "calibration_method", "cavity_radius_mm"):
            values[key] = _g(d.get(key))
    else:
        values["fff"] = bool(cal.fff)
        values["setup"] = cal.setup
    for key in _TEXT_KEYS:
        values[key] = d.get(key) or ""
    values["date"] = d.get("date") or ""
    for key in ("tpr2010", "ndw", *_FLOAT_KEYS, *_OPTIONAL_FLOAT_KEYS, "pdd_zref", "tmr_zref", "v1", "v2"):
        values[key] = _g(d.get(key))
    for key in ("reading_unit", "user_polarity", "beam_type", "ks_method"):
        values[key] = d[key]
    chamber = cal.chamber
    try:
        values["chamber"] = (get_electron_chamber(chamber) if electron else get_chamber(chamber)).name  # type: ignore[arg-type]
    except ChamberNotFound:
        values["chamber"] = str(chamber)
    dose, _, _ = cal.ndw_unit_label().partition("/")
    values["ndw_dose_unit"] = {"gy": "Gy", "cgy": "cGy", "mgy": "mGy"}.get(dose.strip().lower(), "Gy")
    values["calibration_quality"] = _g(cal.calibration_quality)
    unit = pressure_unit if pressure_unit in PRESSURE_UNITS else "kPa"
    per = pressure_to_kpa(1.0, unit)
    values["pressure_unit"] = values["p0_unit"] = unit
    values["p0"] = f"{cal.p0_kpa / per:.6g}"

    def put(prefix: str, series: list[float] | None, what: str, digits: int | None = None) -> None:
        series = series or []
        if len(series) > N_ROWS:
            notes.append(f"Only the first {N_ROWS} {what} are shown.")
        for k, x in enumerate(series[:N_ROWS]):
            values[f"{prefix}_{k}"] = _g(x) if digits is None else f"{x:.{digits}f}"

    readings = _as_list(cal.readings)
    every = [x for series in (cal.readings, cal.readings_plus, cal.readings_minus, cal.readings_v2)
             for x in (_as_list(series) or [])]
    digits = decimals(every, minimum=2)
    put("m1", readings, "readings M1", digits)
    opposite = _as_list(cal.readings_minus if cal.user_polarity == "+" else cal.readings_plus)
    same = _as_list(cal.readings_plus if cal.user_polarity == "+" else cal.readings_minus)
    put("m2", opposite, "opposite-polarity readings", digits)
    put("m3", _as_list(cal.readings_v2), "readings at V2", digits)
    if same and same != readings:
        notes.append("Separate readings at the user polarity for k_pol are not shown; M1 is used.")
    if cal.readings_v1 is not None and _as_list(cal.readings_v1) != readings:
        notes.append("Separate readings at V1 for k_s are not shown; M1 is used.")
    put("t", cal.temperatures(), "temperatures", decimals(cal.temperatures(), minimum=1))
    shown = [round(p / per, 6) for p in cal.pressures_kpa()]
    put("p", shown, "pressures", decimals(shown, minimum=1))
    if cal.polarizing_voltage and cal.v1 is None:
        values["v1"] = _g(cal.polarizing_voltage)
    return values, notes


def read_input_file(path: str | Path) -> tuple[PhotonCalibration | ElectronCalibration, str]:
    """Load a TOML/JSON input file; also return the pressure unit it used, for display."""
    p = Path(path)
    text = p.read_text(encoding="utf-8")
    raw = json.loads(text) if p.suffix.lower() == ".json" else tomllib.loads(text)
    unit = "kPa"
    for key, value in raw.items():
        if key == "pressure_unit":
            unit = value
        elif isinstance(value, dict) and "pressure_unit" in value:
            unit = value["pressure_unit"]
    return calibration_from_dict(raw), str(unit)


def to_toml(values: dict[str, Any]) -> str:
    """Minimal TOML writer for flat input dictionaries (strings, numbers, booleans, number lists)."""
    lines = [f"# TRS-398 Rev.1 calibration input, saved by trs398 {__version__}"]
    for key, value in values.items():
        if value is None or value == "":
            continue
        if isinstance(value, bool):
            text = "true" if value else "false"
        elif isinstance(value, (int, float)):
            text = repr(float(value)) if isinstance(value, float) else str(value)
        elif isinstance(value, (list, tuple)):
            text = "[" + ", ".join(repr(float(x)) for x in value) + "]"
        else:
            text = json.dumps(str(value), ensure_ascii=False)
        lines.append(f"{key} = {text}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------------------------
# Tk application


def _open_file(path: str) -> None:
    if sys.platform.startswith("win"):
        os.startfile(path)  # type: ignore[attr-defined]  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])  # noqa: S603, S607
    else:
        subprocess.Popen(["xdg-open", path])  # noqa: S603, S607


class App:
    """The main window. ``App(root)`` builds the UI; :meth:`recalculate` runs the worksheet."""

    def __init__(self, root, initial: dict[str, Any] | None = None):
        import tkinter as tk
        from tkinter import ttk

        self.tk, self.ttk = tk, ttk
        self.root = root
        self.result: CalibrationResult | ElectronResult | None = None
        self.calibration: PhotonCalibration | ElectronCalibration | None = None
        self.rows: dict[str, tuple[Any, Any]] = {}  # key -> (label, widget), to adapt the form to the beam
        self.mode = "photon"
        self._stash: dict[str, dict[str, Any]] = {}  # last form values of the other beam type
        self.error: str | None = None
        self._pending = None
        self.path: Path | None = None
        self.logo: Logo | None = None  # printed on the PDF and HTML worksheets
        root.minsize(1120, 720)
        self._style()

        self.vars: dict[str, Any] = {}
        for key, (_, default) in FIELDS.items():
            if key == "notes":
                continue
            self.vars[key] = tk.BooleanVar(value=default) if isinstance(default, bool) else tk.StringVar(value=default)

        self._menu()
        toolbar = ttk.Frame(root, padding=(10, 8, 10, 0))
        toolbar.pack(fill="x")
        for text, mode in (("Photon beam", "photon"), ("Electron beam", "electron")):
            ttk.Radiobutton(toolbar, text=text, value=mode, variable=self.vars["modality"],
                            command=self.switch_modality).pack(side="left", padx=(0, 8))
        ttk.Separator(toolbar, orient="vertical").pack(side="left", fill="y", padx=(2, 10))
        for text, cmd in (("Open…", self.open_dialog), ("Save inputs…", self.save_dialog),
                          ("Export PDF…", self.export_pdf_dialog), ("Export HTML…", self.export_html_dialog)):
            ttk.Button(toolbar, text=text, command=cmd).pack(side="left", padx=(0, 6))
        examples = ttk.Menubutton(toolbar, text="Examples")
        menu = tk.Menu(examples, tearoff=False)
        menu.add_command(label="6 MV, SSD set-up (PTW 30013)", command=lambda: self.load_toml_text(EXAMPLE_SSD))
        menu.add_command(label="10 MV FFF, SAD set-up (FC65-G)", command=lambda: self.load_toml_text(EXAMPLE_FFF))
        menu.add_command(label="12 MeV electrons (PTW Roos)", command=lambda: self.load_toml_text(EXAMPLE_ELECTRON))
        examples["menu"] = menu
        examples.pack(side="left", padx=(0, 6))
        ttk.Button(toolbar, text="New", command=self.clear).pack(side="left")
        ttk.Separator(toolbar, orient="vertical").pack(side="left", fill="y", padx=10)
        ttk.Button(toolbar, text="Output lab…", command=self.open_lab).pack(side="left")

        body = ttk.Panedwindow(root, orient="horizontal")
        body.pack(fill="both", expand=True, padx=10, pady=8)
        left = ttk.Frame(body)
        right = ttk.Frame(body, padding=(10, 0, 0, 0))
        body.add(left, weight=3)
        body.add(right, weight=2)
        self._form(left)
        self._results(right)

        self.status = tk.StringVar(value="Ready")
        bar = ttk.Frame(root, padding=(10, 2))
        bar.pack(fill="x", side="bottom")
        self.status_label = ttk.Label(bar, textvariable=self.status, style="Status.TLabel")
        self.status_label.pack(side="left")
        ttk.Label(bar, text="Not a medical device: verify results independently before clinical use.",
                  style="Muted.TLabel").pack(side="right")

        for key, var in self.vars.items():
            var.trace_add("write", lambda *_: self.schedule())
        try:
            self.logo = saved_logo()
        except LogoError as exc:
            self.status.set(f"The saved logo could not be read: {exc}")
        self._show_logo()
        self.set_values(initial or form_defaults())
        self.recalculate()

    # -- construction -------------------------------------------------------------------------
    def _style(self) -> None:
        style = self.ttk.Style(self.root)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        elif "clam" in style.theme_names():
            style.theme_use("clam")
        base = ("Segoe UI", 10) if sys.platform.startswith("win") else ("TkDefaultFont", 10)
        style.configure("Big.TLabel", font=(base[0], 20, "bold"))
        style.configure("Unit.TLabel", font=(base[0], 9), foreground="#5b6675")
        style.configure("Muted.TLabel", font=(base[0], 9), foreground="#5b6675")
        style.configure("Head.TLabel", font=(base[0], 11, "bold"), foreground="#0b5cad")
        style.configure("Status.TLabel", font=(base[0], 9))
        style.configure("Treeview", rowheight=24)

    def _menu(self) -> None:
        tk = self.tk
        bar = tk.Menu(self.root)
        file = tk.Menu(bar, tearoff=False)
        file.add_command(label="New", command=self.clear, accelerator="Ctrl+N")
        file.add_command(label="Open…", command=self.open_dialog, accelerator="Ctrl+O")
        file.add_command(label="Save inputs…", command=self.save_dialog, accelerator="Ctrl+S")
        file.add_separator()
        file.add_command(label="Export PDF worksheet…", command=self.export_pdf_dialog, accelerator="Ctrl+P")
        file.add_command(label="Export HTML worksheet…", command=self.export_html_dialog)
        file.add_command(label="Logo on the report…", command=self.choose_logo_dialog)
        file.add_separator()
        file.add_command(label="Quit", command=self.root.destroy)
        bar.add_cascade(label="File", menu=file)
        helpm = tk.Menu(bar, tearoff=False)
        helpm.add_command(label="Photon output lab (training)…", command=self.open_lab)
        helpm.add_separator()
        helpm.add_command(label="About", command=self.about)
        bar.add_cascade(label="Help", menu=helpm)
        self.root.config(menu=bar)
        self.root.bind("<Control-n>", lambda e: self.clear())
        self.root.bind("<Control-o>", lambda e: self.open_dialog())
        self.root.bind("<Control-s>", lambda e: self.save_dialog())
        self.root.bind("<Control-p>", lambda e: self.export_pdf_dialog())

    def _entry(self, parent, key: str, row: int, width: int = 22, col: int = 0, kind: str = "entry",
               options: Sequence[str] = (), label: str | None = None):
        ttk = self.ttk
        lab = ttk.Label(parent, text=label if label is not None else FIELDS[key][0])
        lab.grid(row=row, column=col, sticky="w", padx=(0, 8), pady=3)
        if kind == "check":
            w = ttk.Checkbutton(parent, variable=self.vars[key])
        elif kind == "choice":
            w = ttk.Combobox(parent, textvariable=self.vars[key], values=list(options), state="readonly", width=width - 3)
        elif kind == "combo":
            w = ttk.Combobox(parent, textvariable=self.vars[key], values=list(options), width=width - 3)
        else:
            w = ttk.Entry(parent, textvariable=self.vars[key], width=width)
        w.grid(row=row, column=col + 1, sticky="w", pady=3)
        self.rows[key] = (lab, w)
        return w

    def _entry_with_units(self, parent, key: str, row: int, width: int = 14):
        """Label, entry and a frame to its right for unit selectors; returns that frame."""
        ttk = self.ttk
        ttk.Label(parent, text=FIELDS[key][0]).grid(row=row, column=0, sticky="w", padx=(0, 8), pady=3)
        frame = ttk.Frame(parent)
        frame.grid(row=row, column=1, sticky="w", pady=3)
        ttk.Entry(frame, textvariable=self.vars[key], width=width).pack(side="left")
        return frame

    def _group(self, parent, title: str):
        frame = self.ttk.LabelFrame(parent, text=title, padding=(10, 6))
        frame.pack(fill="x", pady=(0, 8))
        return frame

    def _form(self, parent) -> None:
        ttk, tk = self.ttk, self.tk
        nb = ttk.Notebook(parent)
        nb.pack(fill="both", expand=True)
        self.notebook = nb

        # 1. set-up
        tab = ttk.Frame(nb, padding=10)
        nb.add(tab, text="1  Beam & set-up")
        g = self._group(tab, "Treatment unit")
        self._entry(g, "institution", 0, 40)
        self._entry(g, "accelerator", 1)
        self._entry(g, "nominal_energy", 2)
        self._entry(g, "fff", 3, kind="check")
        self._entry(g, "nominal_dose_rate", 4)
        ttk.Label(g, text="Logo on report").grid(row=5, column=0, sticky="w", padx=(0, 8), pady=3)
        frame = ttk.Frame(g)
        frame.grid(row=5, column=1, sticky="w", pady=3)
        ttk.Button(frame, text="Choose…", command=self.choose_logo_dialog).pack(side="left")
        self.logo_remove = ttk.Button(frame, text="Remove", command=self.remove_logo)
        self.logo_remove.pack(side="left", padx=(6, 0))
        self.logo_text = tk.StringVar(value="")
        ttk.Label(frame, textvariable=self.logo_text, style="Muted.TLabel").pack(side="left", padx=(10, 0))
        g = self._group(tab, "Reference conditions")
        self.reference_group = g
        for n, (key, width) in enumerate((("tpr2010", 22), ("r50", 22), ("i50", 22), ("setup", 22), ("distance_cm", 22),
                                          ("field_size_cm", 22), ("applicator", 22), ("z_ref", 22), ("phantom", 22))):
            if key == "setup":
                self._entry(g, key, n, kind="choice", options=("SSD", "SAD"))
            else:
                self._entry(g, key, n, width)
        g = self._group(tab, "Record")
        self._entry(g, "date", 0)
        self._entry(g, "user", 1, 30)
        self._entry(g, "checked_by", 2, 30)

        # 2. chamber
        tab = ttk.Frame(nb, padding=10)
        nb.add(tab, text="2  Chamber & electrometer")
        g = self._group(tab, "Ionization chamber and electrometer")
        self._entry(g, "chamber", 0, 46, kind="combo").configure(postcommand=self._list_chambers, height=20)
        self.chamber_info = tk.StringVar()
        ttk.Label(g, textvariable=self.chamber_info, style="Muted.TLabel", wraplength=430).grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(0, 4))
        self._entry(g, "chamber_serial", 2)
        self._entry(g, "electrometer", 3, 30)
        self._entry(g, "electrometer_serial", 4)
        g = self._group(tab, "Calibration certificate")
        units = self._entry_with_units(g, "ndw", 0)
        ttk.Combobox(units, textvariable=self.vars["ndw_dose_unit"], values=["Gy", "cGy", "mGy"],
                     state="readonly", width=5).pack(side="left", padx=(6, 0))
        ttk.Label(units, text="/").pack(side="left", padx=2)
        ttk.Combobox(units, textvariable=self.vars["reading_unit"], values=["nC", "rdg"],
                     state="readonly", width=5).pack(side="left")
        self._entry(g, "calibration_quality", 1, 14)
        self._entry(g, "calibration_method", 2, 30)
        self._entry(g, "calibration_laboratory", 3, 30)
        self._entry(g, "calibration_date", 4, 14)
        self._entry(g, "t0_c", 5, 14)
        units = self._entry_with_units(g, "p0", 6)
        ttk.Combobox(units, textvariable=self.vars["p0_unit"], values=PRESSURE_UNITS, state="readonly",
                     width=7).pack(side="left", padx=(6, 0))
        self._entry(g, "k_elec", 7, 14)
        self._entry(g, "kpol_at_calibration", 8, 14)

        # 3. readings
        tab = ttk.Frame(nb, padding=10)
        nb.add(tab, text="3  Readings")
        g = self._group(tab, "Measurement")
        self._entry(g, "monitor_units", 0, 10)
        self._entry(g, "user_polarity", 1, 6, kind="choice", options=("+", "-"))
        self._entry(g, "v1", 0, 10, col=2, label="     V1 (V)")
        self._entry(g, "v2", 1, 10, col=2, label="     V2 (V)")
        self._entry(g, "beam_type", 2, 16, kind="choice", options=("pulsed", "pulsed-scanned"))
        g = self._group(tab, "Electrometer readings (same MU each)")
        self.reading_heads = [tk.StringVar() for _ in READING_COLUMNS]
        ttk.Label(g, text="#").grid(row=0, column=0, padx=4)
        for j, var in enumerate(self.reading_heads):
            ttk.Label(g, textvariable=var, justify="center", anchor="center").grid(row=0, column=j + 1, padx=4)
        for k in range(N_ROWS):
            ttk.Label(g, text=str(k + 1)).grid(row=k + 1, column=0, padx=4)
            for j, col in enumerate(READING_COLUMNS):
                ttk.Entry(g, textvariable=self.vars[f"{col}_{k}"], width=14, justify="right").grid(
                    row=k + 1, column=j + 1, padx=4, pady=2)
        self.reading_means = [tk.StringVar() for _ in READING_COLUMNS]
        ttk.Label(g, text="Mean").grid(row=N_ROWS + 1, column=0, padx=4)
        for j, var in enumerate(self.reading_means):
            ttk.Label(g, textvariable=var, anchor="e").grid(row=N_ROWS + 1, column=j + 1, sticky="e", padx=8)
        g = self._group(tab, "Air temperature and pressure (averaged for k_TP)")
        ttk.Label(g, text="#").grid(row=0, column=0, padx=4)
        ttk.Label(g, text="Temperature (°C)").grid(row=0, column=1, padx=4)
        pu = ttk.Frame(g)
        pu.grid(row=0, column=2, padx=4)
        ttk.Label(pu, text="Pressure ").pack(side="left")
        ttk.Combobox(pu, textvariable=self.vars["pressure_unit"], values=PRESSURE_UNITS, state="readonly",
                     width=6).pack(side="left")
        for k in range(N_ROWS):
            ttk.Label(g, text=str(k + 1)).grid(row=k + 1, column=0, padx=4)
            ttk.Entry(g, textvariable=self.vars[f"t_{k}"], width=14, justify="right").grid(row=k + 1, column=1, padx=4, pady=2)
            ttk.Entry(g, textvariable=self.vars[f"p_{k}"], width=14, justify="right").grid(row=k + 1, column=2, padx=4, pady=2)
        self._entry(g, "humidity_pct", N_ROWS + 1, 8, label="Relative humidity (%)")

        # 4. dose and options
        tab = ttk.Frame(nb, padding=10)
        nb.add(tab, text="4  Dose & options")
        g = self._group(tab, "Dose at the depth of dose maximum")
        self._entry(g, "pdd_zref", 0, 10)
        self._entry(g, "tmr_zref", 1, 10)
        self._entry(g, "z_max", 2, 10)
        self._entry(g, "expected_cgy_per_mu", 3, 10)
        self._entry(g, "tolerance_pct", 4, 10)
        g = self._group(tab, "Advanced (leave blank to use the code of practice)")
        self._entry(g, "ks_method", 0, 12, kind="choice", options=("auto", "quadratic", "linear"))
        self._entry(g, "kq_override", 1, 10)
        self._entry(g, "kq_source", 2, 30)
        self._entry(g, "k_s_override", 3, 10)
        self._entry(g, "k_pol_override", 4, 10)
        self._entry(g, "cavity_length_cm", 5, 10)
        self._entry(g, "sdd_cm", 6, 10)
        self._entry(g, "cavity_radius_mm", 7, 10)
        g = self._group(tab, "Notes (printed on the worksheet)")
        self.notes = tk.Text(g, height=4, width=60, wrap="word", font=("Segoe UI", 10) if sys.platform.startswith("win") else None)
        self.notes.pack(fill="x")
        self.notes.bind("<<Modified>>", self._notes_changed)

    def _results(self, parent) -> None:
        ttk, tk = self.ttk, self.tk
        ttk.Label(parent, text="Result", style="Head.TLabel").pack(anchor="w")
        cards = ttk.Frame(parent)
        cards.pack(fill="x", pady=(4, 6))
        self.card_vars = {}
        for n, (key, title) in enumerate((("zref", "Dw,Q(z_ref)  cGy/MU"), ("zmax", "Dw,Q(z_max)  cGy/MU"),
                                           ("dev", "Deviation from expected"))):
            f = ttk.Frame(cards, padding=(8, 4), relief="groove")
            f.grid(row=0, column=n, sticky="nsew", padx=(0, 6))
            cards.columnconfigure(n, weight=1)
            ttk.Label(f, text=title, style="Unit.TLabel").pack(anchor="w")
            var = tk.StringVar(value="–")
            ttk.Label(f, textvariable=var, style="Big.TLabel").pack(anchor="w")
            self.card_vars[key] = var
        self.badge = tk.Label(parent, text="", font=("Segoe UI", 10, "bold"), padx=8, pady=4, anchor="w")
        self.badge.pack(fill="x", pady=(0, 6))

        cols = ("value", "basis")
        self.tree = ttk.Treeview(parent, columns=cols, show="tree headings", height=11)
        self.tree.heading("#0", text="Factor")
        self.tree.heading("value", text="Value")
        self.tree.heading("basis", text="Basis")
        self.tree.column("#0", width=120, stretch=False)
        self.tree.column("value", width=90, anchor="e", stretch=False)
        self.tree.column("basis", width=260)
        self.tree.pack(fill="x")

        ttk.Label(parent, text="Findings", style="Head.TLabel").pack(anchor="w", pady=(10, 2))
        self.findings = tk.Text(parent, height=9, wrap="word", relief="flat", borderwidth=0,
                                background=self.root.cget("background"),
                                font=("Segoe UI", 9) if sys.platform.startswith("win") else None)
        self.findings.tag_configure("warning", foreground="#9a5b00")
        self.findings.tag_configure("info", foreground="#1a5499")
        self.findings.tag_configure("error", foreground="#b3261e")
        self.findings.pack(fill="both", expand=True)
        self.findings.configure(state="disabled")

        buttons = ttk.Frame(parent)
        buttons.pack(fill="x", pady=(6, 0))
        ttk.Button(buttons, text="Export PDF worksheet…", command=self.export_pdf_dialog).pack(side="left")
        ttk.Button(buttons, text="Save inputs…", command=self.save_dialog).pack(side="left", padx=6)

    # -- state ----------------------------------------------------------------------------------
    def values(self) -> dict[str, Any]:
        out = {k: v.get() for k, v in self.vars.items()}
        out["notes"] = self.notes.get("1.0", "end").strip()
        return out

    def set_values(self, values: dict[str, Any]) -> None:
        self._loading = True
        try:
            for key, var in self.vars.items():
                if key in values:
                    var.set(values[key])
            self.notes.delete("1.0", "end")
            self.notes.insert("1.0", values.get("notes", ""))
            self.notes.edit_modified(False)
        finally:
            self._loading = False
        self._adapt_form()
        self.schedule()

    def switch_modality(self) -> None:
        """Photon/Electron button: each beam type keeps its own worksheet, restored exactly as it was left."""
        new = self.vars["modality"].get()
        if new == self.mode:
            return
        current = {**self.values(), "modality": self.mode}
        self._stash[self.mode] = current
        values = self._stash.get(new)
        if values is None:
            values = {**form_defaults(new), **{k: current[k] for k in SESSION_KEYS}}
        self.path = None
        self.set_values(values)
        self.recalculate()

    def _adapt_form(self) -> None:
        """Show the entries, labels and chamber list that belong to the selected beam type."""
        self.mode = mode = self.vars["modality"].get()
        electron = mode == "electron"
        for keys, show in ((PHOTON_ONLY, not electron), (ELECTRON_ONLY, electron)):
            for key in keys:
                for widget in self.rows[key]:
                    widget.grid() if show else widget.grid_remove()
        for key, text in ELECTRON_LABELS.items():
            self.rows[key][0].configure(text=text if electron else FIELDS[key][0])
        self._list_chambers()
        self.reference_group.configure(text=f"Reference conditions (Rev.1 Table {19 if electron else 15})")
        name = f"{self.path.name} — " if self.path else ""
        self.root.title(f"{name}TRS-398 Rev.1 {mode} calibration  ·  trs398 {__version__}")

    def _list_chambers(self) -> None:
        """Fill the chamber list: the whole library, or only what matches the text typed so far."""
        electron = self.mode == "electron"
        library = library_order(electron_chambers() if electron else all_chambers())
        typed = self.vars["chamber"].get().strip()
        if typed and all(c.name != typed for c in library):
            library = (find_electron_chambers(typed, 50) if electron else find_chambers(typed, 50)) or library
        self.rows["chamber"][1].configure(values=[c.name for c in library])

    def _notes_changed(self, _event=None) -> None:
        if self.notes.edit_modified():
            self.notes.edit_modified(False)
            self.schedule()

    def schedule(self) -> None:
        if getattr(self, "_loading", False):
            return
        if self._pending is not None:
            self.root.after_cancel(self._pending)
        self._pending = self.root.after(250, self.recalculate)

    # -- calculation ---------------------------------------------------------------------------
    def recalculate(self) -> CalibrationResult | ElectronResult | None:
        self._pending = None
        values = self.values()
        self._update_headings(values)
        try:
            cal = calibration_from_dict(inputs_from_form(values))
            result = cal.calculate()
        except (ValueError, ChamberNotFound, ZeroDivisionError) as exc:
            self.result, self.calibration, self.error = None, None, str(exc)
            self._show_error(str(exc))
            return None
        self.result, self.calibration, self.error = result, cal, None
        self._show(result)
        return result

    def _update_headings(self, values: dict[str, Any]) -> None:
        pol = values.get("user_polarity", "+")
        other = "-" if pol == "+" else "+"
        v1, v2 = values.get("v1", "").strip() or "V1", values.get("v2", "").strip() or "V2"
        unit = values.get("reading_unit", "nC")
        self.reading_heads[0].set(f"M1 at {pol}{v1} V\nuser polarity ({unit})")
        self.reading_heads[1].set(f"M2 at {other}{v1} V\nfor k_pol ({unit})")
        self.reading_heads[2].set(f"M3 at {pol}{v2} V\nfor k_s ({unit})")
        for var, col in zip(self.reading_means, READING_COLUMNS):
            try:
                series = _column(values, col)
            except ValueError:
                series = []
            var.set(f"{sum(series) / len(series):.4f}" if series else "")
        if values.get("modality") == "electron":
            try:
                e = get_electron_chamber(values.get("chamber", ""))
                if not e.has_kq:
                    self.chamber_info.set(f"{e.type.capitalize()}  ·  no TRS-398 Rev.1 chamber matches: enter kQ,Q0 on tab 4")
                    return
                source = "Table 21" if e.table_qint is not None else "from Table 20"
                route = (f"Co-60 calibration (Table 20) or electron-beam calibration ({source})" if e.in_table20
                         else f"electron-beam or cross-calibration only ({source})")
                self.chamber_info.set((f"Uses the Rev.1 values of the {e.match.summary()}\n" if e.match else "")
                                      + f"{e.type.capitalize()}  ·  {route}" + ("  ·  R50 ≥ 3 g/cm² only" if e.cylindrical else ""))
            except ChamberNotFound as exc:
                self.chamber_info.set(str(exc))
            return
        try:
            ch = get_chamber(values.get("chamber", ""))
            length = f"nominal L = {ch.cavity_length_cm:g} cm" if ch.cavity_length_cm else "no nominal length on file"
            if not ch.has_kq:
                text = f"No TRS-398 Rev.1 chamber matches: enter kQ,Q0 on tab 4  ·  {length}"
            elif ch.match is not None:
                text = f"Uses the Rev.1 Table 16 values of the {ch.match.summary()}  ·  {length}"
            elif ch.in_rev1:
                text = f"TRS-398 Rev.1 Table 16  ·  {length}"
            else:
                text = f"Not in Rev.1 Table 16 — kQ from {ch.source}  ·  {length}"
            if not ch.reference_class:
                text += "  ·  not (yet) shown to be reference class"
            self.chamber_info.set(text)
        except ChamberNotFound as exc:
            self.chamber_info.set(str(exc))

    def _show(self, r: Any) -> None:
        i = r.inputs
        self.card_vars["zref"].set(f"{r.dose_zref_cgy_per_mu:.4f}")
        self.card_vars["zmax"].set("–" if r.dose_zmax_cgy_per_mu is None else f"{r.dose_zmax_cgy_per_mu:.4f}")
        if r.deviation_pct is None:
            self.card_vars["dev"].set("–")
            self.badge.configure(text="Enter PDD(z_ref)" + ("" if self.mode == "electron" else " or TMR(z_ref)")
                                 + " to check the output at z_max",
                                 background="#e9f0fb", foreground="#1a5499")
        else:
            self.card_vars["dev"].set(f"{r.deviation_pct:+.2f} %")
            ok = abs(r.deviation_pct) <= i.tolerance_pct
            self.badge.configure(
                text=(f"Within tolerance (±{i.tolerance_pct:g} %)" if ok else f"OUTSIDE TOLERANCE (±{i.tolerance_pct:g} %)")
                + f"   ·   {r.dose_zref_cgy_per_mu * i.monitor_units:.2f} cGy at z_ref for {i.monitor_units:g} MU",
                background="#e3f4e6" if ok else "#fde8e4", foreground="#176b2e" if ok else "#ad1f17")
        unit = i.reading_unit or "nC"
        rec = r.recombination
        rows = [
            ("k_TP", f"{r.k_tp:.5f}", f"T = {r.temperature_c:.2f} °C, P = {r.pressure_kpa:.3f} kPa"),
            ("k_elec", f"{r.k_elec:.5f}", ""),
            ("k_pol", f"{r.k_pol:.5f}", "entered" if i.k_pol_override is not None else "from ±V1 readings"),
            ("k_s", f"{r.k_s:.5f}", rec.method if rec else ("entered" if i.k_s_override is not None else "not measured")),
            ("M_Q", f"{r.m_q:.6g}", f"{unit}/MU"),
            ("N_D,w,Q0", f"{r.ndw_gy:.6g}", f"Gy/{unit}"),
            ("k_Q,Q0", f"{r.kq:.4f}", r.kq_method),
        ]
        if r.match is not None:
            rows.append(("  values of", r.match.grade, f"{r.match.chamber_name}, TRS-398 Rev.1"))
        if r.modality == "electron":
            rows.insert(0, ("z_ref", f"{r.z_ref:.2f}", f"g/cm², R50 = {r.r50:.3f} g/cm²"
                            + (f"; chamber axis at {r.z_chamber:.2f}" if r.chamber.cylindrical else "")))
            if r.kq_qint_user is not None:
                rows.append(("  kQ,Qint", f"{r.kq_qint_user:.4f}", f"at Q; {r.kq_qint_calibration:.4f} at Q0"))
            if r.kq_fit_published is not None:
                rows.append(("  Eq. (98)/(99)", f"{r.kq_fit_published:.4f}", "Table 47 parameters (check)"))
            self._fill(r, rows)
            return
        rows.insert(4, ("k_vol", f"{r.k_vol:.5f}",
                        f"FFF, L = {r.cavity_length_cm:g} cm, SDD = {r.sdd_cm:g} cm" if i.fff else "WFF beam"))
        if r.kq_table is not None:
            rows.append(("  Table 16", f"{r.kq_table:.4f}", "linear interpolation (check)"))
        if r.kq_similar is not None:
            rows.append(("  similar", f"{r.kq_similar[1]:.4f}", f"{r.kq_similar[0]} (check)"))
        if r.kq_legacy_2000 is not None:
            rows.append(("  TRS-398 2000", f"{r.kq_legacy_2000:.4f}", f"superseded; Rev.1 changes Dw by {r.legacy_dose_change_pct:+.2f} %"))
        self._fill(r, rows)

    def _fill(self, r: Any, rows: list[tuple[str, str, str]]) -> None:
        self.tree.delete(*self.tree.get_children())
        for name, value, basis in rows:
            self.tree.insert("", "end", text=name, values=(value, basis))
        self._set_findings([(f.level, f.message) for f in r.findings] or [("info", "No findings.")])
        warnings = len(r.warnings)
        self.status.set(f"Calculated  ·  {len(r.findings)} finding(s), {warnings} warning(s)")
        self.status_label.configure(foreground="#176b2e" if not warnings else "#9a5b00")

    def _show_error(self, message: str) -> None:
        for var in self.card_vars.values():
            var.set("–")
        self.badge.configure(text="Waiting for valid inputs", background="#f1f3f6", foreground="#5b6675")
        self.tree.delete(*self.tree.get_children())
        self._set_findings([("error", message)])
        # the full text is under Findings; a long line here would stretch the window
        self.status.set(message if len(message) <= 110 else message[:107].rstrip() + "...")
        self.status_label.configure(foreground="#b3261e")

    def _set_findings(self, items: list[tuple[str, str]]) -> None:
        self.findings.configure(state="normal")
        self.findings.delete("1.0", "end")
        for level, message in items:
            self.findings.insert("end", f"{level.upper()}  ", (level,))
            self.findings.insert("end", message + "\n\n")
        self.findings.configure(state="disabled")

    # -- files ------------------------------------------------------------------------------------
    def load_toml_text(self, text: str) -> None:
        raw = tomllib.loads(text)
        unit = next((v["pressure_unit"] for v in raw.values() if isinstance(v, dict) and "pressure_unit" in v), "kPa")
        values, _ = form_from_inputs(calibration_from_dict(raw), unit)
        self.path = None
        self.set_values(values)
        self.recalculate()

    def open_path(self, path: str | Path) -> list[str]:
        cal, unit = read_input_file(path)
        values, notes = form_from_inputs(cal, unit)
        self.path = Path(path)
        self.set_values(values)
        self.recalculate()
        return notes

    def open_dialog(self) -> None:
        from tkinter import filedialog, messagebox

        path = filedialog.askopenfilename(title="Open calibration input",
                                          filetypes=[("Calibration input", "*.toml *.json"), ("All files", "*.*")])
        if not path:
            return
        try:
            notes = self.open_path(path)
        except Exception as exc:  # noqa: BLE001 - show any problem with the file
            messagebox.showerror("Could not open the file", str(exc), parent=self.root)
            return
        if notes:
            messagebox.showinfo("Opened with notes", "\n".join(notes), parent=self.root)

    def save_inputs(self, path: str | Path) -> None:
        inputs = inputs_from_form(self.values())
        p = Path(path)
        if p.suffix.lower() == ".json":
            p.write_text(json.dumps(inputs, indent=2), encoding="utf-8")
        else:
            p.write_text(to_toml(inputs), encoding="utf-8")

    def save_dialog(self) -> None:
        from tkinter import filedialog, messagebox

        path = filedialog.asksaveasfilename(title="Save calibration input", defaultextension=".toml",
                                            initialfile=self._stem() + "_inputs.toml",
                                            filetypes=[("TOML", "*.toml"), ("JSON", "*.json")])
        if not path:
            return
        try:
            self.save_inputs(path)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Could not save", str(exc), parent=self.root)
            return
        self.status.set(f"Saved {path}")

    def export_pdf(self, path: str | Path) -> Path:
        result = self.recalculate()
        if result is None:
            raise ValueError(self.error or "The inputs are incomplete")
        p = Path(path)
        p.write_bytes(report.to_pdf(result, logo=self.logo))
        return p

    # -- logo -------------------------------------------------------------------------------------
    def set_logo(self, source: str | Path | bytes) -> Logo:
        """Use ``source`` (PNG or JPEG) on every worksheet from now on, also after a restart."""
        logo = load_logo(source)
        self.logo = logo
        self._show_logo()
        try:
            save_logo(logo)
        except OSError as exc:
            self.status.set(f"Logo set for this session only: it could not be saved ({exc.strerror or exc}).")
        else:
            self.status.set(f"Logo: {logo.describe()}. It is printed on every PDF and HTML worksheet until you remove it.")
        return logo

    def remove_logo(self) -> None:
        self.logo = None
        try:
            forget_logo()
        except OSError:
            pass
        self._show_logo()
        self.status.set("Logo removed from the worksheets.")

    def _show_logo(self) -> None:
        if self.logo is None:
            self.logo_text.set("none: PNG or JPEG, printed at the top of the PDF and HTML")
            self.logo_remove.state(["disabled"])
        else:
            text = self.logo.describe()
            self.logo_text.set(text if len(text) <= 48 else "…" + text[-47:])
            self.logo_remove.state(["!disabled"])

    def choose_logo_dialog(self) -> None:
        from tkinter import filedialog, messagebox

        path = filedialog.askopenfilename(title="Logo for the report", parent=self.root,
                                          filetypes=[("PNG or JPEG image", "*.png *.jpg *.jpeg"), ("All files", "*.*")])
        if not path:
            return
        try:
            self.set_logo(path)
        except LogoError as exc:
            messagebox.showerror("Cannot use this logo", str(exc), parent=self.root)

    def export_pdf_dialog(self) -> None:
        self._export_dialog("pdf")

    def export_html_dialog(self) -> None:
        self._export_dialog("html")

    def _export_dialog(self, kind: str) -> None:
        from tkinter import filedialog, messagebox

        if self.recalculate() is None:
            messagebox.showwarning("Cannot export yet", self.error or "The inputs are incomplete", parent=self.root)
            return
        ext = ".pdf" if kind == "pdf" else ".html"
        path = filedialog.asksaveasfilename(title=f"Export {kind.upper()} worksheet", defaultextension=ext,
                                            initialfile=self._stem() + "_TRS398" + ext,
                                            filetypes=[(kind.upper(), "*" + ext)])
        if not path:
            return
        try:
            if kind == "pdf":
                self.export_pdf(path)
            else:
                Path(path).write_text(report.to_html(self.result, logo=self.logo), encoding="utf-8")
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Could not export", str(exc), parent=self.root)
            return
        self.status.set(f"Exported {path}")
        if messagebox.askyesno("Worksheet exported", f"Saved {Path(path).name}.\n\nOpen it now?", parent=self.root):
            try:
                _open_file(path)
            except OSError as exc:
                messagebox.showerror("Could not open", str(exc), parent=self.root)

    def _stem(self) -> str:
        v = self.values()
        parts = [v.get("accelerator", ""), v.get("nominal_energy", ""), v.get("date", "")]
        stem = "_".join(p.strip().replace(" ", "") for p in parts if p and p.strip())
        return "".join(ch for ch in stem if ch.isalnum() or ch in "-_.") or "calibration"

    def clear(self) -> None:
        self.path = None
        self.set_values(form_defaults(self.mode))

    def open_lab(self) -> Path | None:
        """Open the photon output lab, a training simulation, in the browser."""
        from tkinter import messagebox

        from .lab import open_lab

        try:
            path = open_lab()
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Could not open the lab", str(exc), parent=self.root)
            return None
        self.status.set("Output lab opened in your browser. Open its downloaded inputs here with Open….")
        return path

    def about(self) -> None:
        from tkinter import messagebox

        messagebox.showinfo(
            "About",
            f"trs398 {__version__}\n\nAbsorbed dose to water in high-energy photon and electron "
            "beams following IAEA TRS-398 Rev.1 (2024).\n\nPhoton kQ: Rev.1 Table 16 / Eq. (34) (Andreo et al. 2020); "
            "SNC600c/SNC125c from Alissa et al. 2022.\nElectron kQ: Rev.1 Tables 20 and 21.\n\nNot a medical device. Verify every result "
            "against the official IAEA publication and an independent calculation before clinical use.",
            parent=self.root)


def main(argv: Sequence[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        import tkinter as tk
    except ImportError:
        print("The desktop app needs Tkinter (on Linux: install the python3-tk package).", file=sys.stderr)
        return 1
    if sys.platform.startswith("win"):
        try:  # crisp text on high-DPI screens
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    root = tk.Tk()
    app = App(root)
    if argv:
        try:
            app.open_path(argv[0])
        except Exception as exc:  # noqa: BLE001
            from tkinter import messagebox

            messagebox.showerror("Could not open the file", str(exc), parent=root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
