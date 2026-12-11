# Data sources and verification

Every number the calculator uses comes from one of the JSON files in `src/trs398/data/`. This page says where
each value came from, how it was checked, and what remains to be confirmed against the official
publication.

**Primary reference:** IAEA, *Absorbed Dose Determination in External Beam Radiotherapy: An International Code
of Practice for Dosimetry Based on Standards of Absorbed Dose to Water*, Technical Reports Series No. 398
(Rev. 1), IAEA, Vienna (2024). https://doi.org/10.61092/iaea.ve7q-y94k

> The values below were assembled from the open-access consensus paper behind Rev.1 and from published
> material that reproduces Rev.1 tables (IAEA/ICTP training course slides, Nov 2025; ACPSEM–ARPANSA webinar,
> May 2024). Before clinical use, check them against your copy of the official publication.

## `photon_kq_rev1.json` — k<sub>Q,Q0</sub> for MV photons (Rev.1 Table 16, Eq. 34)

| Item | Source |
|---|---|
| Fit function `kQ = [1 + exp((a − 0.57)/b)] / [1 + exp((a − TPR)/b)]`, normalised at TPR<sub>20,10</sub> = 0.57 | Andreo et al., *Phys. Med. Biol.* **65** (2020) 095011, Eq. (6); the same equation appears as Rev.1 Eq. (34) |
| Chamber parameters a, b (23 types) | Andreo et al. 2020, Table 1 |
| Tabulated k<sub>Q</sub> at TPR<sub>20,10</sub> = 0.56 … 0.82 | Andreo et al. 2020, Table 2 (Rev.1 Table 16 tabulates the same 12 columns) |
| Reference-class notes | Andreo et al. 2020 §4.1; footnote to Rev.1 Table 16 for the PTW 31016 PinPoint 3D |
| Nominal cavity lengths (used **only** for k<sub>vol</sub> in FFF beams) | Manufacturer literature and the chamber tables of TRS-398. Values are left blank where not confirmed, and the user is then asked for L. A 1 mm error in L changes k<sub>vol</sub> by less than 0.02 %. |

**How this was verified**

1. Tables 1 and 2 were extracted by script from the paper's text layer, not typed by hand.
2. Eq. (34) evaluated with each chamber's a, b reproduces **all 322 values** of Table 2 (23 chambers × 14
   columns, including 0.50 and 0.53) within 5.3 × 10⁻⁵, i.e. to the printed rounding. This confirms the
   parameter-to-chamber alignment. The check runs on every chamber in `tests/test_data.py`.
3. The rows for PTW 30010, 30011, 30012, 30013, 31010, 31013 and 31016 were compared with an image of the
   published Rev.1 Table 16 and are identical. `tests/test_data.py` holds those rows as an independent copy.
4. The Rev.1 worksheet ("taken from Table 16") and Eq. (34) were confirmed from IAEA training slides.

**Still to confirm against the official PDF:** the non-PTW rows of Table 16 (they come from the same
consensus data set, so agreement is expected), and any errata issued after publication.

## `photon_kq_supplementary.json` — chambers that are **not** in Rev.1 Table 16

TRS-398 Rev.1 tabulates 23 chamber types. The Sun Nuclear SNC600c and SNC125c are widely used but are not among
them. For these two chambers the calculator uses the Monte Carlo fits of

> Alissa M, Zink K, Tessier F, Schoenfeld AA, Czarnecki D. *Monte Carlo calculated beam quality correction
> factors for two cylindrical ionization chambers in photon beams.* Physica Medica **94** (2022) 17–23.
> https://doi.org/10.1016/j.ejmp.2021.12.012

| Item | Value | Where in the paper |
|---|---|---|
| Fit function | `kQ = [1 + exp((a − 0.572)/b)] / [1 + exp((a − TPR)/b)]`: the Andreo et al. 2020 / Rev.1 Eq. (34) form, set to 1 at TPR<sub>20,10</sub> = 0.572 instead of 0.57 (difference at 0.57: 0.007 %) | Eq. (4) |
| SNC600c | a = 1.068, b = −0.08485 | Table 6 |
| SNC125c | a = 1.097, b = −0.09749 | Table 6 |
| Cavity length (for k<sub>vol</sub>) | SNC600c 22.7 mm (radius 3.05 mm); SNC125c 7.05 mm (radius 2.375 mm) | Table 5 |
| Data range | TPR<sub>20,10</sub> 0.62–0.81 (4–25 MV sources) | Tables 3–4 |

The study used EGSnrc with ICRU Report 90 key data and was computed independently at THM and NRC. Its kQ
follow the TRS-398 convention: reference point on the chamber axis, no shift. The authors report agreement
within the 95 % confidence interval with published data for the similar PTW 30012 (SNC600c) and IBA CC13 /
Exradin A1SL (SNC125c) chambers. The calculator shows the Rev.1 kQ of PTW 30012 (or CC13) next to the SNC value
as a cross-check; between TPR<sub>20,10</sub> 0.62 and 0.80 they agree within 0.002.

These values are **not part of the IAEA code of practice**. The worksheet says so, and the user decides
whether they are acceptable under the local protocol. Any other k<sub>Q,Q0</sub> can be entered with
`kq_override` and `kq_source`.

## `chamber_matches.json` — chambers without their own Rev.1 values

87 more chamber models, and 19 chambers that have photon but no electron data. Each is matched to a chamber in Rev.1, or has a reason why no
match is sound. The k<sub>Q</sub> itself always comes from `photon_kq_rev1.json` or `electron_kq_rev1.json`. The full list is in
[CHAMBERS.md](CHAMBERS.md).

**Rule.** AAPM TG-51 (1999), Section XI, "Using other ion chambers": take the closest chamber that has data. The critical features are, in
order, the wall material, the cavity radius, an aluminium electrode and the wall thickness. TG-51 expects a match on this basis to
hold within 0.5 %, and asks the user to confirm it by comparison with a chamber that has data. Among the candidates the one with the smallest
published difference in k<sub>Q</sub> was taken.

| Item | Source |
|---|---|
| Matching rule; electron factors of the NE 2577 and Capintec PR-05; PTW 23333 and 233641 | AAPM TG-51, *Med. Phys.* **26** (1999) 1847, https://doi.org/10.1118/1.598691 |
| PTW 31003 = 31013, IC10 = CC13, redesign of the PTW 3000x liners, A-150 walls | TG-51 addendum, *Med. Phys.* **41** (2014) 041501, https://doi.org/10.1118/1.4866223 |
| Dimensions and materials of most older chambers; k<sub>Q</sub> differences where no Monte Carlo data exist | TRS-398 (2000), V.12 (2006), Tables 3, 14, 18 and 19, as reprinted in the [errata list](https://www.inmri.enea.it/component/jdownloads/?task=download.send&id=3&catid=2&Itemid=101) |
| Photon k<sub>Q</sub> differences | Muir and Rogers, *Med. Phys.* **37** (2010) 5939, https://doi.org/10.1118/1.3495537 |
| High-Z electrodes | Muir and Rogers, *Med. Phys.* **38** (2011) 1081, https://doi.org/10.1118/1.3532818 |
| Electron k<sub>Q</sub> differences | Muir and Rogers, *Med. Phys.* **41** (2014) 111701, https://doi.org/10.1118/1.4893915 |
| Plane-parallel chamber construction | Muir et al., *Med. Phys.* **39** (2012) 1618, https://doi.org/10.1118/1.3687864 |
| Rosalina FAR 65-GB | Patwe et al., *J. Med. Phys.* **49** (2024) 279, [PMC11309131](https://pmc.ncbi.nlm.nih.gov/articles/PMC11309131/) |
| SNC600c in electron beams | Alissa et al. 2022 (above), which names the PTW 30012 as its closest match |
| Current IBA, PTW and Exradin models | Manufacturers' catalogues and product pages |

**How this was verified** (`tests/test_matches.py`)

1. Every quoted difference is recalculated from the published numbers in `tests/data/match_evidence.json` and is within the limit of its grade.
2. The rule was tried on the reference-class Rev.1 chambers: for each one, the nearest chamber with the same wall and electrode has a Rev.1
   photon k<sub>Q</sub> within 0.4 %. This supports the 0.5 % limit for photon beams.
3. In electron beams the same test gives up to 0.9 % (PTW 30012 and NE 2571). A match without a published comparison is therefore called
   "close" in electron beams only if the wall thickness and the radius agree as well; otherwise it is "approximate".

**Limits**

- A match is a judgement, not a measurement. The grades and the uncertainty added for them (a rectangular distribution of ±0.5 % or
  ±1 %) are this project's, not the IAEA's.
- The electron tables here come from slides. If the printed Rev.1 Tables 20 and 21 list your chamber, enter that value with `kq_override`.
- Not found: wall and electrode of the PTW 31015, the electrodes of the Victoreen and FZH chambers.
- MR versions (Exradin …MR, PTW 31024 and 31025): no magnetic-field correction is applied.

## Verification against a clinical worksheet (Halcyon 6 MV FFF, SNC600c)

`examples/halcyon_6FFF_SSD.toml` holds the readings of a hospital worksheet (institution and serial numbers
removed); `tests/test_halcyon.py` checks them:

| Quantity | Worksheet | trs398 | Comment |
|---|---|---|---|
| Averages M1 / M2 / M3 (nC) | 11.933 / 11.930 / 11.768 | 11.9333 / 11.9297 / 11.7677 | identical |
| k<sub>TP</sub> (T 20.5 °C, P 992.5 mbar, P<sub>0</sub> 1013.2 mbar) | 1.0225973 | 1.0225976 | the worksheet uses 273.2 K (2000 edition); with 273.2 the program gives 1.0225973 exactly |
| k<sub>Q,Q0</sub> at TPR<sub>20,10</sub> 0.626 | 0.9964 | 0.9974 | 0.9964 is the TRS-398 (2000) Table 14 value for the PTW 30013/30010 Farmer; 0.9974 is the SNC600c fit of Alissa et al. 2022 |
| D<sub>w</sub>(z<sub>max</sub>), worksheet method (kQ 0.9964, no k<sub>vol</sub>) | not shown in the screenshot | 1.0043 cGy/MU | 100 MU per reading assumed |
| D<sub>w</sub>(z<sub>max</sub>), Rev.1 (kQ 0.9974, k<sub>vol</sub> 1.0012) | — | 1.0065 cGy/MU | +0.22 %: +0.10 % from kQ, +0.12 % from k<sub>vol</sub> |

## `electron_kq_rev1.json` — k<sub>Q,Q0</sub> for electron beams (Rev.1 Tables 20, 21 and 47)

| Item | Source |
|---|---|
| Table 20: k<sub>Q</sub> for chambers calibrated in ⁶⁰Co, 8 chamber types, R<sub>50</sub> 1.0–10.0 g/cm² | Images of the printed table in the IAEA/ICTP training slides and, for a second reading, the ACPSEM–ARPANSA webinar |
| Table 21: k<sub>Q,Qint</sub> with Q<sub>int</sub>: R<sub>50</sub> = 7.5 g/cm², 10 plane-parallel chamber types | Images of the printed table in the same slides |
| Table 47: parameters of Eq. (98), a + b·exp(−R<sub>50</sub>/c), and Eq. (99), a + b·R<sub>50</sub><sup>−c</sup>, 5 chamber types | Images of the printed table in the same slides |
| `fit_co60`, `fit_qint` | Least-squares fits of each table row made for this project, used only to interpolate between table points |
| Cavity radii (used **only** to place cylindrical chambers 0.5·r<sub>cyl</sub> deeper) | Manufacturer data and published chamber descriptions. A 0.1 mm error moves the chamber by 0.05 mm. |

Slides: [IAEA/ICTP, electron beams](https://indico.ictp.it/event/10876/session/0/contribution/8/material/slides/0.pdf),
[ACPSEM–ARPANSA webinar](https://www.acpsem.org.au/Tenant/C0000020/2024/TRS398%20Revision%201%20-%20Changes%20and%20Recommendations.pdf).

**How this was verified** (`tests/test_electrons.py`)

1. The Table 47 parameters reproduce Table 20 within 0.0006 over the whole range. The two were read from
   separate images.
2. Table 20 divided by its value at 7.5 g/cm² gives Table 21 within 0.0002 for the Roos and NACP-02, the two
   chambers in both tables.
3. Every row decreases steadily with R<sub>50</sub> and lies on the Rev.1 functional form within 0.0003. A single mistyped
   digit in the third decimal would show.
4. Table 20 reads the same in both sets of slides.

**Limits**

- The values come from pictures of the tables, not from the official PDF. The printed tables may list more
  chambers than the slides show.
- k<sub>Q,Qint</sub> of the cylindrical chambers is calculated here as k<sub>Q</sub>/k<sub>Q</sub>(7.5) from Table 20.
- The electron part has not been compared with a clinical worksheet. The readings in the electron examples are
  made up.

**Still to confirm against the official PDF:** all values of Tables 20, 21 and 47.

## `uncertainty_electron_rev1.json` — Rev.1 Tables 24 and 25

Table 24 (⁶⁰Co calibration) is complete, and its components add in quadrature to the printed totals. For Table 25
(electron-beam calibration) only the combined values are included.

## `recombination_rev1.json` — two-voltage coefficients (Rev.1 Table 10)

The Rev.1 worksheet, section 3(d), computes k<sub>s</sub> = a<sub>0</sub> + a<sub>1</sub>(M<sub>1</sub>/M<sub>2</sub>) +
a<sub>2</sub>(M<sub>1</sub>/M<sub>2</sub>)² "using Table 10 for a beam of type pulsed / pulsed-scanned". The
coefficients bundled here are the Weinhous & Meli (1984) values of TRS-398 (2000) Table 9, for V<sub>1</sub>/V<sub>2</sub>
= 2.0, 2.5, 3.0, 3.5, 4.0 and 5.0. In every row a<sub>0</sub> + a<sub>1</sub> + a<sub>2</sub> ≈ 1, so k<sub>s</sub> = 1
when M<sub>1</sub> = M<sub>2</sub>.

The closed form k<sub>s</sub> = (n − 1)/(n − M<sub>1</sub>/M<sub>2</sub>) (n<sup>2</sup> for continuous beams) is
"Method 2" in the IAEA Rev.1 training material. It is used as a cross-check and for voltage ratios that are not
tabulated.

**Still to confirm:** that Rev.1 Table 10 reproduces the 2000 coefficients unchanged.

## `kvol_generic_rev1.json` — k<sub>vol</sub> for FFF beams (Rev.1 Table 11, Section 4.4.3.5)

- The generic table (L = 0.5–2.5 cm, TPR<sub>20,10</sub> = 0.60–0.75) was transcribed from Rev.1 Table 11.
- The formula k<sub>vol</sub> = 1 + (0.0062 Q − 0.0036)(100/SDD)² L² was taken from the Rev.1 worksheet,
  section 3(e).
- Over the whole table the formula and the table agree to within 0.001. The largest difference is at
  L = 2.5 cm, TPR<sub>20,10</sub> = 0.75 (1.0066 against 1.006). The calculator uses the formula, as the
  worksheet does.

## `uncertainty_rev1.json` — Rev.1 Table 17

The components were transcribed from Table 17. They combine in quadrature to 0.6 % (step 1), 0.8 % (step 2) and
1.0 % overall, which `tests/test_data.py` checks.

## `photon_kq_2000_legacy.json` — superseded values, for comparison only

This file holds TRS-398 (2000), Table 14 (version 12, 2006), for the 13 chamber types that also appear in
Rev.1 and for the older models in the library (65 rows). The 13 rows were checked against images of the printed table; all rows were read by
script from the errata list above, and the 13 agree. These values are used only to show how much
D<sub>w</sub> moves when you change from the 2000 to the Rev.1 k<sub>Q</sub>. They are never used in the
calculation.

## Formulas in code

| Quantity | Expression | Reference |
|---|---|---|
| k<sub>TP</sub> | (273.15 + T)/(273.15 + T<sub>0</sub>) · P<sub>0</sub>/P, with T and P the means of all readings | Rev.1 worksheet 3(a) |
| k<sub>pol</sub> | (\|M<sub>+</sub>\| + \|M<sub>−</sub>\|)/(2M) | Rev.1 worksheet 3(c) |
| k<sub>Q,Q0</sub> with a photon calibration beam | k<sub>Q,Co</sub>/k<sub>Q0,Co</sub> | Rev.1 Chapter 3 (intermediate quality) |
| TPR<sub>20,10</sub> from PDD<sub>20,10</sub> | 1.2661 PDD<sub>20,10</sub> − 0.0595 | TRS-398 (2000); informative only |
| TPR<sub>20,10</sub> from PDD(10) | −0.7898 + 0.0329 PDD(10) − 0.000166 PDD(10)² | TRS-398 (2000); informative only |
| D<sub>w</sub>(z<sub>max</sub>) | 100 D/PDD(z<sub>ref</sub>) (SSD) or D/TMR(z<sub>ref</sub>) (SAD) | Rev.1 worksheet section 5 |
| R<sub>50</sub> from R<sub>50,ion</sub> | 1.029 R<sub>50,ion</sub> − 0.06 (≤ 10 g/cm²), 1.059 R<sub>50,ion</sub> − 0.37 (above) | Rev.1 Eq. (37) |
| k<sub>Q,Q0</sub> with an electron calibration beam | k<sub>Q,Qint</sub>/k<sub>Q0,Qint</sub> | Rev.1 Table 21 and Chapter 3 |
| Electron reference conditions | water, z<sub>ref</sub> = 0.6 R<sub>50</sub> − 0.1 g/cm², SSD = 100 cm, 10 cm × 10 cm at the surface | Rev.1 Table 19 |
| Photon reference conditions | water, z<sub>ref</sub> = 10 g/cm², SSD/SCD = 100 cm (or the SAD), 10 cm × 10 cm | Rev.1 Table 15 |
