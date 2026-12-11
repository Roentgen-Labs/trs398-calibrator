import pytest

from trs398 import ChamberNotFound, find_chambers, get_chamber


@pytest.mark.parametrize(
    "query,expected",
    [
        ("30013", "ptw_30013"),
        ("PTW30013", "ptw_30013"),
        ("TN30013", "ptw_30013"),
        ("PTW 30006", "ptw_30006"),
        ("NE2571", "ne_2571"),
        ("ne 2571", "ne_2571"),
        ("FC65-G", "iba_fc65g"),
        ("fc65g", "iba_fc65g"),
        ("IC70", "iba_ic70"),
        ("CC13", "iba_cc13"),
        ("A12", "exradin_a12"),
        ("Exradin A12S", "exradin_a12s"),
        ("IC05", "iba_cc08"),
        ("2611", "ne_2561"),
        ("PR-06C/G", "capintec_pr06c"),
    ],
)
def test_lookup(query, expected):
    assert get_chamber(query).id == expected


@pytest.mark.parametrize("query", ["fc65", "PTW 3001", "Farmer", "pinpoint 3d"])
def test_ambiguous_lookup_lists_candidates(query):
    with pytest.raises(ChamberNotFound) as exc:
        get_chamber(query)
    assert exc.value.ambiguous
    assert len(exc.value.suggestions) > 1


def test_typo_gets_suggestion():
    with pytest.raises(ChamberNotFound) as exc:
        get_chamber("NE 2517")
    assert any(c.id == "ne_2571" for c in exc.value.suggestions)


def test_unknown_chamber():
    with pytest.raises(ChamberNotFound):
        get_chamber("zzzz")
    assert find_chambers("") == []


def test_reference_class_flags():
    assert not get_chamber("31016").reference_class
    assert not get_chamber("A28").reference_class
    assert not get_chamber("31021").reference_class
    assert get_chamber("30013").reference_class


def test_table_interpolation_and_legacy():
    ch = get_chamber("NE2571")
    assert ch.kq_from_table(0.68) == 0.9919
    assert ch.kq_from_table(0.665) == pytest.approx((0.9951 + 0.9919) / 2)
    assert ch.legacy_kq_2000(0.68) == 0.993
    assert get_chamber("A26").legacy_kq_2000(0.68) is None
    with pytest.raises(ValueError):
        ch.kq_from_table(0.84)
