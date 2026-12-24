"""100 independent geographies per capacity. Multiple committed claims per order."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from functools import partial

import pytest
from sqlalchemy import text

from tomato.adapters.postgres.database import Database
from tomato.bootstrap import Application
from tomato.identity.contracts import Principal
from tomato.shared.exceptions import Refusal
from tomato.shared.types import Role, Row

N = 100
pytestmark = pytest.mark.anyio


async def setup(db: Database, cap: int) -> None:
    async with db.sessions.begin() as s:

        async def execute(stmt: str) -> None:
            await s.execute(text(stmt), {"cap": cap, "n": N})

        await execute(
            "INSERT INTO actors(id,role) VALUES(1,'CUSTOMER'),(2,'RESTAURANT'),(3,'ADMIN')"
        )
        await execute("INSERT INTO restaurants(id,name,pickup) VALUES(2,'K','POINT(0 0)')")
        await execute(
            "INSERT INTO actors(id,role) SELECT 1000+i,'RIDER' FROM generate_series(1,2*:n) i"
        )
        await execute(
            "INSERT INTO riders(id,capacity) SELECT id,:cap FROM actors WHERE role='RIDER'"
        )
        await execute("""INSERT INTO rider_positions(rider_id,position,received_at,usable_at,online_epoch)
            SELECT 1000+i,ST_SetSRID(ST_MakePoint((i-1)%100*0.1,0),4326),now(),now(),1
            FROM generate_series(1,2*:n) i""")
        await execute("""INSERT INTO orders(id,customer_id,restaurant_id,idempotency_key,request_fingerprint,
          total_minor,currency,pickup,dropoff,status,placed_at,accepted_at,ready_at)
          SELECT i,1,2,i::text,'a',100,'USD',ST_SetSRID(ST_MakePoint((i-1)%100*0.1,0),4326),'POINT(0 0)',
             'READY',now(),now(),now() FROM generate_series(1,(:cap+1)*:n) i""")
        await execute("""INSERT INTO payment_events(environment,provider,event_id,reported_order_id,order_id,
        amount_minor,signed_at,decided_at,outcome) SELECT 'test','mock',id::text,id::text,id,100,now(),now(),'APPLIED' FROM orders""")
        await execute("""INSERT INTO offers(order_id,rider_id,online_epoch,search_round,issued_at,expires_at,state,closed_at)
        SELECT id,1101+(id-1)%100,1,1,now(),now()+interval '30 s',
            CASE WHEN id>200 THEN 'ACCEPTED' ELSE 'OPEN' END,CASE WHEN id>200 THEN now() END FROM orders WHERE id>100""")
        await execute("""INSERT INTO assignments(offer_id,order_id,rider_id,assigned_at)
               SELECT id,order_id,rider_id,now() FROM offers WHERE state='ACCEPTED'""")


async def check(db: Database) -> None:
    async with db.sessions() as s:
        assert not (
            await s.execute(
                text("""SELECT r.id FROM riders r LEFT JOIN assignments a
           ON a.rider_id=r.id AND ended_at IS NULL GROUP BY r.id HAVING count(a.offer_id)<>active_load OR active_load>capacity""")
            )
        ).all()
        assert not (
            await s.execute(
                text("""SELECT order_id FROM assignments WHERE ended_at IS NULL
                GROUP BY order_id HAVING count(*)>1""")
            )
        ).all()
        assert not await s.scalar(text("select count(*) from jobs where state='FAILED'"))


async def race(*calls: Callable[[], Awaitable[object]]) -> list[object]:
    gate = asyncio.Barrier(len(calls))

    async def go(fn: Callable[[], Awaitable[object]]) -> object:
        await gate.wait()
        return await fn()

    return await asyncio.gather(*(go(fn) for fn in calls), return_exceptions=True)


async def batches(operation: Callable[[int], Awaitable[None]]) -> None:
    for start in range(1, N + 1, 6):
        await asyncio.gather(*(operation(i) for i in range(start, min(start + 6, N + 1))))


@pytest.mark.parametrize("cap", [1, 2])
async def test_c3_c4_one_hundred_races(app: Application, db: Database, cap: int) -> None:
    await setup(db, cap)
    other = Application(app.settings, db)

    async def search(worker: Application, oid: int) -> Row | None:
        return await worker.call(lambda h: h.jobs["FindRider"].run({"order_id": oid}))

    async def duplicate(i: int) -> None:
        assert await race(partial(search, app, i), partial(search, other, i)) == [None, None]

    await batches(duplicate)
    await check(db)
    async with db.sessions.begin() as s:
        result = await s.execute(
            text("""UPDATE offers SET issued_at=now()-interval '30 s',expires_at=now()
            WHERE order_id<=100 RETURNING order_id,id,rider_id""")
        )
        expired = {oid: invite for oid, invite, rid in result if rid == 1000 + oid}
        assert len(expired) == N
        await s.execute(
            text(
                "UPDATE rider_positions SET received_at=statement_timestamp(),usable_at=statement_timestamp()"
            )
        )

    async def expire(i: int) -> None:
        claim = {"order_id": i, "inputs": {"offer_id": expired[i]}}

        async def timer() -> None:
            await app.call(lambda h: h.jobs["ExpireOffer"].run(claim))

        assert await race(timer, partial(search, other, i)) == [None, None]
        await search(app, i)
        await timer()

    await batches(expire)
    await check(db)
    async with db.sessions.begin() as s:
        offers: dict[int, int] = dict(
            (await s.execute(text("SELECT order_id,id FROM offers WHERE state='OPEN'")))
            .tuples()
            .all()
        )
        assert len(offers) == 2 * N
        assert await s.scalar(text("SELECT count(*) FROM offers WHERE state='EXPIRED'")) == N
        assert (
            await s.scalar(text("SELECT count(*) FROM offers WHERE state='OPEN' AND rider_id<1101"))
            == 0
        )

    async def contend(i: int) -> None:
        p = Principal(1100 + i, Role.RIDER)

        async def accept(worker: Application, oid: int) -> Row | Refusal:
            return await worker.call(lambda h: h.accept.handle(p, p.id, offers[oid]))

        results = await race(partial(accept, app, i), partial(accept, other, i + N))
        assert sum(isinstance(x, Refusal) and x.status == 409 for x in results) == 1, results
        (winner,) = [x for x in results if isinstance(x, dict)]
        oid = int(winner["order_id"])
        assert await accept(app, oid) == winner
        if i % 2:
            await app.call(lambda h: h.status.handle(p, oid, "PICKED_UP"))

            async def close() -> Row | Refusal:
                return await app.call(lambda h: h.status.handle(p, oid, "DELIVERED"))
        else:

            async def close() -> Row | Refusal:
                return await app.call(
                    lambda h: h.status.handle(Principal(3, Role.ADMIN), oid, "CANCELLED", "test")
                )

        outcomes = await race(close, close)
        assert isinstance(outcomes[0], dict) and outcomes[0] == outcomes[1]

    await batches(contend)
    await check(db)
    async with db.sessions() as s:
        assert (
            await s.scalar(text("SELECT count(*) FROM assignments WHERE ended_at IS NOT NULL")) == N
        )
        assert await s.scalar(text("SELECT sum(active_load) FROM riders")) == N * (cap - 1)
        assert await s.scalar(text("SELECT count(*) FROM payment_reviews")) == N // 2
