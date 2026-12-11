"""Try retrieval from the command line.

python -m scripts.search_kb "Is flood damage covered?" -k 3
"""

import argparse
import asyncio

from app.rag.retriever import retrieve
from scripts._common import db_pool


async def main(question: str, k: int) -> None:
    async with db_pool() as pool:
        hits = await retrieve(pool, question, k=k, min_similarity=0.0)
    for i, h in enumerate(hits, 1):
        preview = h.content.replace("\n", " ")[:140]
        print(f"[{i}] {h.similarity:.3f}  {h.source} > {h.section}\n     {preview}...\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("question")
    parser.add_argument("-k", type=int, default=4)
    args = parser.parse_args()
    asyncio.run(main(args.question, args.k))
