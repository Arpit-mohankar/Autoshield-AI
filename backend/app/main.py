"""FastAPI entry point.

Startup: DB pool -> schema -> demo policies -> knowledge base (first boot only)
         -> Postgres checkpointer -> compiled LangGraph graph.
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from app.api.health import router as health_router
from app.api.middleware import register_middleware
from app.api.ratelimit import limiter
from app.api.routes import router as chat_router
from app.config import get_settings
from app.db.pool import apply_schema, create_pool, ensure_vector_extension
from app.db.repositories import kb_count
from app.db.seed import seed_policies
from app.errors import register_exception_handlers
from app.logging_setup import configure_logging, get_logger
from app.rag.ingest import ingest_knowledge_base
from app.workflows.graph import build_graph

log = get_logger(__name__)


async def _ensure_knowledge_base(pool, settings) -> None:
    """Load the KB on first boot. Never crash startup: /ready reports an empty KB instead."""
    n = await kb_count(pool)
    if n:
        log.info("knowledge_base_ready", total_in_db=n, source="existing")
        return
    if not settings.openai_api_key:
        log.warning("knowledge_base_skipped", reason="OPENAI_API_KEY not set")
        return
    try:
        await ingest_knowledge_base(pool)
    except Exception:
        log.exception("knowledge_base_ingest_failed")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level, json_logs=settings.app_env != "development")

    await ensure_vector_extension(settings.database_url)
    pool = create_pool(settings)
    await pool.open(wait=True, timeout=30)
    await apply_schema(pool)
    await seed_policies(pool)
    await _ensure_knowledge_base(pool, settings)

    checkpointer = AsyncPostgresSaver(pool)
    await checkpointer.setup()  # creates/migrates the checkpoint tables

    app.state.pool = pool
    app.state.checkpointer = checkpointer
    app.state.graph = build_graph(checkpointer)
    log.info(
        "startup_complete",
        env=settings.app_env,
        version=settings.app_version,
        langsmith_tracing=settings.langsmith_tracing,
    )
    try:
        yield
    finally:
        await pool.close()
        log.info("shutdown_complete")


def create_app(*, with_lifespan: bool = True) -> FastAPI:
    """with_lifespan=False lets tests inject their own pool / graph / checkpointer."""
    settings = get_settings()
    app = FastAPI(
        title="AutoShield AI",
        version=settings.app_version,
        description="Multi-agent car insurance assistant powered by LangGraph + pgvector",
        lifespan=lifespan if with_lifespan else None,
    )
    app.state.limiter = limiter
    register_exception_handlers(app)
    register_middleware(app)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )
    app.include_router(health_router)
    app.include_router(chat_router)
    return app


app = create_app()
