# Changelog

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
