"""Runs conversations through the real graph for the evals.

Real parts: OpenAI router and agent models, pgvector knowledge base, demo policies in
Postgres, the premium and payout engines. Conversation state uses an in-memory
checkpointer, so eval threads never touch the app's checkpoints.

Two stubs make the claims scenarios deterministic and side-effect free:
- Vision: `image` in a scenario names a fixture ("damaged_car", "not_a_car") and
  analyze_damage_image gets that canned assessment instead of calling GPT-4o Vision. The
  tool-selection eval measures the claims agent's decisions, not the vision model, and
  needs no photo files.
- Claim filing: repositories.create_claim returns a fake claim ID instead of inserting a
  row, so evals never write to the database.
"""

import itertools
from collections.abc import AsyncIterator
from contextlib import ExitStack, asynccontextmanager
from dataclasses import dataclass, field
from unittest.mock import patch
from uuid import uuid4

from langchain_core.messages import HumanMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode, tools_condition
from psycopg_pool import AsyncConnectionPool

from app.agents.specialists import build_specialists
from app.config import get_settings
from app.db import repositories
from app.db.pool import create_pool
from app.tools import claims_tools
from app.tools.claims_tools import DamageAssessment
from app.workflows.context import AppContext
from app.workflows.graph import build_graph
from app.workflows.runner import run_config, run_turn
from app.workflows.state import AgentState

VISION_FIXTURES: dict[str, DamageAssessment] = {
    "damaged_car": DamageAssessment(
        is_vehicle_damage_photo=True,
        vehicle_description="Silver hatchback, front-end collision",
        damaged_parts=[
            {
                "part": "Front bumper",
                "severity": "severe",
                "action": "replace",
                "material": "plastic",
                "estimated_cost_inr": 9000,
            },
            {
                "part": "Hood",
                "severity": "moderate",
                "action": "repair",
                "material": "metal",
                "estimated_cost_inr": 6000,
            },
            {
                "part": "Left headlight",
                "severity": "severe",
                "action": "replace",
                "material": "glass",
                "estimated_cost_inr": 7500,
            },
        ],
        overall_severity="moderate",
        possible_total_loss=False,
        summary="Crushed front bumper, dented hood and broken left headlight.",
        confidence=0.9,
    ),
    "not_a_car": DamageAssessment(
        is_vehicle_damage_photo=False,
        vehicle_description="A bicycle leaning against a wall",
        damaged_parts=[],
        overall_severity="none",
        possible_total_loss=False,
        summary="A bicycle with a bent front wheel; no car visible.",
        confidence=0.95,
    ),
}


@dataclass
class EvalEnv:
    pool: AsyncConnectionPool
    graph: CompiledStateGraph  # the full app graph: supervisor + specialists
    qa_graph: CompiledStateGraph  # the policy Q&A agent alone, to judge answers without routing
    upload_dir: str
    filed_claims: list[dict] = field(default_factory=list)


def single_agent_graph(name: str) -> CompiledStateGraph:
    """One specialist and its tool loop, with no supervisor in front."""
    agent, tools = build_specialists()[name]
    g = StateGraph(AgentState, context_schema=AppContext)
    g.add_node(name, agent)
    g.add_node("tools", ToolNode(tools))
    g.add_edge(START, name)
    g.add_conditional_edges(name, tools_condition, {"tools": "tools", END: END})
    g.add_edge("tools", name)
    return g.compile(checkpointer=InMemorySaver())


async def _fake_vision(data_url: str, vehicle: str) -> DamageAssessment:
    return VISION_FIXTURES[data_url.removeprefix("fixture:")]


@asynccontextmanager
async def eval_env() -> AsyncIterator[EvalEnv]:
    settings = get_settings()
    pool = create_pool(settings)
    await pool.open(wait=True, timeout=30)
    try:
        if await repositories.kb_count(pool) == 0:
            raise RuntimeError("Knowledge base is empty: run `python -m scripts.ingest_kb` first.")
        env = EvalEnv(
            pool=pool,
            graph=build_graph(InMemorySaver()),
            qa_graph=single_agent_graph("policy_qa_agent"),
            upload_dir=settings.upload_dir,
        )
        claim_numbers = itertools.count(1)

        async def fake_create_claim(pool, **claim) -> str:
            claim_id = f"CLM-2026-9{next(claim_numbers):05d}"
            env.filed_claims.append({"claim_id": claim_id, **claim})
            return claim_id

        with ExitStack() as stack:
            stack.enter_context(
                patch.object(claims_tools, "load_image_data_url", lambda ref, _: f"fixture:{ref}")
            )
            stack.enter_context(patch.object(claims_tools, "_run_vision", _fake_vision))
            stack.enter_context(patch.object(repositories, "create_claim", fake_create_claim))
            yield env
    finally:
        await pool.close()


async def run_conversation(
    env: EvalEnv, turns: list[dict], graph: CompiledStateGraph | None = None
) -> dict:
    """Run the turns on a fresh thread and describe the LAST turn (earlier turns are setup).

    Each turn is {"message": str, "image": fixture name or absent}. Uses the full app graph
    unless another graph is given.
    """
    graph = graph or env.graph
    ctx = AppContext(pool=env.pool, thread_id=f"eval-{uuid4().hex[:12]}", upload_dir=env.upload_dir)
    results = [await run_turn(graph, ctx, t.get("message", ""), t.get("image")) for t in turns]
    last = results[-1]

    state = await graph.aget_state(run_config(ctx.thread_id))
    messages = state.values["messages"]
    last_human = max(i for i, m in enumerate(messages) if isinstance(m, HumanMessage))
    contexts = [
        str(m.content)
        for m in messages[last_human + 1 :]
        if isinstance(m, ToolMessage) and m.name == "policy_kb_search"
    ]
    return {
        "reply": last.reply,
        "agent": last.agent,
        "intent": last.intent,
        "tools": last.tools_used,
        "quote": last.quote,
        "claim_id": (last.claim or {}).get("claim_id"),
        "contexts": contexts,
        "usage": last.usage,
    }
