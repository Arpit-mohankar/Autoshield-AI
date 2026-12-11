"""Insert / refresh the demo policies.  python -m scripts.seed_policies"""

import asyncio

from app.db.seed import demo_policies, seed_policies
from scripts._common import db_pool


async def main() -> None:
    async with db_pool() as pool:
        await seed_policies(pool)
    for p in demo_policies():
        print(f"{p['policy_no']}  {p['status']:7s} {p['plan']:13s} {p['vehicle_model']}")


if __name__ == "__main__":
    asyncio.run(main())
