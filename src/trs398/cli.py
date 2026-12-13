"""Command line interface: ``trs398 <command>``. Run ``trs398 --help`` for the list."""

from __future__ import annotations

import argparse
import json
import sys
import tomllib
from pathlib import Path
from typing import Any, Callable, Sequence

from . import __version__, clinical, report
from .beam_quality import kq_q0_from_intermediate, tpr2010_from_pdd10, tpr2010_from_pdd2010
from .calibration import PhotonCalibration
from .chambers import Chamber, ChamberNotFound, all_chambers, find_chambers, get_chamber, library_order
from .corrections import k_pol, k_s, k_tp, k_vol_fff, k_vol_generic_table
from .electrons import (
    CYLINDRICAL_R50_MIN,
    R50_MAX,
    ElectronCalibration,
    ElectronChamber,
    calibration_from_dict,
    cross_calibrate,
    electron_chambers,
    find_electron_chambers,
    get_electron_chamber,
    r50_from_i50,
    z_ref_electron,
)
from .logo import load_logo
from .units import PRESSURE_UNITS, pressure_to_kpa

EXAMPLE_SSD = """\
# TRS-398 Rev.1 high-energy photon calibration -- example input (6 MV, SSD set-up)
# Run:  trs398 calibrate -i this_file.toml --html report.html

[unit]
accelerator = "Linac 1"
nominal_energy = "6 MV"
tpr2010 = 0.668
setup = "SSD"            # "SSD" or "SAD"
distance_cm = 100.0
field_size_cm = 10.0
z_ref = 10.0
user = ""
date = ""

[chamber]
chamber = "PTW 30013"    # model name, number or alias, e.g. "NE2571", "FC65-G", "30013"
chamber_serial = ""
electrometer = ""
ndw = 5.330e-2           # N_D,w,Q0 in Gy/nC (Gy/rdg if reading_unit = "rdg")
reading_unit = "nC"
calibration_quality = "Co-60"   # or the TPR20,10 of the calibration photon beam
t0_c = 20.0
p0_kpa = 101.325
user_polarity = "+"
k_elec = 1.0

[readings]
readings = [12.421, 12.425, 12.423]   # at V1, user polarity
monitor_units = 100
temperature_c = 22.4
pressure = 100.62
pressure_unit = "kPa"    # kPa, hPa, mbar, mmHg ...
humidity_pct = 45

[polarity]
readings_plus = [12.423]
readings_minus = [12.437]

[recombination]
v1 = 300
v2 = 100
readings_v2 = [12.325]
beam_type = "pulsed"     # "pulsed" or "pulsed-scanned"

[dose_max]
pdd_zref = 66.8          # percent, SSD set-up
z_max = 1.5
expected_cgy_per_mu = 1.0
tolerance_pct = 2.0
"""

EXAMPLE_FFF = """\
# TRS-398 Rev.1 example input: 10 MV FFF beam, SAD (isocentric) set-up
[unit]
accelerator = "Linac 2"
nominal_energy = "10 MV FFF"
fff = true
tpr2010 = 0.706
setup = "SAD"
distance_cm = 100.0

[chamber]
chamber = "FC65-G"
ndw = 4.810e-2
calibration_quality = "Co-60"

[readings]
readings = [32.414, 32.419, 32.416]
monitor_units = 200
temperature_c = 21.2
pressure = 1008.4
pressure_unit = "hPa"

[polarity]
readings_plus = [32.416]
readings_minus = [32.437]

[recombination]
v1 = 300
v2 = 100
readings_v2 = [32.151]
beam_type = "pulsed"

[dose_max]
tmr_zref = 0.7830        # fraction, SAD set-up
expected_cgy_per_mu = 1.0
"""


EXAMPLE_ELECTRON = """\
# TRS-398 Rev.1 worksheet inputs: 12 MeV electrons, plane-parallel chamber calibrated in 60Co (Table 20).
# Illustrative numbers, not a real measurement.
modality = "electron"

[beam]
accelerator = "Example linac"
nominal_energy = "12 MeV"
r50 = 5.02                  # g/cm2, from the depth-dose curve (or give i50 from depth ionization)
ssd_cm = 100
field_size_cm = 10
applicator = "10 x 10 applicator"
nominal_dose_rate = 300
phantom = "Water tank"
date = "2026-12-01"

[chamber]
chamber = "PTW 34001 Roos"
ndw = 0.0835                # Gy/nC, 60Co calibration
calibration_quality = "Co-60"
calibration_date = "2025-06-10"
polarizing_voltage = 200
user_polarity = "+"

[readings]
monitor_units = 100
readings = [12.792, 12.796, 12.794]
temperature_c = 21.6
pressure = 1002.0
pressure_unit = "hPa"
readings_minus = [12.812, 12.810, 12.814]
v1 = 200
v2 = 50
readings_v2 = [12.581, 12.584, 12.582]
beam_type = "pulsed"

[dose]
pdd_zref = 99.8             # percent, at z_ref = 0.6 R50 - 0.1 = 2.91 g/cm2
z_max = 2.7
expected_cgy_per_mu = 1.0
tolerance_pct = 2.0
"""


# --------------------------------------------------------------------------------------------
# input helpers


def load_input(path: str | Path) -> PhotonCalibration | ElectronCalibration:
    """Read a TOML or JSON input file (photon or electron, see :func:`calibration_from_dict`)."""
    p = Path(path)
    text = p.read_text(encoding="utf-8")
    if p.suffix.lower() == ".json":
        values = json.loads(text)
    else:
        values = tomllib.loads(text)
    return calibration_from_dict(values)


def _parse_list(text: str) -> list[float]:
    parts = text.replace(",", " ").replace(";", " ").split()
    return [float(p) for p in parts]


class _Prompter:
    """Small validated-input helper for the interactive wizard."""

    def __init__(self, inp: Callable[[str], str] = input, out=sys.stdout):
        self.inp = inp
        self.out = out

    def say(self, text: str = "") -> None:
        print(text, file=self.out)

    def ask(self, prompt: str, cast: Callable[[str], Any] = str, default: Any = None,
            check: Callable[[Any], str | None] | None = None, allow_blank: bool = False) -> Any:
        suffix = f" [{default}]" if default not in (None, "") else ""
        while True:
            raw = self.inp(f"{prompt}{suffix}: ").strip()
            if not raw:
                if default is not None:
                    return default
                if allow_blank:
                    return None
                self.say("  Please enter a value.")
                continue
            try:
                value = cast(raw)
            except (ValueError, TypeError):
                self.say("  That doesn't look right, please try again.")
                continue
            problem = check(value) if check else None
            if problem:
                self.say(f"  {problem}")
                continue
            return value

    def yes(self, prompt: str, default: bool = True) -> bool:
        d = "Y/n" if default else "y/N"
        while True:
            raw = self.inp(f"{prompt} [{d}]: ").strip().lower()
            if not raw:
                return default
            if raw in ("y", "yes"):
                return True
            if raw in ("n", "no"):
                return False

    def choose(self, prompt: str, options: Sequence[str], default: str) -> str:
        opts = "/".join(options)
        return self.ask(f"{prompt} ({opts})", str, default,
                        check=lambda v: None if v in options else f"Choose one of: {opts}")

    def kq_if_needed(self, chamber: Any) -> dict[str, Any]:
        """Say whose kQ is used, or ask for kQ when no Rev.1 chamber matches."""
        if chamber.match is None:
            return {}
        self.say(f"  {chamber.match_note()}")
        if chamber.has_kq:
            return {}
        return {"kq_override": self.ask("kQ,Q0 of this chamber at your beam quality", float,
                                        check=lambda v: None if 0.8 < v < 1.2 else "Expected 0.8-1.2"),
                "kq_source": self.ask("Source of this kQ,Q0", default="")}

    def chamber(self, electron: bool = False) -> Any:
        hint = "Roos, NACP-02, NE2571" if electron else "PTW 30013, NE2571, FC65-G"
        while True:
            query = self.ask(f"Ionization chamber model (e.g. {hint}; 'list' for all)")
            options: list[Chamber] | list[ElectronChamber]
            if query.strip().lower() == "list":
                options = library_order(electron_chambers() if electron else all_chambers())
            else:
                try:
                    return get_electron_chamber(query) if electron else get_chamber(query)
                except ChamberNotFound as exc:
                    options = exc.suggestions
                    if not options:
                        self.say(f"  {exc} Type 'list' to see all chambers.")
                        continue
            if len(options) == 1:
                if self.yes(f"  Did you mean {options[0].name}?"):
                    return options[0]
                continue
            self.say("  Several chambers match:")
            for n, ch in enumerate(options, 1):
                self.say(f"   {n:2d}. {ch.name}")
            pick = self.ask("  Number (Enter to search again)", int, allow_blank=True,
                            check=lambda v: None if 1 <= v <= len(options) else "Out of range")
            if pick:
                return options[pick - 1]


def _ask_measurement(p: _Prompter, unit: str, polarity: str, v1_default: float = 300.0,
                     v2_default: float = 100.0) -> dict[str, Any]:
    """Worksheet section 3, common to photons and electrons."""
    pos = lambda v: None if v > 0 else "Must be positive"  # noqa: E731
    p.say("\n3. Dosimeter readings")
    readings = p.ask(f"Readings at V1, user polarity ({unit}, separate with spaces)", _parse_list,
                     check=lambda v: None if v and all(x != 0 for x in v) else "Enter one or more non-zero readings")
    mu = p.ask("Monitor units per reading", float, 100.0, pos)
    temp = p.ask("Temperature (C)", float, check=lambda v: None if 0 <= v <= 50 else "Degrees Celsius, please")
    p_unit = p.choose("Pressure unit", ["kPa", "hPa", "mbar", "mmHg"], "kPa")
    press = pressure_to_kpa(p.ask(f"Pressure ({p_unit})", float, check=pos), p_unit)
    rh = p.ask("Relative humidity % (Enter to skip)", float, allow_blank=True)
    other = "-" if polarity == "+" else "+"
    opp = p.ask(f"Readings at {other}V1 for the polarity correction (Enter to skip)", _parse_list, allow_blank=True)
    v1 = p.ask("Normal polarizing voltage V1 (V, magnitude)", float, v1_default, pos)
    v2 = p.ask("Reduced polarizing voltage V2 (V)", float, v2_default, lambda v: None if 0 < v < v1 else "Must be below V1")
    rv2 = p.ask(f"Readings at V2 ({unit}, same MU; Enter to skip)", _parse_list, allow_blank=True)
    beam_type = p.choose("Beam type", ["pulsed", "pulsed-scanned"], "pulsed")
    return dict(readings=readings, monitor_units=mu, temperature_c=temp, pressure_kpa=press, humidity_pct=rh,
                readings_plus=readings if polarity == "+" else opp, readings_minus=opp if polarity == "+" else readings,
                v1=v1, v2=v2, readings_v2=rv2, beam_type=beam_type)


def interactive_electron(inp: Callable[[str], str] = input, out=sys.stdout) -> ElectronCalibration:
    """Guided entry of an electron-beam calibration (Rev.1 Chapter 7)."""
    p = _Prompter(inp, out)
    pos = lambda v: None if v > 0 else "Must be positive"  # noqa: E731
    depth = lambda v: None if 0.5 <= v <= 20 else "A depth in g/cm2 (about 1-10), not the energy in MeV"  # noqa: E731
    p.say("TRS-398 Rev.1 - absorbed dose to water in a high-energy electron beam")
    p.say("Press Enter to accept the value in [brackets].\n")

    p.say("1. Treatment unit and reference conditions")
    accelerator = p.ask("Accelerator name", default="")
    energy = p.ask("Nominal energy label (e.g. 12 MeV)", default="")
    r50 = i50 = None
    if p.yes("Do you have R50 from a depth-dose curve?", default=True):
        r50 = quality = p.ask("R50 (g/cm2)", float, check=depth)
    else:
        i50 = p.ask("R50,ion from the depth-ionization curve (g/cm2)", float, check=depth)
        quality = r50_from_i50(i50)
    p.say(f"  R50 = {quality:.2f} g/cm2: measure at z_ref = 0.6 R50 - 0.1 = {z_ref_electron(quality):.2f} g/cm2, SSD 100 cm")
    ssd = p.ask("SSD (cm)", float, 100.0, pos)
    field_size = p.ask("Field size at the phantom surface (cm)", float, 10.0, pos)

    p.say("\n2. Ionization chamber and electrometer")
    while True:
        chamber = p.chamber(electron=True)
        if not (chamber.cylindrical and quality < CYLINDRICAL_R50_MIN):
            break
        p.say(f"  Rev.1 requires a plane-parallel chamber for R50 < {CYLINDRICAL_R50_MIN:g} g/cm2.")
    p.say(f"  -> {chamber.name} ({chamber.type})")
    entered = p.kq_if_needed(chamber)
    unit = p.choose("Reading unit", ["nC", "rdg"], "nC")
    dose_unit = p.choose("Unit of N_D,w,Q0 on the certificate", ["Gy", "cGy", "mGy"], "Gy")
    ndw = p.ask(f"N_D,w,Q0 from the certificate ({dose_unit}/{unit})", float, check=pos)
    cal_q: Any = "Co-60"
    electron_only = chamber.has_kq and not chamber.in_table20
    if electron_only:
        p.say(f"  Rev.1 has no 60Co kQ for the {chamber.name}: it must be calibrated in an electron beam.")
    if electron_only or not p.yes("Calibrated in 60Co?", default=True):
        cal_q = p.ask("R50 of the electron beam it was calibrated or cross-calibrated in (g/cm2)", float, check=depth)
    t0 = p.ask("Reference temperature T0 on the certificate (C)", float, 20.0)
    p0 = p.ask("Reference pressure P0 on the certificate (kPa)", float, 101.325, pos)
    k_elec = p.ask("Electrometer calibration factor k_elec (1 if calibrated with the chamber)", float, 1.0, pos)
    polarity = p.choose("Polarity used for measurements", ["+", "-"], "+")
    v1, v2 = (300.0, 100.0) if chamber.cylindrical else (200.0, 50.0)
    measured = _ask_measurement(p, unit, polarity, v1, v2)

    p.say("\n5. Dose at z_max")
    pdd = p.ask("PDD at z_ref (%, Enter to skip)", float, allow_blank=True)
    expected = p.ask("Expected output at z_max (cGy/MU)", float, 1.0, pos)
    return ElectronCalibration(
        chamber=chamber, ndw=ndw, r50=r50, i50=i50, accelerator=accelerator, nominal_energy=energy,
        ssd_cm=ssd, field_size_cm=field_size, reading_unit=unit, ndw_unit=f"{dose_unit}/{unit}",
        calibration_quality=cal_q, t0_c=t0, p0_kpa=p0, k_elec=k_elec, user_polarity=polarity,
        pdd_zref=pdd, expected_cgy_per_mu=expected, **entered, **measured)


def interactive(inp: Callable[[str], str] = input, out=sys.stdout) -> PhotonCalibration:
    """Guided entry of a calibration, section by section as on the Rev.1 worksheet."""
    p = _Prompter(inp, out)
    pos = lambda v: None if v > 0 else "Must be positive"  # noqa: E731
    p.say("TRS-398 Rev.1 - absorbed dose to water in a high-energy photon beam")
    p.say("(For an electron beam, run: trs398 calibrate --electron)")
    p.say("Press Enter to accept the value in [brackets].\n")

    p.say("1. Treatment unit and reference conditions")
    accelerator = p.ask("Accelerator name", default="")
    energy = p.ask("Nominal energy label (e.g. 6 MV)", default="")
    fff = p.yes("Flattening-filter-free (FFF) beam?", default=False)
    if p.yes("Do you have TPR20,10 measured directly?", default=True):
        tpr = p.ask("TPR20,10", float, check=lambda v: None if 0.5 <= v <= 0.86 else "Expected 0.55-0.85")
    else:
        pdd10 = p.ask("PDD(10) in % (10x10, SSD 100)", float, check=lambda v: None if 50 < v < 95 else "Percent, 55-90")
        tpr = round(tpr2010_from_pdd10(pdd10), 3)
        p.say(f"  Estimated TPR20,10 = {tpr:.3f} (measure it directly when you can)")
    setup = p.choose("Set-up", ["SSD", "SAD"], "SSD")
    distance = p.ask(f"{setup} (cm)", float, 100.0, pos)

    p.say("\n2. Ionization chamber and electrometer")
    chamber = p.chamber()
    p.say(f"  -> {chamber.name}" + ("" if chamber.reference_class else f"  (note: {chamber.note})"))
    entered = p.kq_if_needed(chamber)
    unit = p.choose("Reading unit", ["nC", "rdg"], "nC")
    dose_unit = p.choose("Unit of N_D,w,Q0 on the certificate", ["Gy", "cGy", "mGy"], "Gy")
    ndw = p.ask(f"N_D,w,Q0 from the certificate ({dose_unit}/{unit})", float, check=pos)
    cal_q: Any = "Co-60"
    if not p.yes("Calibrated in 60Co?", default=True):
        cal_q = p.ask("TPR20,10 of the calibration beam", float, check=lambda v: None if 0.55 <= v <= 0.85 else "Expected 0.55-0.85")
    t0 = p.ask("Reference temperature T0 on the certificate (C)", float, 20.0)
    p0 = p.ask("Reference pressure P0 on the certificate (kPa)", float, 101.325, pos)
    k_elec = p.ask("Electrometer calibration factor k_elec (1 if calibrated with the chamber)", float, 1.0, pos)
    polarity = p.choose("Polarity used for measurements", ["+", "-"], "+")

    measured = _ask_measurement(p, unit, polarity)
    cavity = None
    if fff and chamber.cavity_length_cm is None:
        cavity = p.ask("Cavity length of the chamber (cm), for k_vol", float, check=pos)

    p.say("\n5. Dose at z_max")
    pdd = tmr = None
    if setup == "SSD":
        pdd = p.ask("PDD at 10 g/cm2 for 10x10 (%, Enter to skip)", float, allow_blank=True)
    else:
        tmr = p.ask("TMR at 10 g/cm2 for 10x10 (fraction, Enter to skip)", float, allow_blank=True)
    expected = p.ask("Expected output at z_max (cGy/MU)", float, 1.0, pos)

    return PhotonCalibration(
        tpr2010=tpr, chamber=chamber, ndw=ndw, accelerator=accelerator, nominal_energy=energy,
        fff=fff, setup=setup, distance_cm=distance, reading_unit=unit, calibration_quality=cal_q,
        t0_c=t0, p0_kpa=p0, k_elec=k_elec, user_polarity=polarity, ndw_unit=f"{dose_unit}/{unit}", cavity_length_cm=cavity,
        pdd_zref=pdd, tmr_zref=tmr, expected_cgy_per_mu=expected, **entered, **measured,
    )


# --------------------------------------------------------------------------------------------
# commands


def cmd_calibrate(args: argparse.Namespace) -> int:
    logo = load_logo(args.logo) if args.logo else None
    if logo is not None and not (args.pdf or args.html):
        print("note: --logo is used only with --pdf or --html", file=sys.stderr)
    cal = load_input(args.input) if args.input else interactive_electron() if args.electron else interactive()
    result = cal.calculate()
    if not args.quiet:
        print(report.to_text(result))
    for path, render in ((args.html, lambda r: report.to_html(r, logo=logo)), (args.markdown, report.to_markdown),
                         (args.json, report.to_json)):
        if path:
            Path(path).write_text(render(result), encoding="utf-8")
            print(f"wrote {path}", file=sys.stderr)
    if args.pdf:
        Path(args.pdf).write_bytes(report.to_pdf(result, logo=logo))
        print(f"wrote {args.pdf}", file=sys.stderr)
    if args.save_input:
        Path(args.save_input).write_text(json.dumps(cal.to_dict(), indent=2, default=str), encoding="utf-8")
        print(f"wrote {args.save_input}", file=sys.stderr)
    return 2 if (args.strict and result.warnings) else 0


def _print_matched(chambers: Sequence[Any]) -> None:
    """The chambers that have no kQ of their own, with the Rev.1 chamber whose values are used."""
    matched = library_order(c for c in chambers if c.match is not None)
    if matched:
        print("\nNo values of their own in TRS-398 Rev.1: the values of the closest listed chamber are used")
        head = f"{'Chamber':42s} Rev.1 chamber used"
        print(head + "\n" + "-" * 78)
        for ch in matched:
            print(f"{ch.name:42s} {ch.match.summary()}")


def cmd_chambers(args: argparse.Namespace) -> int:
    chambers = find_chambers(args.query, limit=200) if args.query else list(all_chambers())
    if not chambers:
        print(f"No chamber matches {args.query!r}.")
        return 1
    tprs = (0.62, 0.68, 0.74, 0.80)
    head = f"{'Chamber':34s} {'a':>8s} {'b':>9s} " + " ".join(f"{t:>6.2f}" for t in tprs) + "  L(cm)"
    own = [ch for ch in chambers if ch.match is None]
    if own:
        print("kQ,Q0 (Q0 = 60Co) from TRS-398 Rev.1 Eq. (34)")
        print(head)
        print("-" * len(head))
    for ch in own:
        length = f"{ch.cavity_length_cm:5.2f}" if ch.cavity_length_cm else "    -"
        flag = ("" if ch.reference_class else "  *") + ("" if ch.in_rev1 else "  +")
        print(f"{ch.name:34s} {ch.a:8.5f} {ch.b:9.5f} " + " ".join(f"{ch.kq(t):6.4f}" for t in tprs) + f"  {length}{flag}")
    if any(not ch.reference_class for ch in own):
        print("\n* not (yet) shown to be reference class - see notes with `trs398 kq <chamber> <tpr>`")
    if any(not ch.in_rev1 for ch in own):
        print("+ not in TRS-398 Rev.1 Table 16: published fit in the same form (Alissa et al. 2022)")
    _print_matched(chambers)
    return 0


def cmd_kq(args: argparse.Namespace) -> int:
    ch = get_chamber(args.chamber)
    kq = ch.kq(args.tpr)
    print(f"{ch.name}   TPR20,10 = {args.tpr:.3f}")
    if ch.match is not None:
        print(f"  {ch.match_note()}")
    if ch.in_rev1 or ch.match is not None:
        print(f"  kQ,Q0 (Q0 = 60Co), Rev.1 Eq. (34) fit : {kq:.4f}   (a = {ch.a}, b = {ch.b})")
    else:
        print(f"  kQ,Q0 (Q0 = 60Co), published fit      : {kq:.4f}   (a = {ch.a}, b = {ch.b}, unity at {ch.tpr_co60})")
        print(f"  Source: {ch.source} (not in TRS-398 Rev.1 Table 16)")
    lo, hi = ch.fit_range
    if ch.has_table and lo <= args.tpr <= hi:
        print(f"  Rev.1 Table 16, linear interpolation : {ch.kq_from_table(args.tpr):.4f}")
    elif not lo <= args.tpr <= hi:
        print(f"  (outside the data range {lo:g}-{hi:g}: fit extrapolated)")
    similar = ch.similar_chamber()
    if similar is not None:
        print(f"  Similar Rev.1 chamber ({similar.name}): {similar.kq(args.tpr):.4f}")
    legacy = ch.legacy_kq_2000(args.tpr)
    if legacy is not None:
        print(f"  TRS-398 (2000) Table 14 [superseded]  : {legacy:.4f}   -> Dw changes by {(kq / legacy - 1) * 100:+.2f}%")
    if args.calibration_tpr:
        k = kq_q0_from_intermediate(kq, ch.kq(args.calibration_tpr))
        print(f"  kQ,Q0 with Q0 = photon beam TPR20,10 {args.calibration_tpr:.3f} : {k:.4f}")
    if ch.note:
        print(f"  Note: {ch.note}")
    return 0


def cmd_echambers(args: argparse.Namespace) -> int:
    chambers = find_electron_chambers(args.query, limit=200) if args.query else list(electron_chambers())
    if not chambers:
        print(f"No electron chamber matches {args.query!r}.")
        return 1
    depths = (1.4, 2.0, 3.0, 5.0, 7.0, 10.0)
    own = [c for c in chambers if c.match is None]
    for title, use, value in (
            ("kQ, chamber calibrated in 60Co (Rev.1 Table 20)", [c for c in own if c.in_table20], ElectronChamber.kq_co60),
            ("kQ,Qint, chamber calibrated in an electron beam (Rev.1 Table 21, Qint: R50 = 7.5 g/cm2)", own,
             ElectronChamber.kq_qint)):
        if not use:
            continue
        head = f"{'Chamber':28s} {'Type':15s}" + "".join(f"{d:>8.1f}" for d in depths)
        print(f"{title}\n{head}   <- R50 (g/cm2)\n" + "-" * len(head))
        for ch in library_order(use):
            print(f"{ch.name:28s} {ch.type:15s}" + "".join(
                f"{value(ch, d):8.4f}" if d >= ch.r50_min else f"{'-':>8s}" for d in depths))
        print()
    print("Cylindrical chambers: R50 >= 3 g/cm2 only; their kQ,Qint is derived from Table 20 as kQ / kQ(7.5).")
    _print_matched(chambers)
    return 0


def cmd_ekq(args: argparse.Namespace) -> int:
    ch = get_electron_chamber(args.chamber)
    r50 = args.r50
    if not 0.5 <= r50 <= 20:
        raise ValueError(f"R50 = {r50:g} g/cm2 is not plausible (R50 is a depth, not the energy in MeV)")
    if ch.cylindrical and r50 < CYLINDRICAL_R50_MIN:
        raise ValueError(f"Rev.1 requires a plane-parallel chamber for R50 < {CYLINDRICAL_R50_MIN:g} g/cm2")
    ch.require_kq()
    print(f"{ch.name} ({ch.type})   R50 = {r50:g} g/cm2, z_ref = {z_ref_electron(r50):.2f} g/cm2")
    if ch.match is not None:
        print(f"  {ch.match_note()}")
    if not ch.r50_min <= r50 <= R50_MAX:
        print(f"  (outside the tabulated range {ch.r50_min:g}-{R50_MAX:g} g/cm2: extrapolated)")
    if ch.in_table20:
        print(f"  kQ (Q0 = 60Co), Rev.1 Table 20          : {ch.kq_co60(r50):.4f}")
        fit = ch.kq_published_fit(r50)
        if fit is not None:
            print(f"  kQ (Q0 = 60Co), Eq. (98)/(99), Table 47 : {fit:.4f}")
    else:
        print("  no kQ for a 60Co calibration in Rev.1 Table 20")
    print(f"  kQ,Qint ({ch.qint_source}) : {ch.kq_qint(r50):.4f}")
    if args.calibration_r50:
        print(f"  kQ,Q0 with Q0 = electron beam R50 {args.calibration_r50:g} : {ch.kq_q0(r50, args.calibration_r50):.4f}")
    return 0


def cmd_r50(args: argparse.Namespace) -> int:
    if not 0.5 <= args.i50 <= 20:
        raise ValueError(f"R50,ion = {args.i50:g} g/cm2 is not plausible")
    r50 = r50_from_i50(args.i50)
    print(f"R50 = {r50:.3f} g/cm2   (R50,ion = {args.i50:g} g/cm2, Rev.1 Eq. 37)")
    print(f"z_ref = 0.6 R50 - 0.1 = {z_ref_electron(r50):.2f} g/cm2")
    return 0


def cmd_cross_cal(args: argparse.Namespace) -> int:
    c = cross_calibrate(args.reference, args.field, args.r50, args.m_ref, args.m_field, args.ndw_ref)
    print(f"Cross-calibration at R50 = {c.r50:g} g/cm2, z_ref = {z_ref_electron(c.r50):.2f} g/cm2")
    print(f"  Reference: {c.reference.name}, N_D,w = {c.ndw_reference_gy:g} Gy/nC (60Co), kQcross = {c.kq_reference:.4f}")
    print(f"  D_w = M_ref N_D,w kQcross = {c.dose_gy_per_mu:.6g} Gy (same MU for both chambers)")
    print(f"  N_D,w,Qcross of the {c.field_chamber.name} = {c.ndw_field_gy:.5g} Gy/nC")
    print(f"  Use it with:  ndw = {c.ndw_field_gy:.5g}   calibration_quality = {c.r50:g}")
    for f in c.findings:
        print(f"  {f}")
    return 0


def cmd_ktp(args: argparse.Namespace) -> int:
    p = pressure_to_kpa(args.pressure, args.unit)
    print(f"k_TP = {k_tp(args.temperature, p, args.t0, args.p0):.4f}   (T = {args.temperature} C, P = {p:.3f} kPa, "
          f"T0 = {args.t0} C, P0 = {args.p0} kPa)")
    return 0


def cmd_kpol(args: argparse.Namespace) -> int:
    user = args.m_plus if args.user_polarity == "+" else args.m_minus
    print(f"k_pol = {k_pol(args.m_plus, args.m_minus, user):.4f}")
    return 0


def cmd_ks(args: argparse.Namespace) -> int:
    r = k_s(abs(args.m1), abs(args.m2), args.v1, args.v2, args.beam, args.method)
    print(f"k_s = {r.k_s:.4f}   [{r.method}; V1/V2 = {r.voltage_ratio:.3f}, M1/M2 = {r.reading_ratio:.5f}]")
    if r.cross_check is not None:
        print(f"      cross-check {r.cross_check:.4f} [{r.cross_check_method}]")
    return 0


def cmd_kvol(args: argparse.Namespace) -> int:
    print(f"k_vol = {k_vol_fff(args.tpr, args.length, args.sdd):.4f}   (Rev.1 worksheet formula, SDD = {args.sdd:g} cm)")
    try:
        if abs(args.sdd - 100) < 1e-9:
            print(f"        {k_vol_generic_table(args.tpr, args.length):.4f}   (Rev.1 Table 11, interpolated)")
    except ValueError:
        pass
    return 0


def cmd_tpr(args: argparse.Namespace) -> int:
    if args.pdd2010 is not None:
        print(f"TPR20,10 = {tpr2010_from_pdd2010(args.pdd2010):.3f}  (from PDD20,10 = {args.pdd2010})")
    if args.pdd10 is not None:
        print(f"TPR20,10 = {tpr2010_from_pdd10(args.pdd10):.3f}  (from PDD(10) = {args.pdd10}%)")
    return 0


def cmd_eqsq(args: argparse.Namespace) -> int:
    print(f"Equivalent square of {args.x:g} x {args.y:g} cm = {clinical.equivalent_square(args.x, args.y):.2f} cm")
    return 0


def cmd_pdd_ssd(args: argparse.Namespace) -> int:
    f = clinical.mayneord_f(args.ssd1, args.ssd2, args.depth, args.zmax)
    print(f"Mayneord F = {f:.4f};  PDD at SSD {args.ssd2:g} cm = {args.pdd * f:.2f}%")
    return 0


def cmd_example(args: argparse.Namespace) -> int:
    print(EXAMPLE_ELECTRON if args.electron else EXAMPLE_FFF if args.fff else EXAMPLE_SSD, end="")
    return 0


def cmd_lab(args: argparse.Namespace) -> int:
    from .lab import open_lab, write_lab

    if args.save:
        print(f"wrote {write_lab(args.save)}", file=sys.stderr)
    else:
        print(f"opened {open_lab()} in the browser", file=sys.stderr)
    return 0


def cmd_gui(args: argparse.Namespace) -> int:
    from .gui import main as gui_main

    return gui_main([args.input] if args.input else [])


def cmd_app(args: argparse.Namespace) -> int:
    import subprocess

    try:
        import streamlit  # noqa: F401
    except ImportError:
        print("The web app needs Streamlit:  pip install \"trs398[app]\"", file=sys.stderr)
        return 1
    app = Path(__file__).with_name("app.py")
    return subprocess.call([sys.executable, "-m", "streamlit", "run", str(app), *args.streamlit_args])


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="trs398", description="IAEA TRS-398 Rev.1 calibration of high-energy photon and electron beams")
    ap.add_argument("--version", action="version", version=f"trs398 {__version__}")
    sub = ap.add_subparsers(dest="command", required=True, metavar="command")

    s = sub.add_parser("calibrate", help="full worksheet calculation (interactive, or from a TOML/JSON file)")
    s.add_argument("-i", "--input", help="input file (.toml or .json); omit for the interactive wizard")
    s.add_argument("--electron", action="store_true", help="electron-beam wizard (input files are recognised by themselves)")
    s.add_argument("--pdf", help="write a printable PDF worksheet with every reading")
    s.add_argument("--html", help="write a printable HTML worksheet")
    s.add_argument("--logo", help="PNG or JPEG logo printed with the institution at the top of the PDF and HTML")
    s.add_argument("--markdown", help="write a Markdown report")
    s.add_argument("--json", help="write all results as JSON")
    s.add_argument("--save-input", help="save the inputs as JSON (handy after the wizard)")
    s.add_argument("-q", "--quiet", action="store_true", help="don't print the text report")
    s.add_argument("--strict", action="store_true", help="exit with status 2 if there are warnings")
    s.set_defaults(func=cmd_calibrate)

    s = sub.add_parser("chambers", help="list chambers with Rev.1 kQ data")
    s.add_argument("query", nargs="?", help="filter by name/model")
    s.set_defaults(func=cmd_chambers)

    s = sub.add_parser("kq", help="kQ,Q0 for a chamber and beam quality")
    s.add_argument("chamber")
    s.add_argument("tpr", type=float, help="TPR20,10 of the user beam")
    s.add_argument("--calibration-tpr", type=float, help="TPR20,10 of a photon calibration beam (instead of 60Co)")
    s.set_defaults(func=cmd_kq)

    s = sub.add_parser("echambers", help="list chambers with Rev.1 electron-beam kQ data")
    s.add_argument("query", nargs="?", help="filter by name/model")
    s.set_defaults(func=cmd_echambers)

    s = sub.add_parser("ekq", help="electron-beam kQ for a chamber and R50")
    s.add_argument("chamber")
    s.add_argument("r50", type=float, help="R50 of the user beam (g/cm2)")
    s.add_argument("--calibration-r50", type=float, help="R50 of the electron calibration beam (instead of 60Co)")
    s.set_defaults(func=cmd_ekq)

    s = sub.add_parser("r50", help="R50 and z_ref from the depth-ionization curve")
    s.add_argument("i50", type=float, help="R50,ion (g/cm2)")
    s.set_defaults(func=cmd_r50)

    s = sub.add_parser("cross-cal", help="cross-calibrate a field chamber in an electron beam")
    s.add_argument("--reference", required=True, help="reference chamber, calibrated in 60Co (e.g. NE2571)")
    s.add_argument("--ndw-ref", type=float, required=True, help="its N_D,w in 60Co (Gy/nC)")
    s.add_argument("--field", required=True, help="chamber to calibrate (e.g. Roos)")
    s.add_argument("--r50", type=float, required=True, help="R50 of the cross-calibration beam (g/cm2)")
    s.add_argument("--m-ref", type=float, required=True, help="reference reading at z_ref, fully corrected (nC)")
    s.add_argument("--m-field", type=float, required=True, help="field-chamber reading at z_ref, fully corrected, same MU (nC)")
    s.set_defaults(func=cmd_cross_cal)

    s = sub.add_parser("ktp", help="temperature-pressure correction")
    s.add_argument("temperature", type=float, help="degrees C")
    s.add_argument("pressure", type=float)
    s.add_argument("--unit", default="kPa", choices=PRESSURE_UNITS, type=str.lower, help="pressure unit (default kPa)")
    s.add_argument("--t0", type=float, default=20.0, help="reference temperature (default 20 C)")
    s.add_argument("--p0", type=float, default=101.325, help="reference pressure (default 101.325 kPa)")
    s.set_defaults(func=cmd_ktp)

    s = sub.add_parser("kpol", help="polarity correction")
    s.add_argument("m_plus", type=float, help="reading at +V1")
    s.add_argument("m_minus", type=float, help="reading at -V1")
    s.add_argument("--user-polarity", choices=["+", "-"], default="+")
    s.set_defaults(func=cmd_kpol)

    s = sub.add_parser("ks", help="recombination correction (two-voltage method)")
    s.add_argument("--v1", type=float, required=True, help="normal voltage")
    s.add_argument("--v2", type=float, required=True, help="reduced voltage")
    s.add_argument("--m1", type=float, required=True, help="reading at V1")
    s.add_argument("--m2", type=float, required=True, help="reading at V2")
    s.add_argument("--beam", choices=["pulsed", "pulsed-scanned", "continuous"], default="pulsed")
    s.add_argument("--method", choices=["auto", "quadratic", "linear"], default="auto")
    s.set_defaults(func=cmd_ks)

    s = sub.add_parser("kvol", help="volume averaging correction for FFF beams")
    s.add_argument("tpr", type=float, help="TPR20,10")
    s.add_argument("length", type=float, help="chamber cavity length (cm)")
    s.add_argument("--sdd", type=float, default=100.0, help="source-detector distance (cm)")
    s.set_defaults(func=cmd_kvol)

    s = sub.add_parser("tpr", help="estimate TPR20,10 from depth-dose data")
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--pdd2010", type=float, help="ratio PDD(20)/PDD(10)")
    g.add_argument("--pdd10", type=float, help="PDD(10) in percent")
    s.set_defaults(func=cmd_tpr)

    s = sub.add_parser("eqsq", help="equivalent square of a rectangular field")
    s.add_argument("x", type=float)
    s.add_argument("y", type=float)
    s.set_defaults(func=cmd_eqsq)

    s = sub.add_parser("pdd-ssd", help="convert a PDD to another SSD (Mayneord F-factor)")
    s.add_argument("pdd", type=float, help="PDD (%%) at SSD1")
    s.add_argument("ssd1", type=float)
    s.add_argument("ssd2", type=float)
    s.add_argument("depth", type=float, help="depth (cm)")
    s.add_argument("zmax", type=float, help="depth of maximum dose (cm)")
    s.set_defaults(func=cmd_pdd_ssd)

    s = sub.add_parser("example", help="print an example input file")
    s.add_argument("--fff", action="store_true", help="FFF / SAD example")
    s.add_argument("--electron", action="store_true", help="electron-beam example")
    s.set_defaults(func=cmd_example)

    s = sub.add_parser("lab", help="photon output lab: a training simulation of the measurement, in the browser")
    s.add_argument("--save", metavar="FILE", help="save the lab as one HTML file instead of opening it")
    s.set_defaults(func=cmd_lab)

    s = sub.add_parser("gui", help="open the desktop app (Tkinter)")
    s.add_argument("input", nargs="?", help="TOML/JSON input file to open")
    s.set_defaults(func=cmd_gui)

    s = sub.add_parser("app", help="launch the Streamlit web app")
    s.add_argument("streamlit_args", nargs=argparse.REMAINDER)
    s.set_defaults(func=cmd_app)
    return ap


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, ChamberNotFound, FileNotFoundError, tomllib.TOMLDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\ncancelled", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
