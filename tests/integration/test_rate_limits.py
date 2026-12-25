from datetime import timedelta

import pytest
from sqlalchemy import text

from tomato.adapters.postgres.database import Database
from tomato.adapters.postgres.rate_limits import SqlRateLimits
from tomato.adapters.postgres.unit_of_work import Transaction
from tomato.identity.contracts import Principal


@pytest.mark.anyio
async def test_refill_and_bucket_isolation(db: Database, people: list[Principal]) -> None:
    actor = people[0].id
    async with db.sessions.begin() as session:
        limits = SqlRateLimits(Transaction(session))

        async def consume(env: str = "test", operation: str = "support.ask") -> int:
            return await limits.consume(env, actor, operation, burst=2, refill_seconds=10)

        assert [await consume(), await consume()] == [0, 0]
        full = text("SELECT full_at FROM rate_limit_buckets")
        before = await session.scalar(full)
        assert 0 < await consume() <= 10
        assert await session.scalar(full) == before

        # A partial refill rounds up the wait. At one full token we can admit exactly one.
        await session.execute(
            text("UPDATE rate_limit_buckets SET full_at=clock_timestamp()+interval '13.8 seconds'")
        )
        assert await consume() == 4
        await session.execute(
            text("UPDATE rate_limit_buckets SET full_at=clock_timestamp()+interval '10 seconds'")
        )
        boundary = await session.scalar(full)
        assert await consume() == 0
        assert await session.scalar(full) == boundary + timedelta(seconds=10)
        assert await consume() > 0

        # An idle period can refill only to capacity.
        await session.execute(
            text("UPDATE rate_limit_buckets SET full_at=clock_timestamp()-interval '1 hour'")
        )
        assert [await consume(), await consume()] == [0, 0]
        assert await consume() > 0
        assert await consume(env="elsewhere") == 0
        assert await consume(operation="another") == 0
