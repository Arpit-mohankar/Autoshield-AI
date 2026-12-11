import pytest

from app.services.payout_calc import (
    Action,
    DamagedPart,
    Material,
    PayoutError,
    calculate_payout,
    metal_depreciation,
)

SWIFT = dict(idv=520_000, vehicle_age_years=2, engine_cc=1197)


def test_mixed_damage_with_depreciation():
    parts = [
        DamagedPart("Front bumper", 12_000, Action.REPLACE),  # plastic 50%
        DamagedPart("Hood", 20_000, Action.REPLACE),  # metal, 2 yrs -> 10%
        DamagedPart("Windshield", 15_000, Action.REPLACE),  # glass 0%
        DamagedPart("Left door", 6_000, Action.REPAIR),  # labour, no depreciation
    ]
    p = calculate_payout(parts=parts, **SWIFT)
    assert p.repair_estimate == 53_000
    assert p.total_depreciation == 6_000 + 2_000 + 0 + 0
    assert p.deductible == 1_000
    assert p.payout == 53_000 - 8_000 - 1_000
    assert not p.total_loss
    materials = {line.part: line.material for line in p.lines}
    assert materials == {
        "Front bumper": "plastic",
        "Hood": "metal",
        "Windshield": "glass",
        "Left door": "metal",
    }


def test_zero_dep_removes_depreciation():
    parts = [DamagedPart("Front bumper", 12_000), DamagedPart("Hood", 20_000)]
    p = calculate_payout(parts=parts, zero_dep=True, **SWIFT)
    assert p.total_depreciation == 0
    assert p.payout == 32_000 - 1_000


def test_explicit_material_overrides_hint():
    p = calculate_payout(parts=[DamagedPart("Bumper", 10_000, material=Material.METAL)], **SWIFT)
    assert p.lines[0].depreciation_percent == 10


def test_large_engine_has_higher_deductible():
    p = calculate_payout(
        parts=[DamagedPart("Hood", 10_000, Action.REPAIR)],
        idv=1_000_000,
        vehicle_age_years=1,
        engine_cc=1956,
    )
    assert p.deductible == 2_000
    assert p.payout == 8_000


def test_constructive_total_loss():
    p = calculate_payout(parts=[DamagedPart("Chassis", 400_000, Action.REPLACE)], **SWIFT)
    assert p.total_loss and p.needs_surveyor
    assert p.payout == 520_000 - 1_000


def test_surveyor_needed_above_50k():
    small = calculate_payout(parts=[DamagedPart("Hood", 50_000, Action.REPAIR)], **SWIFT)
    large = calculate_payout(parts=[DamagedPart("Hood", 50_001, Action.REPAIR)], **SWIFT)
    assert not small.needs_surveyor and large.needs_surveyor


def test_small_claim_below_deductible_pays_zero():
    p = calculate_payout(parts=[DamagedPart("Scratch on door", 800, Action.REPAIR)], **SWIFT)
    assert p.payout == 0


@pytest.mark.parametrize(
    ("age", "pct"),
    [(0.3, 0), (0.8, 5), (1.5, 10), (2.5, 15), (3.5, 25), (4.5, 35), (8, 40), (12, 50)],
)
def test_metal_depreciation_schedule(age, pct):
    assert int(metal_depreciation(age) * 100) == pct


def test_requires_parts():
    with pytest.raises(PayoutError):
        calculate_payout(parts=[], **SWIFT)
