import pytest

from trs398.corrections import k_pol, k_s, k_tp, k_vol_fff, k_vol_generic_table, ks_linear, ks_quadratic


def test_ktp_reference_conditions():
    assert k_tp(20.0, 101.325) == pytest.approx(1.0)


def test_ktp_value():
    expected = (273.15 + 22.4) / (273.15 + 20.0) * 101.325 / 100.62
    assert k_tp(22.4, 100.62) == pytest.approx(expected)
    assert k_tp(22.4, 100.62) == pytest.approx(1.01525, abs=5e-6)


def test_ktp_other_reference_temperature():
    assert k_tp(22.0, 101.325, t0_c=22.0) == pytest.approx(1.0)


def test_kpol():
    assert k_pol(20.0, 20.0, 20.0) == 1.0
    assert k_pol(20.00, -20.04, 20.00) == pytest.approx(1.001)
    assert k_pol(20.00, -20.04, -20.04) == pytest.approx(40.04 / 40.08)
    with pytest.raises(ValueError):
        k_pol(1, 1, 0)


def test_ks_quadratic_table10():
    # pulsed, V1/V2 = 3: a = 1.198, -0.875, 0.677
    q = 1.008
    assert ks_quadratic(20.16, 20.0, 300, 100, "pulsed") == pytest.approx(1.198 - 0.875 * q + 0.677 * q * q)
    # pulsed-scanned, V1/V2 = 2: a = 4.711, -8.242, 4.533
    assert ks_quadratic(20.16, 20.0, 200, 100, "pulsed-scanned") == pytest.approx(4.711 - 8.242 * q + 4.533 * q * q)
    with pytest.raises(ValueError):
        ks_quadratic(20.1, 20.0, 400, 150, "pulsed")


def test_ks_linear():
    assert ks_linear(20.16, 20.0, 300, 100, "pulsed") == pytest.approx(2.0 / (3.0 - 1.008))
    assert ks_linear(20.16, 20.0, 300, 100, "continuous") == pytest.approx(8.0 / (9.0 - 1.008))


def test_ks_auto_selects_method():
    tab = k_s(20.16, 20.0, 300, 100)
    assert "Table 10" in tab.method and tab.cross_check is not None
    assert abs(tab.k_s - tab.cross_check) < 0.0005  # both expressions agree for small corrections
    untab = k_s(20.10, 20.0, 400, 150)
    assert "closed form" in untab.method and untab.cross_check is None
    assert untab.k_s == pytest.approx((400 / 150 - 1) / (400 / 150 - 20.10 / 20.0))


def test_ks_without_recombination_is_one():
    assert k_s(20.0, 20.0, 300, 100).k_s == pytest.approx(1.0, abs=1e-3)


@pytest.mark.parametrize("v1,v2", [(100, 300), (300, 300), (300, 0)])
def test_ks_rejects_bad_voltages(v1, v2):
    with pytest.raises(ValueError):
        k_s(20.0, 19.9, v1, v2)


def test_kvol():
    assert k_vol_fff(0.63, 0.0) == 1.0
    assert k_vol_fff(0.63, 2.3, 100) == pytest.approx(1 + (0.0062 * 0.63 - 0.0036) * 2.3**2)
    # farther from the source the beam is broader, so the correction shrinks
    assert k_vol_fff(0.70, 2.3, 110) < k_vol_fff(0.70, 2.3, 100)


def test_kvol_generic_table_nodes():
    assert k_vol_generic_table(0.72, 2.5) == 1.005
    assert k_vol_generic_table(0.645, 2.0) == pytest.approx((1.001 + 1.002) / 2)
