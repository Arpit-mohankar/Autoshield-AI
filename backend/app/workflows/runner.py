"""Runs one conversation turn through the graph and extracts what the API returns.

Each turn is one LangSmith trace ("autoshield_turn") with the graph's runs nested inside.
Thread id, env and version are known up front; intent, agent and tools are added as tags
and metadata once the turn is done, so traces can be filtered by them (e.g. tag
intent:claims). The trace id is returned as run_id, for user feedback on the answer.
"""

from dataclasses import asdict, dataclass, field

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph.state import CompiledStateGraph
from langsmith import trace
from langsmith.utils import tracing_is_enabled

from app.config import get_settings
from app.workflows.context import AppContext

RECURSION_LIMIT = 25  # max graph steps per turn: guards against tool-call loops
IMAGE_NOTE = "[Customer attached a photo of the damage]"
DEFAULT_IMAGE_MESSAGE = "I've uploaded a photo of the damage to my car."


@dataclass
class TurnResult:
    thread_id: str
    reply: str
    agent: str | None
    intent: str | None
    tools_used: list[str] = field(default_factory=list)
    quote: dict | None = None
    claim: dict | None = None
    usage: dict = field(default_factory=dict)
    run_id: str | None = None  # LangSmith trace id; None when tracing is off

    def to_dict(self) -> dict:
        return asdict(self)


def _build_input(message: str, image_ref: str | None) -> dict:
    text = message.strip()
    if image_ref:
        text = f"{text or DEFAULT_IMAGE_MESSAGE}\n\n{IMAGE_NOTE}"
    update: dict = {
        "messages": [HumanMessage(text)],
        "new_image": bool(image_ref),
        "quote": None,
        "claim": None,
    }
    if image_ref:  # a new photo starts a fresh damage assessment
        update |= {"image_ref": image_ref, "damage": None, "payout": None}
    return update


def run_config(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}, "recursion_limit": RECURSION_LIMIT}


async def run_turn(
    graph: CompiledStateGraph, ctx: AppContext, message: str, image_ref: str | None = None
) -> TurnResult:
    s = get_settings()
    async with trace(
        "autoshield_turn",
        run_type="chain",
        inputs={"message": message, "has_image": bool(image_ref)},
        tags=["autoshield", s.app_env],
        # LangSmith groups traces into conversations by the thread_id metadata key.
        metadata={"thread_id": ctx.thread_id, "app_version": s.app_version, "env": s.app_env},
    ) as root:
        state = await graph.ainvoke(
            _build_input(message, image_ref), run_config(ctx.thread_id), context=ctx
        )
        result = _turn_result(state, ctx.thread_id)
        root.add_tags(
            [f"intent:{result.intent}", f"agent:{result.agent}"] + (["image"] if image_ref else [])
        )
        root.add_metadata(
            {"intent": result.intent, "agent": result.agent, "tools": result.tools_used}
            | result.usage
        )
        root.end(outputs={"reply": result.reply, "quote": result.quote, "claim": result.claim})
        if tracing_is_enabled():
            result.run_id = str(root.id)
    return result


def _turn_result(state: dict, thread_id: str) -> TurnResult:
    messages = state["messages"]
    last_human = max(i for i, m in enumerate(messages) if isinstance(m, HumanMessage))
    turn = messages[last_human + 1 :]

    ai_messages = [m for m in turn if isinstance(m, AIMessage)]
    tools_used = [tc["name"] for m in ai_messages for tc in m.tool_calls]
    final = ai_messages[-1] if ai_messages else None
    return TurnResult(
        thread_id=thread_id,
        reply=str(final.content) if final else "",
        agent=final.name if final else None,
        intent=state.get("intent"),
        tools_used=tools_used,
        quote=state.get("quote"),
        claim=state.get("claim"),
        usage=_sum_usage(ai_messages),
    )


def _sum_usage(messages: list[AIMessage]) -> dict:
    """Token usage of the agent LLM calls this turn (router and vision calls are traced
    separately in LangSmith)."""
    totals = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
    for m in messages:
        for key in totals:
            totals[key] += (m.usage_metadata or {}).get(key, 0)
    return totals
