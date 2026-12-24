from __future__ import annotations

import asyncio
from functools import partial

import pytest
from sqlalchemy import text

from tomato.adapters.postgres.database import Database
from tomato.adapters.postgres.job_queue import SqlJobQueue
from tomato.adapters.postgres.unit_of_work import SqlUnitOfWork, Transaction, transact
from tomato.runner.runner import JobRunner
from tomato.shared.types import Row

pytestmark = pytest.mark.anyio


async def seed(tx: Transaction) -> None:
    w = SqlUnitOfWork(tx)
    await w.execute("insert into actors(role) values('RIDER')")
    await w.execute("insert into riders(id,capacity) values(1,1)")
    w.schedule("WakeNearby", 1)


class Disable:
    def __init__(self, tx: Transaction) -> None:
        self.w = SqlUnitOfWork(tx)

    async def run(self, claim: Row) -> None:
        await self.w.execute("update actors set enabled=false")


async def test_abandoned_and_duplicate_workers(db: Database) -> None:
    await transact(db, seed)
    q = SqlJobQueue(db)
    runner = JobRunner(q, partial(transact, db), lambda tx: {"WakeNearby": Disable(tx)})
    first, second = await asyncio.gather(q.claim_due("DISPATCH"), q.claim_due("DISPATCH"))
    (old,) = first + second
    async with db.sessions.begin() as s:
        await s.execute(text("update jobs set lease_until=now()"))
    await q.reconcile()
    await runner.execute(old)
    async with db.sessions() as s:
        assert await s.scalar(text("select enabled from actors"))
    assert await runner.run_once("DISPATCH") == 1
    async with db.sessions() as s:
        assert not await s.scalar(text("select enabled from actors"))
        assert await s.scalar(text("select count(*) from jobs where state='DONE'")) == 2


async def test_lost_guard_rolls_back_successors(db: Database) -> None:
    await transact(db, seed)

    class Slow(Disable):
        async def run(self, claim: Row) -> None:
            await super().run(claim)
            self.w.schedule("WakeNearby", 1)
            await self.w.execute("update jobs set lease_until=clock_timestamp()")

    runner = JobRunner(SqlJobQueue(db), partial(transact, db), lambda tx: {"WakeNearby": Slow(tx)})
    await runner.run_once("DISPATCH")
    async with db.sessions() as s:
        assert await s.scalar(text("select enabled from actors"))
        assert await s.scalar(text("select count(*) from jobs")) == 1
        assert await s.scalar(text("select state from jobs")) == "RUNNING"


async def test_merge_retry_and_malformed(db: Database) -> None:
    await transact(db, seed)
    q = SqlJobQueue(db)
    (old,) = await q.claim_due("DISPATCH")
    async with db.sessions.begin() as s:
        await s.execute(
            text(
                "insert into jobs(queue,kind,rider_id,work_key,due_at) values ('DISPATCH','WakeNearby',1,'available/1',now())"
            )
        )
    await q.fail(old, "OUTAGE")
    runner = JobRunner(q, partial(transact, db), lambda tx: {})
    await runner.run_once("DISPATCH")
    async with db.sessions() as s:
        assert await s.scalar(text("select attempts from jobs where state='FAILED'")) == 2
