"""Supervisor: classifies each customer message and routes it to one specialist agent."""

from langchain_core.exceptions import OutputParserException
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, Field, ValidationError

from app.agents.prompts import SUPERVISOR_PROMPT
from app.config import get_settings
from app.llm import chat_model
from app.logging_setup import get_logger
from app.workflows.state import AgentState, Intent

log = get_logger(__name__)

FALLBACK_INTENT: Intent = "policy_qa"


class RouteDecision(BaseModel):
    intent: Intent
    reason: str = Field(description="Very short justification")


def _transcript(messages: list[AnyMessage], max_messages: int = 6) -> str:
    """Compact text view of the conversation: customer messages and final agent replies only
    (tool calls/results are noise for routing and cost tokens)."""
    lines = []
    for m in messages:
        if isinstance(m, HumanMessage):
            lines.append(f"Customer: {m.content}")
        elif isinstance(m, AIMessage) and not m.tool_calls and m.content:
            lines.append(f"Assistant ({m.name or 'agent'}): {str(m.content)[:400]}")
    return "\n".join(lines[-max_messages:])


async def supervisor_node(state: AgentState) -> dict:
    # A newly uploaded photo is always a claim: no LLM call needed.
    if state.get("new_image"):
        log.info("routed", intent="claims", reason="image attached")
        return {"intent": "claims"}

    router = chat_model(get_settings().openai_router_model).with_structured_output(RouteDecision)
    prompt = SUPERVISOR_PROMPT.format(last_agent=state.get("last_agent", "none"))
    try:
        decision: RouteDecision = await router.ainvoke(
            [SystemMessage(prompt), HumanMessage(_transcript(state["messages"]))]
        )
        intent, reason = decision.intent, decision.reason
    except (OutputParserException, ValidationError) as exc:
        intent, reason = FALLBACK_INTENT, f"router output invalid: {type(exc).__name__}"
    log.info("routed", intent=intent, reason=reason)
    return {"intent": intent}
