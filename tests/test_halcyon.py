"""Verification against a clinical worksheet: Halcyon 6 MV FFF, SNC600c chamber, SSD set-up.

Values in the worksheet: N_D,w = 5.168 cGy/nC, T = 21 / 20 / 20.5 C, P = 992.5 mbar (x3), T0 = 20 C,
P0 = 1013.2 mbar, k_TP = 1.0225973, kQ = 0.9964, TPR20,10 ("D20/10") = 0.626, PDD(10) = 62.99 %,
M1 (+300 V) = 11.935 / 11.933 / 11.932, M2 (-300 V) = 11.930 / 11.930 / 11.929,
M3 (+100 V) = 11.768 / 11.769 / 11.766, averages 11.933 / 11.930 / 11.768 nC.
"""

import dataclasses
from pathlib import Path

import pytest

from trs398 import get_chamber, k_tp, report
from trs398.cli import load_input

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "halcyon_6FFF_SSD.toml"


@pytest.fixture(scope="module")
def cal():
    return load_input(EXAMPLE)


@pytest.fixture(scope="module")
def result(cal):
    return cal.calculate()


def test_averages_match_worksheet(result):
    assert round(result.m_raw, 3) == 11.933
    sets = report.reading_sets(result)
    assert [round(sum(v) / len(v), 3) for _, _, v in sets] == [11.933, 11.930, 11.768]


def test_ktp_matches_worksheet(cal, result):
    assert cal.p0_kpa == pytest.approx(101.32)
    assert result.temperature_c == pytest.approx(20.5) and result.pressure_kpa == pytest.approx(99.25)
    # The worksheet uses 273.2 K (TRS-398 2000): 1.0225973. Rev.1 uses 273.15 K.
    assert (273.2 + 20.5) / (273.2 + 20) * 1013.2 / 992.5 == pytest.approx(1.0225973, abs=5e-8)
    assert result.k_tp == pytest.approx(1.0225973, abs=5e-7)
    assert result.k_tp == pytest.approx(k_tp(20.5, 99.25, 20.0, 101.32))


def test_worksheet_kq_is_the_2000_farmer_value():
    # 0.9964 is TRS-398 (2000) Table 14 for the PTW 30013/30010 Farmer at TPR20,10 = 0.626.
    assert get_chamber("ptw_30013").legacy_kq_2000(0.626) == pytest.approx(0.9964, abs=5e-5)
    assert get_chamber("ptw_30010").legacy_kq_2000(0.626) == pytest.approx(0.9964, abs=5e-5)


def test_rev1_factors(result):
    assert result.ndw_gy == pytest.approx(0.05168)
    assert result.k_pol == pytest.approx((11.933333 + 11.929667) / (2 * 11.933333), abs=1e-6)
    assert result.recombination.voltage_ratio == 3.0
    assert result.k_s == pytest.approx(1.198 - 0.875 * 1.0140781 + 0.677 * 1.0140781**2, abs=1e-6)
    assert result.k_vol == pytest.approx(1 + (0.0062 * 0.626 - 0.0036) * (100 / 110) ** 2 * 2.27**2)
    assert result.kq == pytest.approx(0.99744, abs=1e-5)
    assert result.kq_similar[0] == "PTW 30012 Farmer"
    assert result.warnings == []


def test_dose(result):
    assert result.dose_zref_cgy_per_mu == pytest.approx(0.63402, abs=5e-5)
    assert result.dose_zmax_cgy_per_mu == pytest.approx(1.00655, abs=5e-5)
    assert result.deviation_pct == pytest.approx(0.65, abs=0.01)


def test_worksheet_method_reproduced_with_kq_override(cal):
    """The worksheet's method (kQ 0.9964, no k_vol) gives 1.0043 cGy/MU; Rev.1 adds about +0.22 %."""
    sheet = dataclasses.replace(cal, fff=False, kq_override=0.9964, kq_source="worksheet").calculate()
    assert sheet.dose_zmax_cgy_per_mu == pytest.approx(1.00429, abs=5e-5)
    assert any("differs by -0.10%" in f.message for f in sheet.findings)
    rev1 = cal.calculate()
    assert (rev1.dose_zmax_cgy_per_mu / sheet.dose_zmax_cgy_per_mu - 1) * 100 == pytest.approx(0.22, abs=0.01)


def test_pdf_lists_every_reading(result):
    import zlib, re

    pdf = report.to_pdf(result)
    text = b"".join(zlib.decompress(m) for m in re.findall(rb"stream\n(.*?)\nendstream", pdf, re.S))
    for value in (b"11.935", b"11.933", b"11.932", b"11.930", b"11.929", b"11.768", b"11.769", b"11.766",
                  b"21.0", b"20.0", b"20.5", b"992.5", b"5.168 cGy/nC", b"1.0065"):
        assert value in text, value
