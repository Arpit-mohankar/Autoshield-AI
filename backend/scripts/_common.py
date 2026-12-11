from contextlib import asynccontextmanager

from app.config import get_settings
from app.db.pool import apply_schema, create_pool, ensure_vector_extension
from app.logging_setup import configure_logging


@asynccontextmanager
async def db_pool():
    """Open a pool with the schema applied, for one-off CLI scripts."""
    settings = get_settings()
    configure_logging(settings.log_level, json_logs=False)
    await ensure_vector_extension(settings.database_url)
    pool = create_pool(settings)
    await pool.open(wait=True, timeout=30)
    try:
        await apply_schema(pool)
        yield pool
    finally:
        await pool.close()
