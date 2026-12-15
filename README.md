# trs398 — TRS-398 Rev.1 photon and electron beam calibration

[![tests](https://github.com/Roentgen-Labs/trs398-calibrator/actions/workflows/tests.yml/badge.svg)](https://github.com/Roentgen-Labs/trs398-calibrator/actions/workflows/tests.yml)
![python](https://img.shields.io/badge/python-3.11%2B-blue)
![license](https://img.shields.io/badge/license-MIT-green)

A calculator for **reference dosimetry of megavoltage photon and electron beams** following the IAEA code of practice
**TRS-398 Rev.1 (2024)**, *Absorbed Dose Determination in External Beam Radiotherapy*.

You give it the linac beam quality, your chamber and its N<sub>D,w</sub> certificate, the electrometer
readings and the room conditions. It works through the Rev.1 worksheet: k<sub>TP</sub>, k<sub>pol</sub>,
k<sub>s</sub>, the FFF volume-averaging correction k<sub>vol</sub>, the Rev.1 k<sub>Q,Q0</sub>, and
then D<sub>w,Q</sub> at z<sub>ref</sub> and z<sub>max</sub>. It checks the inputs as it goes and produces
a **PDF worksheet with every meter reading**, ready to sign, with your hospital's logo if you add one.

- **Photons** (Chapter 6): TPR<sub>20,10</sub> 0.56–0.82, with or without flattening filter, SSD or SAD set-up, chamber calibrated in
  ⁶⁰Co or in a photon beam.
- **Electrons** (Chapter 7): R<sub>50</sub> 1–10 g/cm², plane-parallel and cylindrical chambers, calibrated in ⁶⁰Co,
  in an electron beam, or by cross-calibration.
- **[122 chamber models](docs/CHAMBERS.md)**: a chamber that Rev.1 does not list uses the Rev.1 values of the closest listed
  chamber, and the worksheet says which one and why.
- **[Photon output lab](#photon-output-lab-training)**: a training simulation of the whole measurement, from setting up
  the water phantom to worksheet 6.9, that tells you what influenced your result.

It runs as a **desktop app**, a **command-line tool** (guided wizard or input file), a **Streamlit web app**
and a **Python library**. The core, the desktop app and the PDF writer use only the Python standard library.

**Use it in your browser, with nothing to install: <https://roentgen-labs.github.io/trs398-calibrator/>.** The
calculator and the output lab run on your computer, in the page: your readings are not sent anywhere.
To use the desktop app offline on Windows, without Python, **[download `trs398.exe`](#download)**.

| Desktop app | PDF worksheet |
|---|---|
| ![Desktop app, photon beam](docs/images/desktop-app.png) ![Desktop app, electron beam](docs/images/desktop-app-electron.png) | ![PDF worksheet, page 1](docs/images/pdf-worksheet.png) |

> [!IMPORTANT]
> This is not a medical device. The data were transcribed and cross-checked carefully (see
> [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md)), but before clinical use verify every value against the
> official IAEA publication, and check results with an independent calculation.

## What's new in Rev.1 for MV photons

| | TRS-398 (2000) | TRS-398 Rev.1 (2024) — implemented here |
|---|---|---|
| k<sub>Q,Q0</sub> | Calculated (s<sub>w,air</sub>·p), Table 14, 1.0 % uncertainty | Consensus Monte Carlo + measured values for 23 chamber types (Andreo et al. 2020): **Table 16** and the analytical fit **Eq. (34)**, 0.6 % uncertainty |
| Key data | ICRU 37 | ICRU Report 90 |
| FFF beams | Not covered | Covered up to 10 MV, with a **volume-averaging correction k<sub>vol</sub>** (Section 4.4.3.5, Table 11) |
| Corrected reading | M k<sub>elec</sub> k<sub>TP</sub> k<sub>pol</sub> k<sub>s</sub> | M k<sub>elec</sub> k<sub>TP</sub> k<sub>pol</sub> k<sub>s</sub> **k<sub>vol</sub>** |
| k<sub>TP</sub> | 273.2 | 273.15 |
| Uncertainty of D<sub>w,Q</sub> (k = 1) | 1.5 % | **1.0 %** (Table 17) |

For the 13 chamber types listed in both editions, the new k<sub>Q</sub> values change D<sub>w</sub> by between
about +0.1 % and −0.8 %. The change is mostly a decrease, and larger at higher energies. `trs398 kq <chamber> <TPR>` shows
the change for your chamber.

## What's new in Rev.1 for electrons

| | TRS-398 (2000) | TRS-398 Rev.1 (2024) — implemented here |
|---|---|---|
| Beam quality | R<sub>50</sub> up to 20 g/cm² | R<sub>50</sub> up to **10 g/cm²** (about 25 MeV) |
| Cylindrical chambers | R<sub>50</sub> ≥ 4 g/cm² | R<sub>50</sub> ≥ **3 g/cm²** |
| Phantom | Plastic allowed at low energies | Water only |
| k<sub>Q,Q0</sub> | — | Updated: **Table 20** (⁶⁰Co calibration) and **Table 21** (electron-beam or cross-calibration, through Q<sub>int</sub>: R<sub>50</sub> = 7.5 g/cm²) |
| Uncertainty of D<sub>w,Q</sub> (k = 1), ⁶⁰Co calibration | 1.6 % cylindrical, 2.1 % plane-parallel | **1.1 %** and **1.2 %** (Table 24) |
| … electron-beam calibration | 1.4 % | **0.8 %** and **0.9 %** (Table 25) |

## Download

**Windows 10 and 11: [download `trs398.exe`](https://github.com/Roentgen-Labs/trs398-calibrator/releases/latest/download/trs398.exe)**,
the desktop app in one file. There is nothing else to install (no Python, no administrator rights), and it works
offline. Double-click it to start. **Output lab…** in the app opens the photon output lab in your browser, and a
calibration input file (TOML or JSON) dropped on the program opens in the app.

The program is not code-signed, so Windows may say that it protected your PC from an unrecognized app: click
**More info**, then **Run anyway**. The [latest release](https://github.com/Roentgen-Labs/trs398-calibrator/releases/latest)
has the release notes, the Python wheel, the source code and `SHA256SUMS.txt`: compare it with
`Get-FileHash trs398.exe` in PowerShell to check your download.

The program is the desktop app only. For the command line, the web app and the Python library, install the package
below, on Windows, macOS or Linux.

## Install

```bash
pip install "trs398[app] @ git+https://github.com/Roentgen-Labs/trs398-calibrator"
```

or from a clone:

```bash
git clone https://github.com/Roentgen-Labs/trs398-calibrator
cd trs398-calibrator
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[app,dev]"
```

The core library, the CLI, the desktop app and the PDF export need only Python 3.11+ (on Linux the desktop
app also needs the `python3-tk` package). Streamlit is needed only for the web app.

## Quick start

### Desktop app

```console
$ trs398 gui                      # or: trs398-gui, or: trs398 gui my_inputs.toml
```

On Windows, the [downloaded `trs398.exe`](#download) is the same app.

Choose **Photon beam** or **Electron beam** at the top left; each keeps its own worksheet. The form follows the Rev.1 worksheet in four tabs: beam & set-up, chamber & electrometer, readings, and
dose & options. The readings tab has a grid for M1 at +V1, M2 at −V1 and M3 at V2, and up to five temperature
and pressure readings, which are averaged. Results, every correction factor and the findings update as you
type. **Export PDF…** writes the signed-off worksheet. Inputs open from and save to TOML/JSON.

**Logo on report** (tab 1, or File menu) puts your hospital's logo, with the institution name beside it, at the top of the
PDF and HTML worksheets. Use a PNG or JPEG file; about 600 pixels wide is plenty, and a transparent background stays
transparent. The app keeps a copy in the `.trs398` folder in your home folder, so the logo is still there next time, until
you click **Remove**.

### Guided wizard

```console
$ trs398 calibrate                # photon beam
$ trs398 calibrate --electron     # electron beam
```

This asks for each worksheet entry in order. It fuzzy-matches the chamber name (`fc65` offers FC65-G or
FC65-P, and a typo such as `NE 2517` gets "did you mean NE 2571?"), accepts the pressure in kPa, hPa, mbar or
mmHg, and catches the usual slips (hPa typed as kPa, TMR typed as a percentage, M1 < M2).

### From an input file

```console
$ trs398 example > linac1_6MV.toml        # edit it with your measurements
$ trs398 calibrate -i linac1_6MV.toml --pdf linac1_6MV.pdf --json linac1_6MV.json
$ trs398 example --electron > linac1_12MeV.toml      # a file with r50 or i50 is an electron calibration
```

```text
3. Dosimeter reading and correction for influence quantities
  k_TP                                  1.0153
  (c) k_pol                             1.0006
  (d) Voltages V1 / V2                  300 V / 100 V (ratio 3.000)
      Method                            two-voltage, Table 10 quadratic (pulsed)
  k_s                                   1.0039 (cross-check 1.0040)
  M_Q = M1 k_TP k_elec k_pol k_s k_vol  0.126682 nC/MU

4. Absorbed dose to water at the reference depth z_ref
  k_Q,Q0                              0.9895  [Rev.1 Eq. (34) fit, Q0 = 60Co]
      Table 16 interpolation (check)  0.9894
      TRS-398 (2000) Table 14 value   0.9916  (Rev.1 changes Dw by -0.22%)
  D_w,Q(z_ref) = M_Q N_D,w,Q0 k_Q,Q0  0.006681 Gy/MU  (0.6681 cGy/MU)

5. Absorbed dose to water at the depth of dose maximum z_max
  D_w,Q(z_max) = 100 D_w,Q(z_ref) / PDD(z_ref)  0.010001 Gy/MU  (1.0001 cGy/MU)
  Deviation from expected 1 cGy/MU              +0.01%  (tolerance +/-2%)
```

`examples/` holds a 6 MV SSD example, a 10 MV FFF isocentric (SAD) example, the Halcyon 6 MV FFF
worksheet used for verification (below), and three electron examples with made-up readings: 12 MeV with a Roos
chamber calibrated in ⁶⁰Co, 6 MeV with a cross-calibrated Roos chamber, and 18 MeV with an NE 2571. `--strict` makes the command exit with status 2 if any warning was
raised, which is useful in scripts. `--html` and `--markdown` write the worksheet in those formats.
`--logo hospital.png` (PNG or JPEG) puts a logo at the top of the PDF and HTML worksheets.

Input files accept N<sub>D,w</sub> in Gy, cGy or mGy per nC (`ndw_unit = "cGy/nC"`), lists of temperature and
pressure readings (`temperature_c = [21.0, 20.0, 20.5]`), and P<sub>0</sub> in the pressure unit of the
readings (`p0 = 1013.2`, `pressure_unit = "mbar"`).

### Single factors

```console
$ trs398 kq "PTW 30013" 0.668            # kQ from Eq. (34), Table 16 and the 2000 value
$ trs398 kq NE2571 0.70 --calibration-tpr 0.68   # chamber calibrated in a photon beam
$ trs398 chambers                        # the chamber library, and whose kQ each one uses
$ trs398 r50 5.00                        # R50 and z_ref from the depth-ionization curve
$ trs398 ekq Roos 2.4 --calibration-r50 7.6      # electron kQ: 60Co and electron-beam calibration
$ trs398 echambers                       # the same for electron beams
$ trs398 cross-cal --reference NE2571 --ndw-ref 0.04527 --field Roos --r50 7.6 --m-ref 23.41 --m-field 12.63
$ trs398 ktp 22.4 1006.2 --unit hpa
$ trs398 kpol 12.423 -12.437
$ trs398 ks --v1 300 --v2 100 --m1 12.423 --m2 12.325 --beam pulsed
$ trs398 kvol 0.706 2.31 --sdd 100       # FFF volume averaging
$ trs398 tpr --pdd10 66.8                # estimate TPR20,10 from PDD(10)
$ trs398 eqsq 10 20                      # equivalent square
$ trs398 pdd-ssd 66.8 100 110 10 1.5     # Mayneord F-factor
```

### Web app

```console
$ trs398 app
```

The app has five tabs:

- **Worksheet:** photon or electron beam, live results, findings, and downloads: the PDF worksheet, HTML/JSON reports and the inputs.
  A logo uploaded in the sidebar goes on the PDF and HTML worksheets for that browser session.
- **kQ explorer:** plots the Rev.1 photon curves against the 2000 values, and the electron curves.
- **Tools:** single-factor calculators, R<sub>50</sub> and cross-calibration.
- **What changed in Rev.1:** a summary of the changes.
- **Output lab (training):** the [photon output lab](#photon-output-lab-training), in the page.

You can load a TOML/JSON input file into it. To deploy on Streamlit Community Cloud, use `streamlit_app.py`
as the entry point.

The same app runs in the browser on the [project site](https://roentgen-labs.github.io/trs398-calibrator/), with no
server: [stlite](https://github.com/whitphx/stlite) runs Streamlit on Pyodide, and the page installs this package from a
wheel built from the repository. `python tools/build_site.py` builds the site into `_site/` (view it with
`python -m http.server -d _site`); `.github/workflows/pages.yml` builds it for every pull request and publishes it from
`main`.

### Photon output lab (training)

```console
$ trs398 lab                      # opens it in your browser; or: trs398 lab --save output_lab.html
```

Also **Output lab…** in the desktop app and the **Output lab (training)** tab of the web app. It is one HTML page that
works offline.

A simulated treatment vault with a water phantom, a linac console and an electrometer. You choose and mount the chamber,
set the field, the SSD and the depth, warm up the electrometer, search the vault, check leakage, pre-irradiate, and take
readings at both polarities and at a reduced voltage. Then you fill in worksheet 6.9. **Evaluate my measurement** compares
your result with the simulated machine: it splits the error into the measurement chain, the set-up and the depth-dose
conversion, compares each correction factor with the one in effect during your readings, and points out the mistakes it
finds (wrong depth or SSD, room instead of water temperature, no pre-irradiation, a chamber that is not waterproof, an
expired certificate and others).

- It uses the calculator's data: the chamber cavities, the Rev.1 k<sub>Q</sub> fit and the Table 10 coefficients come
  from this library when the lab is opened by trs398.
- **Download inputs** in the worksheet gives a trs398 input file with your readings. Open it in the desktop app, load it in
  the web app, or run `trs398 calibrate -i lab.toml --pdf worksheet.pdf` for the full calculation, the findings, the
  uncertainty and the PDF worksheet. The calculator gives the same dose as the lab's worksheet.
- The machine, the chambers' certificates and the readings are simulated: the lab is for training, not for clinical data.

### Python API

```python
from trs398 import PhotonCalibration, get_chamber

result = PhotonCalibration(
    tpr2010=0.668, chamber="PTW 30013", ndw=0.0533,            # Gy/nC, 60Co calibration
    readings=[12.421, 12.425, 12.423], monitor_units=100,
    temperature_c=22.4, pressure_kpa=100.62,
    readings_plus=[12.423], readings_minus=[12.437],           # k_pol
    v1=300, v2=100, readings_v2=[12.325],                      # k_s, two-voltage method
    pdd_zref=66.8,                                             # SSD set-up
).calculate()

print(result.k_tp, result.k_pol, result.k_s, result.kq)
print(f"{result.dose_zmax_cgy_per_mu:.4f} cGy/MU", result.findings)

get_chamber("FC65-G").kq(0.706)      # 0.9872
```

```python
from trs398 import ElectronCalibration, cross_calibrate

# 1. transfer N_D,w from a 60Co-calibrated Farmer chamber to a Roos chamber in the 18 MeV beam
x = cross_calibrate("NE 2571", "Roos", r50=7.6, m_reference=23.41, m_field=12.63, ndw_reference_gy=0.04527)

# 2. use it at 6 MeV
result = ElectronCalibration(
    chamber="Roos", ndw=x.ndw_field_gy, calibration_quality=7.6,   # R50 of the cross-calibration beam
    i50=2.36,                                                      # or r50=... from the depth-dose curve
    readings=[12.185, 12.189, 12.187], monitor_units=100, temperature_c=21.3, pressure_kpa=100.74,
    readings_minus=[12.225], v1=200, v2=50, readings_v2=[11.991], pdd_zref=99.9,
).calculate()
print(result.z_ref, result.kq, result.dose_zmax_cgy_per_mu)        # 1.32 g/cm2, 1.0530, 0.996
```

`trs398.report.to_pdf(result)` returns the PDF worksheet as bytes; `to_html`, `to_markdown`, `to_text` and
`to_json` render the other formats. `to_pdf` and `to_html` take `logo=` (a PNG or JPEG path, its bytes, or
`trs398.load_logo(...)`).

## The formalism

```
M_Q       = (M_raw / MU) · k_elec · k_TP · k_pol · k_s · k_vol
k_TP      = (273.15 + T)/(273.15 + T0) · P0/P                        T0 = 20 °C, P0 = 101.325 kPa
k_pol     = (|M+| + |M−|) / (2|M|)
k_s       = a0 + a1(M1/M2) + a2(M1/M2)²          Table 10 (pulsed / pulsed-scanned, V1/V2 = 2…5)
          = (n − 1)/(n − M1/M2)                  closed form, any n = V1/V2 (cross-check / fallback)
k_vol     = 1 + (0.0062·Q − 0.0036)·(100/SDD)²·L²                    FFF only; Q = TPR20,10, L in cm
k_Q,Q0    = [1 + exp((a − 0.57)/b)] / [1 + exp((a − TPR20,10)/b)]    Eq. (34), Q0 = 60Co
D_w,Q(z_ref) = M_Q · N_D,w,Q0 · k_Q,Q0
D_w,Q(z_max) = 100 · D_w,Q(z_ref) / PDD(z_ref)   (SSD)     or     D_w,Q(z_ref) / TMR(z_ref)   (SAD)
```

Electron beams use the same M<sub>Q</sub> without k<sub>vol</sub>, and:

```
R50       = 1.029·R50,ion − 0.06   (R50,ion ≤ 10 g/cm²)       1.059·R50,ion − 0.37   (above)       Eq. (37)
z_ref     = 0.6·R50 − 0.1 g/cm²                  cylindrical chambers: axis 0.5·r_cyl deeper
k_Q,Q0    = Table 20 at R50                                          chamber calibrated in 60Co
          = k_Q,Qint(R50) / k_Q,Qint(R50 of Q0)                      chamber calibrated in an electron beam, Table 21
N_D,w,Qcross(field) = M_ref · N_D,w(ref) · k_Qcross(ref) / M_field   cross-calibration
```

Between the table points the k<sub>Q</sub> is interpolated along the Rev.1 functional form (Eqs 98 and 99), so every
tabulated value is reproduced exactly.

For a photon chamber calibrated in a photon beam of quality Q0, k<sub>Q,Q0</sub> = k<sub>Q,Co</sub> / k<sub>Q0,Co</sub>.
If you have a k<sub>Q,Q0</sub> measured for your own chamber, enter it with `kq_override`.

### Checks and findings

The calculation raises a **warning** when:

- the reference conditions differ from Table 15 (photons) or Table 19 (electrons);
- TPR<sub>20,10</sub> lies outside the 0.56–0.82 range of Table 16, or R<sub>50</sub> outside 1–10 g/cm²;
- an FFF beam is above 10 MV, which needs TRS-483;
- the chamber is not reference class (PTW 31016 PinPoint 3D) or not yet shown to be (Exradin A28, PTW 31021);
- the chamber is only an approximate match to a Rev.1 chamber (see [Chambers](#chambers));
- the polarity effect is above 0.4 %;
- k<sub>s</sub> is above 1.05 or below 1, or V<sub>1</sub>/V<sub>2</sub> is below 2;
- the humidity is outside 20–80 %;
- the spread of repeated readings is above 0.2 %;
- the output is outside your tolerance.

Implausible inputs raise an error with a hint instead of a dose: pressure in hPa, TMR in percent, TPR typed as a
PDD, a PDD given for an SAD set-up, a misplaced decimal point in the readings at V<sub>2</sub> or at the other polarity,
positive and negative values mixed in one series, T<sub>0</sub> in kelvin, a cavity length in mm, text where a number
belongs, the energy typed as R<sub>50</sub>, or a cylindrical chamber at R<sub>50</sub> < 3 g/cm². Electrometers that show negative
readings are handled: the dose depends only on the magnitude.

## Chambers

The library has **122 models** from Capintec, Exradin, Far West, IBA and Wellhöfer, NE, Nuclear Associates, PTW, Rosalina,
Sun Nuclear, Victoreen and others. **[docs/CHAMBERS.md](docs/CHAMBERS.md)** lists them all with the values each one uses. To find
yours, type part of the model number (`30006`, `IC70`, `2611`, `FAR 65`).

### Chambers that Rev.1 does not list

Rev.1 has k<sub>Q</sub> for 23 chamber types in photon beams and 16 in electron beams. Any other chamber uses the Rev.1 values of the
closest of these, by the rule of AAPM TG-51 (1999), Section XI: wall material first, then cavity radius, aluminium electrode and
wall thickness. The worksheet states it, for example:

> PTW 30006 Farmer is not listed in TRS-398 Rev.1. kQ,Q0 is taken from TRS-398 Rev.1 (2024) Table 16 / Eq. (34) for the PTW 30013
> Farmer, which is a close match: predecessor of the 30013 with the same cavity and materials […]

| Grade | Meaning | On the worksheet |
|---|---|---|
| equivalent | the same design under another model number | note |
| close | same construction, published k<sub>Q</sub> within 0.5 % | note; 0.3 % added to the uncertainty |
| approximate | one feature differs or is not confirmed; published k<sub>Q</sub>, if any, within 1 % | **warning**; 0.6 % added to the uncertainty |
| none | no sound match, e.g. A-150 walls and steel electrodes | no dose until you enter k<sub>Q,Q0</sub> and its source |

Only k<sub>Q</sub> comes from the matched chamber; the cavity length and radius are the chamber's own. A match is a substitute for
data, not data: **confirm it once against a chamber that Rev.1 lists**, as TG-51 asks. If you have a k<sub>Q,Q0</sub> for your own
chamber, enter it (`kq_override`, `kq_source`). If your model is missing, choose **Other cylindrical chamber** or
**Other plane-parallel chamber**.

### Photon beams

**Rev.1 Table 16:** Capintec PR-06C · Exradin A1SL, A12, A12S, A18, A19, A26, A28 · IBA CC13, CC25, FC23-C,
FC65-G, FC65-P · NE 2561/2611A, NE 2571 · PTW 30010, 30011, 30012, 30013, 31010, 31013, 31016 (PinPoint 3D),
31021 (Semiflex 3D).

**Not in Rev.1:** Sun Nuclear **SNC600c** and **SNC125c**. Their k<sub>Q</sub> comes from the Monte Carlo fits of
[Alissa et al., Phys. Med. 94 (2022) 17–23](https://doi.org/10.1016/j.ejmp.2021.12.012). Those fits use the same
functional form and ICRU 90 data, and agree with the similar PTW 30012 within 0.002. The worksheet labels these
values as outside the code of practice and prints the PTW 30012 / IBA CC13 value beside them as a cross-check.

**Matched:** 61 more cylindrical chambers. Another 12 need a k<sub>Q,Q0</sub> from you.

### Electron beams

| Calibrated in | Plane-parallel | Cylindrical (R<sub>50</sub> ≥ 3 g/cm²) |
|---|---|---|
| ⁶⁰Co (Table 20) | PTW 34001 Roos · IBA NACP-02 | NE 2571 · IBA FC65-G · Exradin A12, A19 · PTW 30012, 30013 |
| An electron beam, or cross-calibrated (Table 21) | the two above · PTW 34045 Advanced Markus, 23343 Markus · IBA PPC40, PPC05 · Exradin A10, A11, P11 · Sun Nuclear SNC350p | the six above, derived from Table 20 |

Other cylindrical chambers are matched to the six above, and the Exradin P11TW, NACP-01 and Calcam to the plane-parallel ones. Matched
plane-parallel chambers need an electron-beam or cross-calibration: the ⁶⁰Co k<sub>Q</sub> of one type is never used for another.

## Validation

`pytest` runs 804 tests. The main one is a **grid of working conditions**, each compared with a second calculation
that does not use the program's own calculation code (`tests/test_conditions.py`):

| | Photons | Electrons |
|---|---|---|
| Chambers | all 23 of Table 16 | all 16 |
| Beam quality | TPR<sub>20,10</sub> 0.56–0.82 | R<sub>50</sub> 1–10 g/cm² (from 3 for cylindrical), from R<sub>50</sub> or R<sub>50,ion</sub> |
| Set-up | SSD and SAD, with and without FFF | SSD |
| Calibration | ⁶⁰Co and photon beam | ⁶⁰Co and three electron beams |
| Recombination | pulsed and pulsed-scanned, V<sub>1</sub>/V<sub>2</sub> = 2, 2.73, 3, 4, 5 | the same |
| Polarity and units | both user polarities, positive and negative readings, Gy, cGy and mGy per nC | the same |
| Conditions compared | **12 880** | **11 520** |
| Largest difference in D<sub>w</sub> | below 10⁻⁹ | below 0.06 % (two ways to interpolate between table points) |

This shows that the program calculates correctly from its data. It cannot show that the data match the official
publication: see [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md) for how the data were checked. Other tests:

- 92 typical input mistakes, each of which must give an error and not a dose, and 33 departures from the code of
  practice, each of which must give a warning.
- The same inputs through TOML, JSON, the desktop form, the web app and every report give the same dose, and
  the PDF contains every meter reading.
- The electron fit parameters of Table 47 reproduce Table 20 within 0.0006, and Tables 20 and 21 agree
  within 0.0002 for the two chambers listed in both.
- Eq. (34) with the bundled a, b reproduces **all 322 tabulated k<sub>Q</sub> values** (23 chambers × 14 TPR
  columns of the consensus data set) to rounding.
- The PTW rows match the published Rev.1 Table 16 digit for digit.
- The k<sub>vol</sub> formula agrees with the generic Table 11 to within 0.001.
- The Table 17 budget adds in quadrature to 1.0 %.
- Full worksheets are checked against independent hand calculations.
- Every difference quoted for a chamber match is recalculated from the published tables and is within the limit of its
  grade; every chamber in the library runs through a photon and an electron worksheet and the PDF.
- The matching rule, applied to the reference-class Rev.1 chambers themselves, gives photon k<sub>Q</sub> within 0.4 % of each other.
- The CLI, the wizard, the desktop app, the reports and the PDF structure are tested.
- The output lab's data are checked against the library, its script is run with Node, and the input file it exports
  loads in the calculator and gives the same dose as working the worksheet by hand.

### Verified against a clinical worksheet

A hospital's Halcyon 6 MV FFF worksheet (SNC600c, N<sub>D,w</sub> 5.168 cGy/nC, three readings at +300 V, −300 V
and +100 V, three temperature and pressure readings) is reproduced in `examples/halcyon_6FFF_SSD.toml` and
`tests/test_halcyon.py`:

| | Worksheet | trs398 |
|---|---|---|
| Mean readings (nC) | 11.933 / 11.930 / 11.768 | 11.933 / 11.930 / 11.768 |
| k<sub>TP</sub> | 1.0225973 | 1.0225976 (273.15 K; 1.0225973 with the 273.2 K of the 2000 edition) |
| k<sub>Q,Q0</sub> | 0.9964 (TRS-398 2000, PTW 30013 Farmer row) | 0.9974 (SNC600c, Alissa et al. 2022) |
| D<sub>w</sub>(z<sub>max</sub>), method of the worksheet | — | 1.0043 cGy/MU |
| D<sub>w</sub>(z<sub>max</sub>), Rev.1 incl. k<sub>vol</sub> = 1.0012 | — | 1.0065 cGy/MU (+0.22 %) |

See [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md) for the details. The electron part has **not** been compared with a
clinical worksheet yet.

## Scope

The scope is high-energy photon beams (Chapter 6) and high-energy electron beams (Chapter 7). The following are
**not** covered:

- protons, light ions and kilovoltage x-rays;
- FLASH and other very high dose-per-pulse beams;
- small fields, TomoTherapy and CyberKnife (see TRS-483);
- the Niatel/Jaffé recombination methods. Enter a k<sub>s</sub> you determined that way with `k_s_override`.

## Origins

This project is a ground-up rewrite of an early learning script. That script walked through the TRS-398
(2000) 6 MV worksheet with `input()` prompts and looked chambers up in a hand-typed Table 14. The idea is the
same: from the readings, through every correction, to cGy/MU at z<sub>max</sub>. The data are now Rev.1, and
the rewrite adds validation, tests, PDF reports, a desktop app and a web interface. The photon output lab grew out of
the same project.

## License

MIT. TRS-398 is © IAEA. This project reproduces only the numerical data needed for the calculation, with
references, and is not affiliated with or endorsed by the IAEA.
