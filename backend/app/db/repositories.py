"""SQL access for the knowledge base, policies and claims. Plain SQL, no ORM."""

import json
from dataclasses import dataclass
from datetime import date

from pgvector import Vector
from psycopg_pool import AsyncConnectionPool

# ── Knowledge base ────────────────────────────────────────────────────────────


@dataclass
class KBHit:
    source: str
    section: str
    content: str
    similarity: float


async def kb_count(pool: AsyncConnectionPool) -> int:
    async with pool.connection() as conn:
        row = await (await conn.execute("SELECT count(*) AS n FROM kb_chunks")).fetchone()
        return row["n"]


async def upsert_chunks(pool: AsyncConnectionPool, rows: list[dict]) -> int:
    """Insert chunks; rows whose content_hash already exists are skipped. Returns inserted."""
    sql = """
        INSERT INTO kb_chunks (source, section, content, content_hash, metadata, embedding)
        VALUES (%(source)s, %(section)s, %(content)s, %(content_hash)s, %(metadata)s, %(embedding)s)
        ON CONFLICT (content_hash) DO NOTHING
    """
    params = [
        {**r, "metadata": json.dumps(r.get("metadata", {})), "embedding": Vector(r["embedding"])}
        for r in rows
    ]
    async with pool.connection() as conn, conn.transaction():
        cur = conn.cursor()
        await cur.executemany(sql, params)
        return cur.rowcount


async def existing_hashes(pool: AsyncConnectionPool) -> set[str]:
    async with pool.connection() as conn:
        rows = await (await conn.execute("SELECT content_hash FROM kb_chunks")).fetchall()
        return {r["content_hash"] for r in rows}


async def delete_chunks_except(pool: AsyncConnectionPool, keep_hashes: set[str]) -> int:
    """Remove chunks from edited/deleted documents so the KB mirrors the files on disk."""
    async with pool.connection() as conn:
        cur = await conn.execute(
            "DELETE FROM kb_chunks WHERE NOT (content_hash = ANY(%s))", (list(keep_hashes),)
        )
        return cur.rowcount


async def search_kb(
    pool: AsyncConnectionPool, query_embedding: list[float], k: int, min_similarity: float
) -> list[KBHit]:
    """Cosine-similarity search using the HNSW index (<=> is cosine distance)."""
    sql = """
        SELECT source, section, content, 1 - (embedding <=> %(q)s) AS similarity
        FROM kb_chunks
        ORDER BY embedding <=> %(q)s
        LIMIT %(k)s
    """
    async with pool.connection() as conn:
        rows = await (await conn.execute(sql, {"q": Vector(query_embedding), "k": k})).fetchall()
    return [
        KBHit(r["source"], r["section"], r["content"], round(float(r["similarity"]), 4))
        for r in rows
        if r["similarity"] >= min_similarity
    ]


# ── Policies ──────────────────────────────────────────────────────────────────


async def get_policy(pool: AsyncConnectionPool, policy_no: str) -> dict | None:
    async with pool.connection() as conn:
        cur = await conn.execute(
            "SELECT * FROM policies WHERE policy_no = %s", (policy_no.strip().upper(),)
        )
        return await cur.fetchone()


async def upsert_policies(pool: AsyncConnectionPool, policies: list[dict]) -> None:
    cols = list(policies[0])
    updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in cols if c != "policy_no")
    sql = (
        f"INSERT INTO policies ({', '.join(cols)}) "
        f"VALUES ({', '.join(f'%({c})s' for c in cols)}) "
        f"ON CONFLICT (policy_no) DO UPDATE SET {updates}"
    )
    async with pool.connection() as conn, conn.transaction():
        await conn.cursor().executemany(sql, policies)


# ── Claims ────────────────────────────────────────────────────────────────────


async def create_claim(
    pool: AsyncConnectionPool,
    *,
    policy_no: str,
    thread_id: str | None,
    description: str,
    damage: dict,
    repair_estimate: int,
    payout: int,
    breakdown: dict,
    status: str = "submitted",
) -> str:
    async with pool.connection() as conn, conn.transaction():
        seq = await (await conn.execute("SELECT nextval('claim_seq') AS n")).fetchone()
        claim_id = f"CLM-{date.today().year}-{seq['n']:06d}"
        await conn.execute(
            """
            INSERT INTO claims (claim_id, policy_no, thread_id, description, damage,
                                repair_estimate, payout, breakdown, status)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                claim_id,
                policy_no,
                thread_id,
                description,
                json.dumps(damage),
                repair_estimate,
                payout,
                json.dumps(breakdown),
                status,
            ),
        )
    return claim_id
