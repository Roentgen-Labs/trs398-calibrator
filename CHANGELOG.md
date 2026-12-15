# Changelog

## Unreleased

**New: the project site, <https://roentgen-labs.github.io/trs398-calibrator/>**

- The web app runs in the browser, with nothing to install and no server: the calculation happens on your computer and
  your readings are not sent anywhere. All five tabs work, with the PDF, HTML and JSON downloads and your logo.
- The photon output lab, and a home page with what the calculator covers and how to install it.
- `python tools/build_site.py` builds the site; the `pages` workflow builds it for every pull request and publishes it
  from `main`.

**New: a Windows program to download**

- `trs398.exe`, the desktop app in one file, on the [Releases page](https://github.com/Roentgen-Labs/trs398-calibrator/releases/latest):
  no Python and no installation, and it works offline. **Output lab…** opens the output lab, and an input file dropped
  on the program opens in it. The README and the site link to the latest one.
- The `release` workflow builds it, the wheel and the sdist when a version tag (`v1.4.0`) is pushed, checks that the
  program carries the data tables and the lab and that it opens, and publishes them as a GitHub Release with
  SHA-256 checksums and this file's section for the version as the notes. `packaging/trs398.spec` builds the program
  locally with PyInstaller.

## 1.4.0 — 2026-12-13

**New: the photon output lab**, a training simulation of a TRS-398 photon output calibration

- A simulated vault, linac console and electrometer: set up the water phantom and chamber, measure, fill in worksheet 6.9,
  and see how far your result is from the simulated machine and why.
- Open it with `trs398 lab`, **Output lab…** in the desktop app, or the **Output lab (training)** tab of the web app.
  `trs398 lab --save` writes it as one HTML file that works offline.
- The lab now takes the chamber data, the Rev.1 k<sub>Q</sub> fit and the Table 10 coefficients from the library, so it and
  the calculator always agree. Cavity lengths of the IBA FC65-G, NE 2571 and PTW 31013 now match the library.
- **Download inputs** exports the worksheet as a trs398 input file (readings, polarity, recombination, T and P, depth
  dose) for the full calculation and the PDF. **Download logbook** saves every reading as CSV.
- k<sub>s</sub>: Table 10 is used only for the voltage ratios it lists; other ratios use Eq. (14), as in the calculator
  (the lab used to interpolate the coefficients).
- The PTW 31021 is shown as not reference class, and the evaluation says so when it is used.

## 1.3.0 — 2026-12-11

**New: a library of 122 chamber models** (was 35), in the desktop app, the web app, the command line and the Python library

- A chamber without its own values in Rev.1 uses those of the closest listed chamber, matched by the rule of AAPM TG-51, Section XI.
  The worksheet, the PDF and every report name that chamber, the Rev.1 table, the reason for the match and the published difference
  in k<sub>Q</sub>. See [docs/CHAMBERS.md](docs/CHAMBERS.md).
- Approximate matches give a warning. Close and approximate matches add 0.3 % and 0.6 % to the uncertainty budget.
- Chambers with no sound match (A-150 walls, steel electrodes and others) are listed, say why, and ask for k<sub>Q,Q0</sub>.
- All cylindrical chambers can now be chosen for electron beams.
- "Other cylindrical chamber" and "Other plane-parallel chamber" for anything else.
- The chamber list is alphabetical, and in the desktop app it shows only what matches the text you type.

**New: your hospital's logo on the report**

- PNG or JPEG, printed with the institution name at the top of the PDF and HTML worksheets. Transparent PNGs keep their
  transparency. No new dependencies: the images are read with the standard library.
- Desktop app: **Logo on report** on tab 1 or in the File menu; the logo is remembered until you remove it.
  Web app: upload it in the sidebar. Command line: `--logo`. Python: `to_pdf(result, logo=...)`, `to_html(result, logo=...)`.
- Files that cannot be used (GIF, SVG, WebP, damaged or very large files) are refused with a message that says what to do.

**Changed**

- PTW 30001, 30002, 30004, 30006 and Wellhöfer IC10, IC15, IC25, IC28, IC69, IC70 used to select their successors without saying so.
  They are now separate entries with the same k<sub>Q</sub> as before and a note.
- "PinPoint 3D" now asks which one: PTW 31016, 31022 or 31025.

**Fixed**

- The nominal cavity length of the IBA FC23-C was 12 mm; it is 8.8 mm. This lowers k<sub>vol</sub> in FFF beams by 0.02–0.05 %.
- The web app kept the cavity length of the previous chamber when you changed chambers in an FFF beam, and filled in 2.3 cm for
  chambers without one on file.
- A long message no longer widens the desktop window.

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
