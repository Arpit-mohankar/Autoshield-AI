"""Claims agent tools: verify policy -> analyse photo (GPT-4o Vision) -> payout -> file claim.

The LLM never passes damage data or money between tools. Each tool writes its result
into graph state (via Command) and the next tool reads it from there, so figures can't be
mistyped or invented between steps.
"""

import asyncio
import json
from datetime import date
from typing import Literal

from langchain_core.messages import HumanMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.prebuilt import ToolRuntime
from langgraph.types import Command
from pydantic import BaseModel, Field

from app.agents.prompts import VISION_PROMPT
from app.config import get_settings
from app.db import repositories as repo
from app.llm import chat_model, openai_retry
from app.logging_setup import get_logger
from app.services.images import ImageError, load_image_data_url
from app.services.payout_calc import DamagedPart, PayoutError, calculate_payout
from app.workflows.context import AppContext

log = get_logger(__name__)


# ── Structured output schema for the vision model ─────────────────────────────


class DamagedPartAssessment(BaseModel):
    part: str = Field(description="Name of the damaged part, e.g. 'Front bumper'")
    severity: Literal["minor", "moderate", "severe"]
    action: Literal["repair", "replace"]
    material: Literal["metal", "plastic", "fibreglass", "glass", "rubber"]
    estimated_cost_inr: int = Field(description="Repair or replacement cost in INR")


class DamageAssessment(BaseModel):
    is_vehicle_damage_photo: bool = Field(description="False if the photo is not a damaged car")
    vehicle_description: str
    damaged_parts: list[DamagedPartAssessment]
    overall_severity: Literal["none", "minor", "moderate", "severe"]
    possible_total_loss: bool
    summary: str = Field(description="One or two sentences describing the damage")
    confidence: float = Field(description="0 to 1: how clearly the damage is visible")


# ── Tools ─────────────────────────────────────────────────────────────────────


def _reply(runtime: ToolRuntime, content: str | dict, **state_updates) -> Command:
    text = content if isinstance(content, str) else json.dumps(content, default=str)
    return Command(
        update={
            **state_updates,
            "messages": [ToolMessage(text, tool_call_id=runtime.tool_call_id)],
        }
    )


def _policy_eligibility(policy: dict) -> tuple[bool, str]:
    if policy["status"] != "active" or policy["end_date"] < date.today():
        return False, f"Policy is {policy['status']} (ended {policy['end_date']}). Not covered."
    if policy["plan"] == "third_party":
        return False, (
            "This is a Third Party Only policy: it does not cover damage to the customer's own "
            "car. Own-damage claims need Comprehensive cover."
        )
    return True, "Policy is active with own-damage cover."


@tool
async def verify_policy(policy_number: str, runtime: ToolRuntime[AppContext]) -> str:
    """Verify a customer's policy (format POL-YYYY-NNNNN): holder, vehicle, plan, IDV,
    Zero Depreciation cover, validity, and whether it is eligible for an own-damage claim."""
    policy = await repo.get_policy(runtime.context.pool, policy_number)
    if policy is None:
        return json.dumps(
            {"found": False, "message": f"No policy found with number {policy_number}."}
        )
    eligible, reason = _policy_eligibility(policy)
    return json.dumps(
        {
            "found": True,
            "eligible_for_own_damage_claim": eligible,
            "reason": reason,
            "policy_number": policy["policy_no"],
            "holder_name": policy["holder_name"],
            "vehicle": f"{policy['vehicle_make']} {policy['vehicle_model']}",
            "registration": policy["registration"],
            "plan": policy["plan"],
            "zero_depreciation": policy["zero_dep"],
            "idv": policy["idv"],
            "valid_till": policy["end_date"],
        },
        default=str,
    )


@openai_retry
async def _run_vision(data_url: str, vehicle: str) -> DamageAssessment:
    model = chat_model(get_settings().openai_vision_model).with_structured_output(DamageAssessment)
    prompt = VISION_PROMPT.format(vehicle=vehicle or "unknown (estimate for a mid-size car)")
    message = HumanMessage(
        content=[
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": data_url, "detail": "high"}},
        ]
    )
    return await model.ainvoke([message])


@tool
async def analyze_damage_image(runtime: ToolRuntime[AppContext], vehicle: str = "") -> Command:
    """Analyse the damage photo the customer uploaded, using GPT-4o Vision: damaged parts,
    severity, repair vs replace, and estimated cost in INR.

    Args:
        vehicle: make and model from the verified policy (e.g. "Maruti Suzuki Swift"),
            used to calibrate repair costs.
    """
    ref = runtime.state.get("image_ref")
    if not ref:
        return _reply(
            runtime,
            "NO_IMAGE: the customer has not uploaded a photo. Ask them to attach a clear photo "
            "of the damage using the paperclip button.",
        )
    try:
        data_url = await asyncio.to_thread(load_image_data_url, ref, runtime.context.upload_dir)
    except ImageError as exc:
        return _reply(runtime, f"ERROR: could not read the uploaded image ({exc}).")

    assessment = await _run_vision(data_url, vehicle)
    damage = assessment.model_dump()
    log.info(
        "damage_assessed",
        parts=len(assessment.damaged_parts),
        severity=assessment.overall_severity,
        confidence=assessment.confidence,
    )
    if not assessment.is_vehicle_damage_photo:
        return _reply(
            runtime,
            "NOT_A_DAMAGE_PHOTO: the image does not appear to show a damaged vehicle. "
            f"Model saw: {assessment.summary}. Ask for a clear photo of the damage.",
            damage=None,
            payout=None,
        )
    # New damage invalidates any earlier payout calculation.
    return _reply(runtime, damage, damage=damage, payout=None)


@tool
async def estimate_payout(policy_number: str, runtime: ToolRuntime[AppContext]) -> Command:
    """Calculate the expected claim payout for the analysed damage under the customer's
    policy: parts depreciation (waived with Zero Dep), compulsory deductible, IDV cap and
    total-loss check. Requires verify_policy and analyze_damage_image to have run first."""
    damage = runtime.state.get("damage")
    if not damage:
        return _reply(runtime, "ERROR: no damage assessment yet. Run analyze_damage_image first.")
    policy = await repo.get_policy(runtime.context.pool, policy_number)
    if policy is None:
        return _reply(runtime, f"ERROR: policy {policy_number} not found.")
    eligible, reason = _policy_eligibility(policy)
    if not eligible:
        return _reply(runtime, f"NOT_ELIGIBLE: {reason}")

    parts = [
        DamagedPart(
            part=p["part"],
            estimated_cost=p["estimated_cost_inr"],
            action=p["action"],
            material=p["material"],
            severity=p["severity"],
        )
        for p in damage["damaged_parts"]
    ]
    try:
        payout = calculate_payout(
            parts=parts,
            idv=policy["idv"],
            vehicle_age_years=float(policy["vehicle_age_years"]),
            engine_cc=policy["engine_cc"],
            zero_dep=policy["zero_dep"],
        ).to_dict()
    except PayoutError as exc:
        return _reply(runtime, f"ERROR: {exc}")
    payout["policy_number"] = policy["policy_no"]
    instruction = {
        "next_step": "Call file_claim now (policy number + incident description) to register "
        "the claim and get the claim ID. The claim is NOT filed until file_claim returns."
    }
    return _reply(runtime, {**payout, **instruction}, payout=payout)


@tool
async def file_claim(
    policy_number: str, incident_description: str, runtime: ToolRuntime[AppContext]
) -> Command:
    """Register the claim (first notice of loss) and get a claim ID. Call only after
    estimate_payout succeeded for this policy.

    Args:
        incident_description: what happened, in the customer's words (when, where, how).
    """
    damage, payout = runtime.state.get("damage"), runtime.state.get("payout")
    if not damage or not payout:
        return _reply(runtime, "ERROR: run analyze_damage_image and estimate_payout first.")
    if payout.get("policy_number") != policy_number.strip().upper():
        return _reply(runtime, "ERROR: payout was calculated for a different policy.")

    status = "pending_surveyor" if payout["needs_surveyor"] else "submitted"
    claim_id = await repo.create_claim(
        runtime.context.pool,
        policy_no=payout["policy_number"],
        thread_id=runtime.context.thread_id,
        description=incident_description,
        damage=damage,
        repair_estimate=payout["repair_estimate"],
        payout=payout["payout"],
        breakdown=payout,
        status=status,
    )
    claim = {
        "claim_id": claim_id,
        "status": status,
        "policy_number": payout["policy_number"],
        "damage": damage,
        "payout": payout,
    }
    log.info("claim_filed", claim_id=claim_id, payout=payout["payout"], status=status)
    return _reply(runtime, {"claim_id": claim_id, "status": status}, claim=claim)


CLAIMS_TOOLS = [verify_policy, analyze_damage_image, estimate_payout, file_claim]
