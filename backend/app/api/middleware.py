"""Request middleware: request id, structured access log with latency."""

import time
import uuid

import structlog
from fastapi import FastAPI, Request

from app.logging_setup import get_logger

log = get_logger("access")
QUIET_PATHS = {"/health", "/ready"}


def register_middleware(app: FastAPI) -> None:
    @app.middleware("http")
    async def request_context(request: Request, call_next):
        # Reuse an incoming id (e.g. from Nginx) so one request is traceable across hops.
        incoming = request.headers.get("x-request-id", "")
        request_id = incoming if 8 <= len(incoming) <= 64 else uuid.uuid4().hex[:16]
        request.state.request_id = request_id
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id)

        start = time.perf_counter()
        response = await call_next(request)
        latency_ms = round((time.perf_counter() - start) * 1000)
        response.headers["X-Request-ID"] = request_id

        if request.url.path not in QUIET_PATHS:
            log.info(
                "http_request",
                method=request.method,
                path=request.url.path,
                status=response.status_code,
                latency_ms=latency_ms,
                client=request.client.host if request.client else None,
            )
        return response
