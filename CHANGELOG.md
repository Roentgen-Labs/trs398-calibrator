# Changelog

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
