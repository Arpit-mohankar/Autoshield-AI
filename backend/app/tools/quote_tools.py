"""Quote agent tools. All numbers come from the deterministic premium engine, never the LLM."""

import json
from typing import Literal

from langchain_core.messages import ToolMessage
from langchain_core.tools import tool
from langgraph.prebuilt import ToolRuntime
from langgraph.types import Command

from app.services.location import zone_for_location
from app.services.premium_calc import Plan, PremiumError, calculate_premium, lookup_tp_premium
from app.services.vehicle_catalog import list_models, lookup_vehicle
from app.workflows.context import AppContext


@tool
def vehicle_lookup(vehicle_name: str) -> str:
    """Look up a car in the vehicle catalog (mock VAHAN) to get its make, model, engine cc,
    fuel type and ex-showroom price. Call this first to confirm which car the customer means."""
    v = lookup_vehicle(vehicle_name)
    if v is None:
        return json.dumps(
            {
                "found": False,
                "message": f"'{vehicle_name}' is not in the catalog. Ask the customer to pick a "
                "listed model, or to share the engine cc and ex-showroom price.",
                "available_models": list_models(),
            }
        )
    return json.dumps({"found": True, **v.to_dict()})


@tool
def location_zone(location: str) -> str:
    """Get the insurance risk zone (A = metro, B = rest of India) for a city name or 6-digit
    PIN code. Zone A has a slightly higher own-damage premium."""
    return json.dumps(zone_for_location(location))


@tool
def third_party_premium(engine_cc: int) -> str:
    """IRDAI third-party (TP) premium for a private car, 1-year policy, with 18% GST. Use when
    the customer asks ONLY about third-party / TP cover: it depends only on the engine cc,
    so the car's age is not needed (get the cc from the customer or vehicle_lookup)."""
    try:
        plan = Plan(name="Third Party Only", idv=0, third_party=lookup_tp_premium(engine_cc))
    except PremiumError as exc:
        return f"ERROR: {exc}"
    plan.finalize()
    return json.dumps(
        {
            "engine_cc": engine_cc,
            "third_party_premium": plan.third_party,
            "gst": plan.gst,
            "total": plan.total,
            "note": "Rates are fixed by IRDAI and the same with every insurer.",
        }
    )


@tool(name_or_callable="calculate_premium")
def calculate_premium_tool(
    vehicle_name: str,
    age_years: float,
    runtime: ToolRuntime[AppContext],
    claim_free_years: int = 0,
    zone: Literal["A", "B"] = "B",
    engine_cc: int | None = None,
    ex_showroom_price: int | None = None,
) -> Command:
    """Calculate the premium for three plans (Third Party Only, Comprehensive,
    Comprehensive + Zero Depreciation) with IDV, OD, NCB discount, TP and GST.

    Args:
        vehicle_name: car name as confirmed by vehicle_lookup, e.g. "Maruti Suzuki Swift".
        age_years: age of the car in years (e.g. 2, or 0.5 for six months).
        claim_free_years: consecutive claim-free years, used for No Claim Bonus (0 if unknown).
        zone: "A" for metro cities, "B" otherwise (use location_zone to find it).
        engine_cc: only for cars NOT in the catalog, as stated by the customer.
        ex_showroom_price: only for cars NOT in the catalog, as stated by the customer.
    """
    vehicle = lookup_vehicle(vehicle_name)
    if vehicle:
        name, cc, price = vehicle.name, vehicle.engine_cc, vehicle.ex_showroom_price
    elif engine_cc and ex_showroom_price:
        name, cc, price = vehicle_name, engine_cc, ex_showroom_price
    else:
        return _reply(
            runtime,
            f"ERROR: '{vehicle_name}' is not in the catalog. Ask for engine cc and "
            "ex-showroom price.",
        )

    try:
        quote = calculate_premium(
            vehicle=name,
            ex_showroom_price=price,
            engine_cc=cc,
            age_years=age_years,
            claim_free_years=claim_free_years,
            zone=zone,
        ).to_dict()
    except PremiumError as exc:
        return _reply(runtime, f"ERROR: {exc}")

    return Command(
        update={
            "quote": quote,
            "messages": [ToolMessage(json.dumps(quote), tool_call_id=runtime.tool_call_id)],
        }
    )


def _reply(runtime: ToolRuntime, content: str) -> Command:
    return Command(update={"messages": [ToolMessage(content, tool_call_id=runtime.tool_call_id)]})


QUOTE_TOOLS = [vehicle_lookup, location_zone, calculate_premium_tool, third_party_premium]
