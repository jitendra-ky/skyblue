from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import pytest
from sqlalchemy import text

from tests.helpers import assign, offers, ping, ready
from tomato.adapters.postgres.database import Database
from tomato.bootstrap import Application
from tomato.identity.contracts import Principal
from tomato.payments.types import VerifiedPaymentEvent
from tomato.shared.exceptions import Refusal
from tomato.shared.types import Role, Row

pytestmark = pytest.mark.anyio


async def admin(db: Database) -> Principal:
    async with db.sessions.begin() as s:
        actor = await s.scalar(text("INSERT INTO actors(role) VALUES ('ADMIN') RETURNING id"))
    assert actor
    return Principal(actor, Role.ADMIN)


@pytest.mark.parametrize("pickup", [True, False])
async def test_cancellation_competes_with_custody(
    app: Application, db: Database, people: list[Principal], basket: Row, pickup: bool
) -> None:
    operator = await admin(db)
    rider = people[2]
    offer = 0
    if pickup:
        oid = await assign(app, people, basket)
    else:
        oid = await ready(app, people, basket)
        with pytest.raises(Refusal, match="NOT_FOUND"):
            await app.call(lambda h: h.status.handle(rider, oid, "PICKED_UP"))
        await ping(app, rider)
        await app.runner.run_once("DISPATCH")
        (offer,) = await offers(app, rider)
    gate = asyncio.Barrier(2)

    async def take() -> Row | Refusal:
        await gate.wait()
        if pickup:
            return await app.call(lambda h: h.status.handle(rider, oid, "PICKED_UP"))
        return await app.call(lambda h: h.accept.handle(rider, rider.id, offer))

    async def cancel() -> Row | Refusal:
        await gate.wait()
        return await app.call(lambda h: h.status.handle(operator, oid, "CANCELLED", "safety"))

    custody, closed = await asyncio.gather(take(), cancel(), return_exceptions=True)
    for result in (custody, closed):
        assert isinstance(result, dict) or (
            isinstance(result, Refusal) and result.status in (404, 409)
        ), result
    cancelled = isinstance(closed, dict)
    if pickup:
        assert cancelled != isinstance(custody, dict)
    else:
        assert cancelled
    async with db.sessions() as s:
        assert await s.scalar(text("select status from orders")) == (
            "CANCELLED" if cancelled else "PICKED_UP"
        )
        assert await s.scalar(text("select sum(active_load) from riders")) == int(not cancelled)
        assert await s.scalar(
            text("select count(*) from assignments where ended_at is null")
        ) == int(not cancelled)
        assert await s.scalar(text("select count(*) from payment_reviews")) == int(cancelled)
        assert not await s.scalar(text("select count(*) from offers where state='OPEN'"))


@pytest.mark.parametrize("expired", [False, True])
async def test_receipt_deadline_race(
    app: Application, db: Database, people: list[Principal], basket: Row, expired: bool
) -> None:
    customer, kitchen, *_ = people
    _, row = await app.call(lambda h: h.place.handle(customer, basket))
    oid = int(row["id"])
    async with db.sessions.begin() as s:
        await s.execute(
            text("update orders set placed_at=clock_timestamp()-interval '599 seconds'")
        )
    event = VerifiedPaymentEvent("payment", oid, row["total"], datetime.now(UTC))
    assert await app.call(lambda h: h.pay.handle(event)) == "APPLIED"
    with pytest.raises(Refusal, match="DUPLICATE_EVENT"):
        await app.call(lambda h: h.pay.handle(event))
    async with db.sessions.begin() as s:
        if expired:
            await s.execute(
                text("update payment_events set decided_at=clock_timestamp()-interval '5 minutes'")
            )
        await s.execute(text("update jobs set due_at=now() where queue='DEADLINES'"))
    stream = await app.track.handle(customer, oid)
    first = await anext(stream)
    assert first and first["progress"] == "WAITING_FOR_RESTAURANT"
    gate = asyncio.Barrier(2)

    async def timers() -> int:
        await gate.wait()
        return await app.runner.run_once("DEADLINES")

    async def accept() -> Row | Refusal:
        await gate.wait()
        return await app.call(lambda h: h.status.handle(kitchen, oid, "ACCEPTED"))

    jobs, result = await asyncio.gather(timers(), accept(), return_exceptions=True)
    assert jobs == 2
    if expired:
        assert isinstance(result, Refusal) and result.status == 409
    else:
        assert isinstance(result, dict)
    await app.hub.tick()
    update = await anext(stream)
    assert update and update["status"] == ("CANCELLED" if expired else "ACCEPTED")
    if expired:
        assert await anext(stream, None) is None
    await stream.aclose()
    async with db.sessions() as s:
        assert await s.scalar(text("select count(*) from payment_reviews")) == int(expired)
        assert not await s.scalar(text("select count(*) from jobs where state='FAILED'"))


async def test_customer_cancel_competes_with_acceptance(
    app: Application, db: Database, people: list[Principal], basket: Row
) -> None:
    buyer, kitchen, *_ = people
    _, row = await app.call(lambda h: h.place.handle(buyer, basket))
    oid = int(row["id"])
    event = VerifiedPaymentEvent("payment", oid, row["total"], datetime.now(UTC))
    await app.call(lambda h: h.pay.handle(event))
    gate = asyncio.Barrier(2)

    async def change(p: Principal, target: str) -> Row | Refusal:
        await gate.wait()
        return await app.call(lambda h: h.status.handle(p, oid, target))

    outcomes = await asyncio.gather(
        change(buyer, "CANCELLED"), change(kitchen, "ACCEPTED"), return_exceptions=True
    )
    assert sum(isinstance(r, dict) for r in outcomes) == 1
    assert sum(isinstance(r, Refusal) and r.status == 409 for r in outcomes) == 1
    async with db.sessions() as s:
        status = await s.scalar(text("select status from orders"))
        assert status in ("ACCEPTED", "CANCELLED")
        assert await s.scalar(text("select count(*) from payment_reviews")) == int(
            status == "CANCELLED"
        )
