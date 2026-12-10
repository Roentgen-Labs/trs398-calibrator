# Changelog

## 1.2.0 — 2026-12-10

**Fixed — please update if you use 1.0 or 1.1**

- **Negative readings gave a negative dose.** When the electrometer shows negative values for the user polarity,
  the dose came out with the right size but a minus sign. One reading with the wrong sign in a set gave a wrong
  dose. The dose now uses the magnitude, and a series that mixes signs is an error.
- **Text in place of a number** could be misread: `temperature_c = "21"` in an input file was taken as 2 °C and 1 °C.
  It is now an error.
- **Misplaced decimal points** in the readings at V<sub>2</sub> or at the opposite polarity gave a dose with a warning.
  They are now errors, as are T<sub>0</sub> in kelvin, a cavity length in mm, negative distances and `fff = "no"`.
- The web app ignored values it did not show when a file was loaded (k<sub>Q</sub>, k<sub>s</sub> or k<sub>pol</sub> entered directly,
  k<sub>pol</sub> at Q0, separate readings for k<sub>pol</sub> or k<sub>s</sub>). It now uses and shows them.

**New: electron beams** (Rev.1 Chapter 7) in the desktop app, the web app, the command line, the PDF worksheet and
the Python library

- Beam quality from R<sub>50</sub>, or from R<sub>50,ion</sub> with Eq. (37); z<sub>ref</sub> = 0.6 R<sub>50</sub> − 0.1 g/cm²; the position of
  plane-parallel and cylindrical chambers.
- k<sub>Q,Q0</sub> for 16 chamber types: Table 20 for a ⁶⁰Co calibration, Table 21 for an electron-beam calibration.
- Cross-calibration of a field chamber (`trs398 cross-cal`, `cross_calibrate`, web app).
- Uncertainty from Tables 24 and 25.
- New commands `ekq`, `echambers`, `r50` and `cross-cal`; `calibrate --electron` and `example --electron`.
- Three electron examples with made-up readings.

**Tests**

- A grid of 12 880 photon and 11 520 electron conditions compared with a second calculation, and tests for 92
  input mistakes. 486 tests in all.

## 1.1.0 — 2026-12-09

- **PDF worksheet** (`trs398 calibrate --pdf`, the desktop app and the web app). It is an A4 report with every
  meter reading at both polarities and both voltages, every temperature and pressure reading, all correction
  factors with their basis, k<sub>Q</sub> cross-checks, findings, the Table 17 uncertainty budget and signature
  lines. It is written with the standard library only.
- **Desktop app** (`trs398 gui` or `trs398-gui`, Tkinter). The form follows the worksheet, results update live as
  you type, and it can open and save TOML/JSON inputs and export PDF or HTML.
- **Sun Nuclear SNC600c and SNC125c chambers.** These are not in Rev.1 Table 16. Their k<sub>Q</sub> comes from
  Alissa et al., Phys. Med. 94 (2022) 17–23, which uses the same functional form. They are clearly labelled as
  outside the code of practice and cross-checked against the most similar Rev.1 chamber.
- N<sub>D,w</sub> can be entered in Gy, cGy or mGy per nC (`ndw_unit`). A warning is raised when the dose is
  about 100 times off, which usually means the unit is wrong.
- Several temperature and pressure readings can be entered; they are averaged, and a large spread is
  reported. P<sub>0</sub> can be given in any pressure unit (`p0` + `pressure_unit`).
- New input fields: institution, phantom, checked by.
- When k<sub>Q</sub> is entered directly, the worksheet shows how far it is from the fit for the chamber.
- Verified against a clinical Halcyon 6 MV FFF worksheet (`examples/halcyon_6FFF_SSD.toml`,
  `tests/test_halcyon.py`).
- 176 tests.

## 1.0.0 — 2026-12-09

First release, a ground-up rewrite of the original TRS-398 (2000) learning script using TRS-398 Rev.1 (2024)
data.

- Consensus k<sub>Q,Q0</sub> for 23 cylindrical chamber types: the Rev.1 Eq. (34) fit, with Table 16
  interpolation as a cross-check.
- Rev.1 corrections: k<sub>TP</sub> with 273.15, k<sub>pol</sub> (including k<sub>pol</sub> at Q0),
  k<sub>s</sub> by the Table 10 quadratic and the closed-form two-voltage method, and k<sub>vol</sub> for FFF
  beams.
- D<sub>w,Q</sub> at z<sub>ref</sub> and at z<sub>max</sub> (SSD with PDD, SAD with TMR); output deviation and
  tolerance.
- Calibration in a photon beam (intermediate quality) and k<sub>Q</sub> override.
- Input validation, with findings for reference-class status, reference conditions, polarity, recombination
  and humidity.
- Comparison with the superseded TRS-398 (2000) k<sub>Q</sub>.
- CLI with a guided wizard, TOML/JSON input, and HTML / Markdown / JSON / text reports.
- Streamlit web app.
- 137 tests.
