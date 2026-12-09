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
Rev.1. Each value was checked against images of the printed table. These values are used only to show how much
D<sub>w</sub> moves when you change from the 2000 to the Rev.1 k<sub>Q</sub>. They are never used in the
calculation.

## Formulas in code

| Quantity | Expression | Reference |
|---|---|---|
| k<sub>TP</sub> | (273.15 + T)/(273.15 + T<sub>0</sub>) · P<sub>0</sub>/P | Rev.1 worksheet 3(a) |
| k<sub>pol</sub> | (\|M<sub>+</sub>\| + \|M<sub>−</sub>\|)/(2M) | Rev.1 worksheet 3(c) |
| k<sub>Q,Q0</sub> with a photon calibration beam | k<sub>Q,Co</sub>/k<sub>Q0,Co</sub> | Rev.1 Chapter 3 (intermediate quality) |
| TPR<sub>20,10</sub> from PDD<sub>20,10</sub> | 1.2661 PDD<sub>20,10</sub> − 0.0595 | TRS-398 (2000); informative only |
| TPR<sub>20,10</sub> from PDD(10) | −0.7898 + 0.0329 PDD(10) − 0.000166 PDD(10)² | TRS-398 (2000); informative only |
| D<sub>w</sub>(z<sub>max</sub>) | 100 D/PDD(z<sub>ref</sub>) (SSD) or D/TMR(z<sub>ref</sub>) (SAD) | Rev.1 worksheet section 5 |
| Reference conditions | water, z<sub>ref</sub> = 10 g/cm², SSD/SCD = 100 cm (or the SAD), 10 cm × 10 cm | Rev.1 Table 15 |
