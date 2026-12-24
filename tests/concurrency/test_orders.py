from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import text

from tomato.adapters.postgres.database import Database
from tomato.bootstrap import Application
from tomato.identity.contracts import Principal
from tomato.shared.exceptions import Refusal
from tomato.shared.types import Role, Row

pytestmark = pytest.mark.anyio


async def test_twenty_checkouts(
    app: Application, db: Database, basket: Row, people: list[Principal]
) -> None:
    buyer, kitchen, *_ = people
    gate = asyncio.Barrier(20)

    async def buy(i: int) -> tuple[int, Row]:
        cmd = basket | {"items": basket["items"][:: 1 if i % 2 else -1]}
        await gate.wait()
        return await app.call(lambda h: h.place.handle(buyer, cmd))

    results = await asyncio.gather(*(buy(i) for i in range(20)))
    assert sum(code == 201 for code, _ in results) == 1
    assert len({row["id"] for _, row in results}) == 1
    order_id = int(results[0][1]["id"])
    async with db.sessions.begin() as s:
        assert await s.scalar(text("select count(*) from orders")) == 1
        assert await s.scalar(text("select count(*) from jobs where kind='CheckPayment'")) == 1
        await s.execute(text("update menu_items set available=false,price_minor=100"))
    app = Application(app.settings, db)
    assert await app.call(lambda h: h.place.handle(buyer, basket)) == (200, results[0][1])
    with pytest.raises(Refusal, match="IDEMPOTENCY"):
        await app.call(lambda h: h.place.handle(buyer, basket | {"items": basket["items"][:1]}))
    with pytest.raises(Refusal, match="ITEM_UNAVAILABLE"):
        await app.call(lambda h: h.place.handle(buyer, basket | {"key": "new"}))
    with pytest.raises(Refusal, match="NOT_FOUND"):
        await app.call(lambda h: h.status.handle(kitchen, order_id, "ACCEPTED"))
    with pytest.raises(Refusal):
        await app.call(
            lambda h: h.status.handle(Principal(buyer.id + 1, Role.CUSTOMER), order_id, "CANCELLED")
        )
    for _ in range(2):
        await app.call(lambda h: h.status.handle(buyer, order_id, "CANCELLED"))
    assert (await app.call(lambda h: h.place.handle(buyer, basket)))[1]["status"] == "CANCELLED"


async def test_expire_unpaid(
    app: Application, db: Database, people: list[Principal], basket: Row
) -> None:
    buyer, *_ = people
    _, order = await app.call(lambda h: h.place.handle(buyer, basket))
    async with db.sessions.begin() as s:
        await s.execute(text("update orders set placed_at=now()-interval '10 min'"))
        await s.execute(text("update jobs set due_at=now()"))
    await app.runner.run_once("DEADLINES")
    async with db.sessions() as s:
        assert await s.scalar(text("select cancellation_reason from orders")) == "PAYMENT_TIMEOUT"


async def test_checkout_key_scope_and_frozen_payment(
    app: Application, db: Database, people: list[Principal], basket: Row, profiles: Row
) -> None:
    from datetime import UTC, datetime

    from tomato.payments.types import VerifiedPaymentEvent

    first = people[0]
    second = Principal(int(profiles["customers"][1]["id"]), Role.CUSTOMER)
    _, original = await app.call(lambda h: h.place.handle(first, basket))
    async with db.sessions.begin() as s:
        await s.execute(text("UPDATE menu_items SET price_minor=100"))
    code, other = await app.call(lambda h: h.place.handle(second, basket))
    assert code == 201 and other["id"] != original["id"] and other["total"] == 200
    assert await app.call(lambda h: h.place.handle(first, basket)) == (200, original)
    paid = VerifiedPaymentEvent("frozen", int(original["id"]), original["total"], datetime.now(UTC))
    assert await app.call(lambda h: h.pay.handle(paid)) == "APPLIED"
    async with db.sessions() as s:
        assert (
            await s.scalar(
                text("select sum(unit_price_minor*quantity) from order_items where order_id=:oid"),
                {"oid": int(original["id"])},
            )
            == 1500
        )
