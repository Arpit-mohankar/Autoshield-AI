"""Indian private-car insurance premium engine (no LLM involved).

Premium = Own Damage (OD) - No Claim Bonus (NCB) + Third Party (TP) + add-ons, then 18% GST.

Rules used (simplified from IRDAI regulations; see data/knowledge_base for sources):
- IDV  = ex-showroom price x (1 - IRDAI age-based depreciation)
- OD   = IDV x OD rate (by engine cc) x zone loading (metro cities cost more)
- NCB  = discount on OD only: 0 / 20 / 25 / 35 / 45 / 50 % for 0..5+ claim-free years
- TP   = fixed IRDAI-notified rate by engine cc (1-year private car)
- Zero Depreciation add-on = IDV x rate (by vehicle age), only up to 5 years old
- GST  = 18%, truncated to the whole rupee

All money is computed with Decimal and returned as whole rupees (int).
"""

from dataclasses import asdict, dataclass, field
from decimal import ROUND_CEILING, ROUND_DOWN, ROUND_HALF_UP, Decimal
from enum import StrEnum

GST_RATE = Decimal("0.18")

# IRDAI depreciation schedule for IDV: (max age in years, depreciation)
IDV_DEPRECIATION: list[tuple[Decimal, Decimal]] = [
    (Decimal("0.5"), Decimal("0.05")),
    (Decimal("1"), Decimal("0.15")),
    (Decimal("2"), Decimal("0.20")),
    (Decimal("3"), Decimal("0.30")),
    (Decimal("4"), Decimal("0.40")),
    (Decimal("5"), Decimal("0.50")),
]
# Over 5 years IDV is mutually agreed; we use an indicative 50% + 5%/year, capped at 85%.
OLD_VEHICLE_EXTRA_PER_YEAR = Decimal("0.05")
OLD_VEHICLE_MAX_DEPRECIATION = Decimal("0.85")

# IRDAI third-party premium for private cars (1-year policy), by engine cc.
TP_PREMIUM_BY_CC: list[tuple[int, int]] = [
    (1000, 2094),  # up to 1000cc
    (1500, 3416),  # 1000-1500cc
]
TP_PREMIUM_ABOVE_1500 = 7897

# Base OD rate as a share of IDV, by engine cc (detariffed market, indicative).
OD_RATE_BY_CC: list[tuple[int, Decimal]] = [
    (1000, Decimal("0.0280")),
    (1500, Decimal("0.0300")),
]
OD_RATE_ABOVE_1500 = Decimal("0.0320")

NCB_LADDER: dict[int, Decimal] = {
    0: Decimal("0"),
    1: Decimal("0.20"),
    2: Decimal("0.25"),
    3: Decimal("0.35"),
    4: Decimal("0.45"),
    5: Decimal("0.50"),
}

# Zero-Dep add-on rate as a share of IDV, by max vehicle age; not offered beyond 5 years.
ZERO_DEP_RATE_BY_AGE: list[tuple[Decimal, Decimal]] = [
    (Decimal("2"), Decimal("0.0036")),
    (Decimal("3"), Decimal("0.0045")),
    (Decimal("5"), Decimal("0.0060")),
]


class Zone(StrEnum):
    A = "A"  # metro cities: higher theft/accident risk
    B = "B"  # rest of India


ZONE_LOADING: dict[Zone, Decimal] = {Zone.A: Decimal("1.05"), Zone.B: Decimal("1.00")}


class PremiumError(ValueError):
    """Invalid input to the premium engine."""


def _rupees(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _gst(value: int) -> int:
    return int((Decimal(value) * GST_RATE).quantize(Decimal("1"), rounding=ROUND_DOWN))


def idv_depreciation_rate(age_years: float) -> Decimal:
    if age_years < 0:
        raise PremiumError("Vehicle age cannot be negative")
    age = Decimal(str(age_years))
    for max_age, rate in IDV_DEPRECIATION:
        if age <= max_age:
            return rate
    extra_years = (age - Decimal("5")).to_integral_value(rounding=ROUND_CEILING)
    return min(
        Decimal("0.50") + extra_years * OLD_VEHICLE_EXTRA_PER_YEAR, OLD_VEHICLE_MAX_DEPRECIATION
    )


def calculate_idv(ex_showroom_price: int, age_years: float) -> int:
    if ex_showroom_price <= 0:
        raise PremiumError("Ex-showroom price must be positive")
    return _rupees(Decimal(ex_showroom_price) * (1 - idv_depreciation_rate(age_years)))


def lookup_tp_premium(engine_cc: int) -> int:
    if engine_cc <= 0:
        raise PremiumError("Engine cc must be positive")
    for max_cc, premium in TP_PREMIUM_BY_CC:
        if engine_cc <= max_cc:
            return premium
    return TP_PREMIUM_ABOVE_1500


def od_rate(engine_cc: int) -> Decimal:
    for max_cc, rate in OD_RATE_BY_CC:
        if engine_cc <= max_cc:
            return rate
    return OD_RATE_ABOVE_1500


def ncb_rate(claim_free_years: int) -> Decimal:
    if claim_free_years < 0:
        raise PremiumError("Claim-free years cannot be negative")
    return NCB_LADDER[min(claim_free_years, 5)]


def zero_dep_rate(age_years: float) -> Decimal | None:
    age = Decimal(str(age_years))
    for max_age, rate in ZERO_DEP_RATE_BY_AGE:
        if age <= max_age:
            return rate
    return None


@dataclass
class Plan:
    name: str
    idv: int
    own_damage: int = 0
    ncb_discount: int = 0
    third_party: int = 0
    zero_dep: int = 0
    gst: int = 0
    total: int = 0
    available: bool = True
    note: str | None = None

    def finalize(self) -> "Plan":
        net = self.own_damage - self.ncb_discount + self.third_party + self.zero_dep
        self.gst = _gst(net)
        self.total = net + self.gst
        return self


@dataclass
class Quote:
    vehicle: str
    engine_cc: int
    age_years: float
    ex_showroom_price: int
    idv: int
    idv_depreciation_percent: int
    ncb_percent: int
    zone: str
    plans: list[Plan] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def calculate_premium(
    *,
    vehicle: str,
    ex_showroom_price: int,
    engine_cc: int,
    age_years: float,
    claim_free_years: int = 0,
    zone: Zone | str = Zone.B,
) -> Quote:
    """Return three plans: Third Party only, Comprehensive, Comprehensive + Zero Dep."""
    zone = Zone(zone)
    dep = idv_depreciation_rate(age_years)
    idv = calculate_idv(ex_showroom_price, age_years)
    tp = lookup_tp_premium(engine_cc)
    ncb = ncb_rate(claim_free_years)

    od = _rupees(Decimal(idv) * od_rate(engine_cc) * ZONE_LOADING[zone])
    ncb_discount = _rupees(Decimal(od) * ncb)

    quote = Quote(
        vehicle=vehicle,
        engine_cc=engine_cc,
        age_years=age_years,
        ex_showroom_price=ex_showroom_price,
        idv=idv,
        idv_depreciation_percent=int(dep * 100),
        ncb_percent=int(ncb * 100),
        zone=zone.value,
    )

    quote.plans.append(
        Plan(
            name="Third Party Only",
            idv=0,
            third_party=tp,
            note="Mandatory by law; covers only damage/injury to others",
        ).finalize()
    )
    quote.plans.append(
        Plan(
            name="Comprehensive", idv=idv, own_damage=od, ncb_discount=ncb_discount, third_party=tp
        ).finalize()
    )

    zd_rate = zero_dep_rate(age_years)
    if zd_rate is None:
        quote.plans.append(
            Plan(
                name="Comprehensive + Zero Depreciation",
                idv=idv,
                available=False,
                note="Zero Depreciation is offered only for cars up to 5 years old",
            )
        )
    else:
        quote.plans.append(
            Plan(
                name="Comprehensive + Zero Depreciation",
                idv=idv,
                own_damage=od,
                ncb_discount=ncb_discount,
                third_party=tp,
                zero_dep=_rupees(Decimal(idv) * zd_rate),
            ).finalize()
        )

    if age_years > 5:
        quote.notes.append(
            "IDV for cars older than 5 years is mutually agreed; figure is indicative."
        )
    if claim_free_years > 5:
        quote.notes.append("NCB is capped at 50%.")
    return quote
