"""The photon output lab: a training simulation of a TRS-398 photon output calibration, in the browser.

A virtual vault with a water phantom, linac console and electrometer. The trainee sets up, measures and fills in
worksheet 6.9; the lab then shows what influenced the result and exports the inputs for the calculator.

The page is ``web/output_lab.html``. :func:`lab_html` fills in its data block from this library, so the chamber
data, the kQ fit (Rev.1 Eq. 34) and the Table 10 coefficients in the lab are the ones the calculator uses.

>>> open_lab()                       # doctest: +SKIP
>>> write_lab("output_lab.html")     # doctest: +SKIP
"""

from __future__ import annotations

import json
import tempfile
import webbrowser
from pathlib import Path

from . import __version__, data
from .chambers import get_chamber

LAB_FILE = Path(__file__).with_name("web") / "output_lab.html"
PLACEHOLDER = "/*TRS398-DATA*/"

#: chambers in the lab's case -> chamber ids in the library
LAB_CHAMBERS = {
    "PTW30013": "ptw_30013",
    "FC65G": "iba_fc65g",
    "NE2571": "ne_2571",
    "PTW31013": "ptw_31013",
    "PTW31021": "ptw_31021",
    "CC13": "iba_cc13",
}


def lab_data() -> dict:
    """What the lab takes from the library: chamber data, Table 10 (pulsed beams) and the version."""
    chambers = {}
    for key, chamber_id in LAB_CHAMBERS.items():
        c = get_chamber(chamber_id)
        if c.a is None or c.b is None or c.cavity_length_cm is None:
            raise ValueError(f"{c.name}: the lab needs the Rev.1 fit parameters and the cavity length")
        chambers[key] = {"name": c.name, "a": c.a, "b": c.b, "length_mm": round(c.cavity_length_cm * 10, 3),
                         "reference_class": c.reference_class}
    table10 = sorted([float(ratio), *coeffs] for ratio, coeffs in data.recombination()["pulsed"].items())
    return {"version": __version__, "chambers": chambers, "table10": table10}


def lab_html() -> str:
    """The lab page with its data block filled in from the library."""
    page = LAB_FILE.read_text(encoding="utf-8")
    if page.count(PLACEHOLDER) != 1:
        raise RuntimeError(f"{LAB_FILE.name}: data placeholder not found")
    block = "window.TRS398 = " + json.dumps(lab_data(), separators=(",", ":")).replace("</", "<\\/") + ";"
    return page.replace(PLACEHOLDER, block)


def write_lab(path: str | Path) -> Path:
    """Save the lab as one HTML file that works offline in any modern browser."""
    target = Path(path)
    target.write_text(lab_html(), encoding="utf-8")
    return target


def open_lab(path: str | Path | None = None) -> Path:
    """Write the lab (to ``path``, or to the temporary folder) and open it in the default browser."""
    target = write_lab(Path(path) if path else Path(tempfile.gettempdir()) / "trs398_output_lab.html")
    webbrowser.open(target.resolve().as_uri())
    return target
