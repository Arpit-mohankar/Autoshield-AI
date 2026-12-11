"""Query-time retrieval: embed the question, search pgvector, return cited passages."""

from psycopg_pool import AsyncConnectionPool

from app.config import get_settings
from app.db.repositories import KBHit, search_kb
from app.llm import embed_query


async def retrieve(
    pool: AsyncConnectionPool,
    question: str,
    k: int | None = None,
    min_similarity: float | None = None,
) -> list[KBHit]:
    s = get_settings()
    embedding = await embed_query(question)
    return await search_kb(
        pool,
        embedding,
        k=k or s.rag_top_k,
        min_similarity=s.rag_min_similarity if min_similarity is None else min_similarity,
    )


def format_hits(hits: list[KBHit]) -> str:
    """Render hits as numbered, citable context for the LLM."""
    if not hits:
        return "NO_RELEVANT_DOCUMENTS"
    return "\n\n---\n\n".join(
        f"[{i}] source: {h.source} | section: {h.section} | similarity: {h.similarity}\n{h.content}"
        for i, h in enumerate(hits, 1)
    )
