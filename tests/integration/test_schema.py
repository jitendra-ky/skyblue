from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import Result, text
from sqlalchemy.exc import IntegrityError

from tomato.adapters.postgres.database import Database
from tomato.adapters.postgres.models_v1 import metadata

pytestmark = pytest.mark.anyio


async def test_schema(db: Database) -> None:
    tables = [*metadata.tables, "rate_limit_buckets"]
    assert len(tables) == 17
    async with db.sessions() as s:
        assert await s.scalar(text("select postgis_version()"))
        assert (
            await s.scalar(
                text("""select count(*) from information_schema.columns
        where table_schema=current_schema() and table_name=any(:tables)"""),
                {"tables": tables},
            )
            == 129
        )
        assert (
            await s.scalar(
                text("""select count(*) from information_schema.table_constraints
        where table_schema=current_schema() and constraint_type='FOREIGN KEY'""")
            )
            == 24
        )


async def test_integrity(db: Database) -> None:
    async with db.sessions() as s:

        async def execute(stmt: str) -> Result[Any]:
            return await s.execute(text(stmt))

        async def reject(stmt: str) -> None:
            with pytest.raises(IntegrityError):
                async with s.begin_nested():
                    await execute(stmt)

        await execute(
            "insert into actors(id,role) values (1,'CUSTOMER'),(2,'RESTAURANT'),(3,'RIDER'),(4,'RIDER'),(5,'RESTAURANT')"
        )
        bucket = "insert into rate_limit_buckets values ('test',{},'support.ask',now())"
        await execute(bucket.format(1))
        await reject(bucket.format(1))
        await reject(bucket.format(999))
        await reject("insert into riders(id,capacity) values(1,2)")
        await execute("insert into riders(id,capacity) values(3,1),(4,1)")
        await reject("update riders set active_load=1")
        await execute(
            """insert into restaurants(id,name,pickup) select id,'Kitchen','POINT(0 0)' from actors where role='RESTAURANT'"""
        )
        await execute(
            "insert into menu_items(id,restaurant_id,name,price_minor) values (11,2,'Lunch',1250),(12,5,'Tea',50)"
        )
        order = """insert into orders(id,customer_id,restaurant_id,idempotency_key,request_fingerprint,total_minor,currency,pickup,dropoff)
        values ({},1,2,'{}','a',1250,'USD','POINT(0 0)','POINT(0 1)')"""
        await execute(order.format(101, "a"))
        await execute(order.format(102, "b"))
        await reject(order.format(103, "a"))
        await reject("insert into order_items values(101,2,12,'Tea',50,1)")
        await reject("update orders set status='READY'")
        payment = """insert into payment_events(id,environment,provider,event_id,reported_order_id,order_id,amount_minor,signed_at,decided_at,outcome)
        values({},'test','mock','{}','101',101,1250,now(),now(),'{}')"""
        await execute(payment.format(1, "a", "APPLIED"))
        await reject(payment.format(2, "a", "EXTRA"))
        await reject(payment.format(2, "b", "APPLIED"))
        await execute(payment.format(2, "b", "EXTRA"))
        review = (
            "insert into payment_reviews(payment_event_id,reason,opened_at) values(2,'EXTRA',now())"
        )
        await execute(review)
        await reject(review)
        job = "insert into jobs(queue,kind,order_id,work_key,due_at) values ('DISPATCH','FindRider',101,'search/101',now())"
        async with s.begin_nested() as savepoint:
            await execute(
                "update orders set accepted_at=placed_at,ready_at=placed_at,status='READY'"
            )
            await execute(job)
            await reject(job)
            await reject("update jobs set state='RUNNING'")
            await savepoint.rollback()
        assert not (await execute("select * from jobs")).all()
        offer = """insert into offers(id,order_id,rider_id,online_epoch,search_round,issued_at,expires_at)
        values({}, {}, {},1,1,now(),now()+interval '30 seconds')"""
        await execute(offer.format(1, 101, 3))
        await execute(offer.format(2, 102, 3))
        await reject(offer.format(3, 101, 4))
        assignment = (
            "insert into assignments(offer_id,order_id,rider_id,assigned_at) values({},{},{},now())"
        )
        await reject(assignment.format(1, 101, 3))
        await reject("update offers set state='ACCEPTED',closed_at=expires_at")
        await execute("update offers set state='ACCEPTED',closed_at=now()")
        await reject(assignment.format(1, 101, 4))
        await execute(assignment.format(1, 101, 3))
        await reject(assignment.format(2, 102, 3))
        await execute(offer.format(3, 101, 4))
        await execute("update offers set state='ACCEPTED',closed_at=now() where id=3")
        await reject(assignment.format(3, 101, 4))
        await reject("delete from assignments")
        close = "update assignments set ended_at=now(),end_reason='CANCELLED'"
        await execute(close)
        await reject(close)
        assert (await execute("select sum(active_load) from riders")).scalar() == 0
