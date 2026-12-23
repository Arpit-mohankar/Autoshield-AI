import os

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> dict:
    """Liveness: the process is up. `commit` is the git sha baked in by CI (deploy.yml checks
    it to confirm the new image is the one serving), "dev" for local builds."""
    return {"status": "ok", "service": "autoshield-ai", "commit": os.getenv("GIT_SHA", "dev")}


@router.get("/ready")
async def ready(request: Request) -> JSONResponse:
    """Readiness: Postgres reachable, pgvector installed, knowledge base loaded."""
    try:
        async with request.app.state.pool.connection() as conn:
            cur = await conn.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
            ext = await cur.fetchone()
            cur = await conn.execute("SELECT count(*) AS n FROM kb_chunks")
            kb = await cur.fetchone()
    except Exception as exc:  # noqa: BLE001 - readiness must never raise
        return JSONResponse(status_code=503, content={"status": "unavailable", "error": str(exc)})

    healthy = bool(ext) and kb["n"] > 0
    body = {
        "status": "ok" if healthy else "degraded",
        "pgvector": ext["extversion"] if ext else None,
        "kb_chunks": kb["n"],
    }
    return JSONResponse(status_code=200 if healthy else 503, content=body)
