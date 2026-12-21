"""Graph wiring tests with a scripted fake LLM: no OpenAI calls, no database.

They check routing, the agent <-> tool loop, state updates from tools (structured quote),
per-turn resets and multi-turn memory via the checkpointer.
"""

from unittest.mock import MagicMock

import pytest
from langchain_core.exceptions import OutputParserException
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langsmith import tracing_context

from app.agents.specialists import recent_turns
from app.workflows.context import AppContext
from app.workflows.runner import run_turn
from tests.fakes import FakeRouter, ScriptedChatModel, tool_call
from tests.fakes import build_fake_graph as wire


@pytest.fixture
def ctx():
    return AppContext(pool=None, thread_id="t-test", upload_dir="/tmp")


async def test_quote_flow_runs_tools_and_returns_structured_quote(monkeypatch, ctx):
    agent = ScriptedChatModel(
        responses=[
            tool_call("vehicle_lookup", {"vehicle_name": "Maruti Swift"}, "c1"),
            tool_call(
                "calculate_premium",
                {"vehicle_name": "Maruti Suzuki Swift", "age_years": 2, "claim_free_years": 1},
                "c2",
            ),
            AIMessage(content="Here are your three plans."),
        ]
    )
    graph = wire(monkeypatch, FakeRouter(["quote"]), agent)

    result = await run_turn(graph, ctx, "Quote for a 2 year old Swift, 1 year NCB")

    assert result.intent == "quote" and result.agent == "quote_agent"
    assert result.tools_used == ["vehicle_lookup", "calculate_premium"]
    assert result.reply == "Here are your three plans."
    totals = {p["name"]: p["total"] for p in result.quote["plans"]}
    assert totals["Comprehensive"] == 18_757
    # The tool result was fed back to the LLM before its final answer.
    assert isinstance(agent.received[-1][-1], ToolMessage)


async def test_new_image_routes_to_claims_without_router_call(monkeypatch, ctx):
    router = FakeRouter(["quote"])
    agent = ScriptedChatModel(responses=[AIMessage(content="Please share your policy number.")])
    graph = wire(monkeypatch, router, agent)

    result = await run_turn(graph, ctx, "", image_ref="a" * 32 + ".jpg")

    assert router.calls == 0
    assert result.intent == "claims" and result.agent == "claims_agent"
    sent = agent.received[0][-1]
    assert isinstance(sent, HumanMessage) and "attached a photo" in sent.content
    state = await graph.aget_state({"configurable": {"thread_id": ctx.thread_id}})
    assert state.values["image_ref"] == "a" * 32 + ".jpg"


async def test_memory_across_turns_and_per_turn_reset(monkeypatch, ctx):
    agent = ScriptedChatModel(
        responses=[
            tool_call("calculate_premium", {"vehicle_name": "Hyundai Creta", "age_years": 1}, "c1"),
            AIMessage(content="Creta plans."),
            AIMessage(content="NCB is a discount."),
        ]
    )
    graph = wire(monkeypatch, FakeRouter(["quote", "policy_qa"]), agent)

    first = await run_turn(graph, ctx, "Quote for a 1 year old Creta")
    second = await run_turn(graph, ctx, "What is NCB?")

    assert first.quote is not None
    assert second.quote is None  # per-turn field reset
    assert second.agent == "policy_qa_agent" and second.tools_used == []
    history = [m.content for m in agent.received[-1] if isinstance(m, HumanMessage)]
    assert history == ["Quote for a 1 year old Creta", "What is NCB?"]


async def test_router_parse_failure_falls_back_to_policy_qa(monkeypatch, ctx):
    router = FakeRouter(error=OutputParserException("bad json"))
    agent = ScriptedChatModel(responses=[AIMessage(content="How can I help?")])
    graph = wire(monkeypatch, router, agent)

    result = await run_turn(graph, ctx, "hmm")
    assert result.intent == "policy_qa" and result.agent == "policy_qa_agent"


def test_recent_turns_cuts_at_human_boundary():
    msgs = []
    for i in range(8):
        msgs += [
            HumanMessage(f"q{i}"),
            tool_call("x", {}, f"c{i}"),
            ToolMessage("r", tool_call_id=f"c{i}"),
            AIMessage(content=f"a{i}"),
        ]
    kept = recent_turns(msgs, n_turns=3)
    assert kept[0].content == "q5" and len(kept) == 12
    assert recent_turns(msgs[:8], n_turns=3) == msgs[:8]


async def test_turn_trace_is_tagged_with_intent_agent_and_tools(monkeypatch, ctx):
    """With tracing on, each turn is one LangSmith trace; once the turn is done it carries
    the routed intent, agent and tools, and its id is returned for user feedback."""
    agent = ScriptedChatModel(
        responses=[
            tool_call("vehicle_lookup", {"vehicle_name": "Swift"}, "c1"),
            AIMessage(content="Here you go."),
        ]
    )
    graph = wire(monkeypatch, FakeRouter(["quote"]), agent)
    langsmith = MagicMock()  # receives the runs instead of the LangSmith API

    with tracing_context(enabled=True, client=langsmith):
        result = await run_turn(graph, ctx, "Quote for a Swift")

    assert result.run_id is not None
    root = next(
        c.kwargs
        for c in langsmith.update_run.call_args_list
        if str(c.kwargs["run_id"]) == result.run_id
    )
    assert root["name"] == "autoshield_turn" and root["parent_run_id"] is None
    assert {"autoshield", "intent:quote", "agent:quote_agent"} <= set(root["tags"])
    metadata = root["extra"]["metadata"]
    assert metadata["thread_id"] == ctx.thread_id
    assert metadata["intent"] == "quote" and metadata["tools"] == ["vehicle_lookup"]
    assert root["outputs"]["reply"] == "Here you go."
    # The graph's own runs are nested inside the turn's trace.
    children = {c.kwargs["name"] for c in langsmith.create_run.call_args_list}
    assert {"supervisor", "quote_agent"} <= children


async def test_no_run_id_when_tracing_is_off(monkeypatch, ctx):
    graph = wire(
        monkeypatch, FakeRouter(["policy_qa"]), ScriptedChatModel(responses=[AIMessage("Hi")])
    )
    with tracing_context(enabled=False):
        result = await run_turn(graph, ctx, "hello")
    assert result.run_id is None
