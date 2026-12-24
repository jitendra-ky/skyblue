from __future__ import annotations

import pytest
from sqlalchemy import text

from tests.helpers import offers, ping, ready
from tomato.adapters.postgres.database import Database
from tomato.bootstrap import Application
from tomato.identity.contracts import Principal
from tomato.shared.exceptions import Refusal
from tomato.shared.types import Row

pytestmark = pytest.mark.anyio


async def test_expiry_replacement_and_delivery(
    app: Application, db: Database, people: list[Principal], basket: Row
) -> None:
    buyer, kitchen, first, second = people
    await ping(app, first)
    await ping(app, second, 77.01)
    oid = await ready(app, people, basket)
    assert not await offers(app, first)
    await app.runner.run_once("DISPATCH")
    (invitation,) = await offers(app, first)
    with pytest.raises(Refusal, match="NOT_FOUND"):
        await app.call(lambda h: h.accept.handle(second, second.id, invitation))
    async with db.sessions.begin() as s:
        await s.execute(text("update offers set issued_at=now()-interval '30 s',expires_at=now()"))
    with pytest.raises(Refusal, match="OFFER_EXPIRED"):
        await app.call(lambda h: h.accept.handle(first, first.id, invitation))
    await app.runner.run_once("DISPATCH")
    (replacement,) = await offers(app, second)

    async def accept() -> Row | Refusal:
        return await app.call(lambda h: h.accept.handle(second, second.id, replacement))

    result = await accept()
    await app.call(lambda h: h.status.handle(second, oid, "PICKED_UP"))
    for _ in range(2):
        await app.call(lambda h: h.status.handle(second, oid, "DELIVERED"))
    assert await accept() == result
    async with db.sessions() as s:
        assert await s.scalar(text("select sum(active_load) from riders")) == 0
        assert await s.scalar(text("select count(*) from assignments")) == 1


async def test_wake_movement_and_wait(
    app: Application, db: Database, people: list[Principal], basket: Row
) -> None:
    _, _, first, second = people
    await ready(app, people, basket)
    await app.runner.run_once("DISPATCH")
    async with db.sessions.begin() as s:
        assert await s.scalar(text("select search_round from orders")) == 2
        await s.execute(
            text("""update orders set placed_at=now()-interval '3 min',
         accepted_at=now()-interval '3 min',ready_at=now()-interval '2 min'""")
        )
        await s.execute(text("update jobs set due_at=now() where kind='CheckDispatchWait'"))
    await app.runner.run_once("DEADLINES")
    await ping(app, first, 77.01)
    await app.runner.run_once("DISPATCH")
    await app.runner.run_once("DISPATCH")
    (offer,) = await offers(app, first)
    await ping(app, second)
    assert await offers(app, first) == [offer]
    await ping(app, first, 77.2)
    assert not await offers(app, first)
    await app.runner.run_once("DISPATCH")
    assert len(await offers(app, second)) == 1
    async with db.sessions() as s:
        assert (
            await s.scalar(
                text("select count(*) from order_events where event_type='DISPATCH_WAIT'")
            )
            == 1
        )
