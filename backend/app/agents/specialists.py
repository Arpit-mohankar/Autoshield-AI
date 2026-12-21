"""Specialist agents: an LLM bound to a focused tool set, run in a ReAct loop by the graph
(agent -> tools -> agent ... -> final answer)."""

from collections.abc import Awaitable, Callable

from langchain_core.messages import AnyMessage, HumanMessage, SystemMessage
from langchain_core.tools import BaseTool

from app.agents.prompts import CLAIMS_AGENT_PROMPT, POLICY_QA_AGENT_PROMPT, QUOTE_AGENT_PROMPT
from app.config import get_settings
from app.llm import chat_model
from app.tools.claims_tools import CLAIMS_TOOLS
from app.tools.quote_tools import QUOTE_TOOLS
from app.tools.rag_tools import RAG_TOOLS
from app.workflows.state import AgentState

MAX_HISTORY_TURNS = 6

AgentNode = Callable[[AgentState], Awaitable[dict]]


def recent_turns(messages: list[AnyMessage], n_turns: int = MAX_HISTORY_TURNS) -> list[AnyMessage]:
    """Keep the last n customer turns. Cutting at a HumanMessage boundary guarantees every
    tool call stays paired with its tool result, which the OpenAI API requires."""
    human_idx = [i for i, m in enumerate(messages) if isinstance(m, HumanMessage)]
    if len(human_idx) <= n_turns:
        return messages
    return messages[human_idx[-n_turns] :]


def make_agent(
    name: str, model: str, tools: list[BaseTool], prompt: str, sequential: bool = False
) -> AgentNode:
    """sequential=True disables parallel tool calls, for agents whose steps depend on each
    other (e.g. don't analyse a photo before knowing the policy is valid)."""
    bind_kwargs = {"parallel_tool_calls": False} if sequential else {}
    llm = chat_model(model, temperature=0.2).bind_tools(tools, **bind_kwargs)

    async def agent_node(state: AgentState) -> dict:
        response = await llm.ainvoke([SystemMessage(prompt), *recent_turns(state["messages"])])
        response.name = name  # shows which agent answered, in history and in the UI
        return {"messages": [response], "last_agent": name}

    agent_node.__name__ = name
    return agent_node


def build_specialists() -> dict[str, tuple[AgentNode, list[BaseTool]]]:
    s = get_settings()
    return {
        "quote_agent": (
            make_agent("quote_agent", s.openai_agent_model, QUOTE_TOOLS, QUOTE_AGENT_PROMPT),
            QUOTE_TOOLS,
        ),
        "claims_agent": (
            make_agent(
                "claims_agent",
                s.openai_agent_model,
                CLAIMS_TOOLS,
                CLAIMS_AGENT_PROMPT,
                sequential=True,
            ),
            CLAIMS_TOOLS,
        ),
        "policy_qa_agent": (
            make_agent("policy_qa_agent", s.openai_router_model, RAG_TOOLS, POLICY_QA_AGENT_PROMPT),
            RAG_TOOLS,
        ),
    }
