"""Error types and FastAPI exception handlers.

Every error leaves the API in one shape, with a request_id the user can quote and we can
find in the logs:  {"error": {"code": "...", "message": "...", "request_id": "..."}}
Internal details (stack traces, provider messages) are logged, never returned.
"""

import openai
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from langgraph.errors import GraphRecursionError
from slowapi.errors import RateLimitExceeded
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.logging_setup import get_logger

log = get_logger(__name__)


class AppError(Exception):
    """An expected error with a message that is safe to show the user."""

    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(message)
        self.status_code, self.code, self.message = status_code, code, message


def error_response(request: Request, status: int, code: str, message: str, **headers):
    request_id = getattr(request.state, "request_id", None)
    return JSONResponse(
        status_code=status,
        content={"error": {"code": code, "message": message, "request_id": request_id}},
        headers=headers or None,
    )


async def _app_error(request: Request, exc: AppError):
    log.info("request_rejected", code=exc.code, status=exc.status_code, detail=exc.message)
    return error_response(request, exc.status_code, exc.code, exc.message)


async def _validation_error(request: Request, exc: RequestValidationError):
    fields = ", ".join(".".join(str(p) for p in e["loc"][1:]) or "body" for e in exc.errors())
    return error_response(request, 422, "invalid_request", f"Invalid or missing fields: {fields}")


async def _http_error(request: Request, exc: StarletteHTTPException):
    return error_response(request, exc.status_code, "http_error", str(exc.detail))


async def _rate_limited(request: Request, exc: RateLimitExceeded):
    log.warning("rate_limited", limit=str(exc.detail))
    return error_response(
        request,
        429,
        "rate_limited",
        "You're sending messages too quickly. Please wait a minute and try again.",
        **{"Retry-After": "60"},
    )


async def _openai_auth(request: Request, exc: openai.AuthenticationError):
    log.error("openai_auth_failed", error=str(exc))
    return error_response(
        request, 503, "ai_unavailable", "The AI service is not configured correctly right now."
    )


async def _openai_transient(request: Request, exc: openai.OpenAIError):
    log.error("openai_unavailable", error_type=type(exc).__name__, error=str(exc))
    return error_response(
        request,
        503,
        "ai_busy",
        "The AI service is busy or unreachable. Please try again in a moment.",
        **{"Retry-After": "20"},
    )


async def _timeout(request: Request, exc: TimeoutError):
    log.error("request_timeout")
    return error_response(
        request, 504, "timeout", "That took too long to answer. Please try again."
    )


async def _recursion(request: Request, exc: GraphRecursionError):
    log.error("graph_recursion_limit", error=str(exc))
    return error_response(
        request,
        500,
        "agent_loop",
        "Sorry, I got stuck working on that. Could you rephrase or give a bit more detail?",
    )


async def _unhandled(request: Request, exc: Exception):
    log.exception("unhandled_error", error_type=type(exc).__name__)
    return error_response(
        request, 500, "internal_error", "Something went wrong on our side. Please try again."
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(StarletteHTTPException, _http_error)
    app.add_exception_handler(RateLimitExceeded, _rate_limited)
    app.add_exception_handler(openai.AuthenticationError, _openai_auth)
    app.add_exception_handler(openai.PermissionDeniedError, _openai_auth)
    for exc in (
        openai.RateLimitError,
        openai.APITimeoutError,
        openai.APIConnectionError,
        openai.InternalServerError,
    ):
        app.add_exception_handler(exc, _openai_transient)
    app.add_exception_handler(TimeoutError, _timeout)
    app.add_exception_handler(GraphRecursionError, _recursion)
    app.add_exception_handler(Exception, _unhandled)
