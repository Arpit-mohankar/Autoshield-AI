"""Own-damage claim payout calculator (no LLM involved).

Input: the damaged parts found by the vision model, each with an estimated cost and
whether it needs repair (labour) or replacement (new part). Then we apply:

1. Parts depreciation (IRDAI schedule) on *replaced* parts only; labour has none.
     rubber / plastic / nylon / tyres / batteries : 50%
     fibreglass                                   : 30%
     glass                                        : 0%
     metal                                        : by vehicle age (0% .. 50%)
   Zero Depreciation cover removes all parts depreciation.
2. Compulsory deductible: Rs 1,000 up to 1500cc, Rs 2,000 above.
3. Cap at IDV. If the repair estimate is >= 75% of IDV the car is a
   constructive total loss: payout = IDV - deductible, and a human surveyor must review.
"""

from dataclasses import asdict, dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

TOTAL_LOSS_THRESHOLD = Decimal("0.75")
# Claims above this are assessed by an IRDAI-licensed surveyor (matches claims_process.md).
SURVEYOR_THRESHOLD = 50_000


class Material(StrEnum):
    METAL = "metal"
    PLASTIC = "plastic"
    FIBREGLASS = "fibreglass"
    GLASS = "glass"
    RUBBER = "rubber"


class Action(StrEnum):
    REPAIR = "repair"
    REPLACE = "replace"


FIXED_MATERIAL_DEPRECIATION: dict[Material, Decimal] = {
    Material.PLASTIC: Decimal("0.50"),
    Material.RUBBER: Decimal("0.50"),
    Material.FIBREGLASS: Decimal("0.30"),
    Material.GLASS: Decimal("0"),
}

# Metal parts depreciation by vehicle age: (max age in years, rate)
METAL_DEPRECIATION_BY_AGE: list[tuple[Decimal, Decimal]] = [
    (Decimal("0.5"), Decimal("0")),
    (Decimal("1"), Decimal("0.05")),
    (Decimal("2"), Decimal("0.10")),
    (Decimal("3"), Decimal("0.15")),
    (Decimal("4"), Decimal("0.25")),
    (Decimal("5"), Decimal("0.35")),
    (Decimal("10"), Decimal("0.40")),
]
METAL_DEPRECIATION_OVER_10 = Decimal("0.50")

# Typical material of common parts, used when the vision model doesn't say.
PART_MATERIAL_HINTS: dict[str, Material] = {
    "bumper": Material.PLASTIC,
    "grille": Material.PLASTIC,
    "headlight": Material.PLASTIC,
    "headlamp": Material.PLASTIC,
    "tail light": Material.PLASTIC,
    "taillight": Material.PLASTIC,
    "fog lamp": Material.PLASTIC,
    "mirror": Material.PLASTIC,
    "windshield": Material.GLASS,
    "windscreen": Material.GLASS,
    "window": Material.GLASS,
    "glass": Material.GLASS,
    "tyre": Material.RUBBER,
    "tire": Material.RUBBER,
}


class PayoutError(ValueError):
    pass


@dataclass
class DamagedPart:
    part: str
    estimated_cost: int
    action: Action = Action.REPLACE
    material: Material | None = None
    severity: str = "moderate"

    def resolved_material(self) -> Material:
        if self.material:
            return Material(self.material)
        name = self.part.lower()
        for hint, material in PART_MATERIAL_HINTS.items():
            if hint in name:
                return material
        return Material.METAL


@dataclass
class PartLine:
    part: str
    action: str
    material: str
    estimated_cost: int
    depreciation_percent: int
    depreciation: int
    approved: int


@dataclass
class Payout:
    repair_estimate: int
    total_depreciation: int
    deductible: int
    payout: int
    idv: int
    zero_dep: bool
    total_loss: bool
    needs_surveyor: bool
    lines: list[PartLine] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _rupees(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def metal_depreciation(age_years: float) -> Decimal:
    age = Decimal(str(age_years))
    for max_age, rate in METAL_DEPRECIATION_BY_AGE:
        if age <= max_age:
            return rate
    return METAL_DEPRECIATION_OVER_10


def part_depreciation_rate(part: DamagedPart, age_years: float, zero_dep: bool) -> Decimal:
    if zero_dep or Action(part.action) == Action.REPAIR:
        return Decimal("0")
    material = part.resolved_material()
    if material == Material.METAL:
        return metal_depreciation(age_years)
    return FIXED_MATERIAL_DEPRECIATION[material]


def compulsory_deductible(engine_cc: int) -> int:
    return 1000 if engine_cc <= 1500 else 2000


def calculate_payout(
    *,
    parts: list[DamagedPart],
    idv: int,
    vehicle_age_years: float,
    engine_cc: int,
    zero_dep: bool = False,
) -> Payout:
    if idv <= 0:
        raise PayoutError("IDV must be positive")
    if not parts:
        raise PayoutError("At least one damaged part is required")

    lines: list[PartLine] = []
    for p in parts:
        if p.estimated_cost < 0:
            raise PayoutError(f"Negative cost for {p.part}")
        rate = part_depreciation_rate(p, vehicle_age_years, zero_dep)
        dep = _rupees(Decimal(p.estimated_cost) * rate)
        lines.append(
            PartLine(
                part=p.part,
                action=Action(p.action).value,
                material=p.resolved_material().value,
                estimated_cost=p.estimated_cost,
                depreciation_percent=int(rate * 100),
                depreciation=dep,
                approved=p.estimated_cost - dep,
            )
        )

    estimate = sum(line.estimated_cost for line in lines)
    total_dep = sum(line.depreciation for line in lines)
    deductible = compulsory_deductible(engine_cc)
    notes: list[str] = []

    total_loss = Decimal(estimate) >= TOTAL_LOSS_THRESHOLD * idv
    if total_loss:
        payout = idv - deductible
        notes.append(
            "Repair estimate is 75% of IDV or more: treated as a constructive total loss. "
            "Payout is IDV minus deductible, subject to surveyor inspection and salvage."
        )
    else:
        payout = max(0, min(estimate - total_dep - deductible, idv))
        if zero_dep:
            notes.append("Zero Depreciation cover: no depreciation deducted on replaced parts.")

    return Payout(
        repair_estimate=estimate,
        total_depreciation=0 if total_loss else total_dep,
        deductible=deductible,
        payout=payout,
        idv=idv,
        zero_dep=zero_dep,
        total_loss=total_loss,
        needs_surveyor=total_loss or estimate > SURVEYOR_THRESHOLD,
        lines=lines,
        notes=notes,
    )
