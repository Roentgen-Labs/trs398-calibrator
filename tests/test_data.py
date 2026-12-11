"""Integrity checks of the bundled TRS-398 Rev.1 data."""

import math

import pytest

from trs398 import all_chambers, data, get_chamber, k_vol_fff, rev1_chambers

# Rev.1 Table 16 rows for the PTW chambers, transcribed independently from the published table
# (TPR20,10 = 0.56, 0.59, 0.62, 0.65, 0.68, 0.70, 0.72, 0.74, 0.76, 0.78, 0.80, 0.82).
REV1_TABLE16_PTW = {
    "PTW 30010 Farmer": [1.0005, 0.9989, 0.9967, 0.9938, 0.9901, 0.9869, 0.9832, 0.9787, 0.9734, 0.9671, 0.9595, 0.9506],
    "PTW 30011 Farmer": [1.0005, 0.9989, 0.9969, 0.9942, 0.9906, 0.9875, 0.9838, 0.9793, 0.9739, 0.9674, 0.9595, 0.9501],
    "PTW 30012 Farmer": [1.0004, 0.9990, 0.9970, 0.9944, 0.9910, 0.9881, 0.9846, 0.9804, 0.9754, 0.9694, 0.9622, 0.9536],
    "PTW 30013 Farmer": [1.0007, 0.9984, 0.9956, 0.9920, 0.9876, 0.9840, 0.9800, 0.9753, 0.9699, 0.9636, 0.9565, 0.9484],
    "PTW 31010 Semiflex": [1.0008, 0.9982, 0.9952, 0.9914, 0.9869, 0.9835, 0.9795, 0.9750, 0.9700, 0.9643, 0.9579, 0.9507],
    "PTW 31013 Semiflex": [1.0007, 0.9985, 0.9958, 0.9924, 0.9882, 0.9848, 0.9810, 0.9765, 0.9714, 0.9655, 0.9588, 0.9511],
    "PTW 31016 PinPoint 3D": [1.0006, 0.9987, 0.9962, 0.9930, 0.9888, 0.9853, 0.9812, 0.9762, 0.9703, 0.9632, 0.9549, 0.9451],
}


def test_23_chamber_types_with_unique_ids():
    chambers = rev1_chambers()
    assert len(chambers) == 23
    assert len({c.id for c in all_chambers()}) == len(all_chambers())
    assert data.photon_kq()["tpr_columns"] == [0.56, 0.59, 0.62, 0.65, 0.68, 0.70, 0.72, 0.74, 0.76, 0.78, 0.80, 0.82]


@pytest.mark.parametrize("chamber", rev1_chambers(), ids=lambda c: c.id)
def test_fit_reproduces_table16(chamber):
    """Eq. (34) with the chamber's a, b must reproduce every tabulated value to rounding (4 decimals)."""
    for tpr, tabulated in zip(chamber.tpr_columns, chamber.kq_table):
        assert abs(chamber.kq(tpr) - tabulated) <= 0.000055, (chamber.name, tpr)


@pytest.mark.parametrize("chamber", [c for c in all_chambers() if c.has_kq], ids=lambda c: c.id)
def test_kq_is_unity_at_cobalt(chamber):
    assert chamber.kq(chamber.tpr_co60) == pytest.approx(1.0, abs=1e-12)
    assert chamber.kq(0.57) == pytest.approx(1.0, abs=1e-4)


# Alissa et al., Phys. Med. 94 (2022) 17-23, Table 6 (Eq. 4) and Table 5 (cavity length).
ALISSA_2022 = {"snc_600c": (1.068, -0.08485, 22.7, "ptw_30012"), "snc_125c": (1.097, -0.09749, 7.05, "iba_cc13")}


@pytest.mark.parametrize("cid", ALISSA_2022)
def test_supplementary_chambers_match_alissa_2022(cid):
    a, b, length_mm, similar = ALISSA_2022[cid]
    ch = get_chamber(cid)
    assert (ch.a, ch.b, ch.tpr_co60) == (a, b, 0.572)
    assert ch.cavity_length_cm == pytest.approx(length_mm / 10)
    assert not ch.in_rev1 and not ch.has_table and ch.similar_to == similar
    # the paper reports agreement with the similar chamber within the 95 % confidence interval
    for tpr in (0.62, 0.68, 0.74, 0.80):
        assert ch.kq(tpr) == pytest.approx(ch.similar_chamber().kq(tpr), abs=0.003)
    with pytest.raises(ValueError, match="not in TRS-398 Rev.1"):
        ch.kq_from_table(0.68)


@pytest.mark.parametrize("name,row", REV1_TABLE16_PTW.items())
def test_ptw_rows_match_published_table16(name, row):
    assert list(get_chamber(name).kq_table) == row


@pytest.mark.parametrize("beam", ["pulsed", "pulsed-scanned"])
def test_recombination_coefficients_give_unity_without_recombination(beam):
    for ratio, (a0, a1, a2) in data.recombination()[beam].items():
        assert a0 + a1 + a2 == pytest.approx(1.0, abs=0.004), ratio


def test_kvol_formula_agrees_with_generic_table11():
    t = data.kvol_generic()
    for length, row in zip(t["cavity_length_cm"], t["values"]):
        for tpr, tabulated in zip(t["tpr_columns"], row):
            assert abs(k_vol_fff(tpr, length, 100.0) - tabulated) <= 0.0011, (length, tpr)


def test_legacy_rows_refer_to_rev1_chambers():
    ids = {c.id for c in all_chambers()}
    legacy = data.photon_kq_legacy()
    assert len(legacy["tpr_columns"]) == 15
    for row in legacy["chambers"]:
        assert row["id"] in ids
        assert len(row["kq_table"]) == 15


def test_uncertainty_budget_is_quadrature_sum():
    unc = data.uncertainty()
    totals = []
    for step in unc["steps"]:
        rss = math.sqrt(sum(v * v for _, v in step["components"]))
        assert round(rss, 1) == step["combined"]
        totals.append(rss)
    assert round(math.hypot(*totals), 1) == unc["combined_total"] == 1.0
