"""Demo policies for the Claims agent. Dates are relative to today so the demo never expires."""

from datetime import date, timedelta

from psycopg_pool import AsyncConnectionPool

from app.db.repositories import upsert_policies
from app.logging_setup import get_logger

log = get_logger(__name__)


def demo_policies(today: date | None = None) -> list[dict]:
    today = today or date.today()
    start = today - timedelta(days=240)  # ~8 months into a 1-year policy
    end = start + timedelta(days=364)
    lapsed_end = today - timedelta(days=30)

    def policy(**kw) -> dict:
        base = {"start_date": start, "end_date": end, "status": "active", "zero_dep": False}
        return {**base, **kw}

    return [
        policy(
            policy_no="POL-2026-12345",
            holder_name="Priya Sharma",
            vehicle_make="Maruti Suzuki",
            vehicle_model="Swift",
            registration="KA-03-MN-4521",
            engine_cc=1197,
            vehicle_age_years=2,
            idv=520_000,
            plan="comprehensive",
            ncb_percent=20,
        ),
        policy(
            policy_no="POL-2026-67890",
            holder_name="Rahul Verma",
            vehicle_make="Hyundai",
            vehicle_model="Creta",
            registration="MH-12-QR-7788",
            engine_cc=1497,
            vehicle_age_years=1,
            idv=935_000,
            plan="comprehensive",
            zero_dep=True,
            ncb_percent=25,
        ),
        policy(
            policy_no="POL-2026-22222",
            holder_name="Anita Desai",
            vehicle_make="Maruti Suzuki",
            vehicle_model="Alto K10",
            registration="DL-08-CA-1290",
            engine_cc=998,
            vehicle_age_years=7,
            idv=140_000,
            plan="third_party",
            ncb_percent=0,
        ),
        policy(
            policy_no="POL-2025-11111",
            holder_name="Vikram Singh",
            vehicle_make="Tata",
            vehicle_model="Nexon",
            registration="TN-09-BX-3344",
            engine_cc=1199,
            vehicle_age_years=3,
            idv=560_000,
            plan="comprehensive",
            ncb_percent=35,
            start_date=lapsed_end - timedelta(days=364),
            end_date=lapsed_end,
            status="lapsed",
        ),
    ]


async def seed_policies(pool: AsyncConnectionPool) -> int:
    policies = demo_policies()
    await upsert_policies(pool, policies)
    log.info("policies_seeded", count=len(policies))
    return len(policies)
