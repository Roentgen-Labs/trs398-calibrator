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
from .chambers import Chamber, ChamberNotFound, all_chambers, find_chambers, get_chamber
from .corrections import k_pol, k_s, k_tp, k_vol_fff, k_vol_generic_table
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


# --------------------------------------------------------------------------------------------
# input helpers


def load_input(path: str | Path) -> PhotonCalibration:
    """Read a TOML or JSON input file."""
    p = Path(path)
    text = p.read_text(encoding="utf-8")
    if p.suffix.lower() == ".json":
        values = json.loads(text)
    else:
        values = tomllib.loads(text)
    return PhotonCalibration.from_dict(values)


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

    def chamber(self) -> Chamber:
        while True:
            query = self.ask("Ionization chamber model (e.g. PTW 30013, NE2571, FC65-G; 'list' for all)")
            if query.strip().lower() == "list":
                options = list(all_chambers())
            else:
                try:
                    return get_chamber(query)
                except ChamberNotFound as exc:
                    options = exc.suggestions
                    if not options:
                        self.say(f"  {exc}. Type 'list' to see all chambers.")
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


def interactive(inp: Callable[[str], str] = input, out=sys.stdout) -> PhotonCalibration:
    """Guided entry of a calibration, section by section as on the Rev.1 worksheet."""
    p = _Prompter(inp, out)
    pos = lambda v: None if v > 0 else "Must be positive"  # noqa: E731
    p.say("TRS-398 Rev.1 - absorbed dose to water in a high-energy photon beam")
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
    readings_plus = readings if polarity == "+" else opp
    readings_minus = opp if polarity == "+" else readings
    v1 = p.ask("Normal polarizing voltage V1 (V, magnitude)", float, 300.0, pos)
    v2 = p.ask("Reduced polarizing voltage V2 (V)", float, 100.0, lambda v: None if 0 < v < v1 else "Must be below V1")
    rv2 = p.ask(f"Readings at V2 ({unit}, same MU; Enter to skip)", _parse_list, allow_blank=True)
    beam_type = p.choose("Beam type", ["pulsed", "pulsed-scanned"], "pulsed")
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
        tpr2010=tpr, chamber=chamber, ndw=ndw, readings=readings, monitor_units=mu,
        temperature_c=temp, pressure_kpa=press, accelerator=accelerator, nominal_energy=energy,
        fff=fff, setup=setup, distance_cm=distance, reading_unit=unit, calibration_quality=cal_q,
        t0_c=t0, p0_kpa=p0, k_elec=k_elec, user_polarity=polarity, humidity_pct=rh, ndw_unit=f"{dose_unit}/{unit}",
        readings_plus=readings_plus, readings_minus=readings_minus,
        v1=v1, v2=v2, readings_v2=rv2, beam_type=beam_type, cavity_length_cm=cavity,
        pdd_zref=pdd, tmr_zref=tmr, expected_cgy_per_mu=expected,
    )


# --------------------------------------------------------------------------------------------
# commands


def cmd_calibrate(args: argparse.Namespace) -> int:
    cal = load_input(args.input) if args.input else interactive()
    result = cal.calculate()
    if not args.quiet:
        print(report.to_text(result))
    for path, render in ((args.html, report.to_html), (args.markdown, report.to_markdown), (args.json, report.to_json)):
        if path:
            Path(path).write_text(render(result), encoding="utf-8")
            print(f"wrote {path}", file=sys.stderr)
    if args.pdf:
        Path(args.pdf).write_bytes(report.to_pdf(result))
        print(f"wrote {args.pdf}", file=sys.stderr)
    if args.save_input:
        Path(args.save_input).write_text(json.dumps(cal.to_dict(), indent=2, default=str), encoding="utf-8")
        print(f"wrote {args.save_input}", file=sys.stderr)
    return 2 if (args.strict and result.warnings) else 0


def cmd_chambers(args: argparse.Namespace) -> int:
    chambers = find_chambers(args.query, limit=50) if args.query else list(all_chambers())
    if not chambers:
        print(f"No chamber matches {args.query!r}.")
        return 1
    tprs = (0.62, 0.68, 0.74, 0.80)
    head = f"{'Chamber':34s} {'a':>8s} {'b':>9s} " + " ".join(f"{t:>6.2f}" for t in tprs) + "  L(cm)"
    print("kQ,Q0 (Q0 = 60Co) from TRS-398 Rev.1 Eq. (34)")
    print(head)
    print("-" * len(head))
    for ch in chambers:
        length = f"{ch.cavity_length_cm:5.2f}" if ch.cavity_length_cm else "    -"
        flag = ("" if ch.reference_class else "  *") + ("" if ch.in_rev1 else "  +")
        print(f"{ch.name:34s} {ch.a:8.5f} {ch.b:9.5f} " + " ".join(f"{ch.kq(t):6.4f}" for t in tprs) + f"  {length}{flag}")
    if any(not ch.reference_class for ch in chambers):
        print("\n* not (yet) shown to be reference class - see notes with `trs398 kq <chamber> <tpr>`")
    if any(not ch.in_rev1 for ch in chambers):
        print("+ not in TRS-398 Rev.1 Table 16: published fit in the same form (Alissa et al. 2022)")
    return 0


def cmd_kq(args: argparse.Namespace) -> int:
    ch = get_chamber(args.chamber)
    kq = ch.kq(args.tpr)
    print(f"{ch.name}   TPR20,10 = {args.tpr:.3f}")
    if ch.in_rev1:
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
    print(EXAMPLE_FFF if args.fff else EXAMPLE_SSD, end="")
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
    ap = argparse.ArgumentParser(prog="trs398", description="IAEA TRS-398 Rev.1 high-energy photon beam calibration")
    ap.add_argument("--version", action="version", version=f"trs398 {__version__}")
    sub = ap.add_subparsers(dest="command", required=True, metavar="command")

    s = sub.add_parser("calibrate", help="full worksheet calculation (interactive, or from a TOML/JSON file)")
    s.add_argument("-i", "--input", help="input file (.toml or .json); omit for the interactive wizard")
    s.add_argument("--pdf", help="write a printable PDF worksheet with every reading")
    s.add_argument("--html", help="write a printable HTML worksheet")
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
    s.set_defaults(func=cmd_example)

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
