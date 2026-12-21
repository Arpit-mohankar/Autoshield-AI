"""Async Postgres pool (psycopg 3), shared by repositories and the LangGraph checkpointer."""

from pathlib import Path

from pgvector.psycopg import register_vector_async
from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from app.config import Settings

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


async def _configure(conn: AsyncConnection) -> None:
    await register_vector_async(conn)


async def ensure_vector_extension(database_url: str) -> None:
    """The vector type must exist before connections can register it, so create it first."""
    async with await AsyncConnection.connect(database_url, autocommit=True) as conn:
        await conn.execute("CREATE EXTENSION IF NOT EXISTS vector")


def create_pool(settings: Settings) -> AsyncConnectionPool:
    return AsyncConnectionPool(
        conninfo=settings.database_url,
        min_size=settings.db_pool_min_size,
        max_size=settings.db_pool_max_size,
        # autocommit + prepare_threshold=None are required by langgraph's AsyncPostgresSaver.
        kwargs={"autocommit": True, "prepare_threshold": None, "row_factory": dict_row},
        configure=_configure,
        open=False,
    )


async def apply_schema(pool: AsyncConnectionPool) -> None:
    async with pool.connection() as conn:
        await conn.execute(SCHEMA_PATH.read_text())
