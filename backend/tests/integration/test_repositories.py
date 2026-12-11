"""Repository tests against a real Postgres + pgvector (no OpenAI calls: fake embeddings).

Runs only when TEST_DATABASE_URL is set, pointing at a disposable database, e.g.
    TEST_DATABASE_URL=postgresql://autoshield:<pw>@localhost:5432/autoshield_test
The tables in that database are dropped and recreated.
"""

import math
import os

import pytest

from app.config import Settings
from app.db import repositories as repo
from app.db.pool import apply_schema, create_pool, ensure_vector_extension
from app.db.seed import seed_policies

TEST_DB = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_DB, reason="TEST_DATABASE_URL not set")
DIM = 1536


def unit_vector(*hot: int) -> list[float]:
    """A normalised vector with 1s at the given positions: easy-to-reason cosine similarity."""
    v = [0.0] * DIM
    for i in hot:
        v[i] = 1.0
    norm = math.sqrt(len(hot))
    return [x / norm for x in v]


def chunk_row(h: str, section: str, vec: list[float]) -> dict:
    return {
        "source": "test.md",
        "section": section,
        "content": f"content {section}",
        "content_hash": h,
        "metadata": {},
        "embedding": vec,
    }


@pytest.fixture
async def pool():
    await ensure_vector_extension(TEST_DB)
    p = create_pool(Settings(database_url=TEST_DB))
    await p.open(wait=True, timeout=10)
    async with p.connection() as conn:
        await conn.execute("DROP TABLE IF EXISTS claims, policies, kb_chunks CASCADE")
        await conn.execute("DROP SEQUENCE IF EXISTS claim_seq")
    await apply_schema(p)
    yield p
    await p.close()


async def test_upsert_is_idempotent_and_search_ranks_by_cosine(pool):
    rows = [
        chunk_row("h1", "exact", unit_vector(0)),
        chunk_row("h2", "close", unit_vector(0, 1)),
        chunk_row("h3", "unrelated", unit_vector(5)),
    ]
    assert await repo.upsert_chunks(pool, rows) == 3
    assert await repo.upsert_chunks(pool, rows) == 0  # same hashes: skipped
    assert await repo.kb_count(pool) == 3

    hits = await repo.search_kb(pool, unit_vector(0), k=3, min_similarity=0.5)
    assert [h.section for h in hits] == ["exact", "close"]  # unrelated filtered out
    assert hits[0].similarity == pytest.approx(1.0)
    assert hits[1].similarity == pytest.approx(1 / math.sqrt(2), abs=1e-3)


async def test_delete_chunks_except_removes_stale(pool):
    await repo.upsert_chunks(
        pool, [chunk_row("keep", "a", unit_vector(0)), chunk_row("old", "b", unit_vector(1))]
    )
    assert await repo.delete_chunks_except(pool, {"keep"}) == 1
    assert await repo.existing_hashes(pool) == {"keep"}


async def test_policies_and_claims(pool):
    await seed_policies(pool)
    await seed_policies(pool)  # upsert: safe to run twice
    policy = await repo.get_policy(pool, " pol-2026-12345 ")
    assert policy["holder_name"] == "Priya Sharma" and policy["status"] == "active"
    assert await repo.get_policy(pool, "POL-0000-00000") is None

    claim_id = await repo.create_claim(
        pool,
        policy_no="POL-2026-12345",
        thread_id="t-1",
        description="Hit a divider",
        damage={"parts": [{"part": "Front bumper"}]},
        repair_estimate=53_000,
        payout=44_000,
        breakdown={"deductible": 1000},
    )
    assert claim_id.startswith("CLM-") and claim_id.endswith("000001")
    second = await repo.create_claim(
        pool,
        policy_no="POL-2026-12345",
        thread_id="t-1",
        description="Scratch",
        damage={},
        repair_estimate=1,
        payout=0,
        breakdown={},
    )
    assert second.endswith("000002")
