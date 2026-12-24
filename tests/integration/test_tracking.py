from __future__ import annotations

import pytest

from tests.helpers import assign, ping
from tomato.adapters.postgres.database import Database
from tomato.bootstrap import Application
from tomato.identity.contracts import Principal
from tomato.shared.exceptions import Refusal
from tomato.shared.types import Role, Row

pytestmark = pytest.mark.anyio


async def test_live_cleanup(app: Application, people: list[Principal], basket: Row) -> None:
    buyer, kitchen, rider, _ = people
    oid = await assign(app, people, basket)
    await app.runner.run_once("ETA")
    view = await app.get.handle(buyer, oid)
    assert view["eta"] and view["position"]["lat"] == 12
    assert "position" not in await app.get.handle(kitchen, oid)
    with pytest.raises(Refusal):
        await app.track.handle(Principal(buyer.id + 1, Role.CUSTOMER), oid)
    stream = await app.track.handle(buyer, oid)
    first = await anext(stream)
    assert first
    assert first["eta"] == view["eta"]
    await ping(app, rider, 77.001)
    changed = await app.reader.changed_views({oid: first["revision"]})
    point = changed[oid]
    assert point and point["lng"] == 77.001
    await app.hub.tick()
    moved = await anext(stream)
    assert moved and moved["position"]["lng"] == 77.001
    await app.call(lambda h: h.status.handle(rider, oid, "PICKED_UP"))
    await app.runner.run_once("ETA")
    await app.hub.tick()
    f = (await app.reader.read_snapshot(buyer, oid))["relation"]
    assert f["first_eta"] == first["eta"] and f["current_eta"] < first["eta"]
    await app.call(lambda h: h.status.handle(rider, oid, "DELIVERED"))
    await app.hub.tick()
    last = await anext(stream)
    assert last
    assert last["status"] == "DELIVERED" and not last["position"] and not last["eta"]
    assert await anext(stream, None) is None and not app.hub.subscribers
    assert len([row async for row in await app.track.handle(buyer, oid)]) == 1
    with pytest.raises(Refusal):
        await app.get.handle(rider, oid)


async def test_lost_authorization(
    app: Application, db: Database, people: list[Principal], basket: Row
) -> None:
    from sqlalchemy import text

    oid = await assign(app, people, basket)
    stream = await app.track.handle(people[0], oid)
    await anext(stream)
    async with db.sessions.begin() as s:
        await s.execute(text("update actors set enabled=false where role='CUSTOMER'"))
    await app.hub.tick()
    assert await anext(stream, None) is None
