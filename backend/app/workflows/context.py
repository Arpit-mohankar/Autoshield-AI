"""Run-scoped dependencies injected into nodes and tools (not checkpointed, not seen by the LLM)."""

from dataclasses import dataclass

from psycopg_pool import AsyncConnectionPool


@dataclass(frozen=True)
class AppContext:
    pool: AsyncConnectionPool
    thread_id: str
    upload_dir: str
