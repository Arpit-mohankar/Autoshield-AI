"""OpenAI clients with timeouts, retries and rate-limit backoff.

Two layers of resilience:
- The OpenAI SDK retries transient errors itself (`max_retries`, honours Retry-After).
- `openai_retry` (tenacity) adds a longer exponential backoff with jitter around
  whole operations such as an embedding batch, for sustained 429s / outages.
"""

from functools import lru_cache

import openai
from langchain_openai import ChatOpenAI
from langsmith import Client as LangSmithClient
from openai import AsyncOpenAI
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_random_exponential,
)

from app.config import get_settings
from app.logging_setup import get_logger

log = get_logger(__name__)

RETRYABLE_ERRORS = (
    openai.RateLimitError,
    openai.APITimeoutError,
    openai.APIConnectionError,
    openai.InternalServerError,
)


def _log_retry(state) -> None:
    log.warning(
        "openai_retry",
        attempt=state.attempt_number,
        error=type(state.outcome.exception()).__name__,
    )


openai_retry = retry(
    retry=retry_if_exception_type(RETRYABLE_ERRORS),
    wait=wait_random_exponential(multiplier=1, min=2, max=30),
    stop=stop_after_attempt(4),
    before_sleep=_log_retry,
    reraise=True,
)


@lru_cache
def get_openai_client() -> AsyncOpenAI:
    s = get_settings()
    return AsyncOpenAI(
        api_key=s.openai_api_key or None,
        timeout=s.openai_timeout_seconds,
        max_retries=s.openai_max_retries,
    )


@lru_cache
def langsmith_client() -> LangSmithClient:
    """Shared LangSmith client (reads LANGSMITH_API_KEY / LANGSMITH_ENDPOINT from the env)."""
    return LangSmithClient()


@lru_cache(maxsize=16)
def chat_model(model: str, temperature: float = 0.0) -> ChatOpenAI:
    """LangChain chat model with the same timeout/retry settings (traced by LangSmith)."""
    s = get_settings()
    return ChatOpenAI(
        model=model,
        temperature=temperature,
        api_key=s.openai_api_key or None,
        timeout=s.openai_timeout_seconds,
        max_retries=s.openai_max_retries,
        stream_usage=True,
    )


@openai_retry
async def _embed_batch(texts: list[str]) -> list[list[float]]:
    s = get_settings()
    resp = await get_openai_client().embeddings.create(
        model=s.openai_embedding_model, input=texts, dimensions=s.embedding_dimensions
    )
    return [d.embedding for d in sorted(resp.data, key=lambda d: d.index)]


async def embed_texts(texts: list[str], batch_size: int = 64) -> list[list[float]]:
    vectors: list[list[float]] = []
    for i in range(0, len(texts), batch_size):
        vectors.extend(await _embed_batch(texts[i : i + batch_size]))
    return vectors


async def embed_query(text: str) -> list[float]:
    return (await _embed_batch([text]))[0]
