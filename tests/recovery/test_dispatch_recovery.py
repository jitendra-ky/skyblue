from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import text

from tests.helpers import offers, ping, ready
from tomato.adapters.postgres.database import Database
from tomato.adapters.postgres.unit_of_work import Transaction
from tomato.bootstrap import Application
from tomato.identity.contracts import Principal
from tomato.shared.types import Row

pytestmark = pytest.mark.anyio


async def test_abandoned_search_and_missing_expiry(
    app: Application, db: Database, people: list[Principal], basket: Row
) -> None:
    first, second = people[2:]
    await ping(app, first)
    await ping(app, second, 77.01)
    await app.runner.run_once("DISPATCH")
    await ready(app, people, basket)
    old = app.runner
    (abandoned,) = await old.queue.claim_due("DISPATCH", 1)
    async with db.sessions.begin() as s:
        await s.execute(text("UPDATE jobs SET lease_until=now() WHERE state='RUNNING'"))
    new = Application(app.settings, db).runner
    async with asyncio.timeout(30):
        await new.queue.reconcile()
        (retry,) = await new.queue.claim_due("DISPATCH", 1)
        await asyncio.gather(new.execute(retry), old.execute(abandoned))
        # Re-deliver a committed claim after losing the worker acknowledgement.
        await new.execute(retry)
    assert len(await offers(app, first)) == 1
    async with db.sessions.begin() as s:
        assert await s.scalar(text("SELECT count(*) FROM offers")) == 1
        await s.execute(text("DELETE FROM jobs WHERE kind='ExpireOffer'"))
        await s.execute(
            text("UPDATE offers SET issued_at=now()-interval '30 seconds',expires_at=now()")
        )
    assert not await offers(app, first)
    async with asyncio.timeout(30):
        await new.queue.reconcile()
        await new.run_once("DEADLINES")
        await new.run_once("DISPATCH")
    assert len(await offers(app, second)) == 1
    async with db.sessions() as s:
        assert await s.scalar(text("SELECT count(*) FROM offers WHERE state='EXPIRED'")) == 1
        assert not await s.scalar(text("SELECT count(*) FROM jobs WHERE state='FAILED'"))


async def test_failed_schedule_rolls_back_ready(
    app: Application,
    db: Database,
    people: list[Principal],
    basket: Row,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original = Transaction.flush

    async def unavailable(tx: Transaction) -> None:
        if any(item["kind"] == "FindRider" for item in tx.pending.values()):
            raise ConnectionError("queue unavailable")
        await original(tx)

    with monkeypatch.context() as patch:
        patch.setattr(Transaction, "flush", unavailable)
        with pytest.raises(ConnectionError):
            await ready(app, people, basket)
    async with db.sessions() as s:
        assert await s.scalar(text("select status from orders")) == "ACCEPTED"
        oid = await s.scalar(text("select id from orders"))
        assert oid
        assert not await s.scalar(
            text("select count(*) from order_events where event_type='READY'")
        )
    await app.call(lambda h: h.status.handle(people[1], oid, "READY"))
    async with db.sessions.begin() as s:
        await s.execute(text("DELETE FROM jobs WHERE kind='FindRider'"))
    await app.runner.queue.reconcile()
    async with db.sessions() as s:
        assert (
            await s.scalar(
                text("select count(*) from jobs where kind='FindRider' and state='PENDING'")
            )
            == 1
        )
