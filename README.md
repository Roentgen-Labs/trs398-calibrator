# trs398 — TRS-398 Rev.1 photon beam calibration

[![tests](https://github.com/Roentgen-Labs/trs398-calibrator/actions/workflows/tests.yml/badge.svg)](https://github.com/Roentgen-Labs/trs398-calibrator/actions/workflows/tests.yml)
![python](https://img.shields.io/badge/python-3.11%2B-blue)
![license](https://img.shields.io/badge/license-MIT-green)

A calculator for **reference dosimetry of megavoltage photon beams** following the IAEA code of practice
**TRS-398 Rev.1 (2024)**, *Absorbed Dose Determination in External Beam Radiotherapy*.

You give it the linac beam quality, your chamber and its N<sub>D,w</sub> certificate, the electrometer
readings and the room conditions. It works through the Rev.1 worksheet: k<sub>TP</sub>, k<sub>pol</sub>,
k<sub>s</sub>, the new FFF volume-averaging correction k<sub>vol</sub>, the consensus k<sub>Q,Q0</sub>, and
then D<sub>w,Q</sub> at z<sub>ref</sub> and z<sub>max</sub>. It checks the inputs as it goes and produces
a **PDF worksheet with every meter reading**, ready to sign.

It runs as a **desktop app**, a **command-line tool** (guided wizard or input file), a **Streamlit web app**
and a **Python library**. The core, the desktop app and the PDF writer use only the Python standard library.

| Desktop app | PDF worksheet |
|---|---|
| ![Desktop app](docs/images/desktop-app.png) | ![PDF worksheet, page 1](docs/images/pdf-worksheet.png) |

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

The form follows the Rev.1 worksheet in four tabs: beam & set-up, chamber & electrometer, readings, and
dose & options. The readings tab has a grid for M1 at +V1, M2 at −V1 and M3 at V2, and up to five temperature
and pressure readings, which are averaged. Results, every correction factor and the findings update as you
type. **Export PDF…** writes the signed-off worksheet. Inputs open from and save to TOML/JSON.

### Guided wizard

```console
$ trs398 calibrate
```

This asks for each worksheet entry in order. It fuzzy-matches the chamber name (`fc65` offers FC65-G or
FC65-P, and a typo such as `NE 2517` gets "did you mean NE 2571?"), accepts the pressure in kPa, hPa, mbar or
mmHg, and catches the usual slips (hPa typed as kPa, TMR typed as a percentage, M1 < M2).

### From an input file

```console
$ trs398 example > linac1_6MV.toml        # edit it with your measurements
$ trs398 calibrate -i linac1_6MV.toml --pdf linac1_6MV.pdf --json linac1_6MV.json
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

`examples/` holds a 6 MV SSD example, a 10 MV FFF isocentric (SAD) example, and the Halcyon 6 MV FFF
worksheet used for verification (below). `--strict` makes the command exit with status 2 if any warning was
raised, which is useful in scripts. `--html` and `--markdown` write the worksheet in those formats.

Input files accept N<sub>D,w</sub> in Gy, cGy or mGy per nC (`ndw_unit = "cGy/nC"`), lists of temperature and
pressure readings (`temperature_c = [21.0, 20.0, 20.5]`), and P<sub>0</sub> in the pressure unit of the
readings (`p0 = 1013.2`, `pressure_unit = "mbar"`).

### Single factors

```console
$ trs398 kq "PTW 30013" 0.668            # kQ from Eq. (34), Table 16 and the 2000 value
$ trs398 kq NE2571 0.70 --calibration-tpr 0.68   # chamber calibrated in a photon beam
$ trs398 chambers                        # all 23 chamber types with a, b and kQ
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

The app has four tabs:

- **Worksheet:** live results, findings, and downloads: the PDF worksheet, HTML/JSON reports and the inputs.
- **kQ explorer:** plots the Rev.1 curves against the 2000 values.
- **Tools:** single-factor calculators.
- **What changed in Rev.1:** a summary of the changes.

You can load a TOML/JSON input file into it. To deploy on Streamlit Community Cloud, use `streamlit_app.py`
as the entry point.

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

`trs398.report.to_pdf(result)` returns the PDF worksheet as bytes; `to_html`, `to_markdown`, `to_text` and
`to_json` render the other formats.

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

For a chamber calibrated in a photon beam of quality Q0, k<sub>Q,Q0</sub> = k<sub>Q,Co</sub> / k<sub>Q0,Co</sub>.
If you have a k<sub>Q,Q0</sub> measured for your own chamber, enter it with `kq_override`.

### Checks and findings

The calculation raises a **warning** when:

- the reference conditions differ from Table 15;
- TPR<sub>20,10</sub> lies outside the 0.56–0.82 range of Table 16;
- an FFF beam is above 10 MV, which needs TRS-483;
- the chamber is not reference class (PTW 31016 PinPoint 3D) or not yet shown to be (Exradin A28, PTW 31021);
- the polarity effect is above 0.4 %;
- k<sub>s</sub> is above 1.05 or below 1, or V<sub>1</sub>/V<sub>2</sub> is below 2;
- the humidity is outside 20–80 %;
- the spread of repeated readings is above 0.2 %;
- the output is outside your tolerance.

Implausible inputs raise an error with a hint: pressure in hPa, TMR in percent, TPR typed as a PDD, or a PDD
given for an SAD set-up.

## Chambers

**Rev.1 Table 16:** Capintec PR-06C · Exradin A1SL, A12, A12S, A18, A19, A26, A28 · IBA CC13, CC25, FC23-C,
FC65-G, FC65-P · NE 2561/2611A, NE 2571 · PTW 30010, 30011, 30012, 30013, 31010, 31013, 31016 (PinPoint 3D),
31021 (Semiflex 3D).

**Not in Rev.1:** Sun Nuclear **SNC600c** and **SNC125c**. Their k<sub>Q</sub> comes from the Monte Carlo fits of
[Alissa et al., Phys. Med. 94 (2022) 17–23](https://doi.org/10.1016/j.ejmp.2021.12.012). Those fits use the same
functional form and ICRU 90 data, and agree with the similar PTW 30012 within 0.002. The worksheet labels these
values as outside the code of practice and prints the PTW 30012 / IBA CC13 value beside them as a cross-check.
For any other chamber, enter k<sub>Q,Q0</sub> directly (`kq_override`, `kq_source`).

`trs398 chambers` lists all of them with their fit parameters. Look-up accepts model numbers and older names
such as `30006`, `IC70`, `2611` or `600c`.

## Validation

`pytest` runs 176 tests. Among them:

- Eq. (34) with the bundled a, b reproduces **all 322 tabulated k<sub>Q</sub> values** (23 chambers × 14 TPR
  columns of the consensus data set) to rounding.
- The PTW rows match the published Rev.1 Table 16 digit for digit.
- The k<sub>vol</sub> formula agrees with the generic Table 11 to within 0.001.
- The Table 17 budget adds in quadrature to 1.0 %.
- Full worksheets are checked against independent hand calculations.
- The CLI, the wizard, the desktop app, the reports and the PDF structure are tested.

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

See [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md) for the details.

## Scope

The scope is high-energy photon beams (Chapter 6), with a ⁶⁰Co or photon-beam calibration. The following are
**not** covered:

- electrons, protons, light ions and kilovoltage x-rays;
- small fields, TomoTherapy and CyberKnife (see TRS-483);
- the Niatel/Jaffé recombination methods. Enter a k<sub>s</sub> you determined that way with `k_s_override`.

## Origins

This project is a ground-up rewrite of an early learning script. That script walked through the TRS-398
(2000) 6 MV worksheet with `input()` prompts and looked chambers up in a hand-typed Table 14. The idea is the
same: from the readings, through every correction, to cGy/MU at z<sub>max</sub>. The data are now Rev.1, and
the rewrite adds validation, tests, PDF reports, a desktop app and a web interface.

## License

MIT. TRS-398 is © IAEA. This project reproduces only the numerical data needed for the calculation, with
references, and is not affiliated with or endorsed by the IAEA.
