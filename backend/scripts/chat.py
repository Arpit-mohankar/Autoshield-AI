"""Talk to the agent graph from the terminal (same code path the API uses).

python -m scripts.chat -t demo "Get me a quote for a 2-year-old Maruti Swift with 1 year NCB"
python -m scripts.chat -t demo --image /path/to/damage.jpg "POL-2026-12345, hit a divider"
python -m scripts.chat -t demo --reset
"""

import argparse
import asyncio
import json
from pathlib import Path

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from app.config import get_settings
from app.services.images import save_image
from app.workflows.context import AppContext
from app.workflows.graph import build_graph
from app.workflows.runner import run_turn
from scripts._common import db_pool


async def main(args: argparse.Namespace) -> None:
    s = get_settings()
    async with db_pool() as pool:
        checkpointer = AsyncPostgresSaver(pool)
        await checkpointer.setup()
        if args.reset:
            await checkpointer.adelete_thread(args.thread)
            print(f"Thread '{args.thread}' cleared.")
            return
        graph = build_graph(checkpointer)
        image_ref = None
        if args.image:
            data = await asyncio.to_thread(Path(args.image).read_bytes)
            image_ref = save_image(data, s.upload_dir, s.max_image_mb * 1024 * 1024)
        ctx = AppContext(pool=pool, thread_id=args.thread, upload_dir=s.upload_dir)
        result = await run_turn(graph, ctx, args.message, image_ref)

    print(f"\n[{result.agent}]  intent={result.intent}  tools={result.tools_used}\n")
    print(result.reply)
    if args.verbose:
        for key in ("quote", "claim"):
            if getattr(result, key):
                print(f"\n--- {key} ---\n" + json.dumps(getattr(result, key), indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("message", nargs="?", default="")
    p.add_argument("-t", "--thread", default="cli")
    p.add_argument("--image")
    p.add_argument("--reset", action="store_true")
    p.add_argument("-v", "--verbose", action="store_true")
    asyncio.run(main(p.parse_args()))
