"""Per-client rate limiting for the LLM endpoints (protects the OpenAI bill).

The client IP comes from request.client, which uvicorn sets from X-Forwarded-For
(--proxy-headers) when running behind Nginx. In-memory storage is enough for a single
instance; switch storage_uri to Redis when scaling out.
"""

from slowapi import Limiter
from slowapi.util import get_remote_address

from app.config import get_settings


def current_limit() -> str:
    return get_settings().rate_limit  # e.g. "20/minute", read at request time


limiter = Limiter(key_func=get_remote_address, headers_enabled=False)
