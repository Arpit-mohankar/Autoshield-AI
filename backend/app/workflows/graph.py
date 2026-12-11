"""The LangGraph workflow.

    START -> supervisor --quote-----> quote_agent  <-> quote_agent_tools  -> END
                        --claims----> claims_agent <-> claims_agent_tools -> END
                        --policy_qa-> policy_qa_agent <-> policy_qa_agent_tools -> END

Each specialist loops with its own ToolNode until it answers without calling a tool.
State is checkpointed per thread_id (Postgres in production), giving multi-turn memory.
"""

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode, tools_condition
from langgraph.types import RetryPolicy

from app.agents.specialists import build_specialists
from app.agents.supervisor import supervisor_node
from app.llm import RETRYABLE_ERRORS
from app.workflows.context import AppContext
from app.workflows.state import AgentState

INTENT_TO_AGENT = {
    "quote": "quote_agent",
    "claims": "claims_agent",
    "policy_qa": "policy_qa_agent",
}

# Node-level retry for transient OpenAI failures (on top of the SDK's own retries).
LLM_RETRY = RetryPolicy(max_attempts=3, initial_interval=1.0, retry_on=RETRYABLE_ERRORS)


def route_from_supervisor(state: AgentState) -> str:
    return INTENT_TO_AGENT[state.get("intent", "policy_qa")]


def build_graph(checkpointer: BaseCheckpointSaver | None = None) -> CompiledStateGraph:
    g = StateGraph(AgentState, context_schema=AppContext)
    g.add_node("supervisor", supervisor_node, retry_policy=LLM_RETRY)
    g.add_edge(START, "supervisor")
    g.add_conditional_edges("supervisor", route_from_supervisor, list(INTENT_TO_AGENT.values()))

    for name, (agent, tools) in build_specialists().items():
        tools_node = f"{name}_tools"
        g.add_node(name, agent, retry_policy=LLM_RETRY)
        g.add_node(tools_node, ToolNode(tools))
        g.add_conditional_edges(name, tools_condition, {"tools": tools_node, END: END})
        g.add_edge(tools_node, name)

    return g.compile(checkpointer=checkpointer, name="autoshield")
