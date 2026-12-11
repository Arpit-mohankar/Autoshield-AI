"""(Re)load the knowledge base into pgvector.

python -m scripts.ingest_kb          # embed new/changed chunks, drop stale ones
python -m scripts.ingest_kb --dry-run  # just show how the docs are chunked
"""

import argparse
import asyncio

from app.rag.ingest import ingest_knowledge_base, load_chunks
from scripts._common import db_pool


async def main(dry_run: bool) -> None:
    if dry_run:
        chunks = load_chunks()
        for c in chunks:
            print(f"{c.token_count:4d} tok  {c.source:32s} {c.section}")
        print(f"\n{len(chunks)} chunks, {sum(c.token_count for c in chunks)} tokens total")
        return
    async with db_pool() as pool:
        r = await ingest_knowledge_base(pool)
    print(
        f"Knowledge base ready: {r.total_in_db} chunks "
        f"({r.files} files, {r.embedded} newly embedded, {r.deleted} stale removed)"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    asyncio.run(main(parser.parse_args().dry_run))
