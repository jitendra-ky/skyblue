from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import pytest
from sqlalchemy import text

from tomato.adapters.postgres.database import Database
from tomato.bootstrap import Application
from tomato.identity.contracts import Principal
from tomato.payments.types import VerifiedPaymentEvent
from tomato.shared.exceptions import Refusal
from tomato.shared.types import PaymentOutcome, Row

pytestmark = pytest.mark.anyio


async def test_concurrent_receipts(
    app: Application, db: Database, people: list[Principal], basket: Row
) -> None:
    buyer, kitchen, *_ = people
    _, row = await app.call(lambda h: h.place.handle(buyer, basket))
    oid = int(row["id"])

    async def pay(key: str, amount: int = 1500, order: int = oid) -> PaymentOutcome | Refusal:
        event = VerifiedPaymentEvent(key, order, amount, datetime.now(UTC))
        return await app.call(lambda h: h.pay.handle(event))

    assert await pay("unknown", order=9999) == "UNKNOWN_ORDER"
    assert await pay("wrong", 1) == "AMOUNT_MISMATCH"
    outcomes = await asyncio.gather(pay("a"), pay("a"), pay("b"), return_exceptions=True)
    assert outcomes.count("APPLIED") == outcomes.count("EXTRA") == 1
    assert sum(isinstance(e, Refusal) and e.status == 409 for e in outcomes) == 1
    app = Application(app.settings, db)
    with pytest.raises(Refusal, match="DUPLICATE_EVENT"):
        await pay("a", 1)
    async with db.sessions.begin() as s:
        assert await s.scalar(text("select count(*) from payment_events")) == 4
        assert await s.scalar(text("select count(*) from jobs where kind='CheckRestaurant'")) == 1
        await s.execute(
            text(
                "update payment_events set decided_at=now()-interval '5 minutes' where outcome='APPLIED'"
            )
        )
    with pytest.raises(Refusal, match="ORDER_EXPIRED"):
        await app.call(lambda h: h.status.handle(kitchen, oid, "ACCEPTED"))
    assert await pay("late") == "LATE"
    async with db.sessions() as s:
        assert await s.scalar(text("select count(*) from payment_reviews")) == 4
        assert (
            await s.scalar(text("select cancellation_reason from orders")) == "RESTAURANT_TIMEOUT"
        )


async def test_superseded_timer_and_cancellation(
    app: Application, db: Database, people: list[Principal], basket: Row
) -> None:
    buyer, kitchen, *_ = people
    _, row = await app.call(lambda h: h.place.handle(buyer, basket))
    oid = int(row["id"])
    async with db.sessions.begin() as s:
        await s.execute(text("update orders set placed_at=now()-interval '599 seconds'"))
        await s.execute(text("update jobs set due_at=now() where kind='CheckPayment'"))
    evt = VerifiedPaymentEvent("p", oid, 1500, datetime.now(UTC))
    assert await app.call(lambda h: h.pay.handle(evt)) == "APPLIED"
    await app.runner.run_once("DEADLINES")
    with pytest.raises(Refusal, match="INVALID_TRANSITION"):
        await app.call(lambda h: h.status.handle(kitchen, oid, "READY"))
    await app.call(lambda h: h.status.handle(kitchen, oid, "ACCEPTED"))
    with pytest.raises(Refusal, match="CANNOT_CANCEL"):
        await app.call(lambda h: h.status.handle(buyer, oid, "CANCELLED"))
    await app.call(lambda h: h.status.handle(kitchen, oid, "CANCELLED", "Unavailable"))
    async with db.sessions() as s:
        assert await s.scalar(text("select reason from payment_reviews")) == "PAID_CANCELLATION"
