"""Chat API: POST /api/chat (multipart, optional damage photo), POST /api/reset and
POST /api/feedback (thumbs up/down on a reply, stored in LangSmith)."""

import asyncio
import re
import time
import uuid
from typing import Annotated
from weakref import WeakValueDictionary

import structlog
from fastapi import APIRouter, File, Form, Request, Response, UploadFile
from langsmith.utils import tracing_is_enabled

from app.api.ratelimit import current_limit, limiter
from app.api.schemas import (
    ChatResponse,
    ErrorResponse,
    FeedbackRequest,
    ResetRequest,
    ResetResponse,
)
from app.config import get_settings
from app.errors import AppError
from app.llm import langsmith_client
from app.logging_setup import get_logger
from app.services.images import ImageError, save_image
from app.workflows.context import AppContext
from app.workflows.runner import run_turn

log = get_logger(__name__)
router = APIRouter(prefix="/api", tags=["chat"])

THREAD_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
ERRORS = {code: {"model": ErrorResponse} for code in (413, 415, 422, 429, 500, 502, 503, 504)}

# One turn at a time per conversation: two concurrent requests on the same thread would
# race on the same checkpoint. Entries disappear once no request holds the lock.
_thread_locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()


def _lock_for(thread_id: str) -> asyncio.Lock:
    lock = _thread_locks.get(thread_id)
    if lock is None:
        lock = asyncio.Lock()
        _thread_locks[thread_id] = lock
    return lock


async def _read_image(image: UploadFile, max_bytes: int, upload_dir: str) -> str:
    data = await image.read(max_bytes + 1)  # never read more than the limit into memory
    if len(data) > max_bytes:
        raise AppError(413, "image_too_large", f"Images must be {max_bytes // 2**20} MB or less.")
    try:
        return await asyncio.to_thread(save_image, data, upload_dir, max_bytes)
    except ImageError as exc:
        raise AppError(415, "unsupported_image", str(exc)) from exc


@router.post("/chat", response_model=ChatResponse, responses=ERRORS)
@limiter.limit(current_limit)
async def chat(
    request: Request,
    message: Annotated[str, Form(description="Customer message")] = "",
    thread_id: Annotated[
        str | None, Form(description="Conversation id from a previous reply")
    ] = None,
    image: Annotated[UploadFile | None, File(description="Damage photo: JPEG, PNG or WebP")] = None,
) -> ChatResponse:
    s = get_settings()
    message = message.strip()
    has_image = image is not None and bool(image.filename)

    if not message and not has_image:
        raise AppError(422, "empty_message", "Please type a message or attach a photo.")
    if len(message) > s.max_message_chars:
        raise AppError(
            422, "message_too_long", f"Messages are limited to {s.max_message_chars} characters."
        )
    if thread_id and not THREAD_ID_RE.match(thread_id):
        raise AppError(422, "invalid_thread_id", "thread_id must be 8-64 letters, digits, - or _.")
    thread_id = thread_id or uuid.uuid4().hex
    structlog.contextvars.bind_contextvars(thread_id=thread_id)

    image_ref = (
        await _read_image(image, s.max_image_mb * 2**20, s.upload_dir) if has_image else None
    )

    ctx = AppContext(pool=request.app.state.pool, thread_id=thread_id, upload_dir=s.upload_dir)
    start = time.perf_counter()
    async with _lock_for(thread_id), asyncio.timeout(s.request_timeout_seconds):
        result = await run_turn(request.app.state.graph, ctx, message, image_ref)

    log.info(
        "chat_turn",
        intent=result.intent,
        agent=result.agent,
        tools=result.tools_used,
        has_image=has_image,
        claim_id=(result.claim or {}).get("claim_id"),
        latency_ms=round((time.perf_counter() - start) * 1000),
        **result.usage,
    )
    return ChatResponse(**result.to_dict(), request_id=request.state.request_id)


@router.post("/reset", response_model=ResetResponse, responses=ERRORS)
async def reset(request: Request, body: ResetRequest) -> ResetResponse:
    """Forget a conversation (deletes its checkpoints) and get a fresh thread id."""
    await request.app.state.checkpointer.adelete_thread(body.thread_id)
    log.info("thread_reset", thread_id=body.thread_id)
    return ResetResponse(cleared_thread_id=body.thread_id, thread_id=uuid.uuid4().hex)


@router.post("/feedback", status_code=204, responses=ERRORS)
@limiter.limit(current_limit)
async def feedback(request: Request, body: FeedbackRequest) -> Response:
    """Record a customer's thumbs up/down on a reply as LangSmith feedback on its trace."""
    if not tracing_is_enabled():
        raise AppError(503, "feedback_unavailable", "Feedback is not enabled on this server.")
    try:
        await asyncio.to_thread(
            langsmith_client().create_feedback,
            body.run_id,
            key="user_score",
            score=body.score,
            comment=body.comment,
        )
    except Exception as exc:
        log.warning("feedback_failed", run_id=str(body.run_id), error=type(exc).__name__)
        raise AppError(502, "feedback_failed", "Could not save your feedback. Try again.") from exc
    log.info("feedback", run_id=str(body.run_id), score=body.score)
    return Response(status_code=204)
