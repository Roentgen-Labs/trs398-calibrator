import math

import pytest

from trs398 import PhotonCalibration, get_chamber

BASE = dict(
    tpr2010=0.668, chamber="PTW 30013", ndw=0.0533, readings=[12.421, 12.425, 12.423], monitor_units=100,
    temperature_c=22.4, pressure_kpa=100.62, readings_plus=[12.423], readings_minus=[12.437],
    v1=300, v2=100, readings_v2=[12.325], pdd_zref=66.8,
)


def kq_ref(a, b, tpr):
    return (1 + math.exp((a - 0.57) / b)) / (1 + math.exp((a - tpr) / b))


def test_full_worksheet_by_hand():
    r = PhotonCalibration(**BASE).calculate()
    m1 = 12.423 / 100
    ktp = (273.15 + 22.4) / 293.15 * 101.325 / 100.62
    kpol = (12.423 + 12.437) / (2 * 12.423)
    q = 12.423 / 12.325
    ks = 1.198 - 0.875 * q + 0.677 * q * q
    kq = kq_ref(1.18273, -0.13256, 0.668)
    dose_zref = m1 * ktp * kpol * ks * 0.0533 * kq
    assert r.m_per_mu == pytest.approx(m1)
    assert r.k_tp == pytest.approx(ktp)
    assert r.k_pol == pytest.approx(kpol)
    assert r.k_s == pytest.approx(ks)
    assert r.k_vol == 1.0
    assert r.kq == pytest.approx(kq)
    assert r.dose_zref_gy_per_mu == pytest.approx(dose_zref)
    assert r.dose_zmax_gy_per_mu == pytest.approx(100 * dose_zref / 66.8)
    assert r.dose_zmax_cgy_per_mu == pytest.approx(1.0001, abs=5e-4)
    assert r.warnings == []
    assert r.kq_table == pytest.approx(get_chamber("30013").kq_from_table(0.668))
    assert r.kq_legacy_2000 is not None and r.legacy_dose_change_pct < 0


def test_sad_fff_uses_sad_as_sdd():
    r = PhotonCalibration(**{**BASE, "fff": True, "setup": "SAD", "pdd_zref": None, "tmr_zref": 0.78}).calculate()
    assert r.sdd_cm == 100
    assert r.cavity_length_cm == pytest.approx(2.3)
    assert r.k_vol == pytest.approx(1 + (0.0062 * 0.668 - 0.0036) * 2.3**2)
    assert r.dose_zmax_gy_per_mu == pytest.approx(r.dose_zref_gy_per_mu / 0.78)


def test_ssd_fff_uses_ssd_plus_zref():
    r = PhotonCalibration(**{**BASE, "fff": True, "cavity_length_cm": 2.0}).calculate()
    assert r.sdd_cm == 110
    assert r.k_vol == pytest.approx(1 + (0.0062 * 0.668 - 0.0036) * (100 / 110) ** 2 * 4.0)


def test_fff_needs_cavity_length_when_unknown():
    with pytest.raises(ValueError, match="cavity_length_cm"):
        PhotonCalibration(**{**BASE, "chamber": "A26", "fff": True}).calculate()


def test_photon_calibration_quality():
    r = PhotonCalibration(**{**BASE, "calibration_quality": 0.70}).calculate()
    ch = get_chamber("30013")
    assert r.kq == pytest.approx(ch.kq(0.668) / ch.kq(0.70))
    assert r.kq_legacy_2000 is None
    assert PhotonCalibration(**{**BASE, "calibration_quality": "0.57"}).calculate().kq == pytest.approx(ch.kq(0.668))


def test_kq_override():
    r = PhotonCalibration(**{**BASE, "kq_override": 0.9901, "kq_source": "PSDL"}).calculate()
    assert r.kq == 0.9901 and "PSDL" in r.kq_method


def test_kpol_at_calibration():
    r = PhotonCalibration(**{**BASE, "kpol_at_calibration": 1.0010}).calculate()
    assert r.k_pol == pytest.approx(r.k_pol_user / 1.0010)


def test_negative_polarity_user():
    r = PhotonCalibration(**{**BASE, "user_polarity": "-", "readings": [-12.437], "readings_plus": [12.423],
                             "readings_minus": None, "readings_v2": [-12.339]}).calculate()
    assert r.k_pol == pytest.approx((12.423 + 12.437) / (2 * 12.437))
    assert r.dose_zref_gy_per_mu < 0 or r.dose_zref_gy_per_mu > 0  # sign follows the electrometer


def test_missing_measurements_raise_warnings():
    r = PhotonCalibration(**{**BASE, "readings_plus": None, "readings_minus": None, "v1": None,
                             "readings_v2": None, "pdd_zref": None}).calculate()
    text = " ".join(f.message for f in r.findings)
    assert "k_pol assumed" in text and "k_s assumed" in text and "z_ref only" in text
    assert r.dose_zmax_gy_per_mu is None and r.deviation_pct is None


def test_non_reference_chamber_and_tpr_range_warnings():
    r = PhotonCalibration(**{**BASE, "chamber": "31016", "tpr2010": 0.83}).calculate()
    messages = " ".join(w.message for w in r.warnings)
    assert "reference-class" in messages and "outside the range" in messages


def test_tolerance_warning():
    r = PhotonCalibration(**{**BASE, "pdd_zref": 64.0}).calculate()
    assert r.deviation_pct > 2 and any("tolerance" in w.message for w in r.warnings)


@pytest.mark.parametrize(
    "change,match",
    [
        ({"pressure_kpa": 1006.2}, "hPa"),
        ({"setup": "SAD", "pdd_zref": None, "tmr_zref": 78.0}, "fraction"),
        ({"tpr2010": 66.8}, "plausible"),
        ({"temperature_c": 72.0}, "temperature"),
        ({"ndw": 0}, "positive"),
        ({"readings": []}, "reading"),
        ({"setup": "SAD"}, "tmr_zref"),
    ],
)
def test_input_validation(change, match):
    with pytest.raises(ValueError, match=match):
        PhotonCalibration(**{**BASE, **change}).calculate()


def test_from_dict_nested_with_pressure_unit():
    values = {"beam": {"tpr2010": 0.668, "chamber": "30013"},
              "readings": {"readings": [12.4], "monitor_units": 100, "temperature_c": 20, "pressure": 1013.25,
                           "pressure_unit": "hPa"},
              "ndw": 0.0533}
    cal = PhotonCalibration.from_dict(values)
    assert cal.pressure_kpa == pytest.approx(101.325)
    with pytest.raises(ValueError, match="unknown"):
        PhotonCalibration.from_dict({**values, "colour": "red"})
    with pytest.raises(ValueError, match="more than once"):
        PhotonCalibration.from_dict({**values, "x": {"ndw": 1}})


def test_to_dict_round_trip():
    cal = PhotonCalibration(**BASE)
    again = PhotonCalibration.from_dict(cal.to_dict())
    assert again.calculate().dose_zref_gy_per_mu == pytest.approx(cal.calculate().dose_zref_gy_per_mu)
    d = cal.calculate().to_dict()
    assert d["code_of_practice"].startswith("IAEA TRS-398 Rev.1")
    assert d["results"]["kq"] == pytest.approx(cal.calculate().kq)


# --- units and repeated environmental readings (1.1) -----------------------------------------


@pytest.mark.parametrize("value,unit", [(0.0533, "Gy/nC"), (5.33, "cGy/nC"), (53.3, "mGy/nC")])
def test_ndw_units_give_the_same_dose(value, unit):
    r = PhotonCalibration(**{**BASE, "ndw": value, "ndw_unit": unit}).calculate()
    assert r.ndw_gy == pytest.approx(0.0533)
    assert r.dose_zmax_cgy_per_mu == pytest.approx(PhotonCalibration(**BASE).calculate().dose_zmax_cgy_per_mu)


def test_ndw_unit_must_match_reading_unit_and_be_known():
    with pytest.raises(ValueError, match="does not match reading_unit"):
        PhotonCalibration(**{**BASE, "ndw_unit": "Gy/rdg"}).calculate()
    with pytest.raises(ValueError, match="ndw_unit must look like"):
        PhotonCalibration(**{**BASE, "ndw_unit": "Sv/nC"}).calculate()


def test_wrong_ndw_unit_is_flagged():
    r = PhotonCalibration(**{**BASE, "ndw": 5.33}).calculate()  # cGy/nC value entered as Gy/nC
    assert any("check the unit of N_D,w" in f.message for f in r.warnings)


def test_temperature_and_pressure_lists_are_averaged():
    r = PhotonCalibration(**{**BASE, "temperature_c": [22.0, 22.8], "pressure_kpa": [100.60, 100.64]}).calculate()
    assert r.temperature_c == pytest.approx(22.4) and r.pressure_kpa == pytest.approx(100.62)
    assert r.k_tp == pytest.approx(PhotonCalibration(**BASE).calculate().k_tp)
    assert any("Temperature readings span 0.8 C" in f.message and f.level == "info" for f in r.findings)
    r = PhotonCalibration(**{**BASE, "temperature_c": [21.0, 23.5]}).calculate()
    assert any("thermal equilibrium" in f.message for f in r.warnings)
    with pytest.raises(ValueError, match="temperature 60"):
        PhotonCalibration(**{**BASE, "temperature_c": [22.0, 60.0]}).calculate()
    with pytest.raises(ValueError, match="looks like hPa"):
        PhotonCalibration(**{**BASE, "pressure_kpa": [100.6, 1006.0]}).calculate()


def test_from_dict_converts_pressure_lists_and_p0():
    cal = PhotonCalibration.from_dict({**{k: v for k, v in BASE.items() if k != "pressure_kpa"},
                                       "pressure": [1006.2, 1006.2], "p0": 1013.25, "pressure_unit": "hPa"})
    assert cal.pressure_kpa == pytest.approx([100.62, 100.62]) and cal.p0_kpa == pytest.approx(101.325)
    with pytest.raises(ValueError, match="needs 'pressure' or 'p0'"):
        PhotonCalibration.from_dict({**BASE, "pressure_unit": "hPa"})
    with pytest.raises(ValueError, match="P0 = 1013"):
        PhotonCalibration(**{**BASE, "p0_kpa": 1013.25}).calculate()


def test_kq_override_is_compared_with_the_fit():
    r = PhotonCalibration(**{**BASE, "kq_override": 0.9964, "kq_source": "local"}).calculate()
    assert r.kq == 0.9964 and r.kq_fit == pytest.approx(PhotonCalibration(**BASE).calculate().kq)
    assert any("entered directly (0.9964) differs" in f.message for f in r.findings)


def test_chamber_outside_rev1_is_noted_and_cross_checked():
    r = PhotonCalibration(**{**BASE, "chamber": "SNC600c"}).calculate()
    assert "Alissa et al. 2022" in r.kq_method and r.kq_table is None and r.kq_legacy_2000 is None
    assert r.kq_similar[0] == "PTW 30012 Farmer"
    assert any("Not in TRS-398 Rev.1 Table 16" in f.message and f.level == "info" for f in r.findings)
    r = PhotonCalibration(**{**BASE, "chamber": "SNC600c", "tpr2010": 0.83}).calculate()
    assert any("data behind the published fit" in f.message for f in r.warnings)
