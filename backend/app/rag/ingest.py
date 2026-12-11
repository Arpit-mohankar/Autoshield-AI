"""Knowledge-base ingestion: markdown files -> chunks -> embeddings -> pgvector.

Idempotent: chunks are keyed by a content hash, so re-running only embeds new or
changed sections (saving OpenAI cost) and deletes chunks whose source text is gone.
"""

import asyncio
from dataclasses import dataclass
from pathlib import Path

from psycopg_pool import AsyncConnectionPool

from app.db import repositories as repo
from app.llm import embed_texts
from app.logging_setup import get_logger
from app.rag.chunking import Chunk, chunk_markdown

log = get_logger(__name__)

KB_DIR = Path(__file__).resolve().parents[2] / "data" / "knowledge_base"


@dataclass
class IngestResult:
    files: int
    chunks: int
    embedded: int
    deleted: int
    total_in_db: int


def load_chunks(kb_dir: Path = KB_DIR) -> list[Chunk]:
    chunks: list[Chunk] = []
    for path in sorted(kb_dir.glob("*.md")):
        chunks.extend(chunk_markdown(path.read_text(encoding="utf-8"), source=path.name))
    return chunks


def _read_kb(kb_dir: Path) -> tuple[int, list[Chunk]]:
    files = sorted(kb_dir.glob("*.md"))
    if not files:
        raise FileNotFoundError(f"No markdown files found in {kb_dir}")
    return len(files), load_chunks(kb_dir)


async def ingest_knowledge_base(pool: AsyncConnectionPool, kb_dir: Path = KB_DIR) -> IngestResult:
    n_files, chunks = await asyncio.to_thread(_read_kb, kb_dir)
    wanted = {c.content_hash: c for c in chunks}
    already = await repo.existing_hashes(pool)
    new = [c for h, c in wanted.items() if h not in already]

    embedded = 0
    if new:
        vectors = await embed_texts([c.embedding_text for c in new])
        rows = [
            {
                "source": c.source,
                "section": c.section,
                "content": c.content,
                "content_hash": c.content_hash,
                "metadata": {"tokens": c.token_count},
                "embedding": v,
            }
            for c, v in zip(new, vectors, strict=True)
        ]
        embedded = await repo.upsert_chunks(pool, rows)

    deleted = await repo.delete_chunks_except(pool, set(wanted))
    total = await repo.kb_count(pool)
    result = IngestResult(n_files, len(chunks), embedded, deleted, total)
    log.info("knowledge_base_ready", **result.__dict__)
    return result
