from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class TokenUsage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0


class ChatResponse(BaseModel):
    thread_id: str = Field(description="Send this back with the next message to continue")
    reply: str = Field(description="Markdown answer from the specialist agent")
    agent: str | None = Field(description="quote_agent | claims_agent | policy_qa_agent")
    intent: str | None = Field(description="quote | claims | policy_qa")
    tools_used: list[str] = Field(default_factory=list)
    quote: dict | None = Field(default=None, description="Structured quote (three plans)")
    claim: dict | None = Field(default=None, description="Filed claim with damage and payout")
    usage: TokenUsage = Field(default_factory=TokenUsage)
    run_id: str | None = Field(
        default=None, description="LangSmith trace id of this turn, for /api/feedback"
    )
    request_id: str | None = None


class ResetRequest(BaseModel):
    thread_id: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


class ResetResponse(BaseModel):
    cleared_thread_id: str
    thread_id: str = Field(description="Fresh thread id for the new conversation")


class FeedbackRequest(BaseModel):
    run_id: UUID = Field(description="run_id from a /api/chat reply")
    score: Literal[0, 1] = Field(description="1 = helpful (thumbs up), 0 = not helpful")
    comment: str | None = Field(default=None, max_length=1000)


class ErrorBody(BaseModel):
    code: str
    message: str
    request_id: str | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody
