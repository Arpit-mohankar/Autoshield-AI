"""Test doubles for the LLMs, so graph and API tests run with no OpenAI key or cost."""

import asyncio
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableLambda
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import Field

from app.agents import specialists, supervisor
from app.agents.supervisor import RouteDecision
from app.workflows.graph import build_graph


class ScriptedChatModel(BaseChatModel):
    """Returns pre-written AIMessages in order (or raises an exception given in the script)
    and records what it was sent."""

    responses: list[Any] = Field(default_factory=list)  # AIMessage or Exception to raise
    received: list[list[BaseMessage]] = Field(default_factory=list)
    delay_seconds: float = 0.0

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def _next(self, messages) -> ChatResult:
        self.received.append(list(messages))
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return ChatResult(generations=[ChatGeneration(message=item)])

    def _generate(self, messages, stop=None, run_manager=None, **kwargs: Any) -> ChatResult:
        return self._next(messages)

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs: Any):
        if self.delay_seconds:
            await asyncio.sleep(self.delay_seconds)
        return self._next(messages)

    def bind_tools(self, tools, **kwargs):
        return self


def tool_call(name: str, args: dict, call_id: str) -> AIMessage:
    return AIMessage(
        content="", tool_calls=[{"name": name, "args": args, "id": call_id, "type": "tool_call"}]
    )


class FakeRouter:
    def __init__(self, intents: list[str] | None = None, error: Exception | None = None):
        self.intents, self.error, self.calls = list(intents or []), error, 0

    def with_structured_output(self, schema):
        def route(_):
            self.calls += 1
            if self.error:
                raise self.error
            return RouteDecision(intent=self.intents.pop(0), reason="test")

        return RunnableLambda(route)


def build_fake_graph(monkeypatch, router: FakeRouter, agent: ScriptedChatModel):
    monkeypatch.setattr(supervisor, "chat_model", lambda *a, **k: router)
    monkeypatch.setattr(specialists, "chat_model", lambda *a, **k: agent)
    return build_graph(InMemorySaver())
