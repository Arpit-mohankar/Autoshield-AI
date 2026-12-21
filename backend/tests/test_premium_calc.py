import pytest

from app.services.premium_calc import (
    PremiumError,
    Zone,
    calculate_idv,
    calculate_premium,
    idv_depreciation_rate,
    lookup_tp_premium,
    ncb_rate,
)


def plans_by_name(quote):
    return {p.name: p for p in quote.plans}


class TestReferenceQuote:
    """2-year-old Maruti Swift (1197cc, ex-showroom Rs 6.5L), 1 claim-free year.

    Expected numbers come from the reference walkthrough:
    TP only Rs 4,030 / Comprehensive Rs 18,757 / Comprehensive + Zero Dep Rs 20,966.
    """

    @pytest.fixture
    def quote(self):
        return calculate_premium(
            vehicle="Maruti Suzuki Swift",
            ex_showroom_price=650_000,
            engine_cc=1197,
            age_years=2,
            claim_free_years=1,
        )

    def test_idv(self, quote):
        assert quote.idv == 520_000
        assert quote.idv_depreciation_percent == 20

    def test_third_party_only(self, quote):
        tp = plans_by_name(quote)["Third Party Only"]
        assert (tp.third_party, tp.gst, tp.total) == (3416, 614, 4030)

    def test_comprehensive(self, quote):
        c = plans_by_name(quote)["Comprehensive"]
        assert c.own_damage == 15_600
        assert c.ncb_discount == 3_120
        assert c.gst == 2_861
        assert c.total == 18_757

    def test_comprehensive_zero_dep(self, quote):
        z = plans_by_name(quote)["Comprehensive + Zero Depreciation"]
        assert z.zero_dep == 1_872
        assert z.gst == 3_198
        assert z.total == 20_966


@pytest.mark.parametrize(
    ("age", "rate"),
    [
        (0.25, "0.05"),
        (0.5, "0.05"),
        (0.9, "0.15"),
        (1.5, "0.20"),
        (2, "0.20"),
        (2.5, "0.30"),
        (3.5, "0.40"),
        (5, "0.50"),
        (6, "0.55"),
        (7.5, "0.65"),
        (20, "0.85"),
    ],
)
def test_idv_depreciation_schedule(age, rate):
    assert str(idv_depreciation_rate(age)) == rate


@pytest.mark.parametrize(
    ("cc", "premium"), [(796, 2094), (1000, 2094), (1197, 3416), (1500, 3416), (1956, 7897)]
)
def test_tp_premium_slabs(cc, premium):
    assert lookup_tp_premium(cc) == premium


@pytest.mark.parametrize(
    ("years", "pct"), [(0, 0), (1, 20), (2, 25), (3, 35), (4, 45), (5, 50), (9, 50)]
)
def test_ncb_ladder(years, pct):
    assert int(ncb_rate(years) * 100) == pct


def test_ncb_applies_to_od_only():
    no_ncb = plans_by_name(
        calculate_premium(vehicle="x", ex_showroom_price=800_000, engine_cc=1199, age_years=1)
    )
    max_ncb = plans_by_name(
        calculate_premium(
            vehicle="x", ex_showroom_price=800_000, engine_cc=1199, age_years=1, claim_free_years=5
        )
    )
    assert no_ncb["Third Party Only"].total == max_ncb["Third Party Only"].total
    assert max_ncb["Comprehensive"].ncb_discount == round(no_ncb["Comprehensive"].own_damage / 2)


def test_metro_zone_costs_more():
    kwargs = dict(vehicle="x", ex_showroom_price=1_100_000, engine_cc=1497, age_years=1)
    a = plans_by_name(calculate_premium(**kwargs, zone=Zone.A))["Comprehensive"]
    b = plans_by_name(calculate_premium(**kwargs, zone="B"))["Comprehensive"]
    assert a.own_damage > b.own_damage


def test_zero_dep_unavailable_after_five_years():
    q = calculate_premium(vehicle="x", ex_showroom_price=700_000, engine_cc=1197, age_years=6)
    zd = plans_by_name(q)["Comprehensive + Zero Depreciation"]
    assert zd.available is False
    assert zd.total == 0
    assert any("mutually agreed" in n for n in q.notes)


@pytest.mark.parametrize(
    "kwargs",
    [dict(ex_showroom_price=0, age_years=1), dict(ex_showroom_price=500_000, age_years=-1)],
)
def test_invalid_idv_inputs(kwargs):
    with pytest.raises(PremiumError):
        calculate_idv(**kwargs)


def test_invalid_engine_cc():
    with pytest.raises(PremiumError):
        lookup_tp_premium(0)
